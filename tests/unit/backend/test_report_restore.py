"""Research restoration contracts, tested only on disposable SQLite snapshots."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import base64
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from reportlab.pdfgen.canvas import Canvas

import backend.api.http_server as app
import backend.storage.sqlite_store as database


class ReportRestoreTests(unittest.TestCase):
    def setUp(self):
        database.init_databases()
        self.temp = tempfile.TemporaryDirectory(prefix="report-restore-")
        self.folder = Path(self.temp.name)
        self.db = self.folder / "rates_workspace.sqlite3"
        with (
            sqlite3.connect(f"file:{database.SHARED_DB}?mode=ro", uri=True) as src,
            sqlite3.connect(self.db) as dst,
        ):
            src.backup(dst)
        self.patches = [
            patch.object(module, "SHARED_DB", self.db) for module in (app, database)
        ]
        self.patches.append(
            patch.object(app, "REPORT_UPLOAD_DIR", self.folder / "pdfs")
        )
        for item in self.patches:
            item.start()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), app.ApiHandler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def call(self, route, payload=None, method=None, headers=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            self.base + route,
            data=data,
            method=method or ("POST" if data else "GET"),
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            return response.status, (
                json.loads(raw)
                if "json" in response.headers.get("Content-Type", "")
                else raw
            )

    def pdf(
        self,
        text="Research fixture: inflation risk and bond yields are discussed in this original text.",
    ):
        buffer = io.BytesIO()
        canvas = Canvas(buffer)
        canvas.drawString(20, 740, text)
        canvas.save()
        return {
            "pdf_filename": "fixture.pdf",
            "pdf_base64": base64.b64encode(buffer.getvalue()).decode(),
        }

    def test_library_preserves_frequency_body_and_saved_commentary(self):
        status, saved = self.call(
            "/api/reports",
            {
                "id": "restore-test",
                "title": "manual commentary",
                "body": "Original manual body",
                "key_points": "Manual points",
                "inference": "Manual view",
                "tags": "US",
                "source_name": "Desk",
                "report_date": "2026-10-10",
                "published_date": "2026-10-09",
            },
        )
        self.assertEqual(status, 201)
        with database.connect(self.db) as conn:
            conn.execute(
                "UPDATE reports SET report_cadence='daily' WHERE id='restore-test'"
            )
        minimal = self.call("/api/reports")[1]["items"]
        self.assertNotIn(
            "body", next(item for item in minimal if item["id"] == saved["id"])
        )
        detailed = self.call("/api/reports?mode=library")[1]["items"]
        item = next(item for item in detailed if item["id"] == saved["id"])
        self.assertEqual(item["body"], "Original manual body")
        self.assertEqual(item["inference"], "Manual view")
        self.assertEqual(item["report_cadence"], "daily")

    def test_today_inventory_updates_even_when_report_is_outside_consensus_cache(self):
        status, initial = self.call("/api/reports/consensus?window=7")
        self.assertEqual(status, 200)
        status, saved = self.call(
            "/api/reports",
            {
                "id": "today-outside-scope",
                "title": "Today manual fixture",
                "source_name": "Test Desk",
                "published_date": "2026-09-01",
                "body": "Manual notes without original PDF",
            },
        )
        self.assertEqual(status, 201)
        status, result = self.call("/api/reports/consensus?window=7")
        self.assertEqual(status, 200)
        item = next(
            item
            for item in result["today_reports"]["items"]
            if item["report_id"] == saved["id"]
        )
        self.assertEqual(item["change_type"], "new")
        self.assertFalse(item["published_today"])
        self.assertFalse(item["included_in_consensus"])
        self.assertFalse(item["used_in_evidence"])
        self.assertEqual(initial["selected_report_ids"], result["selected_report_ids"])

    def test_heatmap_filters_and_invalid_timeframe(self):
        for timeframe in ("1w", "all"):
            status, result = self.call("/api/reports/heatmap?timeframe=" + timeframe)
            self.assertEqual(status, 200)
            self.assertEqual(result["summary"]["timeframe"], timeframe)
            self.assertFalse(result["source_verified"])
        self.assertEqual(self.call("/api/reports/heatmap?timeframe=invalid")[0], 400)
        status, result = self.call("/api/trading-themes?country=US")
        self.assertEqual(status, 200)
        self.assertTrue(all(item["country"] == "US" for item in result["items"]))

    def test_empty_heatmap_get_does_not_generate_or_write_themes(self):
        with database.connect(self.db) as conn:
            conn.execute("DELETE FROM trading_themes")
        with patch(
            "backend.research.theme_analysis.sync_all_existing_reports",
            side_effect=AssertionError("GET must not write"),
        ):
            status, result = self.call("/api/reports/heatmap?timeframe=all")
        self.assertEqual(status, 200)
        self.assertEqual(result["summary"]["total_themes"], 0)
        with database.connect(self.db) as conn:
            conn.execute("DELETE FROM reports")
        self.assertEqual(
            self.call("/api/reports/heatmap")[1]["summary"]["total_reports"], 0
        )

    def test_pdf_extract_upload_download_and_update_preserve_attachment(self):
        pdf = self.pdf()
        status, extracted = self.call("/api/reports/extract", pdf)
        self.assertEqual(status, 200)
        self.assertIn("[Page 1]", extracted["body"])
        self.assertEqual(extracted["inference"], "")
        status, saved = self.call(
            "/api/reports",
            {
                **pdf,
                "id": "pdf-test",
                "title": "PDF original",
                "body": extracted["body"],
                "published_date": "2026-10-09",
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue((app.REPORT_UPLOAD_DIR / saved["pdf_filename"]).is_file())
        status, downloaded = self.call("/api/reports/pdf-test/pdf")
        self.assertEqual(status, 200)
        self.assertEqual(downloaded, base64.b64decode(pdf["pdf_base64"]))
        status, updated = self.call(
            "/api/reports",
            {"id": "pdf-test", "title": "Updated", "published_date": "2026-10-10"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(updated["pdf_filename"], saved["pdf_filename"])
        self.assertEqual(updated["published_date"], "2026-10-10")

    def test_attaching_real_pdf_replaces_web_original_format(self):
        status, saved = self.call(
            "/api/reports",
            {
                "id": "citi-format-test",
                "title": "Synthetic Citi original",
                "body": "Saved web original",
            },
        )
        self.assertEqual(status, 201)
        with database.connect(self.db) as conn:
            conn.execute(
                "UPDATE reports SET original_format='html' WHERE id='citi-format-test'"
            )
        self.assertEqual(self.call("/api/reports/citi-format-test/pdf")[0], 404)
        status, updated = self.call(
            "/api/reports",
            {
                **self.pdf(),
                "id": "citi-format-test",
                "title": "Synthetic Citi original",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(updated["original_format"], "pdf")
        self.assertEqual(self.call("/api/reports/citi-format-test/pdf")[0], 200)

    def test_invalid_pdf_and_idempotent_manual_save(self):
        self.assertEqual(
            self.call("/api/reports/extract", {"pdf_base64": "not-base64"})[0], 422
        )
        self.assertEqual(
            self.call(
                "/api/reports/extract",
                {"pdf_base64": base64.b64encode(b"%PDF-broken").decode()},
            )[0],
            422,
        )
        payload = {"title": "Retry-safe manual commentary", "body": "Manual notes"}
        headers = {"X-Idempotency-Key": "report-test-idempotency"}
        first = self.call("/api/reports", payload, headers=headers)
        second = self.call("/api/reports", payload, headers=headers)
        self.assertEqual(first[1]["id"], second[1]["id"])

    def test_export_markdown_csv_and_delete_use_isolated_database(self):
        self.call(
            "/api/reports",
            {
                "id": "export-test",
                "title": "Export fixture",
                "body": "Commentary fixture",
            },
        )
        for format in ("markdown", "csv"):
            status, content = self.call("/api/reports/export?format=" + format)
            self.assertEqual(status, 200)
            self.assertIn(b"Export fixture", content)
        status, _ = self.call("/api/reports/clear", {"report_ids": ["export-test"]})
        self.assertEqual(status, 200)
        self.assertFalse(
            any(
                item["id"] == "export-test"
                for item in self.call("/api/reports")[1]["items"]
            )
        )


if __name__ == "__main__":
    unittest.main()
