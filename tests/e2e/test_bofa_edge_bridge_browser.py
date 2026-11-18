"""Test the unpacked bridge in a fresh Edge profile with synthetic cookies."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile

from playwright.sync_api import sync_playwright

from backend.crawlers.bofa_edge import EXTENSION_ORIGIN, edge_launch_options
from backend.runtime import configure_runtime
from backend.settings import ROOT


def main():
    configure_runtime()
    folder = ROOT / "integrations/brokers/bofa/edge-bridge"
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            temporary,
            **edge_launch_options(),
            headless=True,
            ignore_default_args=["--disable-extensions"],
            args=[
                f"--disable-extensions-except={folder}",
                f"--load-extension={folder}",
            ],
        )
        try:
            context.add_cookies(
                [
                    dict(
                        name="synthetic-bofa-session",
                        value="fixture",
                        domain=".ml.com",
                        path="/",
                        secure=True,
                        httpOnly=True,
                    ),
                    dict(
                        name="synthetic-other",
                        value="must-not-export",
                        domain="unrelated.test",
                        path="/",
                        secure=True,
                    ),
                ]
            )
            saved = []

            def accept(route):
                if route.request.method == "OPTIONS":
                    route.fulfill(
                        status=204,
                        headers={
                            "Access-Control-Allow-Origin": EXTENSION_ORIGIN,
                            "Access-Control-Allow-Headers": "Content-Type",
                        },
                    )
                    return
                assert route.request.headers.get("origin") == EXTENSION_ORIGIN
                saved.append(route.request.post_data_json)
                route.fulfill(
                    json={"status": "success", "count": 1},
                    headers={"Access-Control-Allow-Origin": EXTENSION_ORIGIN},
                )

            context.route("http://127.0.0.1:8765/api/crawler/bofa/edge-session", accept)
            page = context.new_page()
            page.goto(EXTENSION_ORIGIN + "/popup.html")
            page.get_by_role("button", name="保存 BofA 登入至本機", exact=True).click()
            try:
                page.get_by_role("status").filter(
                    has_text="已保存 1 個 BofA Cookie"
                ).wait_for(timeout=15000)
            except Exception:
                print("Bridge status:", page.get_by_role("status").inner_text())
                print("Synthetic exported request count:", len(saved))
                raise
            assert len(saved) == 1
            assert [c["name"] for c in saved[0]["cookies"]] == [
                "synthetic-bofa-session"
            ]
            # Same installed extension: no button or service worker is needed.
            automatic = context.new_page()
            request_id = "a" * 48
            automatic.goto(
                EXTENSION_ORIGIN + f"/connect.html#request={request_id}&mode=snapshot"
            )
            automatic.get_by_role("status").filter(
                has_text="已自動同步 1 個 BofA Cookie"
            ).wait_for(timeout=15000)
            assert saved[-1]["request_id"] == request_id
            assert "request=" not in automatic.url
            automatic.close()
            assert len(saved) == 2
            output = ROOT / "docs/qa/bofa"
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / "edge-bridge-fixture.png"))
            print(
                json.dumps(
                    {
                        "result": "PASS",
                        "engine": "Microsoft Edge",
                        "checks": [
                            "manifest loaded",
                            "BofA cookie permission",
                            "unrelated cookie excluded",
                            "extension origin",
                            "local-only export",
                            "automatic snapshot without button",
                        ],
                    }
                )
            )
        finally:
            context.unroute_all(behavior="ignoreErrors")
            context.close()


if __name__ == "__main__":
    main()
