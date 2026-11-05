"""Exercise the dashboard research flow with isolated history and transient CSV."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    items = [
        dict(
            series_id="US_TEST",
            country="US",
            name="Test 10Y Yield",
            ticker="TEST",
            tenor="10Y",
            points=0,
            first_date=None,
            last_date=None,
        )
    ]
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    errors = []
    try:
        with (
            patch("backend.market.backtesting.catalog", return_value=items),
            patch("backend.market.backtesting._history", return_value=[]),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 1100})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def route_api(route):
                    parsed = urlparse(route.request.url)
                    if not parsed.path.startswith("/api/backtests/"):
                        route.fulfill(status=503, json={"error": "Isolated workspace"})
                        return
                    response = route.fetch(url=base + parsed.path)
                    route.fulfill(response=response)

                page.route("**/api/**", route_api)
                page.goto(base, wait_until="domcontentloaded")
                page.get_by_role("button", name="回測與機會", exact=True).first.click()
                run = page.get_by_role("button", name="執行回測與機會掃描", exact=True)
                expect(run).to_be_enabled()
                page.get_by_label("開始日期", exact=True).fill("2026-01-01")
                page.get_by_label("結束日期", exact=True).fill("2026-01-31")
                page.get_by_label("回看筆數", exact=True).fill("2")
                page.get_by_label("持有筆數", exact=True).fill("2")
                page.get_by_label("觸發門檻（bp）", exact=True).fill("1")
                run.click()
                expect(page.get_by_text("歷史資料不足", exact=True)).to_be_visible()
                expect(page.get_by_text("0 個商品可回測", exact=False)).to_be_visible()
                page.get_by_label("利率商品", exact=True).select_option("US_TEST")
                page.get_by_text("貼入歷史利率 CSV（選填）", exact=True).click()
                csv = "date,value\n" + "\n".join(
                    f"2026-01-{i:02d},{4 + i * .01:.2f}" for i in range(1, 31)
                )
                page.get_by_label("歷史利率 CSV", exact=True).fill(csv)
                run.click()
                expect(page.get_by_text("商品績效排行", exact=True)).to_be_visible()
                expect(
                    page.get_by_text("做空存續期間（利率上升）", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_text("使用者 CSV（未核實）", exact=False)
                ).to_be_visible()
                expect(page.get_by_label("累積損益曲線")).to_be_visible()
                expect(page.locator("svg.recharts-surface")).to_be_visible()
                page.get_by_text("貼入歷史利率 CSV（選填）", exact=True).click()
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-desktop.png"), full_page=True
                )
                page.get_by_label("策略", exact=True).select_option("mean_reversion")
                run.click()
                expect(
                    page.get_by_text("本次結果 · 利率均值回歸", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_text("做多存續期間（利率下跌）", exact=True)
                ).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.get_by_label("累積損益曲線")).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Mobile results overflow horizontally"
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-mobile.png"), full_page=True
                )
                page.get_by_text("貼入歷史利率 CSV（選填）", exact=True).click()
                page.get_by_label("歷史利率 CSV", exact=True).fill(
                    "date,value\n2026-01-01,NaN"
                )
                run.click()
                expect(
                    page.get_by_role("alert").filter(has_text="CSV 第 2 行")
                ).to_be_visible()
                expect(page.get_by_text("商品績效排行", exact=True)).to_have_count(0)
                page.set_viewport_size({"width": 390, "height": 844})
                expect(
                    page.get_by_role("heading", name="回測與機會", exact=True).last
                ).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Mobile page overflows horizontally"
                assert not errors, errors
                print(
                    "Backtest browser flow passed: empty history, CSV, strategies, chart, validation, mobile."
                )
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
