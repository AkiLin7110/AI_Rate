"""Policy heatmap navigation and responsive layout with deterministic API fixtures."""

import os
import re
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT


def workspace_fixture():
    countries = ["US", "UK", "EA", "DE", "FR", "IT", "ES"]
    categories = dict(
        inflation="通膨",
        growth="成長",
        employment="就業",
        wages="薪資",
        surveys="調查",
        other="其他已核實數據",
    )
    series = []
    for country in countries:
        core = {"US": "PCE_US_CORE", "UK": "CPI_UK_CORE"}.get(
            country, f"HICP_{country}_CORE"
        )
        prices = [3, 3.3, 3.6] if country == "US" else [2.4, 2.3, 2.2]
        for series_id, category, values, unit in [
            (core, "inflation", prices, "% y/y"),
            (f"{country}_GDP", "growth", [0.6, 0.6, 0.6], "% q/q, real"),
            (f"{country}_UNEMPLOYMENT", "employment", [4.1, 4.3, 4.5], "%"),
            (
                "US_AHE" if country == "US" else f"{country}_WAGES",
                "wages",
                [4.2, 4, 3.8],
                "% y/y",
            ),
            ("ISM_SERVICES", "surveys", [53, 53, 53], "index"),
        ]:
            history = []
            for i, value in enumerate(values):
                period = (
                    f"2026-Q{i + 1}" if category == "growth" else f"2026-{i + 9:02}"
                )
                history.append(
                    dict(
                        id=f"{country}:{series_id}:{period}",
                        entity_key=f"macro:{series_id}:{period}",
                        country=country,
                        series_id=series_id,
                        label=series_id,
                        category=category,
                        period=period,
                        value=value,
                        unit=unit,
                        status="verified",
                        source_url="https://example.com/official",
                        source_name="Browser fixture",
                        verified_at="2026-12-10",
                        release_vintage="2026-12-01",
                        verification_kind="published",
                        verification_scope="published_observation",
                        version_label="測試資料",
                        observation_notes="Deterministic browser fixture",
                        calculation=None,
                        update=None,
                    )
                )
            series.append(
                dict(
                    country=country,
                    series_id=series_id,
                    label=series_id,
                    category=category,
                    latest=history[-1],
                    history=history,
                )
            )
    return dict(
        generated_at="2026-12-10T02:00:00Z",
        countries=countries,
        categories=categories,
        series=series,
        decisions=[],
        communications=[],
        updates=dict(day="2026-12-10", items=[]),
        quality=dict(
            verified_observations=len(series),
            verified_calculated_observations=0,
            official_missing_observations=0,
            unverified_observations=0,
        ),
        hicp_breadth=dict(
            countries=[],
            country_count=0,
            above_threshold_count=0,
            voting_country_count=0,
            threshold=2,
            reference_period="2026-11",
            released_at="2026-12-01",
            source_url="",
            voting_source_url="",
        ),
    )


def add_selection_and_gap_cases(fixture):
    """Exercise the real UI with a stale preferred index and explicit gaps."""
    us_pce = next(s for s in fixture["series"] if s["series_id"] == "PCE_US_CORE")
    cpi_history = [
        {
            **point,
            "id": point["id"].replace("PCE_US_CORE", "CPI_US_CORE"),
            "entity_key": point["entity_key"].replace("PCE_US_CORE", "CPI_US_CORE"),
            "series_id": "CPI_US_CORE",
            "label": "Core CPI",
        }
        for point in us_pce["history"]
    ]
    fixture["series"].append(
        {
            **us_pce,
            "series_id": "CPI_US_CORE",
            "label": "Core CPI",
            "history": cpi_history,
            "latest": cpi_history[-1],
        }
    )
    for i, point in enumerate(us_pce["history"]):
        point["period"] = f"2026-{5 + i:02}"
    for series in fixture["series"]:
        if series["country"] == "UK" and series["category"] == "wages":
            series["latest"]["period"] = "2026 YTD"
        if series["country"] == "DE" and series["category"] == "growth":
            series["latest"]["period"] = "2026-Q1"
        if series["country"] == "FR" and series["category"] == "surveys":
            series["latest"]["period"] = "2025-11"
        if series["country"] == "US" and series["category"] == "wages":
            series["label"] = (
                "每小時薪資成長（全體私人非農員工，季節調整，保留完整官方統計定義）"
            )


def assert_uniform_cells(heatmap, count, selector="[data-policy-cell]"):
    cells = heatmap.locator(selector)
    expect(cells).to_have_count(count)
    bounds = cells.evaluate_all("""cells => cells.map(cell => {
            const rect = cell.getBoundingClientRect();
            return {width: rect.width, height: rect.height,
                    overflow: cell.scrollHeight - cell.clientHeight};
        })""")
    for dimension in ("width", "height"):
        sizes = [rect[dimension] for rect in bounds]
        assert max(sizes) - min(sizes) <= 1, (dimension, sizes)
    assert all(rect["overflow"] <= 1 for rect in bounds), bounds


def main():
    fixture = workspace_fixture()
    add_selection_and_gap_cases(fixture)
    output = ROOT / "docs/qa/macro-heatmap"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_launch_options(), headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1440, height=1000))
            page.on("pageerror", lambda error: errors.append(str(error)))

            def route_api(route):
                path = urlparse(route.request.url).path
                if path == "/api/trader-workspace":
                    route.fulfill(json=fixture)
                elif path in {"/api/overview", "/api/health"}:
                    route.fulfill(
                        json=dict(status="ok", connection=dict(connected=False))
                    )
                else:
                    route.fulfill(json=dict(items=[]))

            page.route("**/api/**", route_api)
            page.goto(
                os.environ.get("RATES_TEST_FRONTEND_URL", "http://127.0.0.1:7110/"),
                wait_until="domcontentloaded",
            )
            categories = page.get_by_role("navigation", name="經濟數據分類")
            expect(categories).to_be_visible(timeout=30000)
            assert categories.get_by_role("button").all_text_contents()[:2] == [
                "Heatmap",
                "通膨",
            ]
            categories.get_by_role("button", name="Heatmap", exact=True).click()
            heatmap = page.get_by_role("region", name="政策環境 Heatmap")
            expect(
                heatmap.get_by_role("table", name="過去12個月綜合判讀矩陣")
            ).to_be_visible()
            expect(heatmap.locator("[data-policy-history-country]")).to_have_count(7)
            assert_uniform_cells(heatmap, 84, "[data-policy-history-cell]")
            expect(heatmap.get_by_role("table").locator("thead th")).to_have_count(13)
            heatmap.get_by_role("group", name="年度 Heatmap 指標").get_by_role(
                "button", name="通膨", exact=True
            ).click()
            heatmap.get_by_role(
                "button", name="美國 2026-11 通膨：偏緊縮", exact=True
            ).click()
            details = heatmap.get_by_role("region", name="歷史格子明細")
            expect(details).to_contain_text("美國 · 2026-11 · 通膨")
            expect(details).to_contain_text("3.6%")
            expect(details).to_contain_text("目前核實的官方版本：2026-12-01")
            expect(details.get_by_role("link", name="官方來源")).to_have_attribute(
                "href", "https://example.com/official"
            )
            heatmap.screenshot(path=str(output / "year-desktop.png"))
            heatmap.get_by_role("button", name="最新總覽", exact=True).click()
            expect(heatmap.locator("[data-policy-country]")).to_have_count(7)
            expect(
                heatmap.get_by_label("美國綜合判讀：偏緊縮", exact=True)
            ).to_be_visible()
            expect(
                heatmap.get_by_label("英國綜合判讀：偏寬鬆", exact=True)
            ).to_be_visible()
            expect(
                heatmap.get_by_role("button", name="查看美國通膨資料", exact=True)
            ).to_contain_text("Core CPI")
            expect(
                heatmap.get_by_role("button", name="查看英國薪資資料", exact=True)
            ).to_contain_text("僅有年度／YTD資料")
            expect(
                heatmap.get_by_role("button", name="查看法國調查資料", exact=True)
            ).to_contain_text("資料期間過舊")
            expect(
                heatmap.get_by_label("德國綜合判讀：資料不足", exact=True)
            ).to_contain_text("成長：資料期間過舊")
            assert_uniform_cells(heatmap, 49)
            expect(
                heatmap.get_by_role("button", name="查看美國薪資資料", exact=True)
            ).to_have_attribute("title", re.compile("保留完整官方統計定義"))
            heatmap.screenshot(path=str(output / "desktop.png"))
            heatmap.get_by_role("button", name="查看英國薪資資料", exact=True).click()
            cards = page.locator("[data-observation-id]")
            expect(cards).to_have_count(1)
            assert cards.first.get_attribute("data-observation-id").startswith("UK:")
            expect(
                categories.get_by_role("button", name="薪資", exact=True)
            ).to_have_attribute("aria-pressed", "true")
            page.get_by_role("button", name="顯示所有國家", exact=True).click()
            expect(cards).to_have_count(7)
            categories.get_by_role("button", name="Heatmap", exact=True).click()
            heatmap.get_by_role("button", name="最新總覽", exact=True).click()
            page.set_viewport_size(dict(width=390, height=844))
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            assert_uniform_cells(heatmap, 49)
            heatmap.screenshot(path=str(output / "mobile.png"))
            heatmap.get_by_role("button", name="過去12個月", exact=True).click()
            assert_uniform_cells(heatmap, 84, "[data-policy-history-cell]")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            heatmap.screenshot(path=str(output / "year-mobile.png"))
            page.set_viewport_size(dict(width=1440, height=1000))
            page.get_by_role("button", name="國家市場地圖", exact=True).first.click()
            page.get_by_role("navigation", name="國家工作區").get_by_role(
                "button", name="Macro", exact=True
            ).click()
            for code, name in zip(
                fixture["countries"],
                ["美國", "英國", "歐元區", "德國", "法國", "義大利", "西班牙"],
            ):
                page.get_by_role("navigation", name="國家選擇").get_by_role(
                    "button", name=f"{name} {code}", exact=True
                ).click()
                categories.get_by_role("button", name="Heatmap", exact=True).click()
                assert_uniform_cells(heatmap, 12, "[data-policy-history-cell]")
                heatmap.get_by_role("button", name="最新總覽", exact=True).click()
                expect(heatmap.locator("[data-policy-country]")).to_have_count(1)
                expect(heatmap.locator("[data-policy-country]")).to_have_attribute(
                    "data-policy-country", code
                )
                heatmap.get_by_role(
                    "button", name=f"查看{name}通膨資料", exact=True
                ).click()
                expect(cards).to_have_count(2 if code == "US" else 1)
                assert cards.first.get_attribute("data-observation-id").startswith(
                    code + ":"
                )
            categories.get_by_role("button", name="Heatmap", exact=True).click()
            heatmap.get_by_role("button", name="最新總覽", exact=True).click()
            assert_uniform_cells(heatmap, 7)
            heatmap.screenshot(path=str(output / "country.png"))
            assert not errors, errors
        finally:
            browser.close()
    print(
        "Passed 12-month matrix, indicator/month selection, point-level provenance, annual/latest switching, equal cell geometry on desktop/mobile/country views and source drilldown; no page errors."
    )


if __name__ == "__main__":
    main()
