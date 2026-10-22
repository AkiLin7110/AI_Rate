"""Contracts for the UI's data feeds and the dashboard build served by the API."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import re
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from backend.api import http_server
from backend.settings import DATABASE_DIR, SOURCE_ROOT
from backend.storage import sqlite_store


class FeatureContractsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connection = patch.object(
            http_server,
            "connection_status",
            return_value={"connected": False, "message": "Test fixture"},
        )
        cls.connection.start()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.ApiHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.connection.stop()

    def get(self, path):
        try:
            response = urlopen(self.base + path, timeout=60)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def test_tests_use_copies_of_all_working_databases(self):
        self.assertNotEqual(DATABASE_DIR, SOURCE_ROOT / "data")
        self.assertTrue(sqlite_store.SHARED_DB.is_relative_to(DATABASE_DIR))
        self.assertEqual(len(list(sqlite_store.COUNTRY_DIR.glob("*.sqlite3"))), 7)

    def test_workspace_feed_keeps_all_country_and_feature_sections(self):
        status, _, raw = self.get("/api/trader-workspace")
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertTrue(
            {
                "series",
                "quality",
                "updates",
                "categories",
                "international_events",
                "central_bank_analysis",
                "central_bank_forecasts",
                "country_ledger",
            }
            <= data.keys()
        )
        self.assertEqual(
            {row["country"] for row in data["series"]},
            {"US", "UK", "EA", "DE", "FR", "IT", "ES"},
        )

    def test_reports_positions_trades_reviews_and_status_feeds(self):
        for route in [
            "/api/health",
            "/api/reports?mode=library",
            "/api/reports/consensus",
            "/api/reports/heatmap",
            "/api/trading-themes",
            "/api/positions",
            "/api/trade-sheets",
            "/api/daily-reviews",
            "/api/refresh-jobs",
            "/api/crawler/status",
        ]:
            with self.subTest(route=route):
                status, headers, body = self.get(route)
                self.assertEqual(status, 200)
                self.assertIn("application/json", headers.get("Content-Type", ""))
                self.assertIsInstance(json.loads(body), dict)

    def test_api_serves_built_dashboard_assets(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', body.decode())
        self.assertTrue(any(path.endswith(".js") for path in assets))
        self.assertTrue(any(path.endswith(".css") for path in assets))
        for route in assets:
            with self.subTest(route=route):
                status, headers, raw = self.get(route)
                self.assertEqual(status, 200)
                expected = "text/css" if route.endswith(".css") else "javascript"
                self.assertIn(expected, headers.get("Content-Type", ""))
                self.assertTrue(raw)

    def test_unknown_route_returns_404(self):
        status, _, raw = self.get("/api/not-a-feature")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(raw)["error"], "not found")

    def test_shared_public_assets_are_served_from_build_root(self):
        for path in (
            "/favicon.svg",
            "/fonts/geist-sans-latin.woff2",
        ):
            with self.subTest(path=path):
                status, _, body = self.get(path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
