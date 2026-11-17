from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import itertools
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from reportlab.pdfgen.canvas import Canvas

from backend.crawlers import crawler_jobs as service
from backend.crawlers import portal_worker as worker


class CrawlerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "test.db"
        columns = [
            "id TEXT PRIMARY KEY",
            "title TEXT",
            "published_date TEXT",
            "report_date TEXT",
            "source_name TEXT",
            "source_url TEXT",
            "body TEXT",
            "key_points TEXT",
            "inference TEXT",
            "outcome TEXT",
            "zh_key_points TEXT",
            "zh_inference TEXT",
            "zh_outcome TEXT",
            "pdf_filename TEXT",
            "pdf_size INTEGER",
            "zero_inference_json TEXT",
            "trading_themes_json TEXT",
            "tags TEXT",
            "report_type TEXT",
            "created_at TEXT",
            "updated_at TEXT",
        ]
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE reports (" + ",".join(columns) + ")")
        self.patches = [
            patch.object(service, "DATA_DIR", self.root),
            patch.object(service, "SHARED_DB", self.db),
            patch.object(service, "REPORTS_DIR", self.root / "uploads"),
            patch.object(service, "RUN_DIR", self.root / "runs"),
        ]
        for p in self.patches:
            p.start()
        self.enrich_patch = patch(
            "backend.research.theme_analysis.sync_all_existing_reports"
        )
        self.enrich = self.enrich_patch.start()

    def tearDown(self):
        self.enrich_patch.stop()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def artifact(self, broker="ms", text="Morgan Stanley Yield Curve Strategy"):
        path = self.root / "crawlers" / broker / "downloads" / "fixture.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        c = Canvas(str(path))
        c.drawString(30, 700, text)
        c.save()
        return dict(
            path=str(path),
            title="Yield Curve Strategy",
            published_date="2026-09-09",
            source_url="https://example.com/report",
        )

    def test_real_artifact_import_is_idempotent(self):
        item = self.artifact()
        first = service.import_artifacts("ms", [item])
        second = service.import_artifacts("ms", [item])
        self.assertEqual((first[2], second[2], second[3]), (1, 0, 1))
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1
            )

    def test_general_research_with_compliance_appendix_is_accepted(self):
        item = self.artifact(
            text="Morgan Stanley Yield Curve Strategy compliance officer"
        )
        accepted, rejected, _, _ = service.import_artifacts("ms", [item])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(rejected, [])

    def test_download_guard_skips_only_when_verified_local_pdf_still_exists(self):
        item = self.artifact()
        inventory = self.root / "inventory.json"
        inventory.write_text(json.dumps({"items": [item]}))
        index = worker.downloaded_report_index(
            "ms", self.root, self.root / "missing.db", self.root / "uploads"
        )
        self.assertTrue(
            worker.was_report_downloaded(
                index,
                "ms",
                item["source_url"] + "?ch=tracking",
                item["title"],
                item["published_date"],
            )
        )
        Path(item["path"]).unlink()
        repaired = worker.downloaded_report_index(
            "ms", self.root, self.root / "missing.db", self.root / "uploads"
        )
        self.assertFalse(
            worker.was_report_downloaded(
                repaired,
                "ms",
                item["source_url"],
                item["title"],
                item["published_date"],
            )
        )

    def test_barclays_known_report_is_skipped_before_pdf_request(self):
        publication = {
            "basicInfo": {"pubId": "known-123", "pubDate": "2026-09-09"},
            "titles": [{"value": "Rates Strategy Daily"}],
            "documents": [{"mediaType": "application/pdf", "docId": "pdf-123"}],
        }
        response = SimpleNamespace(
            ok=True,
            headers={"content-type": "application/json"},
            json=lambda: {"data": {"publications": [publication]}},
        )
        request = SimpleNamespace(get=Mock(return_value=response))
        context = SimpleNamespace(request=request)
        args = SimpleNamespace(mode="live", keyword="", target_date="2026-09-09")
        source = "https://live.barcap.com/BU/research/content/publication-viewer?pubId=known-123"
        index = {
            "sources": {worker._source_identity("barclays", source)},
            "issues": set(),
        }
        with patch.object(worker, "downloaded_report_index", return_value=index):
            status, message, items = worker.run_barclays(
                context, SimpleNamespace(), self.root, args
            )
        self.assertEqual((status, items), ("no_results", []))
        self.assertIn("略過已下載 1 份", message)
        self.assertEqual(
            request.get.call_count, 2
        )  # Auth check + listing; no PDF request.

    def test_wrong_broker_rejected(self):
        item = self.artifact(text="Barclays Yield Curve Strategy")
        accepted, rejected, added, _ = service.import_artifacts("ms", [item])
        self.assertFalse(accepted)
        self.assertTrue(rejected)
        self.assertEqual(added, 0)

    def test_login_html_rejected(self):
        item = self.artifact()
        Path(item["path"]).write_text("<html>Sign in</html>")
        self.assertTrue(service.import_artifacts("ms", [item])[1])

    def test_title_mismatch_rejected(self):
        item = self.artifact()
        item["title"] = "Retail Sales Forecast"
        self.assertTrue(service.import_artifacts("ms", [item])[1])

    def test_date_and_keyword_filters(self):
        item = self.artifact()
        self.assertFalse(
            service.import_artifacts("ms", [item], target_date="2026-09-08")[0]
        )
        self.assertFalse(service.import_artifacts("ms", [item], keyword="inflation")[0])

    def test_path_outside_download_directory_rejected(self):
        item = self.artifact()
        item["path"] = str(self.root / "other.pdf")
        self.assertTrue(service.import_artifacts("ms", [item])[1])

    def test_scan_never_launches_browser_or_invents_reports(self):
        with patch.object(
            service.subprocess, "Popen", side_effect=AssertionError("must not run")
        ):
            result = service.execute_single_crawler("ms", "scan")
        self.assertEqual(result["status"], "no_results")
        self.assertEqual(result["items"], [])

    def test_batch_propagates_failures(self):
        result = dict(
            status="needs_login", broker_id="ms", items=[], logs=[], message="login"
        )
        with patch.object(service, "execute_single_crawler", return_value=result):
            batch = service.run_all_crawlers()
        self.assertEqual(batch["status"], "error")
        self.assertEqual(len(batch["results"]), len(service.CRAWLER_REGISTRY))

    def test_morning_refresh_waits_for_tracked_broker_job(self):
        completed = dict(
            state="completed", status="success", added=1, updated=0, results=[]
        )
        with (
            patch.object(
                service, "start_crawler_job", return_value={"job_id": "a" * 32}
            ) as start,
            patch.object(service, "get_crawler_job", return_value=completed),
        ):
            self.assertEqual(service.run_daily_crawler_batch(), completed)
        start.assert_called_once_with("all", "live")

    def test_official_pdf_timeout_gets_one_retry_without_fake_document(self):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

        from backend.crawlers.recurring_reports import direct_pdf

        response = SimpleNamespace(ok=True, body=lambda: b"%PDF-1.4\nreal report")
        get = Mock(side_effect=[PlaywrightTimeoutError("timed out"), response])
        context = SimpleNamespace(request=SimpleNamespace(get=get))
        self.assertEqual(
            direct_pdf(context, "https://example.org/report.pdf"), response.body()
        )
        self.assertEqual(get.call_count, 2)
        missing = SimpleNamespace(
            request=SimpleNamespace(
                get=Mock(side_effect=PlaywrightTimeoutError("timed out"))
            )
        )
        self.assertIsNone(direct_pdf(missing, "https://example.org/report.pdf"))

    def test_invalid_job_inputs(self):
        self.assertEqual(
            service.start_crawler_job("ms", target_date="bad")["status"], "error"
        )
        self.assertEqual(service.start_crawler_job("all", "login")["status"], "error")
        self.assertIsNone(service.get_crawler_job("../../private"))

    def test_interrupted_persisted_job(self):
        service.RUN_DIR.mkdir()
        job_id = "a" * 32
        (service.RUN_DIR / (job_id + ".json")).write_text(
            json.dumps(dict(state="running"))
        )
        self.assertEqual(service.get_crawler_job(job_id)["status"], "interrupted")

    def test_report_cadence_classifies_without_restricting_home_research(self):
        self.assertEqual(worker.report_cadence("jpm", "Global Data Watch"), "weekly")
        self.assertEqual(
            worker.report_cadence("ms", "Global Macro Commentary"), "daily"
        )
        self.assertTrue(worker.is_relevant_report("barclays", "EUR/UK Rates Strategy"))
        self.assertTrue(
            worker.is_relevant_report("barclays", "European Aviation Daily")
        )
        self.assertFalse(worker.is_relevant_report("hsbc", "Investor Charter"))

    def test_home_reimport_preserves_existing_summary_and_counts_duplicates(self):
        item = self.artifact()
        service.import_artifacts("ms", [item])
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE reports SET key_points='Desk summary',zh_key_points='人工摘要'"
            )
        result = service.import_artifacts("ms", [item], preserve_existing=True)
        self.assertEqual((result[2], result[3]), (0, 0))
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT key_points,zh_key_points FROM reports").fetchone(),
                ("Desk summary", "人工摘要"),
            )

    def test_worker_crash_recovers_validated_checkpoint(self):
        result_path = self.root / "dead.worker.json"
        checkpoint = result_path.with_suffix(".checkpoint.json")
        checkpoint.write_text(
            json.dumps({"items": [self.artifact()], "coverage_complete": True})
        )
        result = service._read_worker_result(result_path, "ms")
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["coverage_complete"])
        self.assertEqual(len(result["items"]), 1)

    def test_worker_timeout_is_not_reported_as_service_restart(self):
        service.RUN_DIR.mkdir()
        result_path = service.RUN_DIR / ("b" * 32 + ".worker.json")
        result_path.with_suffix(".checkpoint.json").write_text(
            json.dumps({"items": [self.artifact()], "stage": "download"})
        )
        process = Mock(returncode=None, wait=Mock(return_value=None), poll=lambda: 0)
        real_popen = service.subprocess.Popen
        # After launch the first reading sets the deadline; later ones pass it.
        clock = []

        def launch(cmd, **kwargs):
            if "backend.crawlers.portal_worker" in cmd:
                clock.append(itertools.chain([0.0], itertools.repeat(10_000.0)))
                return process
            return real_popen(cmd, **kwargs)

        with (
            patch.object(
                service.uuid, "uuid4", return_value=SimpleNamespace(hex="b" * 32)
            ),
            patch.object(service.subprocess, "Popen", side_effect=launch),
            patch.object(
                service.time,
                "monotonic",
                side_effect=lambda: next(clock[0]) if clock else 0.0,
            ),
        ):
            result = service.execute_single_crawler("ms")
        codes = [i["code"] for i in result["issues"]]
        self.assertIn("timeout", codes)
        self.assertNotIn("interrupted", codes)

    def test_worker_checkpoints_are_imported_before_process_finishes(self):
        service.RUN_DIR.mkdir()
        item = self.artifact()
        result_path = service.RUN_DIR / ("b" * 32 + ".worker.json")
        progress = dict(
            status="success",
            items=[item],
            coverage_complete=True,
            window={"scope_key": "home", "end": "2026-10-23T07:00:00+00:00"},
        )
        result_path.with_suffix(".checkpoint.json").write_text(json.dumps(progress))
        waits = []

        def wait(timeout):
            waits.append(timeout)
            if len(waits) == 1:
                raise service.subprocess.TimeoutExpired("worker", timeout)
            with sqlite3.connect(self.db) as conn:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1
                )
            result_path.write_text(json.dumps(progress))
            return 0

        process = Mock(returncode=0, wait=wait, poll=lambda: 0)
        real_popen = service.subprocess.Popen
        launches = []

        def launch(cmd, **kwargs):
            if "backend.crawlers.portal_worker" in cmd:
                launches.append((cmd, kwargs))
                return process
            return real_popen(cmd, **kwargs)

        with (
            patch.object(
                service.uuid, "uuid4", return_value=SimpleNamespace(hex="b" * 32)
            ),
            patch.object(service.subprocess, "Popen", side_effect=launch),
        ):
            result = service.execute_single_crawler("ms")
        self.assertEqual((result["added"], result["counts"]["duplicates"]), (1, 0))
        # The worker ends with the API, so a restart cannot orphan its browser.
        cmd, kwargs = launches[0]
        self.assertIn("--exit-with-parent", cmd)
        self.assertEqual(kwargs["stdin"], service.subprocess.PIPE)
        process.stdin.close.assert_called_once()

    def test_restart_recovers_checkpoint_without_advancing_cursor(self):
        job_id = "a" * 32
        self.root.joinpath("runs").mkdir()
        filename = "b" * 32 + ".worker.json"
        checkpoint = (service.RUN_DIR / filename).with_suffix(".checkpoint.json")
        checkpoint.write_text(
            json.dumps(
                {
                    "items": [self.artifact()],
                    "window": {
                        "scope_key": "home-v2",
                        "end": "2026-10-23T07:00:00+00:00",
                    },
                }
            )
        )
        (service.RUN_DIR / (job_id + ".json")).write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "broker_id": "ms",
                    "state": "running",
                    "workers": {"ms": filename},
                }
            )
        )
        result = service.get_crawler_job(job_id)
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(result["added"], 1)
        self.assertFalse(result["coverage_complete"])
        with sqlite3.connect(self.db) as conn:
            self.assertIsNone(
                conn.execute(
                    "SELECT covered_until FROM crawler_sync_state WHERE broker_id='ms'"
                ).fetchone()[0]
            )

    def test_live_window_covers_current_weekly_issue(self):
        current = __import__("datetime").date(2026, 9, 23)
        self.assertTrue(worker.date_in_scope("2026-09-16", today=current))
        self.assertFalse(worker.date_in_scope("2026-09-08", today=current))
        self.assertTrue(
            worker.date_in_scope("2026-09-08", target_date="2026-09-08", today=current)
        )

    def test_missing_future_and_invalid_dates_rejected(self):
        item = self.artifact()
        for value in ("", "2026-02-30", "2999-01-01", "not-a-date"):
            with self.subTest(value=value):
                item["published_date"] = value
                accepted, rejected, _, _ = service.import_artifacts("ms", [item])
                self.assertFalse(accepted)
                self.assertTrue(rejected)

    def test_stale_pdf_cannot_be_relabelled(self):
        item = self.artifact()
        c = Canvas(item["path"])
        c.drawString(30, 700, "Morgan Stanley Yield Curve Strategy")
        c.drawString(30, 680, "21 September 2026")
        c.save()
        item["published_date"] = "2026-09-22"
        accepted, rejected, _, _ = service.import_artifacts("ms", [item])
        self.assertFalse(accepted)
        self.assertIn("2026-09-21", rejected[0])

    def test_reimport_removes_unsupported_editorial_analysis(self):
        item = self.artifact()
        service.import_artifacts("ms", [item])
        expected = ("Desk analysis", '{"kept":true}', "[1]")
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE reports SET key_points=?,zero_inference_json=?,trading_themes_json=?",
                expected,
            )
        service.import_artifacts("ms", [item])
        with sqlite3.connect(self.db) as conn:
            row = conn.execute(
                "SELECT key_points,zero_inference_json,trading_themes_json FROM reports"
            ).fetchone()
        self.assertEqual(row, ("", "{}", "[]"))

    def test_distinct_same_title_and_date_documents_preserved(self):
        service.import_artifacts(
            "ms",
            [self.artifact(text="Morgan Stanley Yield Curve Strategy first edition")],
        )
        service.import_artifacts(
            "ms",
            [self.artifact(text="Morgan Stanley Yield Curve Strategy revised edition")],
        )
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 2
            )

    def test_scan_never_deletes_existing_research(self):
        service.import_artifacts("ms", [self.artifact()])
        service.execute_single_crawler("ms", "scan")
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1
            )

    def test_cadence_independent_of_editorial_tier(self):
        item = dict(self.artifact(), cadence="weekly", report_tier="flagship")
        result = service.import_artifacts("ms", [item])
        self.assertEqual(result[0][0]["report_cadence"], "weekly")
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT report_cadence,report_tier FROM reports"
                ).fetchone(),
                ("weekly", "flagship"),
            )

    def test_import_extracts_summaries_for_written_reports(self):
        accepted, _, _, _ = service.import_artifacts("ms", [self.artifact()])
        self.assertTrue(accepted)
        self.enrich.assert_called_once_with(
            db_path=self.db, report_ids=[accepted[0]["id"]]
        )

    def test_preserved_duplicate_skips_extraction(self):
        item = self.artifact()
        service.import_artifacts("ms", [item])
        self.enrich.reset_mock()
        service.import_artifacts("ms", [item], preserve_existing=True)
        self.enrich.assert_not_called()

    def test_extraction_failure_keeps_imported_report(self):
        self.enrich.side_effect = sqlite3.OperationalError("database is locked")
        accepted, rejected, added, _ = service.import_artifacts("ms", [self.artifact()])
        self.assertEqual((len(accepted), rejected, added), (1, [], 1))
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0], 1
            )

    def test_article_identity_ignores_tracking(self):
        from backend.crawlers.recurring_reports import article_identity

        self.assertEqual(
            article_identity("https://broker.test/report/123?ch=x"),
            article_identity("https://broker.test/report/123?ch=y"),
        )
        self.assertNotEqual(
            article_identity("https://broker.test/report/123"),
            article_identity("https://broker.test/report/124"),
        )

    def test_pdf_cover_date_precedes_upload_date(self):
        from backend.crawlers.recurring_reports import verified_date

        with patch(
            "backend.crawlers.recurring_reports.pdf_publication_date",
            return_value="2026-09-21",
        ):
            self.assertEqual(
                verified_date(b"pdf", "2026-09-22", "2026-09-23"), "2026-09-21"
            )
        with patch(
            "backend.crawlers.recurring_reports.pdf_publication_date", return_value=""
        ):
            with self.assertRaises(ValueError):
                verified_date(b"pdf")

    def test_date_parser_validates_calendar_dates(self):
        self.assertEqual(worker.normalize_date("2026-02-30"), "")
        self.assertEqual(worker.date_from_text("Published 21-Sep-26"), "2026-09-21")
        self.assertEqual(worker.date_from_text("September 21 2026"), "2026-09-21")

    def test_pdf_date_does_not_use_body_prose(self):
        item = self.artifact(text="Morgan Stanley expects a hike on 21 September 2026.")
        self.assertEqual(
            worker.pdf_publication_date(Path(item["path"]).read_bytes()), ""
        )

    def test_pdf_cover_date_after_disclosures_is_still_recognized(self):
        item = self.artifact()
        path = Path(item["path"])
        canvas = Canvas(str(path), pagesize=(600, 1800))
        text = canvas.beginText(30, 1750)
        for _ in range(65):
            text.textLine("Disclosure and research text")
        text.textLine("October 20, 2026 06:45 PM GMT")
        canvas.drawText(text)
        canvas.save()
        self.assertEqual(worker.pdf_publication_date(path.read_bytes()), "2026-10-20")

    def test_pdf_timestamp_is_a_publication_date(self):
        item = self.artifact()
        c = Canvas(item["path"])
        c.drawString(30, 700, "Morgan Stanley Yield Curve Strategy")
        c.drawString(30, 680, "September 18, 2026 12:12 AM GMT")
        c.save()
        self.assertEqual(
            worker.pdf_publication_date(Path(item["path"]).read_bytes()), "2026-09-18"
        )

    def test_partial_batches_keep_successful_downloads(self):
        partial = dict(
            status="partial", broker_id="ms", items=[{"id": "report"}], logs=[], added=1
        )
        with patch.object(service, "execute_single_crawler", return_value=partial):
            result = service.run_all_crawlers()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["total_added"], len(service.CRAWLER_REGISTRY))
        self.assertEqual(len(result["items"]), len(service.CRAWLER_REGISTRY))

    def test_podcast_pdf_not_mistaken_for_same_named_research(self):
        from backend.crawlers.recurring_reports import is_media_companion

        item = self.artifact(text="Podcast | The Weekly Worldview")
        self.assertTrue(is_media_companion(Path(item["path"]).read_bytes()))
        item = self.artifact(text="Play video with Meike Becker")
        self.assertTrue(is_media_companion(Path(item["path"]).read_bytes()))
        item = self.artifact(text="Global Economic Briefing | The Weekly Worldview")
        self.assertFalse(is_media_companion(Path(item["path"]).read_bytes()))


if __name__ == "__main__":
    unittest.main()
