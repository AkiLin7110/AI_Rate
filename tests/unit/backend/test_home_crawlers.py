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
            (TimeoutError(), "timeout"),
        ]:
            self.assertEqual(sync.exception_code(exc), expected)
