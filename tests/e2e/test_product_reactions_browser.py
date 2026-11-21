"""Exercise product filters, four charts, offline refresh and mobile layout."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import COUNTRY_DIR, ROOT, SHARED_DB
from backend.storage.sqlite_store import connect, init_databases


def main():
    # Apply the same schema migrations as normal API startup to the isolated copy.
    init_databases()
    last = date.today()
    while last.weekday() > 4:
        last -= timedelta(days=1)
    previous = last - timedelta(days=1)
    while previous.weekday() > 4:
        previous -= timedelta(days=1)
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        series = "PRODUCT_FXSWAP_USDJPY_1M"
        conn.execute("DELETE FROM observations WHERE series_id=?", (series,))
        for day, value in ((previous, -100), (last, -95)):
            conn.execute(
                "INSERT INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
                (
                    series,
                    day.isoformat(),
                    value,
                    "bloomberg",
                    "fx-swap-browser-fixture",
                    day.isoformat(),
                ),
            )
    with connect(SHARED_DB) as conn:
        conn.execute("DELETE FROM refresh_jobs WHERE mode='products'")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs/qa/products"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1512, "height": 1080})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def proxy(route):
                    parsed = urlparse(route.request.url)
                    response = route.fetch(
                        url=base
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else ""),
                        timeout=60000,
                    )
                    route.fulfill(response=response)

                page.route("**/api/**", proxy)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role("button", name="商品反應", exact=True).first.click()
                page.get_by_role("navigation", name="商品市場").wait_for(timeout=60000)
                for label in ("Daily", "Weekly", "Monthly", "3M"):
                    expect(
                        page.get_by_role("columnheader", name=label + "／趨勢").first
                    ).to_be_visible()
                assert (
                    page.locator("table svg").count() > 0
                ), "Saved Bloomberg data must draw real trends"
                page.screenshot(path=str(output / "desktop.png"), full_page=False)

                seven = page.get_by_role("region", name="七市場商品表現")
                credit = page.get_by_role("region", name="Credit 市場表現")
                expect(credit).to_have_count(0)
                markets = page.get_by_role("navigation", name="商品市場")
                for country in (
                    "美國",
                    "英國",
                    "歐元區",
                    "德國",
                    "法國",
                    "義大利",
                    "西班牙",
                ):
                    markets.get_by_role("button", name=country, exact=True).click()
                    expect(
                        markets.get_by_role("button", name=country, exact=True)
                    ).to_have_attribute("aria-pressed", "true")
                    assert seven.locator("tbody tr").count() >= 10
                categories = page.get_by_role("navigation", name="商品分類")
                markets.get_by_role("button", name="美國", exact=True).click()
                categories.get_by_role("button", name="利率", exact=True).click()
                rate_tabs = seven.locator(".desk-panel").get_by_role(
                    "tablist", name="利率商品"
                )
                labels = ("公債殖利率", "IRS／OIS 交換利率", "Swap Spread 交換利差")
                expect(
                    rate_tabs.get_by_role("tab", name=labels[0], exact=True)
                ).to_have_attribute("aria-selected", "true")
                for label in labels:
                    rate_tabs.get_by_role("tab", name=label, exact=True).click()
                    expect(
                        page.get_by_role("tabpanel", name=label, exact=True)
                    ).to_be_visible()
                    expect(seven.locator("table")).to_have_count(1)
                    expect(seven.locator("tbody tr")).to_have_count(8)
                    expect(
                        seven.get_by_role("heading", name=label, exact=True)
                    ).to_be_visible()
                    for other in labels:
                        if other != label:
                            expect(
                                seven.get_by_role("heading", name=other, exact=True)
                            ).to_have_count(0)
                rate_tabs.get_by_role("tab", name=labels[2], exact=True).press(
                    "ArrowRight"
                )
                expect(
                    rate_tabs.get_by_role("tab", name=labels[0], exact=True)
                ).to_be_focused()
                rate_tabs.get_by_role("tab", name=labels[0], exact=True).press("End")
                expect(
                    rate_tabs.get_by_role("tab", name=labels[2], exact=True)
                ).to_have_attribute("aria-selected", "true")
                for market, source in (
                    ("美國", "USD SOFR OIS"),
                    ("英國", "GBP SONIA OIS"),
                    ("歐元區", "DE 公債"),
                    ("法國", "FR 公債"),
                ):
                    markets.get_by_role("button", name=market, exact=True).click()
                    categories.get_by_role("button", name="利率", exact=True).click()
                    expect(
                        rate_tabs.get_by_role("tab", name=labels[2], exact=True)
                    ).to_have_attribute("aria-selected", "true")
                    expect(
                        seven.get_by_role(
                            "heading", name="Swap Spread 交換利差", exact=True
                        )
                    ).to_be_visible()
                    expect(seven.locator("table")).to_have_count(1)
                    spreads = seven.locator("table").last
                    expect(spreads.locator("tbody tr")).to_have_count(8)
                    expect(spreads.locator("tbody")).to_contain_text(source)
                page.set_viewport_size({"width": 390, "height": 844})
                rate_tabs.get_by_role("tab", name=labels[1], exact=True).click()
                expect(seven.locator("table")).to_have_count(1)
                rate_tabs.get_by_role("tab", name=labels[2], exact=True).click()
                page.screenshot(
                    path=str(output / "rates-tabs-mobile.png"), full_page=False
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                page.set_viewport_size({"width": 1512, "height": 1080})
                markets.get_by_role("button", name="德國", exact=True).click()
                categories.get_by_role("button", name="股市", exact=True).click()
                expect(
                    seven.get_by_role(
                        "heading", name="Swap Spread 交換利差", exact=True
                    )
                ).to_have_count(0)
                expect(rate_tabs).to_have_count(0)
                expect(
                    page.get_by_role("rowheader", name="DAX", exact=False)
                ).to_be_visible()
                assert seven.locator("tbody tr").count() == 1
                categories.get_by_role("button", name="匯市", exact=True).click()
                expect(
                    page.get_by_text("1 EUR = USD；上升代表歐元對美元升值", exact=True)
                ).to_be_visible()
                assert seven.locator("tbody tr").count() == 2

                categories.get_by_role("button", name="利率", exact=True).click()
                expect(
                    rate_tabs.get_by_role("tab", name=labels[2], exact=True)
                ).to_have_attribute("aria-selected", "true")
                markets.get_by_role("button", name="歐元區", exact=True).click()
                rate_tabs.get_by_role("tab", name=labels[0], exact=True).click()
                expect(seven.locator("table")).to_have_count(0)
                expect(
                    seven.get_by_text(
                        "此市場尚無此類商品，請切換利率分頁或市場。", exact=True
                    )
                ).to_be_visible()
                categories.get_by_role("button", name="匯市", exact=True).click()

                with patch(
                    "backend.market.bloomberg_client.connection_status",
                    return_value={
                        "connected": False,
                        "message": "Test Terminal disconnected",
                        "errors": ["Test Terminal disconnected"],
                    },
                ):
                    page.get_by_role(
                        "button", name="更新 Bloomberg 行情", exact=True
                    ).click()
                    expect(
                        page.get_by_text(
                            "Bloomberg 尚未連線；目前顯示已保存的行情。", exact=False
                        )
                    ).to_be_visible(timeout=15000)
                    expect(
                        page.get_by_role(
                            "button", name="更新 Bloomberg 行情", exact=True
                        )
                    ).to_be_enabled()
                expect(
                    page.get_by_text(
                        "Bloomberg 尚未連線；目前顯示已保存的行情。", exact=False
                    )
                ).to_contain_text("Test Terminal disconnected")

                def recovered(job_id, payload):
                    from backend.market.bloomberg_client import update_job

                    update_job(job_id, "success", 1, "Test recovered", {})

                with patch(
                    "backend.api.http_server.run_refresh", side_effect=recovered
                ):
                    page.get_by_role(
                        "button", name="更新 Bloomberg 行情", exact=True
                    ).click()
                    expect(page.get_by_text("行情更新完成", exact=True)).to_be_visible(
                        timeout=15000
                    )
                    expect(
                        page.get_by_role(
                            "button", name="更新 Bloomberg 行情", exact=True
                        )
                    ).to_be_enabled()
                assert seven.locator("tbody tr").count() == 2

                # Credit belongs to the selected market, using one category after FX.
                assert categories.get_by_role("button").all_text_contents() == [
                    "全部商品",
                    "利率",
                    "股市",
                    "匯市",
                    "Credit",
                    "FX Swap 市場",
                ]
                categories.get_by_role("button", name="Credit", exact=True).click()
                for market, heading, count in (
                    ("美國", "美國 Credit", 5),
                    ("英國", "英國 Credit", 2),
                    ("歐元區", "歐洲 Credit", 6),
                    ("德國", "德國（歐洲指數） Credit", 6),
                    ("法國", "法國（歐洲指數） Credit", 6),
                    ("義大利", "義大利（歐洲指數） Credit", 6),
                    ("西班牙", "西班牙（歐洲指數） Credit", 6),
                ):
                    markets.get_by_role("button", name=market, exact=True).click()
                    expect(
                        credit.get_by_role("heading", name=heading + " 市場表現")
                    ).to_be_visible()
                    assert credit.locator("tbody tr").count() == count
                    expect(seven).to_have_count(0)
                    expect(markets).to_be_visible()
                    expect(
                        categories.get_by_role("button", name="Credit", exact=True)
                    ).to_have_attribute("aria-pressed", "true")
                markets.get_by_role("button", name="英國", exact=True).click()
                expect(
                    credit.get_by_role("button", name="CDX／iTraxx", exact=True)
                ).to_have_count(0)
                markets.get_by_role("button", name="歐元區", exact=True).click()
                credit.get_by_role("button", name="公司債利差 OAS", exact=True).click()
                assert credit.locator("tbody tr").count() == 2
                expect(credit.locator("tbody")).to_contain_text("EUR")
                expect(credit.locator("tbody")).to_contain_text("bp")
                page.screenshot(
                    path=str(output / "credit-desktop.png"), full_page=False
                )
                credit.get_by_role("button", name="CDX／iTraxx", exact=True).click()
                assert credit.locator("tbody tr").count() == 2
                expect(credit.locator("tbody")).to_contain_text("iTraxx")
                credit.get_by_role("button", name="公司債總報酬", exact=True).click()
                assert credit.locator("tbody tr").count() == 2
                expect(credit.locator("tbody")).to_contain_text("%")
                assert credit.locator("table svg").count() == 8
                markets.get_by_role("button", name="全部市場", exact=True).click()
                expect(credit).to_have_count(3)
                assert credit.locator("tbody tr").count() == 13
                for region in ("美國 Credit", "歐洲 Credit", "英國 Credit"):
                    expect(
                        page.get_by_role("heading", name=region + " 市場表現")
                    ).to_be_visible()
                markets.get_by_role("button", name="美國", exact=True).click()
                expect(credit).to_have_count(1)
                assert credit.locator("tbody tr").count() == 5
                expect(credit.locator("tbody")).not_to_contain_text("EUR")
                expect(credit.locator("tbody")).not_to_contain_text("GBP")
                categories.get_by_role("button", name="匯市", exact=True).click()
                expect(credit).to_have_count(0)
                expect(
                    markets.get_by_role("button", name="美國", exact=True)
                ).to_have_attribute("aria-pressed", "true")
                assert seven.locator("tbody tr").count() == 2
                categories.get_by_role("button", name="Credit", exact=True).click()

                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(path=str(output / "mobile.png"), full_page=False)
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Tables must scroll inside their panel on mobile"
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=str(output / "credit-mobile.png"), full_page=False)
                page.set_viewport_size({"width": 1512, "height": 1080})
                categories.get_by_role(
                    "button", name="FX Swap 市場", exact=True
                ).click()
                fx = page.get_by_role("region", name="FX Swap 市場", exact=True)
                expect(seven).to_have_count(0)
                expect(credit).to_have_count(0)
                expect(fx.locator("tbody tr")).to_have_count(30)
                row = fx.get_by_role("row").filter(
                    has=page.get_by_role(
                        "rowheader", name="USD/JPY FX Swap 1M", exact=False
                    )
                )
                expect(row).to_contain_text("-95.00 點")
                expect(row).to_contain_text("+5.00 點")
                expect(row).not_to_contain_text("+5.00 %")
                assert row.locator("svg").count() > 0
                pair = fx.get_by_role("combobox", name="FX Swap 幣對")
                pair.select_option("USD/JPY")
                expect(fx.locator("tbody tr")).to_have_count(5)
                for market, currency in (
                    ("英國", "GBP/USD"),
                    ("歐元區", "EUR/USD"),
                    ("德國", "EUR/USD"),
                    ("法國", "EUR/USD"),
                    ("義大利", "EUR/USD"),
                    ("西班牙", "EUR/USD"),
                ):
                    markets.get_by_role("button", name=market, exact=True).click()
                    expect(pair).to_have_value("all")
                    expect(fx.locator("tbody tr")).to_have_count(5)
                    expect(fx.locator("tbody")).to_contain_text(currency)
                markets.get_by_role("button", name="全部市場", exact=True).click()
                expect(fx.locator("tbody tr")).to_have_count(30)
                payloads = []

                def refresh_fx(job_id, payload):
                    payloads.append(payload)
                    recovered(job_id, payload)

                with patch(
                    "backend.api.http_server.run_refresh", side_effect=refresh_fx
                ):
                    page.get_by_role(
                        "button", name="更新 FX Swap 行情", exact=True
                    ).click()
                    expect(page.get_by_text("行情更新完成", exact=True)).to_be_visible(
                        timeout=15000
                    )
                    expect(
                        page.get_by_role("button", name="更新 FX Swap 行情", exact=True)
                    ).to_be_enabled()
                assert payloads == [
                    {
                        "dataset": "products",
                        "retry_failed": True,
                        "asset_class": "fx_swap",
                    }
                ]
                page.screenshot(
                    path=str(output / "fx-swap-desktop.png"), full_page=False
                )
                pair.select_option("USD/JPY")
                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(
                    path=str(output / "fx-swap-mobile.png"), full_page=False
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                assert not errors, errors
                (output / "results.json").write_text(
                    json.dumps(
                        dict(
                            markets=7,
                            credit_regions={"US": 5, "EA": 6, "UK": 2},
                            periods=4,
                            fx_swap_instruments=30,
                            offline_refresh=True,
                            mobile=True,
                            errors=errors,
                        ),
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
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
