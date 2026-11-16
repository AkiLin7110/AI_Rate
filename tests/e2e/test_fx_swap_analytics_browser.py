"""FX point anomalies, strategies, chart directions and capital via real HTTP."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market.daily_anomalies import previous_session
from backend.runtime import browser_launch_options
from backend.settings import COUNTRY_DIR, ROOT
from backend.storage.sqlite_store import connect, init_databases


def main():
    init_databases()
    end = date.fromisoformat(previous_session())
    days = []
    day = end
    while len(days) < 65:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day -= timedelta(days=1)
    days.reverse()
    values = [-20 + i % 6 for i in range(43)] + [-10 + i % 2 for i in range(21)] + [-5]
    series = "PRODUCT_FXSWAP_GBPUSD_1M"
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        conn.execute("DELETE FROM observations WHERE series_id=?", (series,))
        conn.executemany(
            "INSERT INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
            [
                (series, day, value, "bloomberg", "fx-analytics-browser-fixture", day)
                for day, value in zip(days, values)
            ],
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs/qa/fx-swap-analytics"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    scan_requests = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport={"width": 1512, "height": 1080})
            page.on("pageerror", lambda e: errors.append(str(e)))

            def proxy(route):
                parsed = urlparse(route.request.url)
                if parsed.path == "/api/market/daily-anomalies":
                    scan_requests.append(route.request.post_data_json)
                response = route.fetch(
                    url=base
                    + parsed.path
                    + ("?" + parsed.query if parsed.query else ""),
                    timeout=180000,
                )
                route.fulfill(response=response)

            page.route("**/api/**", proxy)
            try:
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role(
                    "button", name="每日異常掃描", exact=True
                ).first.click()
                expect(page.get_by_label("異常掃描商品類別")).to_be_visible(
                    timeout=60000
                )
                fx_floor = page.get_by_label("FX Swap 最低變動（點）", exact=True)
                bp_floor = page.get_by_label("最低變動（bp）", exact=True)
                submit = page.get_by_role("button", name="重新掃描每日異常", exact=True)
                before = len(scan_requests)
                for field, label in (
                    (fx_floor, "FX Swap 最低變動點"),
                    (bp_floor, "最低變動bp"),
                ):
                    field.fill("0.64")
                    page.get_by_role(
                        "button", name=f"增加 {label} 0.01", exact=True
                    ).click()
                    expect(field).to_have_value("0.65")
                    page.get_by_role(
                        "button", name=f"減少 {label} 0.01", exact=True
                    ).click()
                    expect(field).to_have_value("0.64")
                    field.press("ArrowUp")
                    expect(field).to_have_value("0.65")
                    field.press("ArrowDown")
                    expect(field).to_have_value("0.64")
                    field.fill("0.01")
                    field.press("Tab")
                    expect(
                        page.get_by_role(
                            "button", name=f"減少 {label} 0.01", exact=True
                        )
                    ).to_be_disabled()
                    field.fill("100000")
                    field.press("Tab")
                    expect(
                        page.get_by_role(
                            "button", name=f"增加 {label} 0.01", exact=True
                        )
                    ).to_be_disabled()
                    field.fill("")
                    expect(field).to_have_value("")
                    submit.click()
                    assert not field.evaluate(
                        'el => el.closest("form").checkValidity()'
                    )
                    assert (
                        len(scan_requests) == before
                    ), "Empty field must not submit the previous value"
                    field.fill("2")
                    field.press("Tab")
                assert (
                    len(scan_requests) == before
                ), "Stepper buttons must not submit the form"
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                for label in ("FX Swap 最低變動點", "最低變動bp"):
                    for action in ("增加", "減少"):
                        button = page.get_by_role(
                            "button", name=f"{action} {label} 0.01", exact=True
                        )
                        expect(button).to_be_visible()
                        bounds = button.bounding_box()
                        assert (
                            bounds
                            and 0 <= bounds["x"]
                            and bounds["x"] + bounds["width"] <= 390
                        )
                page.screenshot(path=str(output / "threshold-stepper-mobile.png"))
                page.set_viewport_size({"width": 1512, "height": 1080})
                page.get_by_label("異常掃描商品類別").select_option("fx_swap")
                page.get_by_label("異常掃描國家").select_option("UK")
                page.get_by_label("搜尋異常商品").fill("GBP1M")
                page.get_by_role(
                    "button", name="GBP/USD FX Swap 1M", exact=True
                ).click()
                detail = page.get_by_role("region", name="每日異常明細")
                expect(detail).to_contain_text("-10.00 點")
                expect(detail).to_contain_text("5.00 點")
                expect(detail).to_contain_text("2.00 點")
                assert detail.locator("svg rect").count() == 21
                page.screenshot(path=str(output / "daily-desktop.png"))
                page.get_by_label("FX Swap 最低變動（點）").fill("5.99")
                page.get_by_role(
                    "button", name="增加 FX Swap 最低變動點 0.01", exact=True
                ).click()
                page.get_by_role("button", name="重新掃描每日異常", exact=True).click()
                expect(
                    page.get_by_role("button", name="重新掃描每日異常", exact=True)
                ).to_be_enabled(timeout=60000)
                expect(
                    page.get_by_role("button", name="GBP/USD FX Swap 1M", exact=True)
                ).to_have_count(0)
                page.get_by_label("異常結果篩選").select_option("all")
                page.get_by_role(
                    "button", name="GBP/USD FX Swap 1M", exact=True
                ).click()
                expect(detail).to_contain_text("6.00 點")
                assert scan_requests[-1]["min_move_points"] == 6
                assert scan_requests[-1]["min_move_bp"] == 2
                page.get_by_role("button", name="回測與機會", exact=True).first.click()
                run = page.get_by_role("button", name="執行回測與機會掃描", exact=True)
                expect(run).to_be_enabled(timeout=180000)
                page.get_by_label("商品類別", exact=True).select_option("fx_swap")
                page.get_by_label("國家", exact=True).select_option("UK")
                page.get_by_label("商品", exact=True).select_option(series)
                page.get_by_label("開始日期", exact=True).fill(days[0])
                page.get_by_label("結束日期", exact=True).fill(days[-1])
                page.get_by_label("回看筆數", exact=True).fill("2")
                page.get_by_text("進階設定 · 正常水準、門檻與成本", exact=True).click()
                page.get_by_label("Normal Level 樣本筆數", exact=True).fill("20")
                page.get_by_label("FX Swap 觸發門檻（點）", exact=True).fill("1")
                page.get_by_label("FX Swap 來回成本（點）", exact=True).fill("0")
                run.click()
                expect(run).to_be_enabled(timeout=180000)
                summary = page.locator("summary").filter(
                    has_text="展開完整回測與本金模擬"
                )
                expect(summary).to_have_count(1)
                if summary.locator("..").get_attribute("open") is None:
                    summary.click()
                expect(
                    page.get_by_text("做多遠期點（點數上升）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                expect(page.get_by_label("累積損益曲線", exact=True)).to_be_visible()
                assert (
                    page.get_by_label("行情與進出場訊號圖", exact=True)
                    .locator('[data-trade-event="entry"]')
                    .count()
                    > 0
                )
                page.screenshot(path=str(output / "backtest-desktop.png"))
                page.get_by_label("策略", exact=True).select_option("mean_reversion")
                run.click()
                expect(run).to_be_enabled(timeout=180000)
                expect(summary).to_have_count(1)
                if summary.locator("..").get_attribute("open") is None:
                    summary.click()
                expect(
                    page.get_by_text("做空遠期點（點數下降）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                page.get_by_label("策略", exact=True).select_option("momentum")
                run.click()
                expect(run).to_be_enabled(timeout=180000)
                expect(summary).to_have_count(1)
                if summary.locator("..").get_attribute("open") is None:
                    summary.click()
                page.get_by_text("02 · 設定原因判斷與本金模擬", exact=True).click()
                form = page.get_by_role("form", name="原因與本金模擬設定")
                form.get_by_label("原因與持續性判斷", exact=True).fill(
                    "FX swap funding evidence for isolated browser test"
                )
                form.get_by_label("原因失效條件", exact=True).fill(
                    "Funding condition reverses"
                )
                form.get_by_label("持續性結論", exact=True).select_option("continuing")
                form.get_by_label("原因資料來源", exact=True).fill(
                    "https://example.org/fixture"
                )
                form.get_by_label("原因資料日期", exact=True).fill(days[22])
                form.get_by_label("原因確認日", exact=True).fill(days[22])
                form.get_by_label("每100萬本金的每點損益敏感度", exact=True).fill("100")
                form.get_by_label("加碼最低 點 變動（獲利方向）", exact=True).fill("1")
                form.get_by_label("單筆含加碼 點 停損（損失方向）", exact=True).fill(
                    "2"
                )
                form.get_by_role(
                    "checkbox",
                    name="我已核對當時的原因、方向與有效期間，確認僅執行模擬",
                ).check()
                form.get_by_role(
                    "button", name="模擬加碼與 點 停損", exact=True
                ).click()
                capital = page.get_by_role("region", name="下方本金回測內容")
                expect(capital).to_be_visible(timeout=180000)
                expect(capital).to_contain_text("獲利方向變動（點）")
                expect(
                    page.get_by_label("本金累積損益曲線", exact=True)
                ).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.screenshot(path=str(output / "mobile.png"))
                assert not errors, errors
                (output / "results.json").write_text(
                    json.dumps(
                        {
                            "daily_points": True,
                            "custom_floor": True,
                            "fixed_backtest": True,
                            "capital_points": True,
                            "mobile": True,
                            "errors": errors,
                        },
                        indent=2,
                    )
                )
            finally:
                page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
