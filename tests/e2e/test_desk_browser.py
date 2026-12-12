"""Exercise desk entry, repricing, event analysis and curves on a database copy."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market import economic_surprise
from backend.runtime import browser_launch_options
from backend.settings import ROOT, SHARED_DB
from backend.storage.sqlite_store import connect, init_databases, utc_now


def seed_surprises():
    now = datetime.now(timezone(timedelta(hours=8)))
    ticker = "NFP TCH Index"
    records = []
    clocks = {}
    receipts = []
    for age, actual, two, ten, source in [
        (7, "51", 3, 1, "BBG Test"),
        (180, "54", -1.25, -4.75, "BBG Archive"),
    ]:
        day = now.date() - timedelta(days=age)
        period = day.replace(day=1) - timedelta(days=1)
        records.append(
            {
                "ticker": ticker,
                "stage": "",
                "date": period.isoformat(),
                "ECO_RELEASE_DT": day.strftime("%Y%m%d"),
                "ACTUAL_RELEASE": actual,
                "BN_SURVEY_MEDIAN": "60",
                "FORECAST_STANDARD_DEVIATION": "3",
            }
        )
        at = day.isoformat() + "T21:30"
        clocks[ticker, day.isoformat()] = at
        # Include receipts that predate the background worker.
        payload = json.dumps(
            {"moves": {"two30": two, "ten30": ten}, "sources": [source], "message": ""}
        )
        receipts.append(("US", at, payload, utc_now()))
    economic_surprise._save(records, clocks, now)
    with connect(SHARED_DB) as conn:
        conn.executemany(
            """INSERT INTO bloomberg_surprise_moves(market,release_at,payload,fetched_at)
               VALUES(?,?,?,?)""",
            receipts,
        )


def main():
    init_databases()
    with connect(SHARED_DB) as conn:
        conn.execute("DELETE FROM desk_records")
        conn.execute("DELETE FROM bloomberg_surprise")
        conn.execute("DELETE FROM bloomberg_surprise_moves")
        conn.execute("DELETE FROM bloomberg_surprise_calendar")
    seed_surprises()
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs/qa/desk"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    surprise_requests = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1480, "height": 1000})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def proxy(route):
                    parsed = urlparse(route.request.url)
                    if parsed.path.startswith("/api/desk/surprise"):
                        surprise_requests.append((route.request.method, parsed.path))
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

                click("Economic Surprise")
                view = page.locator(".desk-view")
                surprises = page.get_by_role("table", name="公布與預期差")
                events = view.get_by_role("table", name="事件窗變動")
                status = view.get_by_label("事件窗行情狀態")
                progress = view.get_by_label("Bloomberg 同步狀態")
                expect(surprises).to_contain_text("NFP TCH Index")
                expect(
                    surprises.get_by_role("cell", name="-9", exact=True)
                ).to_be_visible()
                expect(
                    surprises.get_by_role("cell", name="-3", exact=True)
                ).to_be_visible()
                expect(progress).to_contain_text("已查 2 / 2 組事件")
                expect(progress).to_contain_text("有報價 2 組")
                expect(events).to_contain_text("-2")
                expect(status).to_contain_text("BBG Test")
                expect(view.get_by_role("table", name="相似公布")).to_contain_text(
                    "-1.25"
                )
                for label in (
                    "單筆登錄",
                    "匯入 CSV",
                    "帶入",
                    "公開歷史快照",
                    "更新 Bloomberg",
                    "點選上方指標",
                ):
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
                items = surprises.get_by_role("button", name="US · 非農就業季調月增")
                expect(items).to_have_count(2)
                items.last.click()
                expect(events).to_contain_text("-3.5")
                expect(status).to_contain_text("BBG Archive")
                items.first.click()
                expect(events).to_contain_text("-2")
                expect(status).to_contain_text("BBG Test")
                page.screenshot(path=output / "surprise.png")
                # Finish unrelated workspace requests before this navigation
                # cancels a still-pending response from the isolated proxy.
                page.wait_for_load_state("networkidle", timeout=90000)
                page.reload(wait_until="domcontentloaded")
                click("Economic Surprise")
                expect(surprises.locator("tbody tr")).to_have_count(2)
                expect(events).to_contain_text("-2")
                expect(status).to_contain_text("BBG Test")
                navigation = page.locator("nav").get_by_text(
                    "Carry & Roll-down", exact=True
                )
                expect(navigation).to_have_count(0)
                click("Trade Sheet")
                calculator = page.get_by_text("Carry & Roll-down 試算", exact=True)
                calculator.click()
                carry = view.filter(has=page.get_by_role("button", name="帶入既有交易"))
                expect(carry.get_by_text("共同報價日", exact=False)).to_be_visible()
                horizons = carry.locator("table").first.locator("tbody tr")
                expect(horizons).to_have_count(4)
                net = horizons.first.locator("td").nth(4)
                before = net.inner_text()
                cost = carry.get_by_label("A 來回成本 bp")
                cost.fill("5")
                expect(net).not_to_have_text(before)
                calculator.click()
                expect(carry).to_be_hidden()
                calculator.click()
                expect(cost).to_have_value("5")
                click("IRS／OIS")
                click("Curve 曲線")
                expect(carry).to_contain_text("B 淨額")
                carry.get_by_label("曲線來源").select_option("manual")
                click("Cross-market 跨市場")
                expect(carry).to_contain_text("B 腿換匯率")
                page.get_by_label("B 腿換匯率", exact=False).fill("1.2")
                expect(net).to_be_visible()
                page.screenshot(path=output / "carry.png")
                page.set_viewport_size({"width": 390, "height": 844})
                for title in (
                    "Central Bank Pricing",
                    "Economic Surprise",
                    "績效表現",
                ):
                    click(title)
                    if title == "績效表現":
                        calculator.click()
                        expect(
                            carry.get_by_text("共同報價日", exact=False)
                        ).to_be_visible()
                    elif title == "Economic Surprise":
                        expect(view.get_by_label("Bloomberg 同步狀態")).to_be_visible()
                        expect(surprises).to_contain_text("NFP TCH Index")
                        expect(events).to_contain_text("-2")
                    else:
                        expect(view.get_by_label("分析資料來源")).to_be_enabled()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), title
                page.wait_for_load_state("networkidle", timeout=90000)
                page.unroute_all(behavior="wait")
                assert len(surprise_requests) >= 3
                assert set(surprise_requests) == {("GET", "/api/desk/surprise")}, (
                    surprise_requests
                )
                assert not errors, errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
