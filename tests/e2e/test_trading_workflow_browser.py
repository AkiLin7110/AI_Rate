"""Exercise planning, confirmed fills and linked holdings on disposable databases."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import re
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def carry_panel(form):
    panel = form.get_by_role("region", name="開倉前 Carry & Roll-down", exact=True)
    expect(panel).to_be_visible()
    return panel


def weekly_net(panel):
    rows = panel.get_by_role("table", name="持有期試算").locator("tbody tr")
    expect(rows).to_have_count(4)
    for i, horizon in enumerate(("1W", "1M", "3M", "6M")):
        expect(rows.nth(i)).to_contain_text(horizon)
    net = rows.first.locator("td").nth(4)
    expect(net).to_have_text(re.compile(r"\d"))
    return net.inner_text()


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
                        "商品類別": "bond" if i == 1 else "future",
                        "商品代碼": f"Browser UST {tenor}",
                        "幣別": "USD",
                        "天期": tenor,
                        "預計方向（1／-1）": "1" if i == 1 else "-1",
                        "預計本金": "1000",
                        "預計進場價格／利率": "99",
                    }.items():
                        page.get_by_label(f"第{i}腿 {label}", exact=True).fill(value)
                editor = page.locator("#manual-record-editor")
                draft = carry_panel(editor)
                expect(draft).to_contain_text("US 10Y 期貨")
                expect(draft).to_contain_text("公債現券試算")
                expect(draft.get_by_label("第2腿 每百元全價")).to_have_value("")
                source = draft.get_by_label("試算曲線來源", exact=True)
                expect(source).to_have_value("daily")
                source.select_option("manual")
                for i in (1, 2):
                    for label, value in {
                        "整腿 DV01": "1" if i == 1 else "3",
                        "年票息 %": "4",
                        "每百元全價": "100",
                        "Repo 年率 %": "3",
                        "來回成本 bp": "0.5",
                        "起始利率 %": "4" if i == 1 else "4.5",
                        "短端利率 %": "3" if i == 1 else "4.1",
                    }.items():
                        draft.get_by_label(f"第{i}腿 {label}", exact=True).fill(value)
                original = weekly_net(draft)
                cost = draft.get_by_label("第1腿 來回成本 bp", exact=True)
                cost.fill("2")
                assert weekly_net(draft) != original
                editor.evaluate("""el => el.addEventListener('submit', () => {
                        el.dataset.submitted = 'yes';
                    }, {once: true, capture: true})""")
                cost.press("Enter")
                expect(editor).not_to_have_attribute("data-submitted", "yes")
                planned = weekly_net(draft)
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
                preview = carry_panel(confirmation)
                expect(preview).to_contain_text("US 10Y 期貨")
                expect(preview.get_by_label("試算曲線來源", exact=True)).to_have_value(
                    "manual"
                )
                expect(
                    preview.get_by_label("第1腿 來回成本 bp", exact=True)
                ).to_have_value("2")
                assert weekly_net(preview) == planned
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
                for i, dv01 in ((1, 2), (2, 12)):
                    field = preview.get_by_label(f"第{i}腿 整腿 DV01", exact=True)
                    assert float(field.input_value()) == dv01
                assert weekly_net(preview) != planned
                page.set_viewport_size({"width": 390, "height": 844})
                expect(preview).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                page.set_viewport_size({"width": 1600, "height": 1050})
                # An incomplete optional estimate must not block a valid fill.
                preview.get_by_label("第2腿 Repo 年率 %", exact=True).fill("")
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
                expect(page.get_by_label("第2腿 商品類別", exact=True)).to_have_value(
                    "future"
                )
                expect(
                    page.get_by_label("第1腿 預計進場價格／利率", exact=True)
                ).to_have_value("99")
                expect(page.get_by_label("第1腿 預計本金", exact=True)).to_have_value(
                    "1000"
                )
                expect(
                    draft.get_by_label("第2腿 Repo 年率 %", exact=True)
                ).to_have_value("3")
                assert weekly_net(draft) == planned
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
                page.set_viewport_size({"width": 1600, "height": 1050})
                page.get_by_role("button", name="Carry & Roll-down", exact=True).click()
                page.get_by_role("button", name="帶入既有交易").click()
                page.get_by_label("選擇既有交易", exact=True).select_option(
                    label="計畫 · Browser curve plan 第 2 腿 · US 10Y · 期貨按公債現券試算"
                )
                expect(page.get_by_label("A 天期", exact=True)).to_have_value("10")
                expect(page.get_by_label("A 每百元全價", exact=True)).to_have_value("")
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
