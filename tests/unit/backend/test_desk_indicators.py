"""Cached releases remain usable without an external service."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import requests

from backend.api.http_server import ApiHandler
from backend.market import desk_indicators as desk
from backend.storage.sqlite_store import SHARED_DB, connect


class Indicators(unittest.TestCase):
    def setUp(self):
        with connect(SHARED_DB) as conn:
            desk._prepare(conn)
            conn.execute("DELETE FROM desk_indicators")
        state = patch.multiple(desk, _running=set(), _errors={})
        state.start()
        self.addCleanup(state.stop)
        self.release = {"asOf": "2025-12-01", "rows": [1]}

    def test_isolation_refuses_remote_requests_and_custom_payloads(self):
        with self.assertRaises(RuntimeError):
            desk._download("positioning")
        with patch.object(desk.threading, "Thread") as thread:
            self.assertFalse(desk.snapshot("positioning", force=True)["refreshing"])
            thread.assert_not_called()
        handler = ApiHandler.__new__(ApiHandler)
        with patch.object(handler, "_send") as send:
            url = "/api/desk/indicators/"
            handler._desk_indicator(url + "other")
            self.assertEqual(send.call_args.args[1], 404)
            handler._desk_indicator(url + "positioning", self.release)
            self.assertEqual(send.call_args.args[1], 422)
            self.assertIsNone(desk.snapshot("positioning")["data"])

    def test_one_download_per_source_cache_lifetimes_and_manual_updates(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with patch.object(desk, "utc_now", return_value=old):
            for name in desk.SOURCES:
                desk._save(name, self.release)
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(desk.threading, "Thread") as thread,
        ):
            for name in (
                "term-premium",
                "positioning",
                "treasury-flows",
                "foreign-flows",
                "euro-flows",
            ):
                self.assertFalse(desk.snapshot(name)["refreshing"])
            thread.assert_not_called()
            first = desk.snapshot("bond-supply")
            self.assertTrue(first["refreshing"])
            self.assertEqual(first["data"], self.release)
            desk.snapshot("bond-supply", force=True)
            thread.return_value.start.assert_called_once()
            self.assertTrue(desk.snapshot("term-premium", force=True)["refreshing"])
            self.assertEqual(thread.call_count, 2)

    def test_country_auctions_refresh_independently_and_keep_prior_report(self):
        us = {**self.release, "rows": ["Treasury"]}
        uk = {**self.release, "rows": ["Gilt"]}
        desk._save("bond-supply", us)
        desk._save("bond-supply-uk", uk)
        with patch.object(desk, "_download", side_effect=ValueError("invalid PDF")):
            desk._refresh("bond-supply-uk")
        result = desk.snapshot("bond-supply-uk")
        self.assertIn("DMO", result["message"])
        self.assertEqual(result["data"], uk)
        self.assertEqual(desk.snapshot("bond-supply")["data"], us)
        for market in ("uk", "ea", "de", "fr", "it", "es"):
            self.assertEqual(
                desk.SOURCES[f"bond-supply-{market}"],
                (f"auctions_{market}", timedelta(hours=1)),
            )
        self.assertIsNone(desk.snapshot("bond-supply-de")["data"])
        self.assertNotIn("bond-supply-xx", desk.SOURCES)

    def test_revisions_preserve_date_and_rollback_on_an_older_or_nonfinite_result(self):
        name = "treasury-flows"
        desk._save(name, self.release)
        revised = {**self.release, "rows": [2]}
        desk._save(name, revised)
        for bad in (
            {"asOf": "2025-09-30"},
            {"asOf": "2999-01-01"},
            {**revised, "x": float("nan")},
        ):
            with self.assertRaises(ValueError):
                desk._save(name, bad)
        self.assertEqual(desk.snapshot(name)["data"], revised)
        self.assertIsNone(desk.snapshot("bond-supply")["data"])

    def test_failure_keeps_prior_release_and_recovery_clears_error(self):
        name = "positioning"
        with patch.object(desk, "utc_now", return_value="2025-12-02T00:00:00Z"):
            desk._save(name, self.release)
        with patch.object(desk, "_download", side_effect=requests.Timeout()):
            desk._refresh(name)
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(desk.threading, "Thread") as thread,
        ):
            result = desk.snapshot(name)
            thread.assert_not_called()
        self.assertTrue(result["message"])
        self.assertEqual(result["data"], self.release)
        with patch.object(desk, "_download", return_value={"asOf": "2025-12-08"}):
            desk._refresh(name)
        current = desk.snapshot(name)
        self.assertEqual(current["data"]["asOf"], "2025-12-08")
        self.assertFalse(current["message"])
