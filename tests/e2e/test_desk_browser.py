"""Exercise desk entry, repricing, event analysis and curves on a database copy."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT, SHARED_DB
from backend.storage.sqlite_store import connect, init_databases


def payroll_sample():
    day = datetime.now(timezone(timedelta(hours=8))).date() - timedelta(days=7)
    period = day.replace(day=1) - timedelta(days=1)
    ticker = "NFP TCH Index"
    return (
        [
            {
                "ticker": ticker,
                "stage": "",
                "date": period.isoformat(),
                "ECO_RELEASE_DT": day.strftime("%Y%m%d"),
                "ACTUAL_RELEASE": "51",
                "BN_SURVEY_MEDIAN": "60",
                "FORECAST_STANDARD_DEVIATION": "3",
            }
        ],
        {(ticker, day.isoformat()): day.isoformat() + "T21:30"},
    )


def main():
    init_databases()
    with connect(SHARED_DB) as conn:
        conn.execute("DELETE FROM desk_records")
        conn.execute("DELETE FROM bloomberg_surprise")
        conn.execute("DELETE FROM bloomberg_surprise_moves")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs/qa/desk"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    try:
        with (
            patch(
                "backend.market.economic_surprise.fetch_releases",
                return_value=payroll_sample(),
            ) as fetch_releases,
            patch(
                "backend.market.surprise_moves.fetch_moves",
                return_value={
                    "two30": 3,
                    "ten30": 1,
                    "sources": ["BBG Test"],
                    "policyLabel": None,
                },
            ) as fetch_moves,
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1480, "height": 1000})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def proxy(route):
                    parsed = urlparse(route.request.url)
                    route.fulfill(
                        response=route.fetch(
                            url=base
                            + parsed.path
                            + ("?" + parsed.query if parsed.query else ""),
                            timeout=60000,
                        )
                    )

                def click(name):
                    page.get_by_role("button", name=name, exact=True).first.click()

                def save(count=1):
                    click("檢查並預覽")
                    click(f"確認保存 {count} 筆")
                    expect(page.get_by_role("dialog")).to_have_count(0)

                page.route("**/api/**", proxy)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.reload(wait_until="domcontentloaded")
                click("Central Bank Pricing")
                fed = page.get_by_role("table", name="Fed 逐場定價")
                expect(fed).to_contain_text("4.335%")
                click("ECB")
                expect(page.get_by_role("table", name="ECB 逐場定價")).to_contain_text(
                    "2.750%"
                )
                click("BoE")
                click("單筆登錄")
                modal = page.get_by_role("dialog")
                expect(modal.locator("[name=bank]")).to_have_value("UK")
                for field, value in dict(
                    asOf="2026-12-11",
                    meeting="2026-12-17",
                    base="4",
                    rate="3.85",
                    source="test",
                ).items():
                    modal.locator(f"[name={field}]").fill(value)
                save()
                boe = page.get_by_role("table", name="BoE 逐場定價")
                expect(boe).to_contain_text("-15.0")
                click("匯入 CSV")
                modal.locator("input[type=file]").set_input_files(
                    {
                        "name": "desk.csv",
                        "mimeType": "text/csv",
                        "buffer": b"asOf,bank,meeting,base,rate,source\n2026-12-10,UK,2026-12-17,4,3.8,history\n2026-12-11,UK,2027-02-04,4,3.90,next\n",
                    }
                )
                save(2)
                expect(boe).to_contain_text("+5.0")
                page.screenshot(path=output / "pricing.png")
                click("管理紀錄")
                modal.get_by_role("button", name="刪除", exact=True).first.click()
                click("確認刪除")
                expect(page.get_by_label("分析資料來源")).to_contain_text("2 筆")

                def is_refresh(response):
                    return (
                        response.request.method == "POST"
                        and urlparse(response.url).path == "/api/desk/surprise/refresh"
                    )

                with page.expect_response(is_refresh) as auto:
                    click("Economic Surprise")
                assert auto.value.ok
                assert auto.value.request.post_data_json == {"force": False}
                view = page.locator(".desk-view")
                surprises = page.get_by_role("table", name="公布與預期差")
                refresh = view.get_by_role("button", name="更新 Bloomberg")
                expect(surprises).to_contain_text("NFP TCH Index")
                expect(
                    surprises.get_by_role("cell", name="-9", exact=True)
                ).to_be_visible()
                expect(
                    surprises.get_by_role("cell", name="-3", exact=True)
                ).to_be_visible()
                expect(refresh).to_be_enabled()
                fetch_releases.assert_called_once()
                fetch_moves.assert_not_called()
                for label in ("單筆登錄", "匯入 CSV", "帶入", "公開歷史快照"):
                    expect(view).not_to_contain_text(label)
                expect(view.get_by_label("分析資料來源")).to_have_count(0)
                page.get_by_label("驚喜指數標準化方式").select_option("surveyZ")
                markets = view.get_by_role("navigation", name="經濟數據市場")
                expect(markets.get_by_role("button", name="美國")).to_contain_text("-3")
                markets.get_by_role("button", name="英國").click()
                expect(surprises).to_have_count(0)
                markets.get_by_role("button", name="美國").click()
                search = view.get_by_label("搜尋經濟公布")
                search.fill("NFP TCH")
                click("US · 非農就業季調月增")
                expect(page.get_by_role("table", name="事件窗變動")).to_contain_text(
                    "-2"
                )
                expect(view.get_by_label("事件窗行情狀態")).to_contain_text("BBG Test")
                fetch_moves.assert_called_once()
                page.screenshot(path=output / "surprise.png")
                with page.expect_response(is_refresh) as forced:
                    refresh.click()
                assert forced.value.ok
                assert forced.value.request.post_data_json == {"force": True}
                expect(refresh).to_be_enabled()
                assert fetch_releases.call_count == 2
                page.reload(wait_until="domcontentloaded")
                click("Economic Surprise")
                expect(surprises.locator("tbody tr")).to_have_count(1)
                expect(surprises).to_contain_text("NFP TCH Index")
                expect(refresh).to_be_enabled()
                click("Carry & Roll-down")
                expect(view.get_by_text("共同報價日", exact=False)).to_be_visible()
                expect(view.locator("table").first.locator("tbody tr")).to_have_count(4)
                net = view.locator("tbody tr").first.locator("td").nth(4)
                before = net.inner_text()
                page.get_by_label("A 來回成本 bp").fill("5")
                expect(net).not_to_have_text(before)
                click("IRS／OIS")
                click("Curve 曲線")
                expect(view).to_contain_text("B 淨額")
                page.get_by_label("曲線來源").select_option("manual")
                click("Cross-market 跨市場")
                expect(view).to_contain_text("B 腿換匯率")
                page.get_by_label("B 腿換匯率", exact=False).fill("1.2")
                expect(net).to_be_visible()
                page.screenshot(path=output / "carry.png")
                page.set_viewport_size({"width": 390, "height": 844})
                for title in (
                    "Central Bank Pricing",
                    "Economic Surprise",
                    "Carry & Roll-down",
                ):
                    click(title)
                    expect(view).to_be_visible()
                    if title == "Carry & Roll-down":
                        expect(
                            view.get_by_text("共同報價日", exact=False)
                        ).to_be_visible()
                    elif title == "Economic Surprise":
                        expect(view.get_by_label("Bloomberg 同步狀態")).to_be_visible()
                        expect(surprises).to_contain_text("NFP TCH Index")
                        expect(refresh).to_be_enabled()
                    else:
                        expect(view.get_by_label("分析資料來源")).to_be_enabled()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), title
                page.unroute_all(behavior="wait")
                assert not errors, errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
