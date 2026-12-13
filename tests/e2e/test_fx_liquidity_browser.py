"""FX Swap liquidity page: research card link, live-point prefill and calculators."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import re
import threading
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import COUNTRY_DIR, ROOT
from backend.storage.sqlite_store import connect, init_databases


def main():
    init_databases()
    # Keep today's cached OIS from taking precedence over the fixture.
    day = date.today()
    while day.weekday() > 4:
        day -= timedelta(days=1)
    previous = day - timedelta(days=1 if day.weekday() else 3)
    series = "PRODUCT_FXSWAP_AUDUSD_3M"
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        # Keep the missing-1M assertion independent of saved local market data.
        conn.execute(
            "DELETE FROM observations WHERE series_id IN (?,?)",
            (series, "PRODUCT_FXSWAP_AUDUSD_1M"),
        )
        conn.executemany(
            "INSERT INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
            [
                (
                    series,
                    d.isoformat(),
                    v,
                    "bloomberg",
                    "fx-liquidity-fixture",
                    d.isoformat(),
                )
                for d, v in ((previous, -8.5), (day, -7.05))
            ],
        )
        conn.executemany(
            """INSERT OR REPLACE INTO observations
               (series_id, observation_date, value, source, source_run_id, received_at)
               VALUES(?, ?, ?, 'bloomberg', 'fx-curve-fixture', ?)""",
            [
                (f"PRODUCT_{key}", d.isoformat(), value, d.isoformat())
                for key, before, after in (
                    ("FXRATE_AUD_SPOT", 0.65, 0.65),
                    ("FXRATE_USD_3M", 4.0, 4.0),
                    ("FXRATE_AUD_3M", 4.11, 4.10),
                    ("FXRATE_AUD_1M", 4.0, 4.0),
                    ("FXRATE_USD_6M", 4.2, 4.2),
                    ("FXRATE_AUD_6M", 4.3, 4.3),
                    ("FXSWAP_AUDUSD_6M", -6.0, -5.5),
                )
                for d, value in ((previous, before), (day, after))
            ],
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs/qa/fx-liquidity"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport={"width": 1512, "height": 1080})
            page.on("pageerror", lambda e: errors.append(str(e)))

            def proxy(route):
                parsed = urlparse(route.request.url)
                response = route.fetch(
                    url=base
                    + parsed.path
                    + ("?" + parsed.query if parsed.query else ""),
                    timeout=180000,
                )
                try:
                    route.fulfill(response=response)
                except PlaywrightError:
                    # The app aborts superseded requests when switching views.
                    pass

            page.route("**/api/**", proxy)
            try:
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role("button", name="商品反應", exact=True).first.click()
                page.get_by_role("navigation", name="商品分類", exact=True).get_by_role(
                    "button", name="FX Swap 市場", exact=True
                ).click()
                fx = page.get_by_role("region", name="FX Swap 市場", exact=True)
                expect(fx.locator("tbody tr")).to_have_count(30, timeout=60000)
                expect(fx).to_contain_text("USD/SGD 的本幣位於報價後端")
                note = fx.get_by_role("complementary", name="FX Swap 研究重點")
                expect(note).to_contain_text("EUR Desk 快速判讀")
                pair = fx.get_by_role("combobox", name="FX Swap 幣對")
                pair.select_option("AUD/USD")
                expect(fx.locator("tbody tr")).to_have_count(5)
                expect(note).to_contain_text("AUD Desk 快速判讀")
                row = fx.get_by_role("row").filter(
                    has=page.get_by_role(
                        "rowheader", name="AUD/USD FX Swap 3M", exact=False
                    )
                )
                expect(row).to_contain_text("-7.05 點")
                expect(row).to_contain_text("+1.45 點")
                pair.select_option("USD/JPY")
                expect(fx.get_by_role("complementary")).to_have_count(0)
                pair.select_option("AUD/USD")
                page.screenshot(path=str(output / "products-note.png"))
                note.get_by_role(
                    "button", name="開啟 FX Swap 流動性 ›", exact=True
                ).click()
                expect(
                    page.get_by_role("heading", name="FX Swap", level=1, exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role("heading", name="AUD/USD", exact=True)
                ).to_be_visible()
                tabs = page.get_by_role("tablist", name="FX Swap 流動性分頁")
                expect(
                    page.get_by_text("參考資料補充 · AUD/USD", exact=True)
                ).to_be_visible()
                tabs.get_by_role("tab", name="XCCY 資金框架", exact=True).click()
                expect(
                    page.get_by_role(
                        "heading", name="三支柱：美元需求如何進入 FX Swap？"
                    )
                ).to_be_visible()
                expect(page.get_by_text("3 · USD Avenue", exact=True)).to_be_visible()
                page.screenshot(path=str(output / "xccy-framework.png"), full_page=True)
                # Arrow navigation activates the adjacent tab and keeps ARIA linked.
                tabs.get_by_role("tab", name="XCCY 資金框架", exact=True).press(
                    "ArrowRight"
                )
                seasonal = page.get_by_role("tabpanel", name="2027 季節性", exact=True)
                expect(
                    tabs.get_by_role("tab", name="2027 季節性", exact=True)
                ).to_be_focused()
                expect(seasonal.get_by_label("季節性幣別")).to_have_value("AUD")
                for currency in ["EUR", "JPY", "GBP", "CAD", "CHF", "AUD"]:
                    seasonal.get_by_label("季節性幣別").select_option(currency)
                    expect(seasonal.locator("tbody tr")).to_have_count(12)
                    expect(
                        seasonal.get_by_role("region", name=f"{currency} 季節性方向表")
                    ).to_be_visible()
                aud_january = seasonal.get_by_role("row").filter(
                    has=page.get_by_role("rowheader", name="2027/01", exact=True)
                )
                expect(aud_january.locator("td").nth(0)).to_have_text("↓ 下行")
                expect(aud_january.locator("td").nth(1)).to_have_text("↓ 下行")
                expect(aud_january.locator("td").nth(2)).to_have_text("↑ 上行")
                seasonal.get_by_label("季節性月份").select_option("5")
                expect(seasonal.locator("tbody tr")).to_have_count(1)
                expect(
                    seasonal.get_by_role("row").filter(
                        has=page.get_by_role("rowheader", name="2027/05", exact=True)
                    )
                ).to_contain_text("年度繳稅")
                seasonal.get_by_label("季節性月份").select_option("all")
                page.screenshot(
                    path=str(output / "xccy-seasonality.png"), full_page=True
                )
                page.evaluate("document.documentElement.classList.add('dark')")
                page.screenshot(path=str(output / "xccy-dark.png"), full_page=True)
                page.evaluate("document.documentElement.classList.remove('dark')")
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.screenshot(path=str(output / "xccy-mobile.png"), full_page=True)
                table_region = seasonal.get_by_role("region", name="AUD 季節性方向表")
                table_region.focus()
                table_region.press("ArrowRight")
                page.wait_for_function(
                    "document.querySelector('[aria-label=\"AUD 季節性方向表\"]').scrollLeft > 0"
                )
                table_region.evaluate(
                    "element => element.scrollLeft = element.scrollWidth"
                )
                page.screenshot(
                    path=str(output / "xccy-mobile-catalysts.png"), full_page=True
                )
                for currency in ["NZD", "SGD"]:
                    seasonal.get_by_label("季節性幣別").select_option(currency)
                    expect(seasonal.get_by_role("status")).to_contain_text(
                        f"{currency}：原報告未提供"
                    )
                    expect(seasonal.locator("table")).to_have_count(0)
                page.set_viewport_size({"width": 1512, "height": 1080})
                tabs.get_by_role("tab", name="五幣對總覽", exact=True).click()
                page.get_by_role("tabpanel").get_by_role(
                    "button", name=re.compile("^NZD")
                ).click()
                page.get_by_role(
                    "button", name="查看 NZD 2027 季節性", exact=True
                ).click()
                expect(page.get_by_label("季節性幣別")).to_have_value("NZD")
                expect(
                    page.get_by_role("tabpanel").get_by_role("status")
                ).to_contain_text("NZD：原報告未提供")
                tabs.get_by_role("tab", name="五幣對總覽", exact=True).click()
                page.get_by_role("tabpanel").get_by_role(
                    "button", name=re.compile("^AUD")
                ).click()
                tabs.get_by_role("tab", name="CIP 定價試算", exact=True).click()
                expect(page.get_by_text("一致", exact=True)).to_have_count(5)
                tabs.get_by_role("tab", name="Local Funding Basis", exact=True).click()
                expect(page.get_by_label("報價 points（pips）")).to_have_value("-7.05")
                expect(page.get_by_text("Bloomberg AUD/USD FX Swap 3M")).to_be_visible()
                # Report teaching OIS reproduces the fair -7.05 → zero basis.
                expect(page.get_by_text("+0.0 bp", exact=True)).to_be_visible()
                page.get_by_label("報價 points（pips）").fill("-12.05")
                expect(page.get_by_text("+31.6 bp", exact=True)).to_be_visible()
                page.get_by_label("Basis 天期").select_option("1M")
                expect(page.get_by_text("尚無 Bloomberg 遠期點")).to_be_visible()
                tabs.get_by_role("tab", name="Turn Premium", exact=True).click()
                expect(page.get_by_text("跨年資金 premium")).to_be_visible()
                tabs.get_by_role("tab", name="每日監控 · 情境診斷", exact=True).click()
                expect(page.get_by_text("AUD basis ↑、USD Repo 正常")).to_be_visible()
                expect(page.get_by_text("GBP GC−SONIA ↑、FX basis 穩定")).to_have_count(
                    0
                )
                tabs.get_by_role("tab", name="晨會摘要模板", exact=True).click()
                brief = page.get_by_label("晨會摘要", exact=True)
                expect(brief).to_have_value(re.compile("USD/SGD：1M points"))
                curves = page.get_by_role("region", name="各幣別利率曲線")
                expect(curves.get_by_role("figure")).to_have_count(6)
                aud = curves.get_by_role("figure", name="AUD 利率曲線")
                expect(aud.locator(".recharts-line-curve")).to_have_count(2)
                implied = aud.get_by_role("row", name=re.compile("^Implied"))
                expect(implied.locator("td").nth(1)).to_have_text("——")
                expect(implied.locator("td").nth(2)).to_have_text("4.500-9.2")
                expect(aud.locator("tbody tr").last.locator("td").nth(2)).to_have_text(
                    "+40.0"
                )
                curves.get_by_label("USD 隱含利率來源幣對").select_option("AUD/USD")
                usd = curves.get_by_role("figure", name="USD 利率曲線")
                expect(
                    usd.locator("tbody tr").first.locator("td").nth(2)
                ).to_contain_text("3.606")
                choices = page.get_by_role("group", name="晨會幣對")
                choices.get_by_role("button", name="AUD/USD").click()
                expect(curves.get_by_role("figure")).to_have_count(2)
                expect(usd).to_contain_text("AUD/USD")
                expect(curves.get_by_role("combobox")).to_have_count(0)
                page.screenshot(path=str(output / "liquidity-desktop.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                expect(aud.get_by_role("table")).to_be_visible()
                choices.get_by_role("button", name="全部五組").click()
                expect(curves.get_by_role("figure")).to_have_count(6)
                page.screenshot(path=str(output / "liquidity-mobile.png"))
                assert not errors, errors
                (output / "results.json").write_text(
                    json.dumps(
                        dict(
                            fx_swap_rows=30,
                            desk_note=True,
                            cross_link=True,
                            cip_matches=5,
                            basis_prefill=-7.05,
                            mobile=True,
                            xccy_framework=True,
                            seasonal_currencies=6,
                            seasonal_month_filter=True,
                            uncovered_currencies=["NZD", "SGD"],
                            xccy_keyboard_dark_mobile=True,
                            errors=errors,
                        ),
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            finally:
                page.unroute_all(behavior="ignoreErrors")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
