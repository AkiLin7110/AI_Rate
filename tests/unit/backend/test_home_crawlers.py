"""Offline regressions; fixtures are synthetic and contain no account data."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.crawlers import home_reports as home
from backend.crawlers import sync_state as sync
from backend.crawlers.portal_worker import is_relevant_report


class SyncStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / "sync.sqlite3"

    def window(self, scope="home-v2", **kwargs):
        return sync.window_for(
            "barclays",
            scope,
            "2026-10-23T07:00:00+00:00",
            database=self.database,
            **kwargs,
        )

    def save(self, window, complete=True, status="success"):
        sync.save_result(
            "barclays",
            dict(window=window, coverage_complete=complete, status=status),
            "job1",
            self.database,
        )

    def test_first_run_uses_thirty_days_not_legacy_job_files(self):
        window = self.window()
        self.assertEqual(window["start"], "2026-09-23T07:00:00+00:00")
        self.assertIsNone(window["last_success"])

    def test_resume_overlaps_two_days(self):
        self.save(self.window())
        window = sync.window_for(
            "barclays", "home-v2", "2026-10-26T07:00:00+00:00", database=self.database
        )
        self.assertEqual(window["start"], "2026-10-21T07:00:00+00:00")

    def test_partial_timeout_and_filtered_runs_do_not_advance(self):
        window = self.window()
        self.save(window)
        before = sync.read_state("barclays", self.database)["covered_until"]
        for complete, status in [
            (False, "partial"),
            (False, "timeout"),
            (True, "error"),
        ]:
            newer = dict(window, end="2026-10-24T07:00:00+00:00")
            self.save(newer, complete, status)
            self.assertEqual(
                sync.read_state("barclays", self.database)["covered_until"], before
            )
        self.save(
            dict(
                window,
                filtered=True,
                scope_key="filtered",
                end="2026-10-25T07:00:00+00:00",
            )
        )
        state = sync.read_state("barclays", self.database)
        self.assertEqual(
            (state["scope_key"], state["covered_until"]), ("home-v2", before)
        )

    def test_source_view_change_resets_window(self):
        self.save(self.window())
        self.assertIsNone(self.window("other-subscriptions")["last_success"])

    def test_unresolved_login_failure_preserves_cursor_and_resume_state(self):
        window = self.window("selected-subscriptions")
        self.save(window)
        before = sync.read_state("barclays", self.database)
        for _ in range(2):
            self.save(dict(self.window(), scope_resolved=False), False, "needs_login")
        after = sync.read_state("barclays", self.database)
        self.assertEqual(after["scope_key"], before["scope_key"])
        self.assertEqual(after["covered_until"], before["covered_until"])
        resume = json.loads(after["result_json"])["resume_state"]
        self.assertTrue(resume["coverage_complete"])
        self.assertNotIn("resume_state", resume)

    def test_filtered_scan_preserves_unfinished_regular_scan_cache(self):
        result = dict(
            window=self.window(),
            coverage_complete=False,
            status="partial",
            source_records=[{"identity": "article-1"}],
        )
        sync.save_result("barclays", result, database=self.database)
        self.save(dict(self.window(), filtered=True), True)
        saved = json.loads(sync.read_state("barclays", self.database)["result_json"])
        self.assertEqual(
            saved["resume_state"]["source_records"], result["source_records"]
        )

    def test_other_broker_has_independent_cursor(self):
        self.save(self.window())
        self.assertIsNone(
            sync.window_for("ms", "home-v2", database=self.database)["last_success"]
        )

    def test_taipei_date_at_utc_midnight_boundary(self):
        window = sync.window_for(
            "ms", "home", "2026-10-22T23:30:00+00:00", database=self.database
        )
        self.assertEqual(window["end_date"], "2026-10-23")

    def test_late_upload_uses_listing_date_instead_of_pdf_publication(self):
        row = dict(
            title="Revised report",
            listed_at="2026-10-23T03:00:00Z",
            context="01 September 2026",
        )
        self.assertTrue(home.in_window(row, self.window()))

    def test_listing_timestamp_obeys_frozen_upper_bound_and_taipei_date(self):
        self.assertFalse(
            home.in_window(dict(listed_at="2026-10-23T08:00:00Z"), self.window())
        )
        self.assertEqual(
            home.row_date(dict(listed_at="2026-10-22T23:30:00Z")), "2026-10-23"
        )

    def test_error_urls_never_include_tokens_or_passwords(self):
        failure = sync.issue(
            "ms",
            "download",
            "network_error",
            url="https://name:password@example.com/report?token=abc&pubId=123#secret",
            detail="password=hunter2 https://example.com/r?access_token=abcd",
        )
        encoded = json.dumps(failure)
        for secret in ["hunter2", "abcd", "name:password", "token=abc", "#secret"]:
            self.assertNotIn(secret, encoded)
        self.assertIn("pubId=123", encoded)

    def test_barclays_feature_link_id_survives_url_sanitizing(self):
        url = sync.safe_url(
            "https://live.barcap.com/go/publications/link"
            "?contentPubID=FC6a9b21e42707bb2cfadcc6f6&token=abc"
        )
        self.assertIn("contentPubID=FC6a9b21e42707bb2cfadcc6f6", url)
        self.assertNotIn("token", url)

    def test_entire_sensitive_headers_are_redacted(self):
        text = sync.safe_text(
            "Authorization: Bearer actual-secret-token\nCookie: session=secret1; refresh=secret2\nSet-Cookie: auth=secret3; HttpOnly"
        )
        for value in ["actual-secret-token", "secret1", "secret2", "secret3"]:
            self.assertNotIn(value, text)

    def test_http_errors_are_distinct(self):
        for status, code in [
            (401, "auth_required"),
            (403, "access_denied"),
            (429, "rate_limited"),
            (503, "network_error"),
        ]:
            with self.assertRaises(sync.CrawlFailure) as caught:
                home.check_response(SimpleNamespace(status=status))
            self.assertEqual(
                (caught.exception.code, caught.exception.http_status), (code, status)
            )

    def test_transport_browser_certificate_errors_are_distinct(self):
        for exc, expected in [
            (RuntimeError("net::ERR_NAME_NOT_RESOLVED"), "network_error"),
            (RuntimeError("net::ERR_CERT_AUTHORITY_INVALID"), "certificate_error"),
            (RuntimeError("InvalidSessionIdException"), "browser_error"),
            (
                RuntimeError(
                    "BrowserType.launch_persistent_context: Failed to create a "
                    "ProcessSingleton for your profile directory."
                ),
                "browser_error",
            ),
            (TimeoutError(), "timeout"),
        ]:
            self.assertEqual(sync.exception_code(exc), expected)

    def test_exception_detail_keeps_first_message_line(self):
        self.assertEqual(
            sync.exception_detail(
                RuntimeError("Profile in use\nCall log:\n  - <launching>")
            ),
            "RuntimeError: Profile in use",
        )
        self.assertEqual(sync.exception_detail(RuntimeError()), "RuntimeError")


class HomeRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch = patch.object(sync, "SHARED_DB", self.root / "sync.sqlite3")
        self.patch.start()
        self.addCleanup(self.patch.stop)
        args = SimpleNamespace(
            target_date="", keyword="", result=str(self.root / "worker.json")
        )
        self.run = home.HomeRun("barclays", self.root, args)
        self.run.window.update(start_date="2026-09-23", end_date="2026-10-23")

    def test_screenshot_titles_and_anz_weeklies_are_eligible(self):
        for broker, title in [
            ("barclays", "Fund positioning: More off-benchmark"),
            ("barclays", "September CPI: Well, well, well"),
            ("barclays", "AI IG Credit: One theme, increasingly different trades"),
            ("barclays", "Fundamentals in focus and reporting calendar"),
            ("anz", "ANZ Weekly"),
            ("anz", "New Zealand Weekly Focus"),
        ]:
            self.assertTrue(is_relevant_report(broker, title), title)

    def test_cadence_is_not_coverage(self):
        self.run.complete = True
        result = self.run.result()
        self.assertTrue(result["coverage_complete"])
        self.assertEqual(result["status"], "no_results")

    def test_missing_pdf_is_not_no_results_or_complete(self):
        self.run.complete = True
        self.run.problem("pdf_missing", {"title": "New report"})
        result = self.run.result()
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["coverage_complete"])

    def test_access_denied_is_an_explicit_skip(self):
        self.run.complete = True
        self.run.problem("access_denied", {"title": "Restricted"}, skipped=True)
        self.assertTrue(self.run.result()["coverage_complete"])
        self.assertEqual(self.run.counts["skipped"], 1)

    def test_checkpoint_retains_results_on_timeout(self):
        self.run.items = [{"title": "Already downloaded", "path": "original.pdf"}]
        self.run.problem("timeout")
        self.run.checkpoint()
        saved = json.loads((self.root / "worker.checkpoint.json").read_text())
        self.assertEqual(saved["status"], "partial")
        self.assertEqual(len(saved["items"]), 1)
        self.assertFalse(saved["coverage_complete"])

    def test_pagination_waits_until_old_rows_are_replaced(self):
        old = dict(
            rows=[dict(href="https://example.com/1", title="Old")],
            login=False,
            empty=False,
        )
        new = dict(
            rows=[dict(href="https://example.com/2", title="New")],
            login=False,
            empty=False,
        )
        page = SimpleNamespace(wait_for_timeout=Mock())
        with patch.object(home, "bounded_json", side_effect=[old] * 8 + [new] * 5):
            result = home.wait_home_snapshot(
                page, "hsbc", previous_rows=(("https://example.com/1", "Old"),)
            )
        self.assertEqual(result["rows"], new["rows"])
        self.assertGreaterEqual(page.wait_for_timeout.call_count, 8)

    def test_distinct_ids_same_title_and_date_are_both_downloaded(self):
        rows = [
            dict(
                title="New report",
                href=f"https://live.barcap.com/BU/research/content/publication-viewer?pubId={i}",
                context="23 October 2026",
            )
            for i in [1, 2, 1]
        ]
        fetched = []
        with patch.object(
            self.run,
            "accept",
            side_effect=lambda row, content: fetched.append(row["href"]),
        ):
            home.process_rows(self.run, {"rows": rows}, lambda row: b"original-pdf")
        self.assertEqual(len(fetched), 2)

    def test_unversioned_cached_article_is_rechecked_for_revisions(self):
        row = dict(
            title="New report",
            href="https://live.barcap.com/BU/research/content/publication-viewer?pubId=1",
            context="23 October 2026",
        )
        self.run.remember(row, {"path": "previous.pdf"})
        with patch.object(self.run, "accept") as accept:
            home.process_rows(self.run, {"rows": [row]}, lambda r: b"revised-pdf")
        accept.assert_called_once_with(row, b"revised-pdf")

    def test_partial_scan_resumes_one_frozen_window_with_hash_verified_files(self):
        import hashlib

        row = dict(
            title="New report",
            href="https://live.barcap.com/BU/research/content/publication-viewer?pubId=1",
        )
        path = (
            self.root / "downloads" / (hashlib.sha256(b"original").hexdigest() + ".pdf")
        )
        path.parent.mkdir()
        path.write_bytes(b"original")
        self.run.window["scope_resolved"] = True
        self.run.remember(row, dict(path=str(path), published_date="2026-10-23"))
        sync.save_result("barclays", self.run.result())
        resumed = home.HomeRun("barclays", self.root, self.run.args)
        resumed.restore_progress()
        self.assertTrue(resumed.window["continuation"])
        self.assertEqual(resumed.window["end"], self.run.window["end"])
        fetch = Mock()
        home.process_rows(resumed, {"rows": [row]}, fetch)
        fetch.assert_not_called()
        self.assertEqual(resumed.counts["duplicates"], 1)
        path.write_bytes(b"corrupt")
        repaired = home.HomeRun("barclays", self.root, self.run.args)
        repaired.restore_progress()
        self.assertFalse(repaired.source_records)

    def test_completed_or_expired_scan_does_not_reuse_unversioned_cache(self):
        self.run.remember(
            dict(title="New", href="https://example.com/1"), {"path": "untrusted.pdf"}
        )
        for complete, end in [
            (True, self.run.started),
            (False, "2026-09-01T00:00:00+00:00"),
        ]:
            result = self.run.result()
            result.update(coverage_complete=complete)
            result["window"] = dict(result["window"], scope_resolved=True, end=end)
            sync.save_result("barclays", result)
            resumed = home.HomeRun("barclays", self.root, self.run.args)
            resumed.restore_progress()
            self.assertFalse(resumed.window.get("continuation"))
            self.assertFalse(resumed.source_records)

    def test_jpm_card_subtitle_does_not_block_article_readiness(self):
        driver = Mock(current_window_handle="listing")
        path = self.root / "native.pdf"
        path.write_bytes(b"original-pdf")
        module = SimpleNamespace(
            build_driver=Mock(return_value=driver),
            open_article=Mock(),
            current_article_info=Mock(return_value={"doc_id": "GPS-123-0"}),
            try_direct_pdf_download=Mock(return_value=path),
        )
        row = dict(
            title="US Treasury Market Daily : This is fine.",
            href="https://jpmorganmarkets.com/research/content/GPS-123-0",
        )
        snapshot = dict(
            rows=[row],
            selected=[],
            login=False,
            empty=False,
            end=True,
            next=False,
            ordered=False,
            total=1,
            view_all=[],
            frame_path=[],
        )
        run = home.HomeRun("jpm", self.root, self.run.args)
        with (
            patch("backend.crawlers.portal_worker.load_module", return_value=module),
            patch.object(home, "wait_jpm_snapshots", return_value=[snapshot]),
            patch.object(run, "accept") as accept,
        ):
            home.run_jpm_home(run)
        module.open_article.assert_called_once_with(driver, row["href"], "")
        accept.assert_called_once_with(row, b"original-pdf")

    def test_redownload_repairs_corrupt_hash_named_file(self):
        import hashlib

        from backend.crawlers import crawler_jobs

        row = dict(
            title="New report", href="https://example.com/1", context="23 October 2026"
        )
        content = b"original-pdf"
        dest = self.root / "downloads" / (hashlib.sha256(content).hexdigest() + ".pdf")
        dest.parent.mkdir()
        dest.write_bytes(b"corrupt")
        with (
            patch(
                "backend.crawlers.recurring_reports.is_media_companion",
                return_value=False,
            ),
            patch(
                "backend.crawlers.recurring_reports.verified_date",
                return_value="2026-10-23",
            ),
            patch.object(crawler_jobs, "validate_artifact"),
        ):
            self.run.accept(row, content)
        self.assertEqual(dest.read_bytes(), content)

    def test_skipped_media_does_not_block_unrelated_research(self):
        rows = [
            dict(
                title="Video: new view",
                href="https://example.com/1",
                context="23 October 2026",
            ),
            dict(
                title="Equity company update",
                href="https://example.com/2",
                context="23 October 2026",
            ),
        ]
        fetched = []
        with patch.object(
            self.run,
            "accept",
            side_effect=lambda row, content: fetched.append(row["title"]),
        ):
            home.process_rows(self.run, {"rows": rows}, lambda row: b"original-pdf")
        self.assertEqual(fetched, ["Equity company update"])
        self.assertEqual(self.run.issues[0]["code"], "media")

    def test_outside_window_has_an_explicit_document_disposition(self):
        row = dict(
            title="Old report",
            href="https://example.com/1",
            context="01 September 2026",
        )
        fetch = Mock()
        home.process_rows(self.run, {"rows": [row]}, fetch)
        fetch.assert_not_called()
        self.assertEqual(self.run.counts["skipped"], 1)
        self.assertEqual(self.run.result()["documents"][0]["reason"], "outside_window")

    def test_explicit_no_pdf_is_skipped_but_missing_link_is_pending_failure(self):
        for code, skipped in [("no_pdf", True), ("pdf_missing", False)]:
            row = dict(title="Report " + code, href="https://example.com/" + code)
            with patch.object(
                home, "fetch_playwright_pdf", side_effect=sync.CrawlFailure(code)
            ) as fetch:
                home.process_rows(self.run, {"rows": [row]}, fetch)
            self.assertEqual(self.run.issues[-1]["skipped"], skipped)
        documents = self.run.result()["documents"]
        self.assertEqual([d["disposition"] for d in documents], ["skipped", "failed"])

    def test_failed_article_does_not_discard_other_articles(self):
        rows = [
            dict(title="Failed", href="https://example.com/1"),
            dict(title="Good", href="https://example.com/2"),
        ]

        def fetch(row):
            if row["title"] == "Failed":
                raise sync.CrawlFailure("pdf_missing")
            return b"original-pdf"

        with patch.object(
            self.run,
            "accept",
            side_effect=lambda row, content: self.run.items.append(row),
        ):
            home.process_rows(self.run, {"rows": rows}, fetch)
        self.assertEqual(self.run.items[0]["title"], "Good")
        self.assertEqual(self.run.result()["status"], "partial")

    def test_barclays_pdf_is_looked_up_by_pub_id_beyond_newest_page(self):
        # An older report is absent from the unfiltered newest page; only a
        # pubId lookup reaches it.
        publications = [
            dict(
                basicInfo=dict(pubId="other", pubDate="2026-10-23"),
                documents=[dict(docId="9", mediaType="application/pdf")],
            ),
            dict(
                basicInfo=dict(pubId="6abf", pubDate="2026-10-02"),
                documents=[
                    dict(docId="1", mediaType="text/html"),
                    dict(docId="2", mediaType="application/pdf"),
                ],
            ),
        ]
        response = Mock(status=200)
        response.json.return_value = {"data": {"publications": publications}}
        context, page = Mock(), Mock()
        context.request.get.return_value = response
        row = dict(
            title="Global Rates Weekly",
            href="https://live.barcap.com/BU/research/content/publication-viewer?pubId=6abf",
        )
        with patch.object(home, "request_pdf", return_value=b"%PDF-1.7") as fetch:
            content = home.fetch_playwright_pdf(self.run, context, page, row)
        self.assertEqual(content, b"%PDF-1.7")
        self.assertIn("&pubId=6abf", context.request.get.call_args.args[0])
        self.assertNotIn("pageSize", context.request.get.call_args.args[0])
        fetch.assert_called_once_with(
            context, "https://live.barcap.com/PRC/servlets/dv.search?docID=2"
        )
        page.goto.assert_not_called()

    def test_barclays_feature_link_pdf_is_looked_up_by_content_pub_id(self):
        # Homepage feature cards link to /go/publications/link and carry the
        # publication as contentPubID=FC<pubId>, not as pubId.
        pub_id = "6a9b21e42707bb2cfadcc6f6"
        response = Mock(status=200)
        response.json.return_value = {
            "data": {
                "publications": [
                    dict(
                        basicInfo=dict(pubId=pub_id, pubDate="2026-10-20"),
                        documents=[dict(docId="7", mediaType="application/pdf")],
                    )
                ]
            }
        }
        context, page = Mock(), Mock()
        context.request.get.return_value = response
        row = dict(
            title="The Global Energy Race",
            href="https://live.barcap.com/go/publications/link?contentPubID=FC"
            + pub_id,
        )
        with patch.object(home, "request_pdf", return_value=b"%PDF-1.7"):
            content = home.fetch_playwright_pdf(self.run, context, page, row)
        self.assertEqual(content, b"%PDF-1.7")
        self.assertIn("&pubId=" + pub_id, context.request.get.call_args.args[0])
        page.goto.assert_not_called()

    def test_barclays_feature_and_viewer_links_share_identity(self):
        pub_id = "6a9b21e42707bb2cfadcc6f6"
        viewer = "https://live.barcap.com/BU/research/content/publication-viewer?pubId="
        feature = "https://live.barcap.com/go/publications/link?contentPubID=FC"
        self.assertEqual(home.source_identity("barclays", feature + pub_id), pub_id)
        self.assertEqual(home.source_identity("barclays", viewer + pub_id), pub_id)
        # An unrecognised contentPubID is never guessed into a pubId.
        self.assertEqual(
            home.source_identity("barclays", feature[:-2] + "XYZ"),
            "/go/publications/link",
        )


class HomeDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        from backend.runtime import browser_launch_options

        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(
                **browser_launch_options(), headless=True
            )
        except Exception:
            cls.pw.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def test_six_home_shapes_collect_non_recurring_research(self):
        links = {
            "barclays": "/BU/research/content/publication-viewer?pubId=123",
            "jpm": "/jpmm/research.article_page?doc=GPS-123-0",
            "ms": "/eqr/article/webapp/123",
            "nomura": "/research/japi/publication/123",
            "anz": "/file/123",
            "hsbc": "/R/10/123",
        }
        for broker, href in links.items():
            page = self.browser.new_page()
            self.addCleanup(page.close)
            page.set_content(
                f'<base href="{home.HOME_URLS[broker]}"><main><h1>LATEST RESEARCH</h1><article><a href="{href}">Company update: a new view</a><time datetime="2026-10-23">23 October 2026</time></article><p>No more results</p></main>'
            )
            snapshot = page.evaluate(home.SNAPSHOT_SCRIPT, broker)
            self.assertEqual(len(snapshot["rows"]), 1, broker)
            self.assertTrue(snapshot["end"])

    def test_barclays_card_title_is_headline_without_summary_or_tab_hint(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        href = "/BU/research/content/publication-viewer?pubId=123"
        page.set_content(
            f'<base href="{home.HOME_URLS["barclays"]}"><main><article>'
            f'<a href="{href}"><span>(opens in a new tab)</span></a>'
            f'<a href="{href}"><h3>Fund positioning: More off-benchmark</h3>'
            "<p>De-risk. With market liquidity becoming challenging.</p>"
            "<span>(opens in a new tab)</span></a></article></main>"
        )
        snapshot = page.evaluate(home.SNAPSHOT_SCRIPT, "barclays")
        self.assertEqual(
            [r["title"] for r in snapshot["rows"]],
            ["Fund positioning: More off-benchmark"],
        )

    def test_pagination_and_carousel_are_distinguished(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_content(
            '<base href="https://www.research.hsbc.com/"><a href="#">Next &gt;</a><nav class="pagination"><a href="?page=2">Next</a></nav>'
        )
        self.assertTrue(page.evaluate(home.SNAPSHOT_SCRIPT, "hsbc")["next"])
        self.assertEqual(
            page.locator('[data-rates-next="true"]').get_attribute("href"), "?page=2"
        )

    def test_numbered_next_page_and_load_more(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        for controls in [
            '<nav class="pagination"><button aria-current="page">1</button><button>2</button></nav>',
            "<button>Load more</button>",
        ]:
            page.set_content(controls)
            self.assertTrue(page.evaluate(home.SNAPSHOT_SCRIPT, "nomura")["next"])

    def test_shell_is_not_empty_results(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_content('<main><h1>Research</h1><div id="app">Loading</div></main>')
        snapshot = page.evaluate(home.SNAPSHOT_SCRIPT, "nomura")
        self.assertFalse(snapshot["empty"])
        self.assertFalse(snapshot["rows"])

    def test_login_form_is_authentication_failure(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_content('<main><h1>Sign in</h1><input type="password"></main>')
        self.assertTrue(page.evaluate(home.SNAPSHOT_SCRIPT, "barclays")["login"])

    def test_latest_heading_does_not_prove_newest_sort(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_content(
            "<h1>LATEST RESEARCH</h1><select><option selected>Order by date (oldest)</option><option>Order by date (newest)</option></select>"
        )
        self.assertFalse(page.evaluate(home.SNAPSHOT_SCRIPT, "nomura")["ordered"])
        page.locator("select").select_option(label="Order by date (newest)")
        self.assertTrue(page.evaluate(home.SNAPSHOT_SCRIPT, "nomura")["ordered"])

    def test_full_feed_pages_validate_and_checkpoint_original_pdfs(self):
        from reportlab.pdfgen.canvas import Canvas

        from backend.crawlers import crawler_jobs

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            downloads = root / "crawlers/barclays/downloads"
            downloads.mkdir(parents=True)
            args = SimpleNamespace(
                target_date="", keyword="", result=str(root / "worker.json")
            )
            context = self.browser.new_context()
            self.addCleanup(context.close)
            titles = [
                "Fund positioning: More off-benchmark",
                "September CPI: Well, well, well",
            ]
            pdfs = {}
            for i, title in enumerate(titles):
                output = io.BytesIO()
                canvas = Canvas(output)
                canvas.drawString(30, 700, "Barclays " + title)
                canvas.drawString(30, 680, "23 October 2026")
                canvas.save()
                pdfs[f"https://live.barcap.com/original-{i}.pdf"] = output.getvalue()

            def route(request):
                url = request.request.url
                if "publication-viewer" in url:
                    index = 1 if "pubId=1" in url else 0
                    html = f'<a href="https://live.barcap.com/original-{index}.pdf">PDF</a>'
                else:
                    index = 1 if "page=2" in url else 0
                    html = f'<h1>Research</h1><article><a href="/BU/research/content/publication-viewer?pubId={index}">{titles[index]}</a><time>23 October 2026</time></article>'
                    html += (
                        "<p>No more results</p>"
                        if index
                        else '<nav class="pagination"><a href="?page=2">Next</a></nav>'
                    )
                request.fulfill(status=200, content_type="text/html", body=html)

            context.route("**/*", route)

            @contextmanager
            def fake_context(*args):
                yield context

            with (
                patch.object(sync, "SHARED_DB", root / "sync.sqlite3"),
                patch.object(crawler_jobs, "DATA_DIR", root),
                # Keep the feed fixtures inside the initial 30-day crawl window.
                patch.object(home, "datetime", wraps=home.datetime) as clock,
                patch("backend.crawlers.portal_worker.persistent", fake_context),
                patch("playwright.sync_api.sync_playwright", lambda: fake_context()),
                patch("playwright.sync_api.Page.wait_for_timeout"),
                patch.object(
                    home, "request_pdf", side_effect=lambda ctx, url: pdfs[url]
                ),
                # Article-page PDF links remain the fallback when the API has none.
                patch.object(home, "barclays_pdf_links", return_value=[]),
            ):
                clock.now.return_value = home.datetime.fromisoformat(
                    "2026-10-23T07:00:00+00:00"
                )
                run = home.HomeRun("barclays", downloads.parent, args)
                home.run_playwright(run)
                result = run.result()
            self.assertTrue(result["coverage_complete"], result["issues"])
            self.assertEqual(len(result["items"]), 2)
            self.assertTrue(
                all(
                    Path(i["path"]).read_bytes().startswith(b"%PDF-")
                    for i in result["items"]
                )
            )
            self.assertEqual(
                len(json.loads((root / "worker.checkpoint.json").read_text())["items"]),
                2,
            )
