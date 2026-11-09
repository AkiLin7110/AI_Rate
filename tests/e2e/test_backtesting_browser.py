"""Exercise the dashboard research flow with isolated saved history."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import re
import threading
from copy import deepcopy
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market.product_reactions import (
    product_instruments,
    swap_spread_instruments,
)
from backend.market.relative_value import derived_instruments
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    # Apply the same schema migrations as normal API startup to the isolated copy.
    from backend.storage.sqlite_store import init_databases

    init_databases()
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
    history = []
    histories = {"US_TEST": history}

    def saved_history(country, series_id):
        return histories.get(series_id, [])

    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    errors = []
    legacy_response = False
    large_scan = False
    try:
        with (
            patch("backend.market.backtesting.catalog", return_value=items),
            patch("backend.market.backtesting._history", side_effect=saved_history),
            patch(
                "backend.market.backtesting.review_reasons",
                return_value={
                    "status": "research_hypotheses",
                    "as_of": "2026-01-07",
                    "persistence": "unresolved",
                    "report_count": 1,
                    "evidence": [
                        {
                            "report_id": "scenario-source",
                            "report_title": "測試原文：原因與持續性",
                            "source_name": "Isolated research",
                            "source_url": "https://example.org/research",
                            "published_date": "2026-01-01",
                            "market": "US",
                            "factors": ["成長／就業"],
                            "quote": "US equity earnings remain supported by persistent growth until policy changes.",
                            "page": 2,
                            "duration_quotes": [
                                "Persistent growth until policy changes."
                            ],
                        }
                    ],
                },
            ),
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
                    if (
                        legacy_response or large_scan
                    ) and parsed.path == "/api/backtests/run":
                        body = response.json()
                        if legacy_response:
                            for row in body["results"]:
                                row.pop("normal", None)
                        if large_scan:
                            template = body["results"][0]
                            body["results"] = []
                            for i in range(30):
                                row = deepcopy(template)
                                row["instrument"].update(
                                    series_id=f"FOCUS_{i:02d}",
                                    name=f"Focus Product {i:02d}",
                                )
                                row["normal"].update(
                                    status="ok",
                                    age_days=0,
                                    z_score=3 if i < 12 else 1,
                                    mean=4.0,
                                    lower=3.9,
                                    upper=4.1,
                                    deviation_bp=30,
                                    percentile=95,
                                )
                                row["story"] = dict(
                                    status="leads" if i % 2 == 0 else "no_match",
                                    as_of="2026-01-31",
                                    leads=(
                                        [
                                            dict(
                                                report_id=f"lead-{i}",
                                                report_title="Inflation story",
                                                source_name="Story Source",
                                                source_url="https://example.org/story",
                                                published_date="2026-01-29",
                                                market="US",
                                                factors=["通膨／薪資"],
                                            )
                                        ]
                                        if i % 2 == 0
                                        else []
                                    ),
                                )
                                if i == 0:
                                    row["signal"] = None
                                body["results"].append(row)
                        route.fulfill(status=200, json=body)
                    else:
                        route.fulfill(response=response)

                page.route("**/api/**", route_api)
                page.goto(base, wait_until="domcontentloaded")
                page.get_by_role("button", name="回測與機會", exact=True).filter(
                    visible=True
                ).first.click()
                run = page.get_by_role("button", name="執行回測與機會掃描", exact=True)

                def run_and_expand():
                    run.click()
                    summary = page.locator("summary").filter(
                        has_text="展開完整回測與本金模擬"
                    )
                    expect(summary).to_have_count(1)
                    if summary.locator("..").get_attribute("open") is None:
                        summary.click()

                def table_contents():
                    collected = []
                    while True:
                        collected.extend(
                            [
                                row.locator("td").all_text_contents()
                                for row in page.get_by_role("tabpanel")
                                .locator("tbody tr")
                                .all()
                            ]
                        )
                        next_page = page.get_by_role(
                            "button", name="下一頁", exact=True
                        )
                        if next_page.is_disabled():
                            break
                        next_page.click()
                    previous = page.get_by_role("button", name="上一頁", exact=True)
                    while previous.is_enabled():
                        previous.click()
                    return collected

                expect(
                    page.get_by_text(
                        "已使用既有行情載入預設分析；修改條件後，按「執行回測與機會掃描」更新結果。",
                        exact=True,
                    )
                ).to_be_visible()
                expect(run).to_be_enabled()
                expect(page.get_by_label("歷史利率 CSV", exact=True)).to_have_count(0)
                page.get_by_label("開始日期", exact=True).fill("2026-01-01")
                page.get_by_label("結束日期", exact=True).fill("2026-01-31")
                page.get_by_label("回看筆數", exact=True).fill("2")
                page.get_by_label("持有筆數", exact=True).fill("2")
                advanced = page.get_by_text(
                    "進階設定 · 正常水準、門檻與成本", exact=True
                )
                expect(
                    page.get_by_label("觸發門檻（bp）", exact=True)
                ).not_to_be_visible()
                advanced.click()
                page.get_by_label("觸發門檻（bp）", exact=True).fill("1")
                advanced.click()
                run_and_expand()
                expect(page.get_by_text("歷史資料不足", exact=True)).to_be_visible()
                expect(page.get_by_text("0 個商品可回測", exact=False)).to_be_visible()
                page.get_by_label("商品", exact=True).select_option("US_TEST")
                history.extend(
                    dict(
                        observation_date=f"2026-01-{i:02d}",
                        value=4 + i * 0.01,
                        source="bloomberg",
                    )
                    for i in range(1, 31)
                )
                # Entering the page must show saved-data analysis without a scan click.
                preview = browser.new_page()
                preview.route("**/api/**", route_api)
                preview.goto(base, wait_until="domcontentloaded")
                preview.get_by_role("button", name="回測與機會", exact=True).filter(
                    visible=True
                ).first.click()
                expect(
                    preview.get_by_text(
                        "已使用既有行情載入預設分析；修改條件後，按「執行回測與機會掃描」更新結果。",
                        exact=True,
                    )
                ).to_be_visible()
                expect(
                    preview.get_by_text("1 個商品可回測", exact=False)
                ).to_be_visible()
                preview.close()

                # A failed initial load still permits a normal manual retry.
                retry_page = browser.new_page()
                fail_initial = True

                def retry_route(route):
                    nonlocal fail_initial
                    if (
                        fail_initial
                        and urlparse(route.request.url).path == "/api/backtests/run"
                    ):
                        fail_initial = False
                        route.fulfill(status=503, json={"error": "測試預載失敗"})
                    else:
                        route_api(route)

                retry_page.route("**/api/**", retry_route)
                retry_page.goto(base, wait_until="domcontentloaded")
                retry_page.get_by_role("button", name="回測與機會", exact=True).filter(
                    visible=True
                ).first.click()
                expect(
                    retry_page.get_by_role("alert").filter(has_text="測試預載失敗")
                ).to_be_visible()
                retry_page.get_by_role(
                    "button", name="執行回測與機會掃描", exact=True
                ).click()
                expect(
                    retry_page.get_by_text("1 個商品可回測", exact=False)
                ).to_be_visible()
                retry_page.close()
                large_scan = True
                run.click()
                expect(page.get_by_role("tabpanel").locator("tbody tr")).to_have_count(
                    10
                )
                expect(
                    page.get_by_text("Focus Product 00", exact=False)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                summary = page.locator("summary").filter(
                    has_text="展開完整回測與本金模擬"
                )
                assert summary.locator("..").get_attribute("open") is None
                page.get_by_role("button", name="下一頁", exact=True).click()
                expect(
                    page.get_by_role("status").filter(has_text="顯示")
                ).to_contain_text("11–20 / 30")
                page.get_by_role("button", name="研究 × 異常", exact=True).click()
                expect(page.get_by_role("tabpanel").locator("tbody tr")).to_have_count(
                    6
                )
                expect(
                    page.get_by_role("button", name="下一頁", exact=True)
                ).to_be_disabled()
                row_button = (
                    page.get_by_role("tabpanel")
                    .locator("tbody tr")
                    .last.get_by_role("button")
                )
                row_button.scroll_into_view_if_needed()
                before_selection = page.evaluate("window.scrollY")
                row_button.click()
                assert (
                    abs(page.evaluate("window.scrollY") - before_selection) < 2
                ), "Row selection jumped away from scan"
                brief = page.get_by_role("complementary", name="選取商品重點")
                expect(brief).to_contain_text("Focus Product 10")
                expect(brief).to_contain_text("原文待核對")
                expect(brief).to_contain_text("Story Source · 2026-01-29")
                expect(
                    brief.get_by_role("link", name="Inflation story")
                ).to_have_attribute("href", "https://example.org/story")
                page.get_by_role("button", name="全部商品", exact=True).click()
                page.get_by_label("搜尋回測結果", exact=True).fill("Story Source")
                expect(
                    page.get_by_role("status").filter(has_text="顯示")
                ).to_contain_text("1–10 / 15")
                page.get_by_label("搜尋回測結果", exact=True).fill("")
                for tab_name in ["偏離掃描", "機會觀察", "績效排行"]:
                    page.get_by_role("tab", name=tab_name).click()
                    expect(
                        page.get_by_role("tabpanel").locator("tbody tr")
                    ).to_have_count(10)
                page.get_by_role("tab", name="機會觀察").click()
                page.get_by_label("市場重點摘要", exact=True).get_by_role(
                    "button"
                ).filter(has_text="研究 × 異常行情").click()
                expect(page.get_by_role("tab", name="偏離掃描")).to_have_attribute(
                    "aria-selected", "true"
                )
                expect(page.get_by_role("tabpanel").locator("tbody tr")).to_have_count(
                    6
                )
                expect(
                    page.get_by_role("tabpanel").locator("tbody tr").first
                ).to_contain_text("Focus Product 00")
                page.get_by_role("button", name="全部商品", exact=True).click()
                page.get_by_role("tablist").scroll_into_view_if_needed()
                page.screenshot(path=str(ROOT / "tmp" / "backtest-story-workbench.png"))
                large_scan = False
                run_and_expand()
                expect(page.get_by_role("tabpanel")).to_have_count(1)
                page.get_by_role("tab", name="績效排行").click()
                expect(page.get_by_text("商品績效排行", exact=True)).to_be_visible()
                page.get_by_role("tab", name="機會觀察").click()
                expect(
                    page.get_by_text("做空存續期間（利率上升）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                expect(page.get_by_text("來源：Bloomberg", exact=False)).to_be_visible()
                expect(page.get_by_label("累積損益曲線")).to_be_visible()
                expect(
                    page.get_by_label("累積損益曲線", exact=True).locator(
                        "svg.recharts-surface"
                    )
                ).to_be_visible()
                fixed_market = page.get_by_label("行情與進出場訊號圖", exact=True)
                expect(
                    fixed_market.locator('[data-trade-event="entry"]').first
                ).to_be_visible()
                expect(
                    fixed_market.locator('[data-trade-event="exit"]').first
                ).to_be_visible()
                short_entry = fixed_market.locator('[data-trade-event="entry"]').first
                expect(short_entry).to_have_attribute("data-trade-side", "short")
                short_shape = [
                    float(value)
                    for value in re.findall(
                        r"-?\d+(?:\.\d+)?",
                        short_entry.locator("path").first.get_attribute("d"),
                    )
                ]
                assert (
                    short_shape[1] > short_shape[3]
                ), "Short entry must point downward"
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-desktop.png"), full_page=True
                )
                page.get_by_label("策略", exact=True).select_option("mean_reversion")
                run_and_expand()
                expect(
                    page.get_by_text("本次結果 · 利率均值回歸", exact=True)
                ).to_be_visible()
                page.get_by_role("tab", name="機會觀察").click()
                expect(
                    page.get_by_text("做多存續期間（利率下跌）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                long_entry = (
                    page.get_by_label("行情與進出場訊號圖", exact=True)
                    .locator('[data-trade-event="entry"]')
                    .first
                )
                expect(long_entry).to_have_attribute("data-trade-side", "long")
                long_shape = [
                    float(value)
                    for value in re.findall(
                        r"-?\d+(?:\.\d+)?",
                        long_entry.locator("path").first.get_attribute("d"),
                    )
                ]
                assert long_shape[1] < long_shape[3], "Long entry must point upward"
                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.get_by_label("累積損益曲線")).to_be_visible()
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Mobile results overflow horizontally"
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-mobile.png"), full_page=True
                )
                page.set_viewport_size({"width": 390, "height": 844})
                expect(
                    page.get_by_role("heading", name="回測與機會", exact=True).last
                ).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Mobile page overflows horizontally"

                bases = []
                for country, tenor, values in [
                    ("US", "10Y", [r["value"] for r in history]),
                    ("US", "2Y", [3] * len(history)),
                    ("DE", "10Y", [2] * len(history)),
                ]:
                    key = f"PRODUCT_{country}_GOVT_{tenor}"
                    bases.append(
                        dict(
                            series_id=key,
                            country=country,
                            tenor=tenor,
                            asset_class="cash",
                            name=f"{country} 公債 {tenor}",
                            ticker=key,
                            points=len(history),
                            first_date="2026-01-01",
                            last_date="2026-01-30",
                        )
                    )
                    histories[key] = [
                        {**row, "value": value} for row, value in zip(history, values)
                    ]
                baskets = derived_instruments(bases, saved_history)
                items.extend([*bases, *baskets])
                extra_ids = [
                    "PRODUCT_US_EQUITY",
                    "PRODUCT_GBPUSD",
                    "PRODUCT_CREDIT_USD_IG_OAS",
                    "PRODUCT_CREDIT_USD_IG_TOTAL_RETURN",
                    "PRODUCT_USD_IRS_10Y",
                ]
                for source in product_instruments():
                    if source["series_id"] not in extra_ids:
                        continue
                    kind = {"cash": "yield", "irs": "yield"}.get(
                        source["asset_class"], source["asset_class"]
                    )
                    items.append(
                        {
                            **source,
                            "kind": kind,
                            "display_unit": source["unit"],
                            "countries": [source["country"]],
                            "points": len(history),
                        }
                    )
                    values = (
                        [r["value"] * 1000 for r in history]
                        if source["unit"] == "index"
                        else (
                            [100 + i for i in range(1, len(history) + 1)]
                            if source["unit"] == "bp"
                            else (
                                [1 + i * 0.01 for i in range(1, len(history) + 1)]
                                if source["unit"] == "fx"
                                else [4] * len(history)
                            )
                        )
                    )
                    histories[source["series_id"]] = [
                        {**row, "value": value} for row, value in zip(history, values)
                    ]
                swap = next(
                    x
                    for x in swap_spread_instruments()
                    if x["series_id"] == "PRODUCT_US_SWAP_SPREAD_10Y"
                )
                items.append(
                    {
                        **swap,
                        "kind": "swap_spread",
                        "display_unit": "bp",
                        "countries": ["US"],
                    }
                )
                page.reload(wait_until="domcontentloaded")
                page.get_by_role("button", name="回測與機會", exact=True).filter(
                    visible=True
                ).first.click()
                expect(run).to_be_enabled()
                page.get_by_text("進階設定 · 正常水準、門檻與成本", exact=True).click()
                page.get_by_label("開始日期", exact=True).fill("2026-01-01")
                page.get_by_label("結束日期", exact=True).fill("2026-01-31")
                page.get_by_label("回看筆數", exact=True).fill("2")
                page.get_by_label("Normal Level 樣本筆數", exact=True).fill("2")
                page.get_by_label("觸發門檻（bp）", exact=True).fill("1")
                run_and_expand()
                scan_tab = page.get_by_role("tab", name="偏離掃描")
                expect(scan_tab).to_have_attribute("aria-selected", "true")
                expect(page.get_by_role("tabpanel")).to_have_count(1)
                sort = page.get_by_label("結果排序方式", exact=True)
                sort.select_option("name")
                names = page.get_by_role("tabpanel").locator("tbody tr td:first-child")
                ascending = [cells[0] for cells in table_contents()]
                assert len(ascending) > 4, ascending
                page.get_by_role("button", name="改為降冪排序", exact=True).click()
                expect(names.first).to_have_text(ascending[-1])
                assert [cells[0] for cells in table_contents()] == list(
                    reversed(ascending)
                )
                scan_tab.focus()
                scan_tab.press("ArrowRight")
                expect(page.get_by_role("tab", name="機會觀察")).to_be_focused()
                expect(sort).to_have_value("attention")
                page.get_by_role("tab", name="機會觀察").press("ArrowRight")
                expect(page.get_by_role("tab", name="績效排行")).to_be_focused()
                expect(sort).to_have_value("net_bp")
                rows = table_contents()
                groups = []
                values = {}
                for cells in rows:
                    if cells[4] == "—":
                        continue
                    basis = cells[3]
                    groups.append(basis)
                    values.setdefault(basis, []).append(float(cells[4].split()[0]))
                assert len(set(groups)) == 2, groups
                assert (
                    len(
                        [
                            i
                            for i, group in enumerate(groups)
                            if not i or group != groups[i - 1]
                        ]
                    )
                    == 2
                )
                for series_values in values.values():
                    assert series_values == sorted(series_values, reverse=True)
                page.get_by_role("tab", name="績效排行").press("Home")
                expect(scan_tab).to_be_focused()
                expect(sort).to_have_value("name")
                expect(
                    page.get_by_role("button", name="改為升冪排序", exact=True)
                ).to_be_visible()
                search = page.get_by_label("搜尋回測結果", exact=True)
                search.fill("Test 10Y Yield")
                expect(names).to_have_count(1)
                names.get_by_role("button").click()
                expect(
                    page.get_by_role("complementary", name="選取商品重點")
                ).to_contain_text("Test 10Y Yield")
                summary = page.locator("summary").filter(
                    has_text="展開完整回測與本金模擬"
                )
                assert (
                    summary.locator("..").get_attribute("open") is None
                ), "Selecting a row must not expand or jump into full detail"
                page.get_by_role(
                    "button", name="查看完整回測與本金模擬", exact=True
                ).click()
                expect(
                    page.get_by_role(
                        "heading", name="Test 10Y Yield · 回測明細", exact=True
                    )
                ).to_be_visible()
                search.fill("no-matching-instrument")
                expect(names).to_have_count(0)
                expect(
                    page.get_by_text("沒有符合搜尋條件的商品。", exact=False)
                ).to_be_visible()
                page.get_by_role("button", name="清除搜尋", exact=True).click()
                expect(names).to_have_count(min(10, len(ascending)))
                page.set_viewport_size({"width": 390, "height": 844})
                for label in ["偏離掃描", "機會觀察", "績效排行"]:
                    page.get_by_role("tab", name=label).click()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), label
                page.set_viewport_size({"width": 1600, "height": 1100})
                scan_tab.click()
                page.get_by_role("tablist").scroll_into_view_if_needed()
                page.screenshot(path=str(ROOT / "tmp" / "backtest-sorting-desktop.png"))
                page.get_by_label("國家", exact=True).select_option("US")
                page.get_by_label("商品類別", exact=True).select_option("cross_country")
                spread = next(x for x in baskets if x["kind"] == "cross_country")
                # US is the second leg; the US country filter must still include it.
                page.get_by_label("商品", exact=True).select_option(spread["series_id"])
                page.get_by_label("開始日期", exact=True).fill("2026-01-01")
                page.get_by_label("結束日期", exact=True).fill("2026-01-31")
                page.get_by_label("Normal Level 樣本筆數", exact=True).fill("2")
                page.get_by_label("回看筆數", exact=True).fill("2")
                page.get_by_label("觸發門檻（bp）", exact=True).fill("1")
                run_and_expand()
                expect(
                    page.get_by_text("利差收窄（多 A／空 B）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "heading", name="Normal Level 與偏離原因", exact=True
                    )
                ).to_be_visible()
                expect(
                    page.get_by_text("-230.00 bp", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                expect(
                    page.get_by_role("heading", name="可驗證的數值分解", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role("heading", name="市場原因待驗證", exact=True)
                ).to_be_visible()
                expect(page.get_by_label("商品水準與 Normal Level")).to_be_visible()
                page.get_by_label("商品類別", exact=True).select_option("curve")
                expect(page.get_by_label("商品", exact=True)).to_have_value("all")
                run_and_expand()
                expect(
                    page.get_by_text("Curve 趨陡（空長端／多短端）", exact=True)
                    .filter(visible=True)
                    .first
                ).to_be_visible()
                expect(
                    page.get_by_text("130.00 bp", exact=True).filter(visible=True).first
                ).to_be_visible()
                expect(
                    page.get_by_text("Normal Level（歷史平均）", exact=True)
                ).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Relative value mobile results overflow"
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-relative-value-mobile.png"),
                    full_page=True,
                )
                page.set_viewport_size({"width": 1600, "height": 1100})
                page.screenshot(
                    path=str(ROOT / "tmp" / "backtest-relative-value-desktop.png"),
                    full_page=True,
                )
                assert not errors, errors
                for kind, series, level, direction in [
                    ("equity", "PRODUCT_US_EQUITY", "4300.00 點", "做多（報價上升）"),
                    (
                        "credit",
                        "PRODUCT_CREDIT_USD_IG_OAS",
                        "130.00 bp",
                        "利差擴大曝險",
                    ),
                    (
                        "credit",
                        "PRODUCT_CREDIT_USD_IG_TOTAL_RETURN",
                        "4300.00 點",
                        "做多（報價上升）",
                    ),
                    ("fx", "PRODUCT_GBPUSD", "1.3000", "做多（報價上升）"),
                    (
                        "swap_spread",
                        swap["series_id"],
                        "-30.00 bp",
                        "Swap Spread 下降（多 IRS／空公債久期）",
                    ),
                ]:
                    page.get_by_label("國家", exact=True).select_option("all")
                    page.get_by_label("商品類別", exact=True).select_option(kind)
                    page.get_by_label("商品", exact=True).select_option(series)
                    page.get_by_label("股匯／總報酬門檻（%）", exact=True).fill("0.1")
                    run_and_expand()
                    expect(
                        page.get_by_text(level, exact=True).filter(visible=True).first
                    ).to_be_visible()
                    expect(
                        page.get_by_text(direction, exact=True)
                        .filter(visible=True)
                        .first
                    ).to_be_visible()
                    expect(
                        page.get_by_role(
                            "heading",
                            name="商品反應 · Daily／Weekly／Monthly／3M",
                            exact=True,
                        )
                    ).to_be_visible()
                    expect(page.get_by_label("商品水準與 Normal Level")).to_be_visible()
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.wait_for_function(
                        "document.documentElement.scrollWidth <= window.innerWidth",
                        timeout=5000,
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), f"{kind} mobile results overflow"
                    if kind == "equity":
                        page.screenshot(
                            path=str(ROOT / "tmp" / "backtest-all-products-mobile.png"),
                            full_page=True,
                        )
                    page.set_viewport_size({"width": 1600, "height": 1100})
                assert not errors, errors
                # Separate capital scenario: initial + next-quote add + gap stop.
                histories["PRODUCT_US_EQUITY"] = [
                    {**row, "value": value}
                    for row, value in zip(
                        history, [90, 95, 100, 100, 110, 120, 60] + [60] * 23
                    )
                ]
                page.get_by_label("商品類別", exact=True).select_option("equity")
                page.get_by_label("商品", exact=True).select_option("PRODUCT_US_EQUITY")
                page.get_by_label("策略", exact=True).select_option("momentum")
                page.get_by_label("結束日期", exact=True).fill("2026-01-07")
                page.get_by_label("持有筆數", exact=True).fill("10")
                page.get_by_label("股匯／總報酬門檻（%）", exact=True).fill("1")
                page.get_by_label("股匯／總報酬來回成本（報酬 bp）", exact=True).fill(
                    "0"
                )
                run_and_expand()

                def run_capital_scenario():
                    page.get_by_role(
                        "button", name="查找原因與持續性證據", exact=True
                    ).click()
                    expect(
                        page.get_by_role(
                            "heading", name="測試原文：原因與持續性", exact=True
                        )
                    ).to_be_visible()
                    page.get_by_role("button", name="帶入判斷來源", exact=True).click()
                    page.get_by_text("02 · 設定原因判斷與本金模擬", exact=True).click()
                    simulate = page.get_by_role(
                        "button", name="模擬加碼與 bp 停損", exact=True
                    )
                    expect(simulate).to_be_disabled()
                    page.get_by_label("原因與持續性判斷", exact=True).fill(
                        "獲利與成長因素持續，已核對當時原文。"
                    )
                    page.get_by_label("原因失效條件", exact=True).fill(
                        "政策反向或資料遭撤回時失效。"
                    )
                    page.get_by_label("持續性結論", exact=True).select_option(
                        "continuing"
                    )
                    page.get_by_label("原因確認日", exact=True).fill("2026-01-01")
                    page.get_by_label("判斷有效至", exact=True).fill("2026-01-20")
                    page.get_by_label("初始投入本金", exact=True).fill("100")
                    add_bp = page.get_by_label(
                        "加碼最低 bp 變動（獲利方向）", exact=True
                    )
                    stop_bp = page.get_by_label(
                        "單筆含加碼 bp 停損（損失方向）", exact=True
                    )
                    expect(add_bp).to_have_value("")
                    expect(stop_bp).to_have_value("")
                    add_bp.fill("1000")
                    stop_bp.fill("2000")
                    page.get_by_role(
                        "checkbox", name="我已核對當時的原因", exact=False
                    ).check()
                    simulate.click()
                    expect(
                        page.get_by_label("本金加碼模擬結果", exact=True)
                    ).to_be_visible()

                run_capital_scenario()
                capital_results = page.get_by_label("本金加碼模擬結果", exact=True)
                expect(
                    capital_results.get_by_text("bp 停損", exact=True)
                ).to_be_visible()
                expect(
                    capital_results.get_by_text(
                        "本次門檻：獲利方向 1000 bp 加碼；損失方向 2000 bp 停損。",
                        exact=False,
                    )
                ).to_be_visible()
                expect(
                    capital_results.get_by_role("cell", name="-4500.00", exact=True)
                ).to_be_visible()
                expect(
                    capital_results.get_by_text("-45.00%", exact=True)
                ).to_be_visible()
                expect(
                    capital_results.get_by_text("加碼 2026-01-06", exact=False)
                ).to_be_visible()
                lower = page.get_by_label("下方本金回測內容", exact=True)
                expect(lower).to_be_visible()
                capital_mode = page.get_by_role(
                    "button", name="本金模擬（含加碼）", exact=True
                )
                expect(capital_mode).to_have_attribute("aria-pressed", "true")
                expect(lower.get_by_text("-45.00%", exact=True)).to_be_visible()
                comparison_table = lower.get_by_role(
                    "table", name="加碼情境比較表", exact=True
                )
                expect(
                    comparison_table.locator("tbody tr").nth(0).locator("td").nth(0)
                ).to_have_text("-90")
                expect(
                    comparison_table.locator("tbody tr").nth(1).locator("td").nth(0)
                ).to_have_text("-40")
                expect(lower.get_by_text("-50", exact=True)).to_be_visible()
                expect(lower.get_by_label("加碼比較圖例", exact=True)).to_be_visible()
                expect(
                    lower.get_by_label("本金累積損益曲線", exact=True).locator(
                        ".without-additions-line path.recharts-curve"
                    )
                ).to_have_attribute("stroke-dasharray", "6 4")
                comparison_curve = lower.get_by_label("本金累積損益曲線", exact=True)
                comparison_curve.locator('[data-trade-event="stop"]').hover()
                expect(
                    comparison_curve.get_by_text("無加碼：-40（本金幣別）", exact=True)
                ).to_be_visible()
                expect(
                    comparison_curve.get_by_text("損益差額（有−無）：-50", exact=True)
                ).to_be_visible()
                page.mouse.move(0, 0)
                expect(
                    lower.get_by_role("cell", name="-4500.00", exact=True)
                ).to_be_visible()
                market = lower.get_by_label("行情與進出場訊號圖", exact=True)
                expect(market.locator('[data-trade-event="signal"]')).to_have_count(2)
                expect(market.locator('[data-trade-event="entry"]')).to_have_count(1)
                expect(market.locator('[data-trade-event="add"]')).to_have_count(1)
                expect(market.locator('[data-trade-event="add"]')).to_have_attribute(
                    "data-trade-side", "long"
                )
                expect(market.locator('[data-trade-event="add"] path')).to_have_count(2)
                expect(market.locator('[data-trade-event="stop"]')).to_have_count(1)
                expect(market.locator('[data-trade-event="entry"]')).to_have_attribute(
                    "aria-label", "2026-01-04 · 進場 · 做多（報價上升） · 投入 100"
                )
                expect(market.locator('[data-trade-event="add"]')).to_have_attribute(
                    "aria-label", "2026-01-06 · 加碼 · 做多（報價上升） · 投入 100"
                )
                expect(market.locator('[data-trade-event="stop"]')).to_have_attribute(
                    "aria-label", "2026-01-07 · 停損出場 · 做多（報價上升） · bp 停損"
                )
                entry_box = market.locator('[data-trade-event="entry"]').bounding_box()
                add_box = market.locator('[data-trade-event="add"]').bounding_box()
                stop_box = market.locator('[data-trade-event="stop"]').bounding_box()
                assert entry_box["x"] < add_box["x"] < stop_box["x"]
                assert add_box["y"] < entry_box["y"] < stop_box["y"]
                market.locator('[data-trade-event="add"]').hover()
                expect(
                    market.get_by_text("加碼 · 做多（報價上升） · 投入 100", exact=True)
                ).to_be_visible()
                page.mouse.move(0, 0)
                expect(
                    lower.get_by_label("本金累積損益曲線", exact=True).locator(
                        '[data-trade-event="stop"]'
                    )
                ).to_have_count(1)
                page.get_by_role("button", name="固定單位回測", exact=True).click()
                expect(page.get_by_label("累積損益曲線", exact=True)).to_be_visible()
                expect(lower).to_have_count(0)
                capital_mode.click()
                expect(lower).to_be_visible()
                lower.screenshot(
                    path=str(ROOT / "tmp" / "backtest-capital-charts-desktop.png")
                )
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth"
                ), "Capital UI overflows on mobile"
                capital_results.screenshot(
                    path=str(ROOT / "tmp" / "backtest-capital-mobile.png")
                )
                lower.screenshot(
                    path=str(ROOT / "tmp" / "backtest-capital-charts-mobile.png")
                )
                page.set_viewport_size({"width": 1600, "height": 1100})
                capital_results.screenshot(
                    path=str(ROOT / "tmp" / "backtest-capital-desktop.png")
                )
                page.get_by_label("初始投入本金", exact=True).fill("200")
                expect(capital_results).to_have_count(0)
                expect(lower).to_have_count(0)
                expect(capital_mode).to_be_disabled()
                expect(
                    page.get_by_role("button", name="固定單位回測", exact=True)
                ).to_have_attribute("aria-pressed", "true")
                page.get_by_label("結束日期", exact=True).fill("2026-01-05")
                run_and_expand()
                run_capital_scenario()
                open_market = page.get_by_label(
                    "下方本金回測內容", exact=True
                ).get_by_label("行情與進出場訊號圖", exact=True)
                expect(open_market.locator('[data-trade-event="entry"]')).to_have_count(
                    1
                )
                expect(open_market.locator('[data-trade-event="add"]')).to_have_count(0)
                expect(
                    open_market.locator(
                        '[data-trade-event="exit"], [data-trade-event="stop"]'
                    )
                ).to_have_count(0)
                confirm_add = page.get_by_role(
                    "button", name="手動確認此模擬加碼建議", exact=True
                )
                expect(confirm_add).to_be_enabled()
                confirm_add.click()
                expect(
                    page.get_by_role(
                        "button", name="已確認此模擬建議 · 尚未成交", exact=True
                    )
                ).to_be_disabled()
                # Daily volatility prefill, date changes, and manual overrides.
                histories["PRODUCT_US_EQUITY"] = [
                    {**row, "value": 100 + (i % 2) * 0.02}
                    for i, row in enumerate(history)
                ]
                page.get_by_label("結束日期", exact=True).fill("2026-01-30")
                run_and_expand()
                page.get_by_text("02 · 設定原因判斷與本金模擬", exact=True).click()
                add_bp = page.get_by_label("加碼最低 bp 變動（獲利方向）", exact=True)
                stop_bp = page.get_by_label(
                    "單筆含加碼 bp 停損（損失方向）", exact=True
                )
                expect(add_bp).to_have_value("2.06")
                expect(stop_bp).to_have_value("2.06")
                add_bp.fill("7")
                page.get_by_label("原因確認日", exact=True).fill("2026-01-25")
                defaults = page.get_by_label("20 天正常變動預設", exact=True)
                expect(defaults.get_by_text("2026-01-24", exact=False)).to_be_visible()
                expect(add_bp).to_have_value("7")
                expect(stop_bp).to_have_value("2.06")
                page.get_by_label("原因確認日", exact=True).fill("2026-01-15")
                expect(stop_bp).to_have_value("")
                expect(
                    defaults.get_by_text("有效日變動不足", exact=False)
                ).to_be_visible()
                expect(add_bp).to_have_value("7")
                page.get_by_label("原因確認日", exact=True).fill("2026-01-30")
                expect(stop_bp).to_have_value("2.06")
                expect(add_bp).to_have_value("7")
                page.get_by_role(
                    "button", name="重新套用 20 天預設", exact=True
                ).click()
                expect(add_bp).to_have_value("2.06")
                assert not errors, errors
                legacy_response = True
                run_and_expand()
                expect(
                    page.get_by_text("回測服務尚未載入新版", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_text("服務未提供正常水準", exact=True)
                ).to_be_visible()
                expect(page.get_by_text("資料不足（0/60）", exact=True)).to_have_count(
                    0
                )
                print(
                    "Backtest browser flow passed: yields, cross-country, curve, swap spreads, equities, FX, credit OAS/total return, shared periods, Normal Level and mobile."
                )
            finally:
                if "page" in locals() and not page.is_closed():
                    page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
