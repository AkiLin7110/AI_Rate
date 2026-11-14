"""Stable curves, chronological fills and source-separated historical P&L."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api import http_server as api
from backend.storage import sqlite_store as store
from backend.workspace import position_bbg as bbg
from backend.workspace import position_executions as fills
from backend.workspace import position_groups as curves
from backend.workspace import position_pnl as pnl


class CurveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init_databases()
        tables = (
            "position_groups",
            "positions",
            "position_executions",
            "position_pnl_entries",
            "position_bbg_valuations",
            "refresh_jobs",
            "idempotency_keys",
        )
        with store.connect(store.SHARED_DB) as conn:
            cls.schema = [
                r["sql"]
                for r in conn.execute(
                    'SELECT name,sql FROM sqlite_schema WHERE type="table"'
                )
                if r["name"] in tables
            ]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "curve.sqlite3"
        with store.connect(self.path) as conn:
            for sql in self.schema:
                conn.execute(sql)
        for module in (store, api, bbg, fills, curves, pnl):
            p = patch.object(module, "SHARED_DB", self.path)
            p.start()
            self.addCleanup(p.stop)
        self.group = self.create("Curve one")
        self.long = self.position("L1", 1)
        self.short = self.position("L2", -1)

    def create(self, name, ids=None):
        with store.connect(self.path) as conn:
            return curves.create(conn, dict(name=name, position_ids=ids or []))

    def position(self, external, direction, currency="USD", group=True):
        with store.connect(self.path) as conn:
            return store.insert_position(
                conn,
                dict(
                    external_position_id=external,
                    book="Test",
                    ticker=external,
                    country="US",
                    currency=currency,
                    asset_class="bond",
                    trade_date="2026-01-02",
                    direction=direction,
                    entry_price=4,
                    group_id=self.group["id"] if group else None,
                    details={
                        "bbg_valuation": dict(
                            model="yield_dv01",
                            ticker="TEST Curncy",
                            field="PX_LAST",
                            effective_from="2026-01-02",
                            dv01=1000,
                        )
                    },
                ),
            )

    def fill(self, p, action, rate, size, day="2026-11-02", time="09:00", **extra):
        return fills.save(
            dict(
                position_id=p["id"],
                action=action,
                rate=rate,
                dv01=size,
                fees=0,
                executed_at=f"{day}T{time}",
            )
            | extra
        )

    def test_portfolio_periods_include_ungrouped_closed_and_separate_currencies(self):
        standalone = self.position("Standalone", 1, group=False)
        self.position("Missing", 1, group=False)
        sterling = self.position("Sterling", 1, currency="GBP", group=False)
        deleted = self.position("Deleted", 1, group=False)
        for position, day, value in [
            (self.long, "2026-01-05", 20),
            (self.long, "2026-11-01", 30),
            (self.long, "2026-11-02", 40),
            (self.long, "2026-11-06", 10),
            (self.long, "2026-11-09", 999999),
            (self.short, "2026-11-06", -3),
            (standalone, "2026-11-06", 7),
            (sterling, "2026-11-06", 90),
            (deleted, "2026-11-06", 999999),
        ]:
            pnl.record_pnl(
                dict(
                    position_id=position["id"],
                    pnl_date=day,
                    realized=value,
                    unrealized_change=0,
                )
            )
        with store.connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET status='closed' WHERE id=?", (self.short["id"],)
            )
            conn.execute(
                "UPDATE positions SET deleted_at='2026-11-07' WHERE id=?",
                (deleted["id"],),
            )
            conn.execute(
                "UPDATE positions SET linked_trade_sheet_id='sheet-a' WHERE id=?",
                (self.long["id"],),
            )
        response = curves.overview("2026-11-06", "manual")
        overview = response["overview"]
        self.assertEqual(
            (
                overview["position_count"],
                overview["active_count"],
                overview["closed_count"],
            ),
            (5, 4, 1),
        )
        amounts = {a["currency"]: a["metrics"] for a in overview["amounts"]}
        for period, expected in [
            ("day", 14),
            ("week", 54),
            ("month", 84),
            ("year", 104),
        ]:
            self.assertEqual(
                amounts["USD"][period], dict(value=expected, available=3, total=4)
            )
            self.assertEqual(amounts["GBP"][period]["value"], 90)
        self.assertEqual(
            response["items"][0]["amounts"][0]["metrics"]["day"]["value"], 7
        )
        self.assertEqual(overview["period_starts"]["week"], "2026-11-02")
        usd = next(a for a in overview["amounts"] if a["currency"] == "USD")
        self.assertEqual(usd["cumulative"][-1]["value"], 104)
        self.assertEqual(usd["latest_daily"]["daily_pnl"], 14)
        self.assertEqual(len(usd["contributors"]), 4)
        self.assertEqual(len({p["position_id"] for p in usd["contributors"]}), 4)
        filtered = curves.overview("2026-11-06", "manual", "sheet-a")["overview"]
        self.assertEqual(filtered["position_count"], 1)
        self.assertEqual(filtered["amounts"][0]["metrics"]["day"]["value"], 10)

    def test_bbg_portfolio_uses_all_positions_once_and_keeps_missing_distinct_from_zero(
        self,
    ):
        standalone = self.position("Standalone", 1, group=False)
        sterling = self.position("Sterling", 1, currency="GBP", group=False)
        deleted = self.position("Deleted", 1, group=False)
        with store.connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET deleted_at='2026-11-07' WHERE id=?",
                (deleted["id"],),
            )
        values = {
            self.long["id"]: 0,
            self.short["id"]: -5,
            standalone["id"]: None,
            sterling["id"]: 1000,
        }

        def summary(as_of, currency, trade_sheet_id, *, positions_snapshot):
            self.assertEqual({p["id"] for p in positions_snapshot}, set(values))
            return dict(
                positions=[
                    dict(
                        position_id=p["id"],
                        message="test",
                        **{
                            period: values[p["id"]]
                            for period in ("daily", "weekly", "monthly", "yearly")
                        },
                    )
                    for p in positions_snapshot
                    if p["currency"] == currency
                ]
            )

        with patch.object(bbg, "summary", side_effect=summary) as fetch:
            result = curves.overview("2026-11-06")
        self.assertEqual(fetch.call_count, 2)
        amounts = {a["currency"]: a["metrics"] for a in result["overview"]["amounts"]}
        for period in ("day", "week", "month", "year"):
            self.assertEqual(
                amounts["USD"][period], dict(value=-5, available=2, total=3)
            )
            self.assertEqual(amounts["GBP"][period]["value"], 1000)
        self.assertEqual(len(result["items"][0]["legs"]), 2)

    def test_unique_codes_and_permanent_membership_preserve_csv_and_legacy(self):
        second = self.create("Same strategy new round")
        self.assertNotEqual(second["group_code"], self.group["group_code"])
        with store.connect(self.path) as conn:
            saved = store.insert_position(
                conn, dict(external_position_id="L1", book="Test")
            )
            self.assertEqual(saved["group_id"], self.group["id"])
            with self.assertRaises(ValueError):
                store.insert_position(
                    conn, dict(external_position_id="L1", group_id=second["id"])
                )
        ungrouped = self.position("Standalone", 1, group=False)
        self.assertIsNone(ungrouped["group_id"])
        linked = self.create("Attach old holding", [ungrouped["id"]])
        self.assertEqual(store.get_position(ungrouped["id"])["group_id"], linked["id"])

    def test_weighted_cost_partial_close_full_close_and_costs(self):
        self.fill(self.long, "open", 4, 1000, fees=5)
        self.fill(self.long, "add", 4.1, 1000, time="10:00", fees=3)
        self.fill(self.long, "reduce", 4.15, 500, time="11:00")
        state = self.fill(self.long, "close", 4.2, 1500, time="12:00")["state"]
        self.assertEqual(state["remaining_dv01"], 0)
        self.assertAlmostEqual(state["realized_pnl"], -27500, places=6)
        self.assertEqual(state["fees"], 8)
        self.assertAlmostEqual(state["entry_basis"], 4.05)
        self.assertEqual(state["exit_rate"], 4.2)
        self.assertEqual(store.get_position(self.long["id"])["status"], "closed")
        self.assertIsNone(state["weighted_entry"])
        with self.assertRaises(ValueError):
            self.fill(self.long, "open", 4, 1000, time="13:00")

    def test_short_zero_negative_rates_and_bad_inputs(self):
        self.fill(self.short, "open", -0.1, 1000)
        self.assertAlmostEqual(
            self.fill(self.short, "close", 0, 1000, time="10:00")["state"][
                "realized_pnl"
            ],
            10000,
        )
        for change in (
            dict(rate="nan"),
            dict(dv01=-1),
            dict(fees=-1),
            dict(executed_at="2099-01-01T00:00"),
            dict(executed_at="2025-01-01T00:00"),
        ):
            with self.assertRaises(ValueError):
                fills.save(
                    dict(
                        position_id=self.long["id"],
                        action="open",
                        rate=4,
                        dv01=1000,
                        fees=0,
                        executed_at="2026-11-02T09:00",
                    )
                    | change
                )

    def test_overclose_out_of_order_duplicate_and_invalid_void_are_atomic(self):
        opening = self.fill(self.long, "open", 4, 1000, execution_ref="broker-1")[
            "item"
        ]
        for action, size, stamp in [
            ("close", 1001, "10:00"),
            ("close", 500, "10:00"),
            ("reduce", 1000, "10:00"),
            ("add", 100, "08:00"),
        ]:
            with self.assertRaises(ValueError):
                self.fill(self.long, action, 4.1, size, time=stamp)
        with self.assertRaises(ValueError):
            self.fill(
                self.long, "add", 4.1, 100, time="10:00", execution_ref="broker-1"
            )
        close = self.fill(self.long, "close", 4.1, 1000, time="11:00")["item"]
        with self.assertRaises(ValueError):
            fills.void(opening["id"])
        fills.void(close["id"])
        self.assertEqual(store.get_position(self.long["id"])["status"], "active")
        fills.void(opening["id"])
        with store.connect(self.path) as conn:
            self.assertFalse(fills.records(conn, self.long["id"]))
            self.assertEqual(len(fills.records(conn, self.long["id"], True)), 2)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM position_pnl_entries").fetchone()[0],
                0,
            )

    def test_ledger_freezes_direction_currency_and_dates_and_preserves_import(self):
        self.fill(self.long, "open", 4, 1000)
        for field, value in [
            ("direction", -1),
            ("currency", "GBP"),
            ("trade_date", "2026-01-03"),
        ]:
            with store.connect(self.path) as conn:
                with self.assertRaises(ValueError):
                    store.insert_position(
                        conn, dict(external_position_id="L1", **{field: value})
                    )
        with store.connect(self.path) as conn:
            saved = store.insert_position(
                conn, dict(external_position_id="L1", book="Test")
            )
        self.assertTrue(saved["details"]["execution_ledger"])
        with store.connect(self.path) as conn:
            current = store.get_position(self.long["id"], conn)
            edited = store.insert_position(
                conn,
                {
                    **current,
                    "details": {
                        **current["details"],
                        "execution_ledger": False,
                        "execution_original_status": "closed",
                    },
                },
            )
        self.assertTrue(edited["details"]["execution_ledger"])
        self.assertEqual(edited["details"]["execution_original_status"], "active")

    def test_manual_group_periods_lifetime_currency_and_missing_values(self):
        for p, day, value in [
            (self.long, "2026-01-02", 100),
            (self.long, "2026-11-02", 10),
            (self.short, "2026-11-02", -3),
        ]:
            pnl.record_pnl(
                dict(
                    position_id=p["id"],
                    pnl_date=day,
                    realized=value,
                    unrealized_change=0,
                )
            )
        self.position("GBP-leg", 1, currency="GBP")
        item = curves.overview("2026-11-02", "manual")["items"][0]
        usd = next(a for a in item["amounts"] if a["currency"] == "USD")["metrics"]
        gbp = next(a for a in item["amounts"] if a["currency"] == "GBP")["metrics"]
        self.assertEqual(usd["day"]["value"], 7)
        self.assertEqual(usd["year"]["value"], 107)
        self.assertEqual(usd["lifetime"]["value"], 107)
        self.assertIsNone(gbp["day"]["value"])
        self.assertEqual(gbp["day"]["available"], 0)
        with patch.object(
            bbg,
            "summary",
            return_value={
                "positions": [
                    dict(
                        position_id=self.long["id"],
                        daily=0,
                        weekly=0,
                        monthly=0,
                        yearly=0,
                    )
                ]
            },
        ):
            bbg_item = curves.overview("2026-11-02", "bloomberg")["items"][0]
        usd = next(a for a in bbg_item["amounts"] if a["currency"] == "USD")["metrics"]
        self.assertEqual(usd["day"], dict(value=0, available=1, total=2))
        self.assertIsNone(usd["lifetime"]["value"])

    def test_quote_replay_turns_unrealized_into_realized_without_double_count(self):
        self.fill(self.long, "open", 4, 1000, fees=2)
        self.fill(self.long, "add", 4.1, 1000, day="2026-11-03", fees=3)
        self.fill(self.long, "reduce", 4.15, 500, day="2026-11-04")
        self.fill(self.long, "close", 4.2, 1500, day="2026-11-05", fees=5)
        spec = bbg.spec_for(store.get_position(self.long["id"]))
        quotes = [
            dict(date=d, value=v)
            for d, v in [
                ("2026-11-02", 4.05),
                ("2026-11-03", 4.1),
                ("2026-11-04", 4.15),
            ]
        ]
        result = bbg.flows(spec, quotes, "2026-11-05")
        self.assertAlmostEqual(sum(r["price_pnl"] for r in result), -27510, places=6)
        self.assertAlmostEqual(sum(r["realized"] for r in result), -27500, places=6)
        self.assertAlmostEqual(sum(r["unrealized_change"] for r in result), 0, places=6)
        self.assertEqual(sum(r["fees"] for r in result), 10)
        self.assertAlmostEqual(
            fills.marked_state(spec["executions"], quotes, "2026-11-05")["net_pnl"],
            -27510,
            places=6,
        )
        before = bbg.flows(spec, quotes, "2026-11-02")
        self.assertEqual(len(before), 1)
        self.assertAlmostEqual(before[0]["price_pnl"], -5002, places=6)
        missing = bbg.flows(spec, [], "2026-11-04")
        self.assertEqual(missing, [])
        self.assertIsNone(
            fills.marked_state(spec["executions"], [], "2026-11-04")["net_pnl"]
        )

    def test_closed_bbg_summary_and_group_use_recorded_batches(self):
        self.fill(self.long, "open", 4, 1000, fees=2)
        self.fill(self.long, "close", 4.1, 1000, day="2026-11-03", fees=3)
        spec = bbg.spec_for(store.get_position(self.long["id"]))
        quotes = [
            dict(date="2026-11-02", value=4.05),
            dict(date="2026-11-03", value=4.1),
        ]
        with store.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO position_bbg_valuations(id,position_id,config_hash,settings_json,quotes_json,source_time,error) VALUES(?,?,?,?,?,?,?)",
                (
                    "test-cache",
                    self.long["id"],
                    bbg.fingerprint(spec),
                    json.dumps(spec),
                    json.dumps(quotes),
                    "2026-11-03T12:00:00Z",
                    "",
                ),
            )
        report = bbg.summary("2026-11-03", "USD")
        leg = next(
            d for d in report["positions"] if d["position_id"] == self.long["id"]
        )
        self.assertAlmostEqual(leg["lifetime"], -10005, places=6)
        self.assertAlmostEqual(report["week"]["net_pnl"], -10005, places=6)
        self.assertAlmostEqual(
            report["cumulative"][-1]["value"], report["year"]["net_pnl"], places=6
        )
        group = curves.overview("2026-11-03")["items"][0]
        self.assertAlmostEqual(
            group["amounts"][0]["metrics"]["lifetime"]["value"], -10005, places=6
        )
        self.assertEqual(group["status"], "partial")

    def test_closed_lifetime_without_bbg_and_manual_status_guard(self):
        self.fill(self.long, "open", 4, 1000, fees=2)
        with store.connect(self.path) as conn:
            with self.assertRaises(ValueError):
                store.insert_position(
                    conn, dict(external_position_id="L1", status="closed")
                )
        self.fill(self.long, "close", 4.1, 1000, day="2026-11-03", fees=3)
        report = bbg.summary("2026-11-03", "USD")
        leg = next(
            p for p in report["positions"] if p["position_id"] == self.long["id"]
        )
        self.assertAlmostEqual(leg["lifetime"], -10005)
        self.assertIsNone(leg["daily"])
        report = bbg.summary("2026-11-06", "USD")
        leg = next(
            p for p in report["positions"] if p["position_id"] == self.long["id"]
        )
        self.assertEqual(leg["daily"], 0)
        self.assertAlmostEqual(leg["weekly"], -10005)
        self.assertAlmostEqual(leg["monthly"], -10005)
        self.assertAlmostEqual(report["month"]["net_pnl"], -10005)
        self.assertAlmostEqual(report["monthly"][-1]["net_pnl"], -10005)
        self.assertAlmostEqual(report["weekly"][0]["net_pnl"], -10005)

    def test_historical_currency_and_prior_year_lifetime_stay_separate(self):
        with store.connect(self.path) as conn:
            store.insert_position(conn, {**self.long, "trade_date": "2025-01-01"})
        pnl.record_pnl(
            dict(
                position_id=self.long["id"],
                pnl_date="2025-12-31",
                realized=50,
                unrealized_change=0,
            )
        )
        pnl.record_pnl(
            dict(
                position_id=self.long["id"],
                pnl_date="2026-11-02",
                realized=100,
                unrealized_change=0,
            )
        )
        with store.connect(self.path) as conn:
            store.insert_position(
                conn, {**store.get_position(self.long["id"], conn), "currency": "EUR"}
            )
        report = curves.overview("2026-11-02", "manual")["items"][0]
        usd = next(r for r in report["amounts"] if r["currency"] == "USD")["metrics"]
        eur = next(r for r in report["amounts"] if r["currency"] == "EUR")["metrics"]
        self.assertEqual(usd["year"]["value"], 100)
        self.assertEqual(usd["lifetime"]["value"], 150)
        self.assertIsNone(eur["lifetime"]["value"])

    def test_close_does_not_use_relative_tolerance_for_large_dv01(self):
        self.fill(self.long, "open", 4, 1e9)
        with self.assertRaises(ValueError):
            self.fill(self.long, "close", 4.1, 1e9 - 0.5, time="10:00")

    def test_exact_fractional_dv01_and_grouped_external_id_guard(self):
        self.fill(self.long, "open", 4, 0.1)
        self.fill(self.long, "add", 4, 0.2, time="10:00")
        state = self.fill(self.long, "close", 4.1, 0.3, time="11:00")["state"]
        self.assertEqual(state["remaining_dv01"], 0)
        with store.connect(self.path) as conn:
            with self.assertRaises(ValueError):
                store.insert_position(
                    conn, {**self.long, "external_position_id": "changed"}
                )

    def test_two_leg_bbg_net_matches_leg_contributions(self):
        for position, size in ((self.long, 1000), (self.short, 600)):
            self.fill(position, "open", 4, size)
            spec = bbg.spec_for(store.get_position(position["id"]))
            with store.connect(self.path) as conn:
                conn.execute(
                    "INSERT INTO position_bbg_valuations(id,position_id,config_hash,settings_json,quotes_json,source_time,error) VALUES(?,?,?,?,?,?,?)",
                    (
                        position["id"],
                        position["id"],
                        bbg.fingerprint(spec),
                        json.dumps(spec),
                        json.dumps([dict(date="2026-11-02", value=4.1)]),
                        "2026-11-02T12:00:00Z",
                        "",
                    ),
                )
        group = curves.overview("2026-11-02")["items"][0]
        metric = group["amounts"][0]["metrics"]["day"]
        self.assertAlmostEqual(metric["value"], -4000)
        self.assertEqual((metric["available"], metric["total"]), (2, 2))
        self.assertAlmostEqual(
            sum(leg["pnl"]["day"] for leg in group["legs"]), metric["value"]
        )

    def test_source_scope_and_failed_creation_do_not_mix_groups(self):
        with store.connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET linked_trade_sheet_id='plan-one' WHERE id=?",
                (self.long["id"],),
            )
            conn.execute(
                "UPDATE positions SET linked_trade_sheet_id='plan-two' WHERE id=?",
                (self.short["id"],),
            )
        scoped = curves.overview("2026-11-02", "manual", "plan-one")["items"]
        self.assertEqual(len(scoped), 1)
        self.assertEqual([p["id"] for p in scoped[0]["legs"]], [self.long["id"]])
        self.assertEqual(
            curves.overview("2026-11-02", "manual", "no-plan")["items"], []
        )
        with store.connect(self.path) as conn:
            count = conn.execute("SELECT COUNT(*) FROM position_groups").fetchone()[0]
            with self.assertRaises(ValueError):
                curves.create(
                    conn, dict(name="bad", position_ids=[self.long["id"], "missing"])
                )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM position_groups").fetchone()[0],
                count,
            )

    def test_api_idempotency_and_concurrent_close(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), api.ApiHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(path, payload, key):
            req = Request(
                f"http://127.0.0.1:{server.server_port}/api" + path,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "X-Idempotency-Key": key},
            )
            try:
                with urlopen(req) as r:
                    return r.status, json.load(r)
            except HTTPError as r:
                return r.code, json.load(r)

        body = dict(
            position_id=self.long["id"],
            action="open",
            rate=4,
            dv01=1000,
            fees=0,
            executed_at="2026-11-02T09:00",
        )
        self.assertEqual(call("/position-executions", body, "test-open")[0], 201)
        self.assertEqual(call("/position-executions", body, "test-open")[0], 200)
        from concurrent.futures import ThreadPoolExecutor

        body |= dict(action="close", rate=4.1, executed_at="2026-11-02T10:00")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda key: call("/position-executions", body, key),
                    ["close-1", "close-2"],
                )
            )
        self.assertEqual(sorted(r[0] for r in results), [201, 422])
        with store.connect(self.path) as conn:
            self.assertEqual(len(fills.records(conn, self.long["id"])), 2)
