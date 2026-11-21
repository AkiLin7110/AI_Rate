"""BNP official classifications survive import and never imply a frequency."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import sqlite3
import unittest
from unittest.mock import patch

from backend.crawlers import crawler_jobs as jobs
from backend.crawlers.bnp_sources import (
    ASSET_MAP,
    HOME_URL,
    classify,
    merge_taxonomy,
    public_url,
    taxonomy,
)
from backend.crawlers.portal_worker import prepare_item


class BNPTaxonomyTests(unittest.TestCase):
    def test_every_official_asset_maps_without_losing_its_original(self):
        for name, asset in ASSET_MAP.items():
            item = prepare_item(
                "bnp",
                dict(
                    title="Synthetic publication",
                    source_asset_classes=[dict(id="source-" + name, label=name)],
                    source_publication_types=["PERIODICAL"],
                ),
            )
            self.assertEqual(item["asset_class"], asset)
            self.assertEqual(item["source_asset_classes"][0]["label"], name)
            self.assertEqual(item["source_publication_types"][0]["label"], "PERIODICAL")
            self.assertNotEqual(item["cadence"], "weekly")
        unknown = classify(
            dict(
                source_asset_classes=["NEW OFFICIAL CLASS"],
                source_publication_types=["NEW TYPE"],
            )
        )
        self.assertEqual(unknown["asset_class"], "unclassified")
        self.assertEqual(unknown["source_publication_types"][0]["label"], "NEW TYPE")

    def test_taxonomy_merges_cross_listings_and_discards_selector_and_private_fields(
        self,
    ):
        a = classify(
            dict(
                source_asset_classes=["RATES"], source_publication_types=["PERIODICAL"]
            )
        )
        b = classify(
            dict(
                source_asset_classes=[
                    dict(id="FX", label="FX", trackingToken="private")
                ],
                source_publication_types=["TRADE IDEA", "ALL"],
            )
        )
        result = merge_taxonomy(a, b)
        self.assertEqual(result["asset_class"], "multi_asset")
        self.assertEqual(
            [v["label"] for v in result["source_asset_classes"]], ["FX", "RATES"]
        )
        self.assertEqual(
            [v["label"] for v in result["source_publication_types"]],
            ["PERIODICAL", "TRADE IDEA"],
        )
        self.assertNotIn("private", str(result))
        with self.assertRaises(ValueError):
            taxonomy("RATES")

    def test_same_pdf_cross_listings_import_once_with_all_official_classifications(
        self,
    ):
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            item = fixture.artifact("bnp", text="BNP Paribas Synthetic Rates Report")
            item.update(
                title="Synthetic Rates Report",
                source_url=HOME_URL,
                source_asset_classes=["RATES"],
                source_publication_types=["PERIODICAL"],
            )
            other = {
                **item,
                "source_asset_classes": ["FX"],
                "source_publication_types": ["TRADE IDEA"],
            }
            with patch.dict(jobs.CRAWLER_REGISTRY, {"bnp": {"name": "BNP Paribas"}}):
                accepted, rejected, added, _ = jobs.import_artifacts(
                    "bnp", [item, other], preserve_existing=True
                )
            self.assertEqual(rejected, [])
            self.assertEqual((len(accepted), added), (1, 1))
            self.assertEqual(accepted[0]["asset_class"], "multi_asset")
            self.assertEqual(
                [v["label"] for v in accepted[0]["source_asset_classes"]],
                ["FX", "RATES"],
            )
            self.assertEqual(
                [v["label"] for v in accepted[0]["source_publication_types"]],
                ["PERIODICAL", "TRADE IDEA"],
            )
        finally:
            fixture.tearDown()

    def test_personal_jwt_paths_cannot_enter_saved_source_links(self):
        from backend.crawlers.sync_state import safe_text

        token = "eyJ" + "a" * 20 + "." + "b" * 40 + "." + "c" * 30
        self.assertNotIn(token, safe_text("Failed reference " + token))
        self.assertEqual(public_url(HOME_URL), HOME_URL)
        self.assertEqual(
            public_url(
                "https://markets360.bnpparibas.com/evo/slink/rLLpVijfHPZH6B?token=private"
            ),
            "https://markets360.bnpparibas.com/evo/slink/rLLpVijfHPZH6B",
        )
        for suffix in [
            "eyJ" + "a" * 50,
            "eyJheader.eyJpayload.signature",
            "eyJheader+eyJpayload+signature",
        ]:
            self.assertEqual(
                public_url("https://markets360.bnpparibas.com/evo/slink/" + suffix),
                HOME_URL,
            )
        self.assertEqual(
            public_url("https://markets360.bnpparibas.com.evil.test/report"), ""
        )

    def test_unchanged_pdf_accepts_official_classification_correction_and_keeps_notes(
        self,
    ):
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            item = dict(
                id="download-bnp-synthetic",
                title="Synthetic BNP",
                body="Original BNP report",
                source_name="BNP Paribas",
                source_url=HOME_URL,
                published_date="2026-11-20",
                source_asset_classes=["RATES"],
                source_publication_types=["PERIODICAL"],
            )
            first = jobs._upsert_verified_reports([dict(item)], preserve_existing=True)
            self.assertEqual(first[0], 1)
            with sqlite3.connect(fixture.db) as conn:
                conn.execute(
                    "CREATE TABLE trading_themes (id TEXT, report_id TEXT, asset_class TEXT, notes TEXT)"
                )
                conn.execute(
                    "INSERT INTO trading_themes VALUES(?,?,?,?)",
                    ("theme", item["id"], "bond", "Manual theme notes"),
                )
                conn.execute(
                    "UPDATE reports SET key_points='Manual notes',inference='Manual inference'"
                )
            changed = {
                **item,
                "source_asset_classes": ["FX"],
                "source_publication_types": ["DATA WATCH"],
            }
            second = jobs._upsert_verified_reports([changed], preserve_existing=True)
            self.assertEqual(second[:2], (0, 1))
            third = jobs._upsert_verified_reports([changed], preserve_existing=True)
            self.assertEqual(third[:2], (0, 0))
            corrected_date = {**changed, "published_date": "2026-11-19"}
            self.assertEqual(
                jobs._upsert_verified_reports([corrected_date], preserve_existing=True)[
                    :2
                ],
                (0, 1),
            )
            self.assertEqual(
                jobs._upsert_verified_reports([corrected_date], preserve_existing=True)[
                    :2
                ],
                (0, 0),
            )
            from backend.storage.sqlite_store import decode_row

            with sqlite3.connect(fixture.db) as conn:
                conn.row_factory = sqlite3.Row
                self.assertEqual(
                    conn.execute(
                        "SELECT asset_class,notes FROM trading_themes"
                    ).fetchone()[:],
                    ("fx", "Manual theme notes"),
                )
                saved = decode_row(
                    dict(conn.execute("SELECT * FROM reports").fetchone())
                )
            self.assertEqual(saved["asset_class"], "fx")
            self.assertEqual(saved["published_date"], "2026-11-19")
            self.assertEqual(
                saved["source_publication_types"][0]["label"], "DATA WATCH"
            )
            self.assertEqual(
                (saved["key_points"], saved["inference"]),
                ("Manual notes", "Manual inference"),
            )
        finally:
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main()
