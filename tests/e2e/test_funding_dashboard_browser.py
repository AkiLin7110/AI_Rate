"""Funding HTTP/UI integration with temporary snapshots and no market writes."""

import json
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market import funding_dashboard
from backend.runtime import browser_launch_options
from backend.settings import SOURCE_ROOT
from tests.unit.backend.test_funding_dashboard import fixture


def main():
    output = SOURCE_ROOT / "docs/qa/funding-dashboard"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    payload = fixture()
    for currency in ("EUR", "JPY", "CAD", "CHF"):
        payload["currencies"][currency] = [
            dict(payload["currencies"]["USD"][0], indicator=f"{currency} reserves")
        ]
    mode = {"error": False}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        source = root / "funding_dashboard" / funding_dashboard.FILENAME
        source.parent.mkdir()
        source.write_text(json.dumps(payload))
        with (
            patch.object(funding_dashboard, "DATABASE_DIR", root),
            patch.object(funding_dashboard, "SOURCE_ROOT", root),
        ):
            server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        **browser_launch_options(), headless=True
                    )
                    try:
                        page = browser.new_page(
                            viewport={"width": 1512, "height": 1080}
                        )
                        page.on("pageerror", lambda error: errors.append(str(error)))

                        def route_api(route):
                            parsed = urlparse(route.request.url)
                            if parsed.path == "/api/funding-dashboard":
                                if mode["error"]:
                                    route.fulfill(
                                        status=503, json={"error": "funding-test-error"}
                                    )
                                else:
                                    route.fulfill(
                                        response=route.fetch(url=base + parsed.path)
                                    )
                            elif parsed.path == "/api/reports":
                                route.fulfill(json={"items": []})
                            else:
                                # Funding remains usable when the main workspace fails.
                                route.fulfill(
                                    status=503, json={"error": "workspace-offline-test"}
                                )

                        page.route("**/api/**", route_api)
                        page.goto(base)
                        sidebar = page.get_by_role(
                            "navigation", name="主要功能", exact=True
                        ).get_by_role("group", name="Funding Market", exact=True)
                        expect(sidebar.get_by_role("button")).to_have_count(2)
                        funding = sidebar.get_by_role(
                            "button", name="Funding Dashboard", exact=True
                        )
                        funding.click()
                        expect(funding).to_have_attribute("aria-current", "page")
                        workspace = page.get_by_label(
                            "Funding Dashboard 工作區", exact=True
                        )
                        expect(
                            workspace.get_by_role(
                                "heading", name="USD Funding Dashboard", exact=True
                            )
                        ).to_be_visible()
                        tables = workspace.get_by_role("table")
                        expect(tables).to_have_count(6)
                        expect(
                            workspace.get_by_text("2026-12-09 10:10:27", exact=False)
                        ).to_be_visible()
                        usd = workspace.get_by_role(
                            "region", name="USD 資金指標", exact=True
                        )
                        for value in ("0.0", "+2.0", "40%"):
                            expect(
                                usd.get_by_role("cell", name=value, exact=True)
                            ).to_be_visible()
                        page.screenshot(
                            path=str(output / "desktop.png"), full_page=True
                        )

                        workspace.get_by_label("六幣別資金摘要").get_by_role(
                            "button", name="GBP", exact=False
                        ).click()
                        expect(tables).to_have_count(1)
                        expect(
                            workspace.get_by_role(
                                "heading", name="GBP Funding Dashboard", exact=True
                            )
                        ).to_be_visible()
                        search = workspace.get_by_role(
                            "searchbox", name="搜尋指標或 Ticker"
                        )
                        search.fill("strbtaa")
                        expect(
                            workspace.get_by_role(
                                "rowheader", name="STR, GBP billions", exact=True
                            )
                        ).to_be_visible()
                        search.fill("SOFR")
                        expect(
                            workspace.get_by_text(
                                "目前篩選沒有符合的指標。", exact=False
                            )
                        ).to_be_visible()
                        workspace.get_by_role(
                            "button", name="清除篩選", exact=True
                        ).click()
                        expect(tables).to_have_count(6)

                        payload["currencies"]["USD"][0]["today"] = 9
                        source.write_text(json.dumps(payload))
                        reload = workspace.get_by_role(
                            "button", name="重新讀取 Funding 資料", exact=True
                        )
                        reload.click()
                        expect(
                            usd.get_by_role("cell", name="9.0", exact=True)
                        ).to_be_visible()
                        mode["error"] = True
                        reload.click()
                        expect(workspace.get_by_role("alert")).to_contain_text(
                            "funding-test-error"
                        )
                        expect(tables).to_have_count(0)
                        mode["error"] = False
                        reload.click()
                        expect(tables).to_have_count(6)

                        source.unlink()
                        reload.click()
                        expect(
                            workspace.get_by_text(
                                "請將 Funding Dashboard 更新程式產生的", exact=False
                            )
                        ).to_be_visible()
                        expect(tables).to_have_count(0)
                        source.write_text(json.dumps(payload))
                        reload.click()
                        expect(tables).to_have_count(6)

                        page.get_by_role("button", name="收合側邊選單").click()
                        swap = sidebar.get_by_role(
                            "button", name="FX Swap 流動性", exact=True
                        )
                        swap.click()
                        expect(swap).to_have_attribute("aria-current", "page")
                        expect(funding).not_to_have_attribute("aria-current", "page")
                        funding.click()
                        expect(funding).to_have_attribute("aria-current", "page")
                        page.get_by_role("button", name="展開側邊選單").click()
                        expect(
                            sidebar.get_by_text("Funding Market", exact=True)
                        ).to_be_visible()

                        page.set_viewport_size({"width": 390, "height": 844})
                        mobile = page.get_by_role(
                            "navigation", name="主要功能行動版", exact=True
                        ).get_by_role("group", name="Funding Market", exact=True)
                        expect(mobile.get_by_role("button")).to_have_count(2)
                        mobile.get_by_role(
                            "button", name="FX Swap 流動性", exact=True
                        ).click()
                        expect(mobile).to_be_in_viewport(ratio=0.99)
                        mobile.get_by_role(
                            "button", name="Funding Dashboard", exact=True
                        ).click()
                        expect(tables).to_have_count(6)
                        workspace.get_by_label(
                            "Funding 幣別", exact=True
                        ).select_option("GBP")
                        expect(tables).to_have_count(1)
                        expect(
                            workspace.get_by_role(
                                "heading", name="GBP Funding Dashboard", exact=True
                            )
                        ).to_be_visible()
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth + 1"
                        ), "Mobile page overflows horizontally"
                        page.screenshot(path=str(output / "mobile.png"), full_page=True)
                        assert not errors, errors
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
    print(
        "Funding browser integration passed: currencies, values, filters, reload, errors, missing source, mobile, independent loading"
    )


if __name__ == "__main__":
    main()
