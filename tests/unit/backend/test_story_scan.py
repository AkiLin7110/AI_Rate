"""Research scan remains source-linked, bounded and point-in-time safe."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.market.story_scan import match_story_rows, story_scan


class StoryScanTests(unittest.TestCase):
    def row(self, **overrides):
        return (
            dict(
                report_id="report-1",
                report_title="US rates and policy",
                source_name="Research house",
                source_url="https://example.org/research",
                published_date="2026-01-29",
                report_created_at="2026-01-29T10:00:00Z",
                report_updated_at="2026-01-29T10:00:00Z",
                theme_created_at="2026-01-29T10:00:00Z",
                theme_updated_at="2026-01-29T10:00:00Z",
                original_paragraph="US Treasury yields remain sensitive to Fed policy and inflation.",
                tags="US",
            )
            | overrides
        )

    def test_links_are_unverified_market_asset_leads_not_causal_evidence(self):
        items = [dict(country="US", kind="yield", series_id=str(i)) for i in range(364)]
        with patch(
            "backend.market.story_scan.match_reasons",
            wraps=__import__(
                "backend.market.deviation_reasons", fromlist=["match_reasons"]
            ).match_reasons,
        ) as matcher:
            results = match_story_rows([self.row(), self.row()], items, "2026-01-31")
        self.assertEqual(matcher.call_count, 1)
        self.assertEqual(len(results), 364)
        self.assertEqual(results[0]["status"], "leads")
        self.assertEqual(results[0]["verification"], "original_not_checked")
        self.assertEqual(len(results[0]["leads"]), 1)
        self.assertNotIn("quote", results[0]["leads"][0])
        self.assertNotIn("page", results[0]["leads"][0])

    def test_future_revisions_old_research_wrong_asset_and_bad_links_excluded(self):
        item = dict(country="US", kind="yield")
        for row in [
            self.row(published_date="2026-02-01"),
            self.row(published_date="2025-12-01"),
            self.row(report_updated_at="2026-02-01"),
            self.row(theme_created_at="2026-02-01"),
            self.row(theme_updated_at=""),
            self.row(original_paragraph="US equity earnings react to growth."),
            self.row(source_url="javascript:alert(1)"),
            self.row(
                tags="JP", original_paragraph="Japan JGB yields react to BoJ policy."
            ),
        ]:
            with self.subTest(row=row):
                result = match_story_rows([row], [item], "2026-01-31")[0]
                self.assertEqual(result["status"], "no_match")

    def test_many_paragraphs_in_one_report_do_not_hide_other_reports(self):
        rows = [
            self.row(original_paragraph=self.row()["original_paragraph"] + str(i))
            for i in range(8)
        ]
        rows.extend([self.row(report_id="report-2"), self.row(report_id="report-3")])
        result = match_story_rows(
            rows, [dict(country="US", kind="yield")], "2026-01-31"
        )[0]
        self.assertEqual(
            [lead["report_id"] for lead in result["leads"]],
            ["report-1", "report-2", "report-3"],
        )

    def test_one_read_for_all_products_and_unavailable_is_distinct(self):
        items = [dict(country="US", kind="yield"), dict(country="JP", kind="yield")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "research.sqlite3"
            with sqlite3.connect(path) as conn:
                conn.execute(
                    "CREATE TABLE reports(id, title, tags, source_name, source_url, published_date, report_date, created_at, updated_at)"
                )
                conn.execute(
                    "CREATE TABLE trading_themes(id, report_id, original_paragraph, created_at, updated_at)"
                )
                row = self.row()
                conn.execute(
                    "INSERT INTO reports VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        row["report_id"],
                        row["report_title"],
                        row["tags"],
                        row["source_name"],
                        row["source_url"],
                        row["published_date"],
                        "",
                        row["report_created_at"],
                        row["report_updated_at"],
                    ),
                )
                conn.execute(
                    "INSERT INTO trading_themes VALUES(?,?,?,?,?)",
                    (
                        1,
                        row["report_id"],
                        row["original_paragraph"],
                        row["theme_created_at"],
                        row["theme_updated_at"],
                    ),
                )
            with (
                patch("backend.market.story_scan.SHARED_DB", path),
                patch(
                    "backend.market.story_scan.sqlite3.connect", wraps=sqlite3.connect
                ) as connect,
            ):
                results = story_scan(items, "2026-01-31")
                self.assertEqual(connect.call_count, 1)
                self.assertEqual([r["status"] for r in results], ["leads", "no_match"])
            with patch(
                "backend.market.story_scan.SHARED_DB", Path(folder) / "missing.sqlite3"
            ):
                self.assertTrue(
                    all(
                        r["status"] == "unavailable"
                        for r in story_scan(items, "2026-01-31")
                    )
                )
