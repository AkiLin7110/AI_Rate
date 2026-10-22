"""Disposable API for UI verification; all writes stay in temporary storage.

Browse http://localhost:7110 to use this IPv6 API. The optional control file selects
HeatMap failure/timeout cases and a simulated crawler result without logging in.
"""

import argparse
import json
import shutil
import socket
import sqlite3
import tempfile
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()


import backend.api.http_server as app
import backend.storage.sqlite_store as database


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--control", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rates-report-ui-") as temporary:
        folder = Path(temporary)
        db = folder / "rates_workspace.sqlite3"
        with (
            sqlite3.connect(f"file:{database.SHARED_DB}?mode=ro", uri=True) as src,
            sqlite3.connect(db) as dst,
        ):
            src.backup(dst)
        uploads = folder / "uploads"
        uploads.mkdir()
        for pdf in app.REPORT_UPLOAD_DIR.glob("*.pdf"):
            shutil.copy2(pdf, uploads / pdf.name)
        app.SHARED_DB = database.SHARED_DB = db
        app.REPORT_UPLOAD_DIR = uploads

        class TestHandler(app.ApiHandler):
            def _origin(self):
                return "http://localhost:7110"

            def control(self):
                return (
                    json.loads(args.control.read_text())
                    if args.control.exists()
                    else {}
                )

            def do_GET(self):
                if self.path.startswith("/api/reports/heatmap"):
                    mode = self.control().get("heatmap", "success")
                    if mode in ("409", "503"):
                        self._send({"error": f"測試 HeatMap {mode}"}, int(mode))
                        return
                    if mode == "timeout":
                        time.sleep(18)
                    if mode == "malformed":
                        self._headers(200)
                        self.wfile.write(b"not-json")
                        return
                super().do_GET()

            def do_POST(self):
                if self.path == "/api/crawler/run":
                    self._body()
                    mode = self.control().get("crawler", "success")
                    if mode == "busy":
                        self._send({"error": "測試：研報更新執行中"}, 409)
                    else:
                        self._send(
                            {
                                "status": mode,
                                "message": "隔離測試結果",
                                "total_added": 0,
                                "total_updated": 0,
                            }
                        )
                    return
                super().do_POST()

        class TestServer(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        with TestServer(("::1", 8765), TestHandler) as httpd:
            print(f"Isolated report API: [::1]:8765; database {db}", flush=True)
            httpd.serve_forever()


if __name__ == "__main__":
    main()
