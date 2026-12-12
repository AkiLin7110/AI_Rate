"""Synthetic Citi originals and requested-feed provenance contracts."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.crawlers import crawler_jobs as jobs
from backend.crawlers.citi_originals import (
    canonical_snapshot,
    publication_time,
    validate_snapshot,
)
from backend.crawlers.citi_sources import article_identity, classify, public_url
from backend.crawlers.sync_state import safe_url
from backend.validation.report_audit import audit_report_sources


def web_payload():
    return dict(
        schema="citi-web-v1",
        title="Synthetic Rates Commentary",
        source_url="https://www.citivelocity.com/cv2/smartlink/commentary/API-synthetic",
        source_section="global_desk_strategy",
        published_at="17 Nov 2026 17:19:40 ET",
        text="Citi Markets\nSynthetic Rates Commentary\n17 Nov 2026 17:19:40 ET\n"
        + "Synthetic rates analysis and market flows. " * 8,
    )


class CitiOriginalTests(unittest.TestCase):
    def test_hash_routed_identity_survives_without_account_parameters(self):
        url = "https://www.citivelocity.com/fxcp/#/wire/12345"
        self.assertEqual(safe_url(url), url)
        self.assertEqual(article_identity(url), "fxwire:12345")
        self.assertEqual(
            public_url(
                "https://www.citivelocity.com/cvfxwire/rss/ViewArticle?p=12345&user_id=private&Platform=null"
            ),
            url,
        )
        self.assertEqual(
            public_url(
                "https://www.citivelocity.com/cv2/smartlink/research/123?token=private&menuCode=RATES_OV"
            ),
            "https://www.citivelocity.com/cv2/smartlink/research/123",
        )
        for value in [
            "https://www.citivelocity.com/rendition/eppublic/documentService/dXNlcl9pZA==",
            "https://www.citivelocity.com/cv2/go/RATES_OV/encoded-private-account",
        ]:
            self.assertNotIn("private", safe_url(value))
            self.assertNotIn("dXNlcl9pZA", safe_url(value))
        self.assertEqual(
            article_identity("https://www.citivelocity.com.evil.test/fxcp/#/wire/1"), ""
        )

    def test_rotating_access_parameters_and_unknown_fields_never_change_a_snapshot(
        self,
    ):
        first = web_payload()
        second = {
            **first,
            "source_url": first["source_url"]
            + "?token=private&user_id=private-account",
            "trackingToken": "private-token",
        }
        self.assertEqual(canonical_snapshot(first), canonical_snapshot(second))
        saved = json.dumps(canonical_snapshot(second))
        self.assertNotIn("private", saved)
        self.assertNotIn("trackingToken", saved)

    def test_classification_is_driven_by_the_requested_section(self):
        for section, ac, url in [
            ("fx_wire_quants", "fx", "https://www.citivelocity.com/fxcp/#/wire/123"),
            (
                "global_desk_strategy",
                "bond",
                "https://www.citivelocity.com/cv2/smartlink/commentary/API123",
            ),
            (
                "rates_weekly",
                "bond",
                "https://www.citivelocity.com/cv2/smartlink/research/123",
            ),
        ]:
            result = classify(
                dict(source_section=section, source_url=url, asset_class="forex")
            )
            self.assertEqual(result["asset_class"], ac)
            self.assertEqual(
                result["cadence"], "weekly" if section == "rates_weekly" else ""
            )
        for section in ["rates_videos", "rates_knowledge_blocks", "", None]:
            with self.assertRaises(ValueError):
                classify(
                    dict(
                        source_section=section,
                        source_url="https://www.citivelocity.com/cv2/smartlink/research/123",
                    )
                )
        with self.assertRaises(ValueError):
            classify(
                dict(
                    source_section="fx_wire_quants",
                    source_url="https://www.citivelocity.com/cv2/smartlink/research/123",
                )
            )

    def test_official_times_handle_the_date_boundary_and_dst(self):
        self.assertEqual(
            publication_time("13 Nov 2026 17:19:40 ET").isoformat(),
            "2026-11-13T17:19:40-05:00",
        )
        self.assertEqual(
            publication_time("13 Jul 2026 17:19:40 ET").isoformat(),
            "2026-07-13T17:19:40-04:00",
        )
        self.assertEqual(
            publication_time("Nov 14, 2026 6:19AM CST").isoformat(),
            "2026-11-14T06:19:00+08:00",
        )
        payload = web_payload()
        published, _ = validate_snapshot(payload, payload)
        self.assertEqual(published, "2026-11-18")
        with self.assertRaises(ValueError):
            publication_time("8 hours ago")

    def test_audit_requires_the_original_that_matches_each_record(self):
        payload = canonical_snapshot(web_payload())
        citi = {
            "id": "download-citi-" + "a" * 24,
            "source_url": payload["source_url"],
            "source_name": "Citi",
            "report_type": "Commentary",
            "original_format": "html",
            "pdf_filename": "",
            "title": payload["title"],
            "published_date": "2026-11-18",
            "body": payload["text"],
        }
        news = {
            "id": "bbg_news_ABC123",
            "source_url": "https://blinks.bloomberg.com/news/stories/ABC123",
            "report_type": "BBG News",
            "source_name": "Bloomberg Terminal · BFW",
            "original_format": "",
            "pdf_filename": "",
        }
        pdf = dict(citi, id="missing-pdf", original_format="pdf")
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            original = folder / f"{citi['id']}.web.json"
            original.write_text(json.dumps(payload), encoding="utf-8")
            findings, counts = audit_report_sources(folder, [citi, news, pdf])
            self.assertEqual(counts["verified_report_web_originals"], 1)
            self.assertEqual(counts["report_news_references"], 1)
            self.assertEqual(
                [row["code"] for row in findings], ["unverified_report_pdf"]
            )

            findings, counts = audit_report_sources(
                folder,
                [
                    dict(citi, body="A different article"),
                    dict(citi, id="download-citi-" + "b" * 24),
                    dict(
                        news, source_url="https://blinks.bloomberg.com/news/stories/XYZ"
                    ),
                ],
            )
            self.assertFalse(counts)
            self.assertEqual(
                [row["code"] for row in findings],
                [
                    "unverified_report_web_original",
                    "unverified_report_web_original",
                    "unverified_report_news_reference",
                ],
            )

    def test_web_original_import_preserves_full_text_and_never_invents_a_pdf(self):
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            from backend.research.theme_analysis import _THEME_COLUMNS

            fixture.enrich_patch.stop()
            with sqlite3.connect(fixture.db) as conn:
                conn.execute(
                    "CREATE TABLE trading_themes ("
                    + ",".join(
                        c + " TEXT"
                        for c in [*_THEME_COLUMNS, "created_at", "updated_at"]
                    )
                    + ")"
                )
            payload = canonical_snapshot(web_payload())
            content = json.dumps(
                payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            folder = fixture.root / "crawlers/citi/downloads"
            folder.mkdir(parents=True)
            path = folder / (hashlib.sha256(content).hexdigest() + ".web.json")
            path.write_bytes(content)
            item = dict(
                payload,
                path=str(path),
                published_date="2026-11-18",
                original_format="html",
            )
            first = jobs.import_artifacts("citi", [item], preserve_existing=True)
            second = jobs.import_artifacts("citi", [item], preserve_existing=True)
            self.assertEqual(first[1], [])
            self.assertEqual((first[2], second[2], second[3]), (1, 0, 0))
            self.assertEqual(first[0][0]["body"], payload["text"])
            with sqlite3.connect(fixture.db) as conn:
                row = conn.execute(
                    "SELECT asset_class,original_format,pdf_filename,pdf_size,source_name,body FROM reports"
                ).fetchone()
            self.assertEqual(row[:5], ("bond", "html", "", 0, "Citi"))
            self.assertEqual(row[5], payload["text"])
            self.assertFalse(list(fixture.root.glob("uploads/*.pdf")))
            with sqlite3.connect(fixture.db) as conn:
                marker = conn.execute(
                    "SELECT zero_inference_json FROM reports"
                ).fetchone()[0]
                self.assertGreater(json.loads(marker)["extractor_version"], 0)
                conn.execute("UPDATE reports SET key_points='Manual notes'")
            payload["text"] += "\nOfficial revised content."
            path.write_text(json.dumps(payload))
            third = jobs.import_artifacts("citi", [item], preserve_existing=True)
            self.assertEqual((third[2], third[3]), (0, 1))
            self.assertEqual(third[0][0]["id"], first[0][0]["id"])
            with sqlite3.connect(fixture.db) as conn:
                saved = conn.execute("SELECT body,key_points FROM reports").fetchall()
            self.assertEqual(saved, [(payload["text"], "Manual notes")])
        finally:
            fixture.tearDown()

    def test_partial_web_original_scan_resumes_without_retrieving_saved_articles(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from backend.crawlers import home_reports as home
        from backend.crawlers import sync_state
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            args = SimpleNamespace(
                target_date="", keyword="", result=str(fixture.root / "result.json")
            )
            root = fixture.root / "crawlers/citi"
            (root / "downloads").mkdir(parents=True)
            run = home.HomeRun("citi", root, args)
            payload = web_payload()
            payload["published_at"] = (
                datetime.now(timezone.utc) - timedelta(minutes=5)
            ).isoformat()
            row = dict(
                title=payload["title"],
                href=payload["source_url"],
                source_section=payload["source_section"],
                listed_at=canonical_snapshot(payload)["published_at"],
            )
            run.accept(row, payload)
            run.window["scope_resolved"] = True
            sync_state.save_result("citi", run.result(), database=fixture.db)
            saved = sync_state.read_state("citi", fixture.db)
            self.assertIsNone(saved["covered_until"])
            with patch.object(home, "read_state", return_value=saved):
                resumed = home.HomeRun("citi", root, args)
                resumed.restore_progress()
            fetch = Mock()
            home.process_rows(resumed, {"rows": [row]}, fetch)
            fetch.assert_not_called()
            self.assertEqual(resumed.counts["duplicates"], 1)
            self.assertEqual(resumed.window["end"], run.window["end"])
            self.assertTrue(resumed.window["continuation"])
        finally:
            fixture.tearDown()

    def test_mismatched_source_title_date_login_and_other_broker_are_rejected(self):
        original = web_payload()
        for changes in [
            dict(
                source_url="https://www.citivelocity.com/cv2/smartlink/commentary/OTHER"
            ),
            dict(title="Different article"),
            dict(published_date="2026-11-17"),
            dict(source_section="rates_videos"),
        ]:
            with self.assertRaises(ValueError):
                validate_snapshot(original, {**original, **changes})
        with self.assertRaises(ValueError):
            validate_snapshot(
                {**original, "text": "Log in to view this report. " + original["text"]},
                original,
            )
        with self.assertRaises(ValueError):
            validate_snapshot(
                {**original, "text": "Other Broker\n" + "No publisher identity. " * 20},
                original,
            )


if __name__ == "__main__":
    unittest.main()
