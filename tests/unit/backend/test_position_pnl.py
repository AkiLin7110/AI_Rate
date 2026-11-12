"""Daily P&L flows reconcile without invented marks, FX or missing zeros."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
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
from backend.storage.sqlite_store import (
    SHARED_DB,
    connect,
    init_databases,
    insert_position,
)
from backend.workspace import position_pnl as pnl


class PositionPnlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()
        with connect(SHARED_DB) as conn:
            cls.schema = [
                r[0]
                for r in conn.execute(
                    "SELECT sql FROM sqlite_schema WHERE name IN ('positions','position_pnl_entries','idempotency_keys')"
                )
            ]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "pnl.sqlite3"
        with connect(self.path) as conn:
            for sql in self.schema:
                conn.execute(sql)
            self.positions = []
            for external, currency, status, country, source in [
                ("A", "USD", "active", "US", "plan-1"),
                ("B", "USD", "closed", "UK", "plan-1"),
                ("C", "GBP", "active", "UK", "plan-2"),
                ("D", "USD", "active", "US", "plan-2"),
            ]:
                self.positions.append(
                    insert_position(
                        conn,
                        dict(
                            external_position_id=external,
                            currency=currency,
                            status=status,
                            country=country,
                            linked_trade_sheet_id=source,
                            book="Test",
                            trade_date="2026-01-01",
                            asset_class="bond",
                            ticker=external,
                            notional=100,
                            entry_price=99,
                        ),
                    )
                )
        self.ids = {p["external_position_id"]: p["id"] for p in self.positions}
        self.addCleanup(patch.stopall)
        patch.object(pnl, "SHARED_DB", self.path).start()
        patch.object(http_server, "SHARED_DB", self.path).start()
        patch.object(pnl, "today_taipei", return_value=date(2026, 11, 9)).start()

    def entry(self, external="A", day="2026-11-06", **values):
        return (
            dict(
                position_id=self.ids[external],
                pnl_date=day,
                realized=10,
                unrealized_change=20,
                carry=2,
                fees=1,
                other=-1,
            )
            | values
        )

    def test_daily_weekly_flows_include_closed_and_reconcile_components(self):
        pnl.record_pnl(self.entry(day="2026-11-02", realized=100))
        pnl.record_pnl(
            self.entry(
                "B", realized=40, unrealized_change=-10, carry=0, fees=5, other=0
            )
        )
        pnl.record_pnl(self.entry())
        pnl.record_pnl(self.entry(day="2026-10-30", realized=-500))
        summary = pnl.pnl_summary("2026-11-06")
        self.assertEqual(summary["day"]["net_pnl"], 55)
        self.assertEqual(summary["week"]["net_pnl"], 175)
        self.assertEqual(summary["week_start"], "2026-11-02")
        self.assertEqual(summary["day"]["position_count"], 2)
        self.assertEqual(summary["missing_active_count"], 1)
        self.assertEqual(summary["week"]["components"]["fees"], -7)
        self.assertAlmostEqual(
            sum(summary["week"]["components"].values()), summary["week"]["net_pnl"]
        )
        self.assertAlmostEqual(
            sum(r["net_pnl"] for r in summary["composition"]["week"]["country"]), 175
        )
        self.assertEqual(len(summary["entries"]), 2)

    def test_currencies_and_plan_scope_never_mix_and_history_is_not_relabelled(self):
        pnl.record_pnl(self.entry())
        pnl.record_pnl(
            self.entry(
                "C", realized=1000, unrealized_change=0, carry=0, fees=0, other=0
            )
        )
        self.assertEqual(pnl.pnl_summary("2026-11-06", "GBP")["day"]["net_pnl"], 1000)
        self.assertEqual(
            pnl.pnl_summary("2026-11-06", "USD", "plan-2")["day"]["net_pnl"], None
        )
        self.assertEqual(
            pnl.pnl_summary("2026-11-06", "USD", "plan-1")["day"]["net_pnl"], 30
        )
        with connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET currency='EUR' WHERE external_position_id='A'"
            )
        self.assertEqual(pnl.pnl_summary("2026-11-06", "USD")["day"]["net_pnl"], 30)
        with self.assertRaisesRegex(ValueError, "不同幣別"):
            pnl.record_pnl(self.entry(realized=99))

    def test_missing_is_null_real_zero_is_zero_and_next_week_does_not_carry_forward(
        self,
    ):
        pnl.record_pnl(
            self.entry(realized=0, unrealized_change=0, carry=0, fees=0, other=0)
        )
        self.assertEqual(pnl.pnl_summary("2026-11-06")["day"]["net_pnl"], 0)
        missing = pnl.pnl_summary("2026-11-09")
        self.assertIsNone(missing["day"]["net_pnl"])
        self.assertIsNone(missing["week"]["net_pnl"])
        self.assertIsNone(missing["weekly"][0]["net_pnl"])
        self.assertEqual(missing["weekly"][1]["net_pnl"], 0)

    def test_correction_upserts_one_daily_record(self):
        pnl.record_pnl(self.entry())
        pnl.record_pnl(self.entry(realized=15))
        pnl.record_pnl(self.entry(realized=15))
        summary = pnl.pnl_summary("2026-11-06")
        self.assertEqual(summary["day"]["count"], 1)
        self.assertEqual(summary["day"]["net_pnl"], 35)

    def test_month_and_year_include_older_flows_and_reconcile_scoped_components(self):
        for external, stamp, value in [
            ("A", "2026-01-02", 10),
            ("A", "2026-09-01", 20),
            ("A", "2026-10-30", -5),
            ("A", "2026-11-02", 30),
            ("A", "2026-11-06", 40),
            ("B", "2026-11-06", 50),
            ("C", "2026-11-06", 1000),
        ]:
            pnl.record_pnl(
                self.entry(
                    external,
                    stamp,
                    realized=value,
                    unrealized_change=0,
                    carry=0,
                    fees=0,
                    other=0,
                )
            )
        summary = pnl.pnl_summary("2026-11-06", "USD")
        self.assertEqual(summary["month_start"], "2026-11-01")
        self.assertEqual(summary["year_start"], "2026-01-01")
        self.assertEqual(summary["month"]["net_pnl"], 120)
        self.assertEqual(summary["year"]["net_pnl"], 145)
        self.assertEqual(summary["monthly"][0]["net_pnl"], 120)
        self.assertEqual(summary["yearly"][0]["net_pnl"], 145)
        self.assertNotIn("2026-01-02", [row["date"] for row in summary["daily"]])
        for period in ("month", "year"):
            self.assertEqual(
                sum(summary[period]["components"].values()), summary[period]["net_pnl"]
            )
            for dimension in ("ticker", "country", "asset_class", "book"):
                self.assertEqual(
                    sum(
                        row["net_pnl"]
                        for row in summary["composition"][period][dimension]
                    ),
                    summary[period]["net_pnl"],
                )
        self.assertIsNone(
            pnl.pnl_summary("2026-11-06", "USD", "plan-2")["year"]["net_pnl"]
        )

    def test_month_and_year_reset_at_january_and_exclude_future_entries(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE positions SET trade_date='2025-01-01'")
        for stamp, value in [
            ("2025-12-31", 9),
            ("2026-01-01", 0),
            ("2026-01-02", -2),
            ("2026-01-05", 100),
        ]:
            pnl.record_pnl(
                self.entry(
                    day=stamp,
                    realized=value,
                    unrealized_change=0,
                    carry=0,
                    fees=0,
                    other=0,
                )
            )
        summary = pnl.pnl_summary("2026-01-02")
        self.assertEqual(summary["week"]["net_pnl"], 7)
        self.assertEqual(summary["month"]["net_pnl"], -2)
        self.assertEqual(summary["year"]["net_pnl"], -2)
        self.assertEqual([row["date"] for row in summary["monthly"]], ["2026-01-01"])
        self.assertEqual(pnl.pnl_summary("2026-01-01")["month"]["net_pnl"], 0)
        self.assertIsNone(pnl.pnl_summary("2026-02-01")["month"]["net_pnl"])
        self.assertEqual(pnl.period_starts(date(2024, 2, 29))["month"], "2024-02-01")
        self.assertEqual(pnl.period_starts(date(2024, 2, 29))["year"], "2024-01-01")

    def test_csv_preview_is_readonly_invalid_batch_atomic_and_duplicates_rejected(self):
        text = "external_position_id,pnl_date,realized,unrealized_change,fees\nA,2026-11-06,10,20,2\n"
        self.assertEqual(pnl.import_pnl(dict(csv_text=text))["valid_count"], 1)
        self.assertIsNone(pnl.pnl_summary("2026-11-06")["day"]["net_pnl"])
        bad = text + "unknown,2026-11-06,1,2,0\n"
        self.assertFalse(pnl.import_pnl(dict(csv_text=bad, commit=True))["committed"])
        self.assertIsNone(pnl.pnl_summary("2026-11-06")["day"]["net_pnl"])
        duplicate = text + "A,2026-11-06,1,2,0\n"
        self.assertTrue(pnl.import_pnl(dict(csv_text=duplicate, commit=True))["errors"])
        token = pnl.import_pnl(dict(csv_text=text))["preview_token"]
        pnl.import_pnl(dict(csv_text=text, commit=True, preview_token=token))
        pnl.import_pnl(dict(csv_text=text, commit=True, preview_token=token))
        self.assertEqual(pnl.pnl_summary("2026-11-06")["day"]["net_pnl"], 28)
        self.assertEqual(pnl.pnl_summary("2026-11-06")["day"]["count"], 1)

    def test_csv_currency_mismatch_does_not_partially_commit(self):
        pnl.record_pnl(self.entry())
        with connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET currency='EUR' WHERE external_position_id='A'"
            )
        text = "external_position_id,pnl_date,realized,unrealized_change\nD,2026-11-06,8,0\nA,2026-11-06,9,0\n"
        result = pnl.import_pnl(dict(csv_text=text, commit=True))
        self.assertFalse(result["committed"])
        self.assertEqual(pnl.pnl_summary("2026-11-06", "USD")["day"]["count"], 1)

    def test_bad_dates_nonfinite_numbers_blank_required_and_negative_fees_rejected(
        self,
    ):
        for values in [
            dict(pnl_date="2026-11-10"),
            dict(pnl_date="2025-12-31"),
            dict(pnl_date="2026-02-30"),
            dict(realized="nan"),
            dict(unrealized_change="inf"),
            dict(realized=""),
            dict(fees=-1),
            dict(position_id="missing"),
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                pnl.record_pnl(self.entry(**values))
        with self.assertRaises(ValueError):
            pnl.record_pnl(dict(position_id=self.ids["A"], pnl_date="2026-11-06"))

    def test_preview_and_manual_entry_reject_currency_changed_after_review(self):
        text = "external_position_id,pnl_date,realized,unrealized_change\nA,2026-11-06,10,20\n"
        token = pnl.import_pnl(dict(csv_text=text))["preview_token"]
        with connect(self.path) as conn:
            conn.execute(
                "UPDATE positions SET currency='EUR' WHERE external_position_id='A'"
            )
        with self.assertRaisesRegex(ValueError, "重新預覽"):
            pnl.import_pnl(dict(csv_text=text, commit=True, preview_token=token))
        with self.assertRaisesRegex(ValueError, "幣別已變更"):
            pnl.record_pnl(self.entry(currency="USD"))
        self.assertIsNone(pnl.pnl_summary("2026-11-06", "EUR")["day"]["net_pnl"])

    def test_http_summary_validation_import_and_idempotent_save_share_transaction(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.ApiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}/api/positions/pnl"
            payload = json.dumps(self.entry()).encode()
            for _ in range(2):
                with urlopen(
                    Request(
                        base,
                        data=payload,
                        headers={
                            "Content-Type": "application/json",
                            "X-Idempotency-Key": "pnl-test-key",
                        },
                    )
                ) as response:
                    self.assertEqual(json.load(response)["item"]["net_pnl"], 30)
            with urlopen(base + "?as_of=2026-11-06&currency=USD") as response:
                self.assertEqual(json.load(response)["day"]["count"], 1)
            with self.assertRaises(HTTPError) as invalid:
                urlopen(base + "?as_of=2026-11-10")
            self.assertEqual(invalid.exception.code, 422)
            with self.assertRaises(HTTPError) as invalid_currency:
                urlopen(base + "?as_of=2026-11-06&currency=EUR")
            self.assertEqual(
                json.load(invalid_currency.exception)["code"],
                "pnl_currency_unavailable",
            )
            csv_body = dict(
                csv_text="external_position_id,pnl_date,realized,unrealized_change\nD,2026-11-06,1,2\n"
            )
            with urlopen(
                Request(
                    base + "/import",
                    data=json.dumps(csv_body).encode(),
                    headers={"Content-Type": "application/json"},
                )
            ) as response:
                token = json.load(response)["preview_token"]
            with urlopen(
                Request(
                    base + "/import",
                    data=json.dumps(
                        dict(**csv_body, commit=True, preview_token=token)
                    ).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "X-Idempotency-Key": "pnl-import-test",
                    },
                )
            ) as response:
                self.assertTrue(json.load(response)["committed"])
            self.assertEqual(pnl.pnl_summary("2026-11-06")["day"]["net_pnl"], 33)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
