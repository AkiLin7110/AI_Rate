"""Contract checks for the observed Markets360 feed and private download links."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.crawlers.bnp_reports import (
    document_row,
    fetch_original,
    query_for,
    scan_feed,
)
from backend.crawlers.bnp_sources import HOME_URL
from backend.crawlers.sync_state import CrawlFailure


def record(identity=1):
    return dict(
        id=str(identity),
        title="Synthetic rates publication",
        publishDate="Fri, 20 Nov 2026 14:41:00 GMT",
        publicationClass="RESEARCH",
        tags=dict(assetClasses=["Rates"], publicationTypes=["Periodical"]),
        documentName="presentation.pptx",
        documentLink="https://markets360.bnpparibas.com/evo/slink/eyJprivate.token.signature",
        primaryAuthor={"private": "discard"},
        trackingToken="never-save",
    )


def response(records, total):
    return SimpleNamespace(
        status=200, json=lambda: dict(totalHit=total, researchDocuments=records)
    )


class BNPReportsTests(unittest.TestCase):
    def test_crawl_and_login_use_authenticated_feed_without_portal_rendering(self):
        from contextlib import nullcontext

        from backend.crawlers.bnp_reports import login_bnp, run_bnp

        ctx = SimpleNamespace(request=Mock())
        ctx.request.put.return_value = response([], 0)
        run = self.make_run()
        run.root = "synthetic-profile"
        run.restore_progress = Mock()
        with (
            patch(
                "playwright.sync_api.sync_playwright", return_value=nullcontext(Mock())
            ),
            patch(
                "backend.crawlers.portal_worker.persistent",
                side_effect=lambda *a, **k: nullcontext(ctx),
            ),
            patch("backend.crawlers.bnp_reports.edge_launch_options", return_value={}),
        ):
            run_bnp(run)
            self.assertTrue(run.complete)
            self.assertEqual(login_bnp(run.root)["status"], "success")
        self.assertEqual(ctx.request.put.call_count, 2)

    def test_feed_login_redirect_is_needs_login_not_malformed_data(self):
        ctx = SimpleNamespace(request=Mock())
        ctx.request.put.return_value = SimpleNamespace(
            status=200, url="https://ssologin.bnpparibas.com/"
        )
        with self.assertRaises(CrawlFailure) as exc:
            scan_feed(self.make_run(), ctx)
        self.assertEqual(exc.exception.code, "auth_required")

    def test_metadata_whitelist_keeps_official_membership_without_personal_slink(self):
        row, link = document_row(record())
        self.assertEqual(row["article_id"], "bnp:1")
        self.assertEqual(row["href"], HOME_URL)
        self.assertEqual(row["listed_at"], "2026-11-20T14:41:00+00:00")
        self.assertEqual(row["publication_date"], "2026-11-20")
        self.assertEqual(row["source_publication_types"][0]["label"], "Periodical")
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("never-save", json.dumps(row))
        self.assertIn("eyJprivate", link)
        blog, _ = document_row(record() | {"publicationClass": "COMMENTARY"})
        self.assertEqual(blog["report_type"], "Commentary")
        for change in [
            dict(id="wrong"),
            dict(publishDate="bad"),
            dict(tags={}),
            dict(documentLink="https://foreign.example/evo/slink/abc"),
            dict(
                documentLink="https://user:pass@markets360.bnpparibas.com/evo/slink/abc"
            ),
        ]:
            with self.subTest(change=change), self.assertRaises(CrawlFailure):
                document_row(record() | change)

    def test_undated_pdf_uses_official_publisher_day_across_taipei_midnight(self):
        from backend.crawlers.home_reports import (
            HomeRun,
            process_rows,
            row_date,
            row_signature,
        )
        from tests.unit.backend.test_crawler_integration import CrawlerIntegrationTests

        fixture = CrawlerIntegrationTests()
        fixture.setUp()
        try:
            artifact = fixture.artifact(
                "bnp", text="BNP Paribas Synthetic rates publication"
            )
            row, _ = document_row(
                record() | {"publishDate": "Fri, 20 Nov 2026 17:06:14 GMT"}
            )
            self.assertEqual(row_date(row), "2026-11-21")
            self.assertEqual(row["publication_date"], "2026-11-20")
            args = SimpleNamespace(
                target_date="2026-11-20",
                keyword="",
                result=str(fixture.root / "result.json"),
            )
            run = HomeRun("bnp", fixture.root / "crawlers/bnp", args)
            run.window["end_date"] = "2026-11-21"
            from pathlib import Path

            run.window.update(end="2026-11-21T00:00:00+00:00", continuation=True)
            old_row = dict(row)
            old_row.pop("publication_date")
            run.source_records[row["article_id"]] = dict(
                signature=row_signature(old_row),
                version="",
                item=dict(path=artifact["path"], published_date="2026-11-21"),
            )
            fetch = Mock(return_value=Path(artifact["path"]).read_bytes())
            process_rows(run, {"rows": [row]}, fetch)
            fetch.assert_called_once_with(row)
            self.assertEqual(len(run.items), 1)
            self.assertEqual(run.items[0]["published_date"], "2026-11-20")
        finally:
            fixture.tearDown()

    def test_frozen_date_query_and_publication_date_timezone(self):
        run = SimpleNamespace(
            window=dict(
                start="2026-10-21T01:00:00+00:00", end="2026-11-21T01:00:00+00:00"
            ),
            args=SimpleNamespace(target_date=""),
        )
        self.assertEqual(query_for(run, 45)["startIdx"], 45)
        self.assertEqual(query_for(run, 0)["startDate"], run.window["start"])
        run.args.target_date = "2026-11-20"
        q = query_for(run, 0)
        self.assertEqual(q["startDate"], "2026-11-19T00:00:00+08:00")
        self.assertEqual(q["endDate"], run.window["end"])
        self.assertFalse(q["assetClasses"])
        self.assertFalse(q["publicationTypes"])

    def make_run(self):
        return SimpleNamespace(
            window=dict(
                start="2026-10-21T00:00:00+00:00", end="2026-11-21T00:00:00+00:00"
            ),
            args=SimpleNamespace(target_date=""),
            checkpoint=Mock(),
            complete=False,
            issues=[],
        )

    def test_raw_pagination_avoids_native_overlap_and_confirms_terminal_empty_page(
        self,
    ):
        context = SimpleNamespace(request=Mock())
        context.request.put.side_effect = [
            response([record(i) for i in range(45)], 93),
            response([record(i) for i in range(48, 93)], 93),
            response([], 93),
        ]
        run = self.make_run()
        with patch("backend.crawlers.bnp_reports.process_rows") as process:
            scan_feed(run, context)
        self.assertTrue(run.complete)
        self.assertEqual(run.window["source_coverage"]["research"]["not_returned"], 3)
        self.assertEqual(run.issues[0]["code"], "source_omitted")
        self.assertTrue(run.issues[0]["skipped"])
        self.assertFalse(run.window["cursor_safe"])
        self.assertTrue(run.window["scope_resolved"])
        self.assertEqual(
            context.request.put.call_args_list[1].kwargs["data"]["startIdx"], 48
        )
        self.assertEqual(
            sum(len(c.args[1]["rows"]) for c in process.call_args_list), 90
        )
        self.assertNotIn("eyJprivate", json.dumps(run.window))

    def test_empty_or_repeated_page_cannot_claim_complete(self):
        for pages in [
            [response([record()], 96), response([], 96)],
            [response([record()], 2), response([record()], 2)],
            [
                response([record(1), record(2)], 96),
                response([record(2), record(3)], 96),
            ],
            [response([record(1)], 96), response([], 48)],
        ]:
            run = self.make_run()
            context = SimpleNamespace(request=Mock())
            context.request.put.side_effect = pages
            with (
                patch("backend.crawlers.bnp_reports.process_rows"),
                self.assertRaises(CrawlFailure) as exc,
            ):
                scan_feed(run, context)
            self.assertEqual(exc.exception.code, "coverage_incomplete")
            self.assertFalse(run.complete)
        run = self.make_run()
        context = SimpleNamespace(request=Mock())
        context.request.put.return_value = response([], 0)
        scan_feed(run, context)
        self.assertTrue(run.complete)

    def test_original_sniff_ignores_filename_and_rejects_login_html(self):
        ctx = SimpleNamespace(request=Mock())
        ctx.request.get.return_value = SimpleNamespace(
            status=200, url=HOME_URL, body=lambda: b"%PDF-original"
        )
        self.assertEqual(fetch_original(ctx, "private-link"), b"%PDF-original")
        for url, body, code in [
            ("https://ssologin.bnpparibas.com/", b"login", "auth_required"),
            (HOME_URL, b'<input type="password">', "auth_required"),
            (HOME_URL, b"<h1>Not a PDF</h1>", "pdf_missing"),
        ]:
            ctx.request.get.return_value = SimpleNamespace(
                status=200, url=url, body=lambda: body
            )
            with self.assertRaises(CrawlFailure) as exc:
                fetch_original(ctx, "private-link")
            self.assertEqual(exc.exception.code, code)

    def test_transient_original_timeout_retries_once(self):
        ctx = SimpleNamespace(request=Mock())
        original = SimpleNamespace(
            status=200, url=HOME_URL, body=lambda: b"%PDF-original"
        )
        ctx.request.get.side_effect = [TimeoutError("slow original"), original]
        self.assertEqual(fetch_original(ctx, "private-link"), b"%PDF-original")
        self.assertEqual(ctx.request.get.call_count, 2)
        ctx.request.get.reset_mock()
        ctx.request.get.side_effect = [
            TimeoutError("slow original"),
            TimeoutError("slow original"),
        ]
        with self.assertRaises(TimeoutError):
            fetch_original(ctx, "private-link")
        self.assertEqual(ctx.request.get.call_count, 2)

    def test_socket_read_timeout_is_classified_and_retried(self):
        from backend.crawlers.sync_state import exception_code

        error = RuntimeError("APIRequestContext.get: read ETIMEDOUT")
        self.assertEqual(exception_code(error), "timeout")
        ctx = SimpleNamespace(request=Mock())
        ctx.request.get.side_effect = [
            error,
            SimpleNamespace(status=200, url=HOME_URL, body=lambda: b"%PDF-original"),
        ]
        self.assertEqual(fetch_original(ctx, "private-link"), b"%PDF-original")
        self.assertEqual(ctx.request.get.call_count, 2)

    def test_temporary_publisher_unavailability_retries_without_accepting_error_page(
        self,
    ):
        ctx = SimpleNamespace(request=Mock())
        ctx.request.get.side_effect = [
            SimpleNamespace(status=503),
            SimpleNamespace(status=200, url=HOME_URL, body=lambda: b"%PDF-original"),
        ]
        self.assertEqual(fetch_original(ctx, "private-link"), b"%PDF-original")
        self.assertEqual(ctx.request.get.call_count, 2)

    def test_resume_signature_changes_when_official_membership_changes(self):
        from backend.crawlers.home_reports import row_signature

        row, _ = document_row(record())
        changed, _ = document_row(
            record()
            | {"tags": dict(assetClasses=["FX"], publicationTypes=["Data Watch"])}
        )
        self.assertNotEqual(row_signature(row), row_signature(changed))

    def test_source_omissions_keep_cursor_without_restoring_a_completed_scan(self):
        import tempfile
        from pathlib import Path

        from backend.crawlers.sync_state import read_state, save_result

        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "sync.sqlite3"
            result = dict(
                status="success",
                coverage_complete=True,
                source_records=[],
                window=dict(
                    scope_key="bnp-test",
                    scope_resolved=True,
                    filtered=False,
                    cursor_safe=False,
                    end="2026-11-21T00:00:00+00:00",
                ),
            )
            save_result("bnp", result, database=db)
            state = read_state("bnp", db)
            self.assertIsNone(state["covered_until"])
            self.assertNotIn("resume_state", json.loads(state["result_json"]))
            result["window"]["cursor_safe"] = True
            save_result("bnp", result, database=db)
            self.assertEqual(
                read_state("bnp", db)["covered_until"], result["window"]["end"]
            )

    def test_malformed_totals_and_forbidden_response_fail(self):
        for total in [True, -1, "93"]:
            ctx = SimpleNamespace(request=Mock())
            ctx.request.put.return_value = response([], total)
            with self.assertRaises(CrawlFailure):
                scan_feed(self.make_run(), ctx)
        ctx = SimpleNamespace(request=Mock())
        ctx.request.put.return_value = SimpleNamespace(status=403)
        with self.assertRaises(CrawlFailure) as exc:
            scan_feed(self.make_run(), ctx)
        self.assertEqual(exc.exception.code, "access_denied")
