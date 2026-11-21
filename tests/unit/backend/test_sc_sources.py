"""SC classification follows the two requested source feeds, not title words."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import sqlite3
import unittest
from unittest.mock import patch

from backend.crawlers.sc_sources import (
    SOURCE_URLS,
    article_identity,
    classify,
    merge_classification,
    public_url,
)


class SCSourceTests(unittest.TestCase):
    def test_render_watermarks_do_not_duplicate_articles_but_real_revisions_update(
        self,
    ):
        from reportlab.pdfgen.canvas import Canvas

        from backend.crawlers import crawler_jobs as jobs
        from backend.crawlers.sc_sources import content_fingerprint
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            item = fixture.artifact("sc")
            item.update(
                title="Synthetic Rates Report",
                published_date="2026-11-20",
                source_url="https://research.sc.com/research/api/application/static/reports/1",
                source_asset_classes=["Rate"],
                source_publication_types=["On the Ground"],
            )

            def render(clock, view):
                canvas = Canvas(item["path"])
                for index, line in enumerate(
                    [
                        "Standard Chartered Synthetic Rates Report",
                        "20 November 2026",
                        view,
                        f"Downloaded by Synthetic User at Synthetic Desk [21 Nov 2026 {clock} GMT]",
                    ]
                ):
                    canvas.drawString(30, 700 - index * 25, line)
                canvas.save()

            render("06:33", "Unchanged research view")
            first = jobs.import_artifacts("sc", [item], preserve_existing=True)
            self.assertEqual(first[1], [])
            self.assertEqual(first[2:], (1, 0))
            with sqlite3.connect(fixture.db) as conn:
                conn.execute(
                    "UPDATE reports SET key_points='Manual notes',inference='Manual inference'"
                )
            render("06:40", "Unchanged research view")
            second = jobs.import_artifacts("sc", [item], preserve_existing=True)
            self.assertEqual(second[1], [])
            self.assertEqual(second[2:], (0, 0))
            self.assertEqual(first[0][0]["id"], second[0][0]["id"])
            render("06:45", "Revised research view")
            third = jobs.import_artifacts("sc", [item], preserve_existing=True)
            self.assertEqual(third[1], [])
            self.assertEqual(third[2:], (0, 1))
            with sqlite3.connect(fixture.db) as conn:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1
                )
                body, notes, inference = conn.execute(
                    "SELECT body,key_points,inference FROM reports"
                ).fetchone()
                self.assertIn("Revised research view", body)
                self.assertEqual(
                    (notes, inference), ("Manual notes", "Manual inference")
                )
            self.assertNotEqual(
                content_fingerprint("Yield at 06:33 GMT"),
                content_fingerprint("Yield at 06:40 GMT"),
            )
        finally:
            fixture.tearDown()

    def test_import_cross_listed_original_once_and_preserve_notes_on_rerun(self):
        from backend.crawlers import crawler_jobs as jobs
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            item = fixture.artifact(
                "sc", text="Standard Chartered Synthetic Rates Report"
            )
            item.update(
                title="Synthetic Rates Report",
                source_url="https://research.sc.com/research/api/application/static/reports/1",
                source_asset_classes=["FX"],
                source_publication_types=["On the Ground"],
            )
            with patch("backend.research.theme_analysis.sync_all_existing_reports"):
                accepted, rejected, added, _ = jobs.import_artifacts(
                    "sc",
                    [item, {**item, "source_asset_classes": ["Rate"]}],
                    preserve_existing=True,
                )
            self.assertEqual(rejected, [])
            self.assertEqual((len(accepted), added), (1, 1))
            self.assertEqual(accepted[0]["asset_class"], "multi_asset")
            with sqlite3.connect(fixture.db) as conn:
                conn.execute(
                    "CREATE TABLE trading_themes (id TEXT, report_id TEXT, asset_class TEXT, notes TEXT)"
                )
                conn.execute(
                    "INSERT INTO trading_themes VALUES (?,?,?,?)",
                    ("theme", accepted[0]["id"], "multi_asset", "Manual theme"),
                )
                conn.execute(
                    "UPDATE reports SET key_points='Manual notes',inference='Manual inference'"
                )
            corrected = {**accepted[0], "source_asset_classes": ["Rate"]}
            self.assertEqual(
                jobs._upsert_verified_reports([corrected], preserve_existing=True)[:2],
                (0, 1),
            )
            self.assertEqual(
                jobs._upsert_verified_reports([corrected], preserve_existing=True)[:2],
                (0, 0),
            )
            with sqlite3.connect(fixture.db) as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT asset_class,key_points,inference FROM reports"
                    ).fetchone(),
                    ("bond", "Manual notes", "Manual inference"),
                )
                self.assertEqual(
                    conn.execute(
                        "SELECT asset_class,notes FROM trading_themes"
                    ).fetchone(),
                    ("bond", "Manual theme"),
                )
        finally:
            fixture.tearDown()

    def test_explicit_fx_and_rate_sources_and_missing_source(self):
        for section, asset, label in [("fx", "fx", "FX"), ("rates", "bond", "Rate")]:
            item = classify(
                dict(source_section=section, title="Precious metals weekly strategy")
            )
            self.assertEqual(item["asset_class"], asset)
            self.assertEqual(item["source_asset_classes"][0]["label"], label)
        with self.assertRaises(ValueError):
            classify(dict(title="FX rates strategy"))
        with self.assertRaises(ValueError):
            classify(dict(source_asset_classes=["Unrequested Credit"]))

    def test_same_original_cross_lists_with_both_memberships(self):
        fx = classify(
            dict(
                source_section="fx",
                source_publication_types=[dict(id="EA", label="Economic Alert")],
            )
        )
        rates = classify(
            dict(source_section="rates", source_publication_types=["On the Ground"])
        )
        merged = merge_classification(fx, rates)
        self.assertEqual(merged["asset_class"], "multi_asset")
        self.assertEqual(
            [v["label"] for v in merged["source_asset_classes"]], ["FX", "Rate"]
        )
        self.assertEqual(len(merged["source_publication_types"]), 2)
        self.assertEqual(merge_classification(merged, rates), merged)

    def test_exact_origin_and_stable_document_identity_without_auth_queries(self):
        report = (
            "https://research.sc.com/research/api/application/static/reports/320942"
        )
        pdf = "https://research.sc.com/research/api/application/protected/rp/api/data/render/320942"
        for url in [
            report,
            pdf,
            report + "?access_token=private&email=private@example.test",
        ]:
            self.assertEqual(article_identity(url), "sc:320942")
            self.assertEqual(public_url(url), report)
        for url in [
            "https://research.sc.com.evil.test/reports/320942",
            "http://research.sc.com/reports/320942",
            "https://user:pass@research.sc.com/research/api/application/static/reports/320942",
            "https://research.sc.com:444/research/api/application/static/reports/320942",
        ]:
            self.assertEqual(article_identity(url), "")
            self.assertEqual(public_url(url), "")
        self.assertEqual(public_url(SOURCE_URLS["rates"]), SOURCE_URLS["rates"])
