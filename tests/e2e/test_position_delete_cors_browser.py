"""Real browser preflight across ports; no API request interception or route.fetch."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.storage.sqlite_store import (
    SHARED_DB,
    connect,
    get_position,
    init_databases,
    insert_position,
    new_id,
)


class Frontend(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            b"<!doctype html><title>Cross origin deletion regression</title>"
        )

    def log_message(self, *args):
        pass


class Backend(ApiHandler):
    preflights = []

    def do_OPTIONS(self):
        self.preflights.append(
            (
                self.headers.get("Origin"),
                self.headers.get("Access-Control-Request-Method"),
            )
        )
        super().do_OPTIONS()


def main():
    init_databases()
    frontend = ThreadingHTTPServer(("127.0.0.1", 0), Frontend)
    backend = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
    for server in (frontend, backend):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**browser_launch_options(), headless=True)
            try:
                for host in ("localhost", "127.0.0.1"):
                    with connect(SHARED_DB) as conn:
                        position = insert_position(
                            conn,
                            dict(
                                external_position_id=new_id("cors-test"),
                                book="Test",
                                country="US",
                                currency="USD",
                                ticker="Test rate",
                                asset_class="bond",
                                trade_date="2026-01-02",
                                entry_price=4.1,
                            ),
                        )
                    page = browser.new_page()
                    origin = f"http://{host}:{frontend.server_port}"
                    base = f"http://{host}:{backend.server_port}/api"
                    page.goto(origin, wait_until="domcontentloaded")

                    def mutate(method, path):
                        return page.evaluate(
                            """async ({base,method,path})=>{
                          try {
                            const response=await fetch(base+path,{method,headers:{'Content-Type':'application/json','X-Idempotency-Key':crypto.randomUUID()},body:'{}'});
                            return {status:response.status,data:await response.json()};
                          } catch(error) { return {error:String(error)}; }
                        }""",
                            dict(base=base, method=method, path=path),
                        )

                    result = mutate("DELETE", "/positions/" + position["id"])
                    assert result.get("status") == 200, (host, result)
                    assert get_position(position["id"]) == {}
                    assert get_position(position["id"], include_deleted=True)[
                        "deleted_at"
                    ]
                    result = mutate("POST", "/positions/" + position["id"] + "/restore")
                    assert result.get("status") == 200, (host, result)
                    assert get_position(position["id"])["entry_price"] == 4.1
                    assert (origin, "DELETE") in Backend.preflights
                    assert (origin, "POST") in Backend.preflights
                    page.close()
                print(
                    "PASS: real cross-origin localhost and 127.0.0.1 DELETE/restore, browser preflights and preserved data; no interception"
                )
            finally:
                browser.close()
    finally:
        for server in (frontend, backend):
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
