"""Explanation arithmetic, source dates, evidence limits and read-only API contract."""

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
from urllib.request import urlopen

from backend.api import http_server as api
from backend.storage import sqlite_store as store
from backend.workspace import position_bbg as bbg
from backend.workspace import position_executions as fills
from backend.workspace import position_explanations as reasons
from backend.workspace import position_pnl as pnl


class ExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init_databases()
        with store.connect(store.SHARED_DB) as conn:
            cls.schema = [
                r["sql"]
                for r in conn.execute(
                    "SELECT name,sql FROM sqlite_schema WHERE type='table'"
                )
                if r["name"]
                in {
                    "positions",
                    "position_executions",
                    "position_pnl_entries",
                    "position_bbg_valuations",
                    "reports",
                }
            ]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "reasons.sqlite3"
        with store.connect(self.db) as conn:
            for sql in self.schema:
                conn.execute(sql)
        for module in (store, api, bbg, fills, reasons, pnl):
            mock = patch.object(module, "SHARED_DB", self.db)
            mock.start()
            self.addCleanup(mock.stop)
        with store.connect(self.db) as conn:
            self.position = store.insert_position(
                conn,
                dict(
                    external_position_id="test-10",
                    ticker="TEST10 Curncy",
                    country="UK",
                    currency="GBP",
                    asset_class="irs",
                    tenor_bucket="10Y",
                    direction=-1,
                    trade_date="2026-11-13",
                    entry_price=4.0,
                    details={
                        "bbg_valuation": dict(
                            model="yield_dv01",
                            ticker="TEST10 Curncy",
                            field="PX_LAST",
                            effective_from="2026-11-13",
                            dv01=1000,
                        )
                    },
                ),
            )
        self.pid = self.position["id"]
        self.cache([dict(date="2026-11-13", value=4.05)])

    def cache(self, quotes, config_hash=None):
        with store.connect(self.db) as conn:
            conn.execute(
                """INSERT INTO position_bbg_valuations
                (id,position_id,config_hash,settings_json,quotes_json,source_time,error)
                VALUES(?,?,?,?,?,?,?)""",
                (
                    store.new_id("val"),
                    self.pid,
                    config_hash or bbg.fingerprint(bbg.spec_for(self.position)),
                    "{}",
                    json.dumps(quotes),
                    "2026-11-14T00:00:00Z",
                    "",
                ),
            )

    def explain(self, **kw):
        return reasons.explain(self.pid, "2026-11-14", **kw)

    def test_fixed_size_pay_and_receive_have_correct_bp_and_pnl(self):
        result = self.explain()
        self.assertAlmostEqual(result["pnl"], 5000)
        row = result["observations"][0]
        self.assertAlmostEqual(row["delta_bp"], 5.0)
        self.assertEqual(row["baseline"], 4.0)
        self.assertEqual(result["source_dates"], ["2026-11-13"])
        self.assertEqual(result["evidence_status"], "no_evidence")
        self.assertEqual(len(result["coverage"]), 3)
        self.assertEqual(result["dv01"], 1000)
        self.assertIsNone(self.explain(period="day")["pnl"])
        self.assertEqual(self.explain(period="day")["observations"], [])
        self.position["direction"] = 1
        self.position["entry_price"] = 4.5
        with store.connect(self.db) as conn:
            conn.execute(
                "UPDATE positions SET direction=1,entry_price=4.5 WHERE id=?",
                (self.pid,),
            )
        self.cache([dict(date="2026-11-13", value=4.47)])
        self.assertAlmostEqual(self.explain()["pnl"], 3000)
        self.assertAlmostEqual(self.explain()["observations"][0]["delta_bp"], -3.0)

    def test_latest_quote_version_wins_but_wrong_config_and_future_are_ignored(self):
        self.cache(
            [dict(date="2026-11-13", value=4.06), dict(date="2026-11-15", value=100)]
        )
        self.cache([dict(date="2026-11-13", value=1)], "wrong")
        self.assertAlmostEqual(self.explain()["pnl"], 6000)
        for period in ("week", "month", "year"):
            self.assertAlmostEqual(self.explain(period=period)["pnl"], 6000)
        with store.connect(self.db) as conn:
            conn.execute("UPDATE positions SET entry_price=3.5 WHERE id=?", (self.pid,))
        self.assertIsNone(self.explain()["pnl"])

    def test_manual_components_include_fees_and_historical_currency_without_yield_inference(
        self,
    ):
        pnl.record_pnl(
            dict(
                position_id=self.pid,
                pnl_date="2026-11-13",
                realized=10,
                unrealized_change=20,
                carry=2,
                fees=3,
                other=1,
            )
        )
        result = self.explain(source="manual")
        self.assertEqual(result["pnl"], 30)
        self.assertEqual(result["components"]["fees"], 3)
        self.assertIsNone(result["dv01"])
        self.assertNotIn("delta_bp", result["observations"][0])
        with store.connect(self.db) as conn:
            conn.execute("UPDATE positions SET currency='USD' WHERE id=?", (self.pid,))
        self.assertEqual(self.explain(source="manual", currency="GBP")["pnl"], 30)
        self.assertIsNone(self.explain(source="manual", currency="EUR")["pnl"])
        with self.assertRaises(ValueError):
            self.explain(currency="GBP")

    def test_ledger_period_uses_actual_components_and_never_current_dv01_to_reverse_bp(
        self,
    ):
        with store.connect(self.db) as conn:
            d = self.position["details"]
            d["execution_ledger"] = True
            conn.execute(
                "UPDATE positions SET details_json=? WHERE id=?",
                (json.dumps(d), self.pid),
            )
        fills.save(
            dict(
                position_id=self.pid,
                action="open",
                executed_at="2026-11-13T09:00",
                rate=4.0,
                dv01=1000,
                fees=10,
                execution_ref="one",
            )
        )
        self.position = store.get_position(self.pid)
        self.cache([dict(date="2026-11-13", value=4.05)])
        result = self.explain()
        self.assertAlmostEqual(result["pnl"], 4990)
        self.assertEqual(result["components"]["fees"], 10)
        self.assertIsNone(result["dv01"])
        self.assertNotIn("delta_bp", result["observations"][0])

    def test_bad_parameters_deleted_and_unknown_positions(self):
        for kw in [
            dict(period="invalid"),
            dict(source="news"),
            dict(currency="GBP<script>"),
        ]:
            with self.assertRaises(ValueError):
                self.explain(**kw)
        with self.assertRaises(ValueError):
            reasons.explain(self.pid, "invalid")
        with self.assertRaises(LookupError):
            reasons.explain("unknown", "2026-11-14")
        with store.connect(self.db) as conn:
            conn.execute(
                "UPDATE positions SET deleted_at='2026-11-14' WHERE id=?", (self.pid,)
            )
        with self.assertRaises(LookupError):
            self.explain()

    def test_saved_tenor_is_used_for_source_scope_and_terminal_search(self):
        with store.connect(self.db) as conn:
            conn.execute(
                """INSERT INTO reports
                (id,title,report_date,published_date,report_type,body,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (
                    "test-source",
                    "Synthetic rates daily",
                    "2026-11-14",
                    "2026-11-13",
                    "Commentary",
                    "UK 10-year swap rates rose after inflation surprised higher.",
                    "2026-11-14",
                    "2026-11-14",
                ),
            )
        result = self.explain()
        self.assertIn("UK 10Y rates swaps", result["search_terms"])
        self.assertEqual(result["leads"][0]["scope"], "tenor")
        self.assertEqual(result["leads"][0]["published_date"], "2026-11-13")
        self.assertTrue(result["leads"][0]["retrospective"])

    def test_publication_timestamps_include_last_pnl_day_without_future_sources(self):
        publications = {
            "date-only": "2026-11-13",
            "with-time": "2026-11-13T09:15:00+00:00",
            "with-space": "2026-11-13 23:59:59",
            "future": "2026-11-14T00:00:00+00:00",
        }
        with store.connect(self.db) as conn:
            for source_id, stamp in publications.items():
                conn.execute(
                    """INSERT INTO reports
                    (id,title,report_date,published_date,report_type,body,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        source_id,
                        "Synthetic rates news",
                        "2026-11-14",
                        stamp,
                        "BBG News",
                        "UK 10-year swap rates rose after inflation surprised higher.",
                        "2026-11-14",
                        "2026-11-14",
                    ),
                )
        result = self.explain()
        self.assertEqual(
            {lead["report_id"] for lead in result["leads"]},
            {"date-only", "with-time", "with-space"},
        )
        coverage = next(
            row for row in result["coverage"] if row["kind"] == "bloomberg_news"
        )
        self.assertEqual(coverage["dated_reports"], 3)
        for lead in result["leads"]:
            self.assertEqual(lead["published_at"], publications[lead["report_id"]])
        with store.connect(self.db) as conn:
            self.assertEqual(
                dict(conn.execute("SELECT id,published_date FROM reports")),
                publications,
            )

    def test_http_contract_is_read_only_and_preserves_errors(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), api.ApiHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}/api/positions/"
        with store.connect(self.db) as conn:
            before = conn.execute("SELECT * FROM positions").fetchall()
        with urlopen(
            base + self.pid + "/explanation?as_of=2026-11-14&period=week&currency=GBP"
        ) as response:
            result = json.load(response)
        self.assertAlmostEqual(result["pnl"], 5000)
        for suffix, code in [
            ("missing/explanation", 404),
            (self.pid + "/explanation?period=bogus", 422),
        ]:
            with self.assertRaises(HTTPError) as error:
                urlopen(base + suffix)
            self.assertEqual(error.exception.code, code)
        with store.connect(self.db) as conn:
            self.assertEqual(
                [tuple(r) for r in before],
                [tuple(r) for r in conn.execute("SELECT * FROM positions")],
            )


class SourceLeadTests(unittest.TestCase):
    position = dict(country="UK", tenor_bucket="10Y", asset_class="irs")

    def report(self, **kw):
        return dict(
            id="report",
            title="Rates daily",
            report_type="Research",
            published_date="2026-11-13",
            report_date="2026-11-13",
            updated_at="2026-11-14T01:00:00Z",
            body="UK 10-year swap rates rose after inflation surprised to the upside.",
            source_url="https://example.com/original",
            **kw,
        )

    def match(self, rows):
        return reasons.source_leads(self.position, rows, {"2026-11-13"}, "yield_dv01")

    def test_matching_saved_text_remains_unverified_retrospective_lead(self):
        leads, coverage = self.match([self.report(), self.report()])
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["scope"], "tenor")
        self.assertEqual(leads[0]["verification"], "saved_text_unverified")
        self.assertTrue(leads[0]["retrospective"])
        self.assertIn("inflation", leads[0]["excerpt"])
        self.assertEqual(coverage[2]["matched_reports"], 1)

    def test_future_stale_other_country_mixed_market_and_summary_only_cannot_be_causes(
        self,
    ):
        for change in [
            dict(published_date="2026-11-07"),
            dict(published_date="2026-11-15"),
            dict(body="US 10-year Treasury yields rose after inflation accelerated."),
            dict(body="UK and US yields rose after inflation accelerated."),
            dict(body="", inference="UK yields rose after inflation accelerated."),
            dict(body="UK equities rallied after strong earnings reports."),
        ]:
            row = self.report()
            row.update(change)
            self.assertEqual(self.match([row])[0], [])

    def test_other_tenor_and_predictions_are_only_unverified_market_leads(self):
        row = self.report()
        row["body"] = (
            "UK 2-year swap rates may rise next month if inflation accelerates."
        )
        leads, _ = self.match([row])
        self.assertEqual(leads[0]["scope"], "market")
        self.assertEqual(leads[0]["verification"], "saved_text_unverified")

    def test_all_source_types_and_dangerous_links(self):
        for kind, expected in [
            ("Commentary", "commentary"),
            ("BBG News", "bloomberg_news"),
            ("Research Daily", "research"),
        ]:
            row = self.report()
            row.update(report_type=kind, source_url="javascript:alert(1)")
            leads, coverage = self.match([row])
            self.assertEqual(leads[0]["kind"], expected)
            self.assertIsNone(leads[0]["source_url"])
            self.assertEqual(
                next(r for r in coverage if r["kind"] == expected)["matched_reports"], 1
            )
        for url in [
            "file:///etc/passwd",
            "https://user:secret@example.com",
            "https://[invalid",
        ]:
            self.assertIsNone(reasons.safe_url(url))

    def test_chinese_country_tenor_and_rates_are_recognized_without_corporate_false_match(
        self,
    ):
        row = self.report()
        row["body"] = "英國10年期交換利率因通膨數據超出預期而上升，長天期利率走高。"
        self.assertEqual(self.match([row])[0][0]["scope"], "tenor")
        row["body"] = "UK corporate earnings rose after stronger employment figures."
        self.assertEqual(self.match([row])[0], [])

    def test_hidden_text_beyond_excerpt_does_not_claim_relevance(self):
        row = self.report()
        row["body"] = "Unrelated text " * 40 + row["body"]
        self.assertEqual(self.match([row])[0], [])

    def test_bounded_leads_prioritize_recent_sources_and_preserve_total_matches(self):
        rows = [
            self.report() | dict(id=f"r{i}", published_date="2026-11-12")
            for i in range(15)
        ]
        rows.append(self.report() | dict(id="latest", published_date="2026-11-13"))
        leads, coverage = reasons.source_leads(
            self.position, rows, {"2026-11-12", "2026-11-13"}, "yield_dv01"
        )
        self.assertEqual(leads[0]["report_id"], "latest")
        self.assertEqual(len(leads), 12)
        self.assertEqual(coverage[2]["matched_reports"], 16)
