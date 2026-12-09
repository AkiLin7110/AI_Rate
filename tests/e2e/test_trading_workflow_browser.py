"""Exercise planning, confirmed fills and linked holdings on disposable databases."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    # Apply the same schema migrations as normal API startup to the isolated copy.
    from backend.storage.sqlite_store import init_databases

    init_databases()
    output = ROOT / "docs" / "qa" / "trading-workflow"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    api = f"http://127.0.0.1:{server.server_port}"
    errors = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 1050})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def route_api(route):
                    parsed = urlparse(route.request.url)
                    response = route.fetch(
                        url=api
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else ""),
                        timeout=60000,
                    )
                    route.fulfill(response=response)

                page.route("**/api/**", route_api)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role("button", name="績效表現", exact=True).first.click()
                expect(page.get_by_role("table")).to_be_visible()
                expect(page.locator("#manual-record-editor")).to_have_count(0)
                expect(page.get_by_label("CSV 內容", exact=True)).not_to_be_visible()
                page.get_by_role("button", name="新增部位", exact=True).click()
                expect(page.get_by_label("外部部位編號", exact=True)).to_be_visible()
                page.get_by_role("button", name="收起部位表單", exact=True).click()

                page.get_by_role("button", name="Trade Sheet", exact=True).first.click()
                for label, value in {
                    "策略名稱": "Browser curve plan",
                    "國家代碼": "US",
                    "商品類別": "bond",
                    "天期": "2s10s",
                    "交易假說": "Browser plan remains separate from actual fills",
                }.items():
                    page.get_by_label(label, exact=True).fill(value)
                for i, tenor in enumerate(("2Y", "10Y"), start=1):
                    page.get_by_role("button", name="新增交易腿", exact=True).click()
                    for label, value in {
                        "國家": "US",
                        "商品類別": "bond",
                        "商品代碼": f"Browser UST {tenor}",
                        "幣別": "USD",
                        "天期": tenor,
                        "預計方向（1／-1）": "1" if i == 1 else "-1",
                        "預計本金": "1000",
                        "預計進場價格／利率": "99",
                    }.items():
                        page.get_by_label(f"第{i}腿 {label}", exact=True).fill(value)
                page.get_by_role("button", name="保存交易計畫", exact=True).click()
                plan = page.locator("article").filter(has_text="Browser curve plan")
                expect(plan).to_have_count(1, timeout=60000)
                plan.get_by_role(
                    "button", name="確認成交並轉入部位", exact=True
                ).click()
                confirmation = plan.get_by_role("form", name="確認成交資料")
                expect(
                    confirmation.get_by_label("第1腿 實際成交價格／利率", exact=True)
                ).to_have_value("")
                expect(
                    confirmation.get_by_label("第1腿 實際本金", exact=True)
                ).to_have_value("1000")
                for i in (1, 2):
                    for label, value in {
                        "交易簿": "Browser actual",
                        "交易日期": "2026-11-05",
                        "實際成交價格／利率": str(98 + i / 10),
                        "實際本金": str(i * 2000),
                    }.items():
                        confirmation.get_by_label(f"第{i}腿 {label}", exact=True).fill(
                            value
                        )
                confirmation.get_by_role(
                    "button", name="確認成交並建立部位", exact=True
                ).click()
                expect(
                    plan.get_by_role("button", name="查看已建立部位", exact=True)
                ).to_be_visible()
                expect(
                    plan.get_by_role("button", name="確認成交並轉入部位", exact=True)
                ).to_be_disabled()
                plan.get_by_role("button", name="查看已建立部位", exact=True).click()
                table = page.get_by_role("table")
                expect(table.locator("tbody tr")).to_have_count(2)
                first = table.locator("tbody tr").filter(has_text="Browser UST 2Y")
                expect(first).to_contain_text("98.1")
                expect(first).to_contain_text("2000")
                expect(first).to_contain_text("Browser actual")
                page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
                page.screenshot(path=str(output / "positions.png"), full_page=True)
                first.get_by_role("button", name="編輯部位", exact=True).click()
                page.get_by_label("數量", exact=True).fill("10")
                page.get_by_role("button", name="保存部位", exact=True).click()
                expect(page.locator("#manual-record-editor")).to_have_count(
                    0, timeout=60000
                )
                expect(first).to_contain_text("10")
                first.get_by_role("button", name="關閉部位", exact=True).click()
                expect(first).to_contain_text("已關閉")
                page.get_by_label("顯示部位狀態", exact=True).select_option("active")
                expect(table.locator("tbody tr")).to_have_count(1)
                page.get_by_label("顯示部位狀態", exact=True).select_option("all")
                first.get_by_role("button", name="查看原始交易計畫", exact=True).click()
                expect(plan).to_be_visible()
                plan.get_by_role("button", name="編輯計畫", exact=True).click()
                expect(
                    page.get_by_label("第1腿 預計進場價格／利率", exact=True)
                ).to_have_value("99")
                expect(page.get_by_label("第1腿 預計本金", exact=True)).to_have_value(
                    "1000"
                )
                page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
                page.screenshot(path=str(output / "trade-plan.png"), full_page=True)
                plan.get_by_role("button", name="查看已建立部位", exact=True).click()
                page.get_by_role("button", name="顯示所有來源", exact=True).click()
                expect(
                    page.get_by_role("button", name="顯示所有來源", exact=True)
                ).to_have_count(0)
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                first.get_by_role("button", name="刪除部位", exact=True).click()
                page.get_by_role("dialog", name="確認刪除部位").get_by_role(
                    "button", name="確認刪除", exact=True
                ).click()
                expect(first).to_have_count(0)
                page.get_by_role("button", name="Trade Sheet", exact=True).first.click()
                expect(
                    plan.get_by_text(
                        "此計畫含已刪除部位，請至績效表現的「已刪除」篩選復原後更正。",
                        exact=True,
                    )
                ).to_be_visible()
                expect(
                    plan.get_by_role("button", name="確認成交並轉入部位", exact=True)
                ).to_be_disabled()
                plan.get_by_role("button", name="查看已建立部位", exact=True).click()
                page.get_by_label("顯示部位狀態", exact=True).select_option("deleted")
                expect(first).to_have_count(1)
                first.get_by_role("button", name="復原部位", exact=True).click()
                expect(first).to_have_count(0)
                page.get_by_label("顯示部位狀態", exact=True).select_option("all")
                expect(first).to_contain_text("已關閉")
                assert not errors, errors
                print(
                    "PASS: holdings entry, plan/fill separation, conversion, source navigation, edit/close, filters and mobile layout"
                )
            finally:
                if "page" in locals() and not page.is_closed():
                    page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
