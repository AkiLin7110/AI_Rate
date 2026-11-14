"""BBG estimate contracts, real-observation baselines, versioned sources and jobs."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import os
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api import http_server
from backend.market import bloomberg_client, daily_refresh
from backend.storage.sqlite_store import (
    SHARED_DB,
    connect,
    init_databases,
    insert_position,
)
from backend.workspace import position_bbg as bbg
from backend.workspace.workspace_projection import manual_record


class PositionBloombergTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()
        with connect(SHARED_DB) as conn:
            cls.schema = [
                r[0]
                for r in conn.execute(
                    "SELECT sql FROM sqlite_schema WHERE name IN ('positions','position_bbg_valuations','refresh_jobs','idempotency_keys')"
                )
            ]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "bbg.sqlite3"
        with connect(self.path) as conn:
            for sql in self.schema:
                conn.execute(sql)
            self.position = insert_position(
                conn,
                dict(
                    external_position_id="TEST-BOND",
                    country="US",
                    currency="USD",
                    asset_class="bond",
                    book="Test",
                    ticker="Actual Bond",
                    trade_date="2026-11-02",
                    entry_price=99,
                    notional=1000000,
                    details={
                        "bbg_valuation": dict(
                            model="price_per_100",
                            ticker="TESTBOND Govt",
                            field="PX_LAST",
                            effective_from="2026-11-02",
                        )
                    },
                ),
            )
        self.positions = [self.position]
        self.addCleanup(patch.stopall)
        patch.object(bbg, "SHARED_DB", self.path).start()
        patch.object(bloomberg_client, "SHARED_DB", self.path).start()
        patch.object(
            bbg, "list_positions", side_effect=lambda _: self.positions
        ).start()
        patch.object(bbg, "today_taipei", return_value=date(2026, 11, 9)).start()

    def spec(self, **changes):
        return bbg.spec_for(self.position | changes)

    def test_price_and_first_trade_day_use_actual_entry_not_prior_market(self):
        rows = bbg.flows(
            self.spec(),
            [
                dict(date="2026-10-30", value=98),
                dict(date="2026-11-02", value=100),
                dict(date="2026-11-03", value=101),
            ],
            "2026-11-03",
        )
        self.assertEqual([r["price_pnl"] for r in rows], [10000, 10000])
        self.assertEqual(rows[0]["baseline"], 99)
        self.assertEqual(
            bbg.flows(
                self.spec(direction=-1),
                [dict(date="2026-11-02", value=100)],
                "2026-11-02",
            )[0]["price_pnl"],
            -10000,
        )

    def test_yield_dv01_is_position_sized_and_futures_use_confirmed_multiplier(self):
        position = self.position | dict(
            asset_class="irs",
            entry_price=4,
            notional=999999,
            details={
                "bbg_valuation": dict(
                    model="yield_dv01",
                    ticker="USSW10 Curncy",
                    field="PX_LAST",
                    effective_from="2026-11-02",
                    dv01=1000,
                )
            },
        )
        move = bbg.flows(
            bbg.spec_for(position), [dict(date="2026-11-02", value=4.02)], "2026-11-02"
        )[0]["price_pnl"]
        self.assertAlmostEqual(move, -2000)
        position = self.position | dict(
            asset_class="future",
            quantity=2,
            entry_price=110,
            details={
                "bbg_valuation": dict(
                    model="future_points",
                    ticker="TYZ6 Comdty",
                    field="PX_LAST",
                    effective_from="2026-11-02",
                    multiplier=1000,
                )
            },
        )
        self.assertEqual(
            bbg.flows(
                bbg.spec_for(position),
                [dict(date="2026-11-02", value=111)],
                "2026-11-02",
            )[0]["price_pnl"],
            2000,
        )

    def test_missing_quotes_gaps_future_and_effective_date_are_not_filled(self):
        spec = self.spec(trade_date="2026-01-01")
        rows = bbg.flows(
            spec,
            [
                dict(date="2026-10-30", value=100),
                dict(date="2026-11-02", value=101),
                dict(date="2026-11-03", value=102),
                dict(date="2026-11-10", value=900),
            ],
            "2026-11-09",
        )
        self.assertEqual([r["pnl_date"] for r in rows], ["2026-11-02", "2026-11-03"])
        self.assertEqual(
            bbg.flows(
                spec,
                [
                    dict(date="2026-10-01", value=100),
                    dict(date="2026-11-02", value=101),
                ],
                "2026-11-02",
            ),
            [],
        )

    def test_generic_bonds_continuous_futures_and_missing_scales_are_rejected(self):
        for model, ticker in [
            ("price_per_100", "USGG10YR Index"),
            ("price_per_100", "GT10 Govt"),
            ("future_points", "TY1 Comdty"),
        ]:
            with self.assertRaises(ValueError):
                bbg.settings(
                    dict(
                        bbg_model=model,
                        bbg_ticker=ticker,
                        bbg_effective_from="2026-11-02",
                        bbg_multiplier=1000,
                    )
                )
        with self.assertRaises(ValueError):
            self.spec(notional=0)
        with self.assertRaises(ValueError):
            self.spec(asset_class="fx_swap")
        with self.assertRaises(ValueError):
            self.spec(status="closed")

    def test_refresh_keeps_source_and_fingerprint_and_never_calls_fill(self):
        quotes = [
            dict(ticker="TESTBOND Govt", date=d, value=v)
            for d, v in [
                ("2026-11-02", 100),
                ("2026-11-03", 101),
                ("2026-11-06", 100.5),
            ]
        ]
        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(bbg, "_historical_rows", return_value=quotes) as history,
        ):
            job = bbg.start_refresh(dict(as_of="2026-11-06"))
            bbg.run_refresh(job, dict(as_of="2026-11-06"))
        self.assertTrue(history.call_args.kwargs["trading_days_only"])
        summary = bbg.summary("2026-11-06")
        self.assertEqual(summary["day"]["net_pnl"], -5000)
        self.assertEqual(summary["week"]["net_pnl"], 15000)
        self.assertTrue(summary["positions"][0]["source_time"])
        self.assertIsNone(bbg.summary("2026-11-09")["day"]["net_pnl"])
        self.positions = [self.position | dict(notional=2000000)]
        self.assertIsNone(bbg.summary("2026-11-06")["day"]["net_pnl"])
        self.assertIn("本設定", bbg.summary("2026-11-06")["positions"][0]["message"])
        with connect(self.path) as conn:
            cached = dict(
                conn.execute("SELECT * FROM position_bbg_valuations").fetchone()
            )
        self.assertEqual(json.loads(cached["settings_json"])["scale"], 10000)

    def test_failed_security_does_not_erase_other_positions(self):
        bad = self.position | dict(
            id="missing-id",
            details={
                "bbg_valuation": dict(
                    model="price_per_100",
                    ticker="BADBOND Govt",
                    field="PX_LAST",
                    effective_from="2026-11-02",
                )
            },
        )
        with connect(self.path) as conn:
            bad = insert_position(
                conn,
                dict(
                    external_position_id="BAD",
                    country="US",
                    currency="USD",
                    asset_class="bond",
                    trade_date="2026-11-02",
                    entry_price=99,
                    notional=1000,
                    details=bad["details"],
                ),
            )
        self.positions.append(bad)

        def fetch(tickers, *args, **kwargs):
            if len(tickers) > 1 or tickers == ["BADBOND Govt"]:
                raise ValueError("unlicensed security")
            return [dict(ticker=tickers[0], date="2026-11-02", value=100)]

        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(bbg, "_historical_rows", side_effect=fetch),
        ):
            job = bbg.start_refresh(dict(as_of="2026-11-02"))
            bbg.run_refresh(job, dict(as_of="2026-11-02"))
        summary = bbg.summary("2026-11-02")
        self.assertEqual(summary["day"]["net_pnl"], 10000)
        self.assertEqual(summary["missing_count"], 1)
        self.assertEqual(summary["last_job"]["status"], "partial")

    def test_fetch_phase_is_persisted_before_waiting_for_quotes(self):
        def fetch(*args, **kwargs):
            with connect(self.path) as conn:
                state = conn.execute(
                    "SELECT status,progress,message FROM refresh_jobs WHERE id=?",
                    (job,),
                ).fetchone()
            self.assertEqual(state["status"], "running")
            self.assertGreater(state["progress"], 0)
            self.assertIn("正在擷取", state["message"])
            return [dict(ticker="TESTBOND Govt", date="2026-11-02", value=100)]

        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(bbg, "_historical_rows", side_effect=fetch),
        ):
            job = bbg.start_refresh(dict(as_of="2026-11-02"))
            bbg.run_refresh(job, dict(as_of="2026-11-02"))
        self.assertEqual(bbg.summary("2026-11-02")["last_job"]["status"], "success")

    def test_offline_and_restarted_jobs_preserve_missing_state(self):
        with patch.object(
            bbg,
            "connection_status",
            return_value={"connected": False, "message": "Terminal unavailable"},
        ):
            job = bbg.start_refresh({})
            bbg.run_refresh(job, {})
        summary = bbg.summary("2026-11-09")
        self.assertEqual(summary["last_job"]["status"], "offline")
        self.assertIsNone(summary["day"]["net_pnl"])
        with connect(self.path) as conn:
            conn.execute(
                "UPDATE refresh_jobs SET status='running',result_json=?",
                (json.dumps({"owner_pid": os.getpid() + 1000}),),
            )
        self.assertEqual(bbg.summary("2026-11-09")["last_job"]["status"], "failed")

    def test_projection_exposes_only_config_not_old_computed_values(self):
        projected = manual_record("positions", self.position)
        self.assertEqual(projected["bbg_ticker"], "TESTBOND Govt")
        self.assertNotIn("market_price", projected)
        self.assertFalse(projected["valuation_available"])

    def test_year_refresh_starts_before_january_and_totals_do_not_truncate_to_12_weeks(
        self,
    ):
        self.position = self.position | dict(
            trade_date="2026-01-01",
            details={
                "bbg_valuation": dict(
                    model="price_per_100",
                    ticker="TESTBOND Govt",
                    field="PX_LAST",
                    effective_from="2026-01-01",
                )
            },
        )
        self.positions = [self.position]
        quotes = [
            dict(ticker="TESTBOND Govt", date=d, value=v)
            for d, v in [
                ("2026-01-01", 100),
                ("2026-01-02", 101),
                ("2026-01-05", 103),
                ("2026-10-30", 99),
                ("2026-11-02", 100),
                ("2026-11-03", 101),
                ("2026-11-06", 100.5),
            ]
        ]
        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(bbg, "_historical_rows", return_value=quotes) as history,
        ):
            job = bbg.start_refresh(dict(as_of="2026-11-06"))
            bbg.run_refresh(job, dict(as_of="2026-11-06"))
        self.assertLess(history.call_args.args[2], "2026-01-01")
        summary = bbg.summary("2026-11-06")
        self.assertEqual(summary["month"]["net_pnl"], 15000)
        self.assertEqual(summary["year"]["net_pnl"], 55000)
        self.assertEqual(summary["cumulative"][-1]["value"], 55000)
        self.assertLess(summary["cumulative"][0]["date"], "2026-08-01")
        self.assertEqual(summary["positions"][0]["monthly"], 15000)
        self.assertEqual(summary["positions"][0]["yearly"], 55000)
        self.assertEqual(summary["monthly"][0]["net_pnl"], 15000)
        self.assertEqual(summary["yearly"][0]["net_pnl"], 55000)
        self.assertNotIn("2026-01-01", [row["date"] for row in summary["daily"]])
        for period in ("month", "year"):
            for dimension in ("ticker", "country", "asset_class", "book"):
                self.assertEqual(
                    sum(
                        row["net_pnl"]
                        for row in summary["composition"][period][dimension]
                    ),
                    summary[period]["net_pnl"],
                )
        self.assertIsNone(bbg.summary("2026-02-01")["month"]["net_pnl"])

    def test_bbg_january_totals_use_december_only_as_quote_baseline(self):
        self.position = self.position | dict(
            trade_date="2025-01-01",
            details={
                "bbg_valuation": dict(
                    model="price_per_100",
                    ticker="TESTBOND Govt",
                    field="PX_LAST",
                    effective_from="2025-01-01",
                )
            },
        )
        self.positions = [self.position]
        quotes = [
            dict(ticker="TESTBOND Govt", date=d, value=v)
            for d, v in [
                ("2025-12-30", 99),
                ("2025-12-31", 100),
                ("2026-01-01", 100),
                ("2026-01-02", 99.5),
                ("2026-01-05", 150),
            ]
        ]
        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(bbg, "_historical_rows", return_value=quotes),
        ):
            job = bbg.start_refresh(dict(as_of="2026-01-02"))
            bbg.run_refresh(job, dict(as_of="2026-01-02"))
        summary = bbg.summary("2026-01-02")
        self.assertEqual(summary["week"]["net_pnl"], 5000)
        self.assertEqual(summary["month"]["net_pnl"], -5000)
        self.assertEqual(summary["year"]["net_pnl"], -5000)
        self.assertEqual(bbg.summary("2026-01-01")["year"]["net_pnl"], 0)

    def test_malformed_legacy_settings_do_not_break_portfolio_summary(self):
        for details in (["legacy"], {"bbg_valuation": ["bad"]}):
            position = self.position | {"details": details}
            self.positions = [position]
            self.assertIsNone(bbg.summary("2026-11-06")["day"]["net_pnl"])
            self.assertNotIn("bbg_model", manual_record("positions", position))
        self.assertTrue(
            http_server.validate_position(
                dict(
                    self.position,
                    details={"bbg_valuation": ["bad"]},
                    bbg_ticker="TEST Govt",
                )
            )
        )

    def test_missing_trade_day_quote_never_uses_pre_trade_market_baseline(self):
        rows = bbg.flows(
            self.spec(),
            [
                dict(date="2026-10-30", value=98),
                dict(date="2026-11-03", value=101),
                dict(date="2026-11-04", value=102),
            ],
            "2026-11-04",
        )
        self.assertEqual([r["pnl_date"] for r in rows], ["2026-11-04"])
        self.assertEqual(rows[0]["price_pnl"], 10000)

    def test_older_refresh_preserves_newer_quotes_and_latest_correction_wins(self):
        def refresh(as_of, quotes):
            with (
                patch.object(
                    bbg, "connection_status", return_value={"connected": True}
                ),
                patch.object(
                    bbg,
                    "_historical_rows",
                    return_value=[
                        dict(ticker="TESTBOND Govt", date=d, value=v) for d, v in quotes
                    ],
                ),
                patch.object(bbg, "utc_now", return_value="2026-11-09T00:00:00Z"),
            ):
                job = bbg.start_refresh(dict(as_of=as_of))
                bbg.run_refresh(job, dict(as_of=as_of))

        refresh(
            "2026-11-06",
            [("2026-11-02", 100), ("2026-11-05", 102), ("2026-11-06", 101.5)],
        )
        refresh("2026-11-02", [("2026-11-02", 100.25)])
        self.assertEqual(bbg.summary("2026-11-06")["day"]["net_pnl"], -5000)
        self.assertEqual(bbg.summary("2026-11-02")["day"]["net_pnl"], 12500)
        with (
            patch.object(bbg, "connection_status", return_value={"connected": True}),
            patch.object(
                bbg, "_historical_rows", side_effect=RuntimeError("quote unavailable")
            ),
        ):
            job = bbg.start_refresh(dict(as_of="2026-11-06"))
            bbg.run_refresh(job, dict(as_of="2026-11-06"))
        summary = bbg.summary("2026-11-06")
        self.assertEqual(summary["day"]["net_pnl"], -5000)
        self.assertIn("最近擷取失敗", summary["positions"][0]["message"])
        self.assertNotIn("components", summary["composition"]["day"]["ticker"][0])

    def test_blocked_second_refresh_cannot_hide_running_job(self):
        first = bbg.start_refresh({})
        bbg.update_job(first, "running", 0.2, "first is running")
        self.assertTrue(bbg.LOCK.acquire(blocking=False))
        try:
            second = bbg.start_refresh({})
            bbg.run_refresh(second, {})
            self.assertEqual(bbg.summary("2026-11-09")["last_job"]["id"], first)
            with connect(self.path) as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT status FROM refresh_jobs WHERE id=?", (second,)
                    ).fetchone()[0],
                    "blocked",
                )
        finally:
            bbg.LOCK.release()

    def test_position_reimport_preserves_config_and_explicit_clear_removes_it(self):
        payload = dict(
            external_position_id="TEST-BOND",
            country="US",
            currency="USD",
            ticker="Renamed",
            asset_class="bond",
            notional=1000000,
            entry_price=99,
        )
        with connect(self.path) as conn:
            updated = insert_position(conn, payload, source="csv")
            self.assertEqual(
                updated["details"]["bbg_valuation"],
                self.position["details"]["bbg_valuation"],
            )
            self.assertEqual(updated["trade_date"], "2026-11-02")
            self.assertEqual(
                bbg.fingerprint(bbg.spec_for(updated)), bbg.fingerprint(self.spec())
            )
            cleared = insert_position(
                conn, payload | {"details": {"bbg_valuation": {}}}
            )
            self.assertEqual(cleared["details"]["bbg_valuation"], {})

    def test_partial_config_update_preserves_model_and_explicit_clear_works(self):
        payload = dict(self.position, bbg_ticker="ANOTHER Govt")
        self.assertEqual(http_server.validate_position(payload), [])
        self.assertEqual(payload["details"]["bbg_valuation"]["model"], "price_per_100")
        self.assertEqual(payload["details"]["bbg_valuation"]["ticker"], "ANOTHER Govt")
        payload["bbg_model"] = ""
        self.assertEqual(http_server.validate_position(payload), [])
        self.assertEqual(payload["details"]["bbg_valuation"], {})
        self.assertTrue(http_server.validate_position(dict(bbg_ticker="ANOTHER Govt")))

    def test_http_refresh_replay_starts_one_worker_after_job_commits(self):
        patch.object(http_server, "SHARED_DB", self.path).start()
        patch.object(daily_refresh, "SHARED_DB", self.path).start()
        completed = threading.Event()
        seen = []

        def worker(job_id, payload):
            with connect(self.path) as conn:
                seen.append(
                    conn.execute(
                        "SELECT id FROM refresh_jobs WHERE id=?", (job_id,)
                    ).fetchone()[0]
                )
            bbg.update_job(job_id, "success", 1, "test finished")
            completed.set()

        server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.ApiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}/api"
            with patch.object(bbg, "run_refresh", side_effect=worker):
                responses = []
                for attempt in range(2):
                    with urlopen(
                        Request(
                            base + "/positions/pnl/bloomberg/refresh",
                            data=b'{"as_of":"2026-11-06"}',
                            headers={
                                "Content-Type": "application/json",
                                "X-Idempotency-Key": "bbg-refresh-replay",
                            },
                        )
                    ) as response:
                        self.assertEqual(response.status, 202 if attempt == 0 else 200)
                        responses.append(json.load(response))
                self.assertTrue(completed.wait(timeout=5))
                self.assertEqual(responses[0], responses[1])
                self.assertEqual(seen, [responses[0]["job_id"]])
            with urlopen(base + "/refresh/" + seen[0]) as response:
                self.assertEqual(json.load(response)["status"], "success")
            with urlopen(
                base + "/positions/pnl/bloomberg?as_of=2026-11-06"
            ) as response:
                self.assertIsNone(json.load(response)["day"]["net_pnl"])
            with self.assertRaises(HTTPError) as invalid:
                urlopen(base + "/positions/pnl/bloomberg?as_of=2026-11-06&currency=EUR")
            self.assertEqual(
                json.load(invalid.exception)["code"], "pnl_currency_unavailable"
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
