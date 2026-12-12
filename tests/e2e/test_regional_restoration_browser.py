"""Check restored regional content with saved snapshots and no business-data writes."""

import json
import os
import re
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT
from backend.validation.official_industry_facts import verified_regional_industry
from backend.validation.regional_review import regional_review
from tests.e2e.test_macro_heatmap_browser import workspace_fixture


def main():
    fixture = workspace_fixture()
    reviewed = verified_regional_industry()
    fixture["regional_review"] = regional_review()
    snapshots = json.loads((ROOT / "config/regional_structure.json").read_text())
    fixture["regional_industry"] = reviewed
    fixture["regional_structure"] = {
        **snapshots,
        "markets": {row["code"]: row for row in snapshots["markets"]},
    }
    output = ROOT / "docs/qa/regional-restoration"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(), headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))

            def route_api(route):
                path = urlparse(route.request.url).path
                if path == "/api/trader-workspace":
                    route.fulfill(json=fixture)
                elif path in {"/api/overview", "/api/health"}:
                    route.fulfill(
                        json={"status": "ok", "connection": {"connected": False}}
                    )
                else:
                    route.fulfill(json={"items": []})

            page.route("**/api/**", route_api)
            # Serve the real geometry bytes so fingerprint checks remain exercised.
            page.route(
                "**/maps/reference-*.json",
                lambda route: route.fulfill(
                    path=str(
                        ROOT / "public" / urlparse(route.request.url).path.lstrip("/")
                    ),
                    content_type="application/json",
                ),
            )
            page.goto(
                os.environ.get("RATES_TEST_FRONTEND_URL", "http://127.0.0.1:7110/"),
                wait_until="commit",
            )
            page.get_by_role("button", name="國家市場地圖", exact=True).first.click()
            page.get_by_role("navigation", name="國家工作區").get_by_role(
                "button", name="區域與產業", exact=True
            ).click()
            navigation = page.get_by_role("navigation", name="區域與產業內容")
            labels = {
                "US": "美國",
                "UK": "英國",
                "EA": "歐元區",
                "DE": "德國",
                "FR": "法國",
                "IT": "義大利",
                "ES": "西班牙",
            }
            for code, label in labels.items():
                page.get_by_role("navigation", name="國家選擇").get_by_role(
                    "button", name=f"{label} {code}", exact=True
                ).click()
                expect(
                    navigation.get_by_role("button", name="區域地圖", exact=True)
                ).to_have_attribute("aria-pressed", "true")
                expect(page.get_by_role("region", name="市場產業重點")).to_be_visible()
                page.get_by_role("button", name="歷史資料索引", exact=True).click()
                expect(
                    page.get_by_role(
                        "heading", name="原先放在「區域與產業」的內容", exact=True
                    )
                ).to_be_visible()
                expect(page.get_by_text("逐項審查完成", exact=False)).to_have_count(0)
                equity_card = page.locator("article").filter(
                    has=page.get_by_role(
                        "heading", name="大型股指數產業權重", exact=True
                    )
                )
                expect(equity_card).to_contain_text("已恢復")
                review = fixture["regional_review"]["markets"][code]
                navigation.get_by_role("button", name="區域地圖", exact=True).click()
                expect(page.locator(f'[data-map-geometry="{code}"]')).to_be_visible()
                expect(page.get_by_label("地圖區域", exact=True)).to_have_value("")
                map_svg = page.locator(f'[data-map-geometry="{code}"]')
                expect(map_svg).to_have_attribute("data-map-layer", "income")
                legend = page.get_by_role("region", name="地圖著色概覽", exact=True)
                expect(legend).to_be_visible()
                expect(legend).to_contain_text("由淺至深表示低至高")
                numeric_colors = map_svg.locator(
                    '[data-color-status="value"]'
                ).evaluate_all(
                    "paths => [...new Set(paths.map(path => path.getAttribute('fill')))]"
                )
                assert len(numeric_colors) > 1, (code, numeric_colors)
                layer = page.get_by_label("地圖著色指標", exact=True)
                layer.select_option("wages")
                expect(map_svg).to_have_attribute("data-map-layer", "wages")
                if code == "UK":
                    expect(
                        map_svg.locator('[data-color-status="value"]')
                    ).to_have_count(0)
                    expect(legend).to_contain_text("尚無可比較")
                if code == "EA":
                    expect(
                        map_svg.locator('[data-color-status="value"]')
                    ).to_have_count(11)
                    version = page.get_by_label("已核實資料版本", exact=True)
                    version.select_option("eurostat-compensation-latest2023-ea")
                    expect(
                        map_svg.locator('[data-color-status="value"]')
                    ).to_have_count(10)
                    expect(legend).to_contain_text("2023 · EUR/hour")
                expect(layer.locator('option[value="politics"]')).to_have_count(0)
                layer.select_option("income")
                overview = page.get_by_role("region", name="區域地圖概覽", exact=True)
                expect(overview).to_be_visible()
                expect(
                    page.get_by_role("region", name="同版本區域前三")
                ).to_be_visible()
                expect(overview.get_by_role("table")).to_have_count(0)
                overview.get_by_text("展開各區數值比較", exact=True).click()
                expect(
                    page.locator(f'[data-map-geometry="{code}"] [aria-current="true"]')
                ).to_have_count(0)
                sample = {
                    "US": "California",
                    "UK": "London",
                    "EA": "Germany",
                    "DE": "Bayern",
                    "FR": "Île-de-France",
                    "IT": "Trentino-Alto Adige",
                    "ES": "Comunidad de Madrid",
                }[code]
                geometry = json.loads(
                    (ROOT / f"public/maps/reference-{code.lower()}.json").read_text()
                )
                expect(overview.locator("tbody tr")).to_have_count(
                    len(geometry["regions"]) + (5 if code == "FR" else 0)
                )
                region_id = next(
                    row["id"] for row in geometry["regions"] if row["name"] == sample
                )
                if code == "US":
                    original_fill = map_svg.locator(
                        '[data-region-id="CA"]'
                    ).get_attribute("fill")
                    overview.get_by_role(
                        "button", name="查看 California 區域明細", exact=True
                    ).click()
                    expect(
                        page.get_by_role("region", name="所選區域核實資料")
                    ).to_contain_text("4,530,521.4")
                    expect(map_svg.locator('[data-region-id="CA"]')).to_have_attribute(
                        "fill", original_fill
                    )
                    expect(map_svg.locator('[data-region-id="CA"]')).to_have_attribute(
                        "aria-current", "true"
                    )
                    page.locator('[data-region-id="NY"]').focus()
                    page.locator('[data-region-id="NY"]').press("Enter")
                    expect(
                        page.get_by_role("region", name="所選區域核實資料").get_by_role(
                            "heading", name="New York", exact=True
                        )
                    ).to_be_visible()
                page.get_by_label("地圖區域", exact=True).select_option(region_id)
                facts = page.get_by_role("region", name="所選區域核實資料")
                expect(
                    facts.get_by_role("heading", name=sample, exact=True)
                ).to_be_visible()
                income = facts.get_by_role("region", name="區域 GDP 或 GVA", exact=True)
                wages = facts.get_by_role("region", name="區域薪資", exact=True)
                expect(income.locator("article")).to_have_count(
                    2 if code == "IT" else 1
                )
                expect(wages.locator("article")).to_have_count(
                    0 if code == "UK" else 2 if code == "IT" else 1
                )
                expect(facts.get_by_role("region", name="區域政治")).to_have_count(0)
                expect(income).to_contain_text("2026-12-12")
                if code == "EA":
                    expect(wages).to_contain_text("最新可用 2023")
                    expect(wages).to_contain_text("2024 版未提供此區數值")
                if code == "FR":
                    page.get_by_label("地圖區域", exact=True).select_option("stat:FRY1")
                    expect(facts).to_contain_text("Guadeloupe")
                    expect(facts).to_contain_text("地圖範圍外")
                    expect(
                        page.locator('[data-map-geometry="FR"] [aria-current="true"]')
                    ).to_have_count(0)
                if code in {"US", "UK", "IT"}:
                    facts.screenshot(path=str(output / f"map-facts-{code.lower()}.png"))
                page.get_by_label("地圖區域", exact=True).select_option("")
                expect(overview).to_be_visible()
                expect(facts).to_have_count(0)
                expect(
                    page.locator(f'[data-map-geometry="{code}"] [aria-current="true"]')
                ).to_have_count(0)
                print(
                    f"PASS {code}: selected map GDP/GVA, wages and source dates",
                    flush=True,
                )
                if code == "FR":
                    navigation.get_by_role(
                        "button", name="股市產業結構", exact=True
                    ).click()
                    expect(
                        page.get_by_text("資料期：2026-11-30", exact=False)
                    ).to_be_visible()
                    expect(page.get_by_text("28.56%", exact=True)).to_be_visible()
                navigation.get_by_role(
                    "button", name="指數成分股營收", exact=True
                ).click()
                directory = page.get_by_role("region", name="指數成分股營收")
                counts = {
                    "US": 500,
                    "UK": 100,
                    "EA": 50,
                    "DE": 40,
                    "FR": 40,
                    "IT": 40,
                    "ES": 35,
                }
                expect(
                    directory.get_by_text(f"符合 {counts[code]} 家", exact=True)
                ).to_be_visible()
                expect(
                    directory.get_by_text(
                        f"{counts[code]} 家公司 · {counts[code]} 家有年度營收"
                    )
                ).to_be_visible()
                if code == "US":
                    search = directory.get_by_role("searchbox")
                    search.fill("GOOG")
                    table = directory.get_by_role(
                        "table", name="S&P 500 各公司年度營收"
                    )
                    expect(table.locator("tbody tr")).to_have_count(1)
                    expect(table.locator("tbody")).to_contain_text("GOOG")
                    expect(table.locator("tbody")).to_contain_text("GOOGL")
                    expect(
                        table.locator("tbody").get_by_role("link")
                    ).to_have_attribute(
                        "href", re.compile("^https://www.sec.gov/Archives/")
                    )
                    search.fill("")
                    directory.get_by_role("button", name="下一頁").click()
                    expect(directory.get_by_text("第 2／20 頁")).to_be_visible()
                directory.get_by_text("公司公告與分項營收", exact=True).click()
                for company in review["companies"]:
                    expect(
                        page.get_by_role("heading", name=company["name"], exact=True)
                    ).to_be_visible()
                    expect(
                        page.get_by_text(company["period"], exact=False).first
                    ).to_be_visible()
                navigation.get_by_role("button", name="區域經濟帳", exact=True).click()
                for release in review["economics"]:
                    if release["rows"]:
                        table = page.get_by_role(
                            "table",
                            name=f"{release['title']} · {release['period']}",
                            exact=True,
                            include_hidden=True,
                        )
                        expect(table.locator("tbody tr")).to_have_count(
                            len(release["rows"])
                        )
                expect(
                    page.get_by_text("歷史快照已恢復 · 待逐列核實", exact=True)
                ).to_be_visible()
                page.get_by_text("展開區域人口、GDP 與產業歷史快照", exact=True).click()
                expect(
                    page.get_by_role("img", name=f"{label}人口占比熱度地圖", exact=True)
                ).to_be_visible()
                page.get_by_role("button", name="歷史資料索引", exact=True).click()
                expect(
                    navigation.get_by_role("button", name="地方政治舊快照", exact=True)
                ).to_have_count(0)
                page.get_by_role(
                    "button", name="查看地方執政／反對黨", exact=True
                ).click()
                workspace = page.get_by_role("navigation", name="國家工作區")
                expect(
                    workspace.get_by_role("button", name="政治風險地圖", exact=True)
                ).to_have_attribute("aria-pressed", "true")
                current = page.get_by_role("table", name="本次核對政治首長", exact=True)
                expect(page.get_by_label("政治地圖區域")).to_have_value("")
                directory = page.get_by_role(
                    "complementary",
                    name="各成員國執政黨" if code == "EA" else "各行政區執政黨",
                )
                listing = directory.get_by_role("list", name="地區與政黨清單")
                geometry_count = len(
                    json.loads(
                        (
                            ROOT / f"public/maps/reference-{code.lower()}.json"
                        ).read_text()
                    )["regions"]
                )
                expect(listing.locator("[data-government-region]")).to_have_count(
                    geometry_count + (5 if code == "FR" else 0)
                )
                expect(current).to_have_count(0)
                if code == "US":
                    expect(listing).to_contain_text("Democratic")
                    expect(listing).to_contain_text("Republican")
                    expect(listing).to_contain_text("州長黨籍")
                if code == "UK":
                    expect(listing).to_contain_text("Sinn Féin + DUP + Alliance + UUP")
                    expect(listing).to_contain_text("無同層級單一地方政府")
                    expect(listing).to_contain_text("Labour Party")
                if code == "DE":
                    expect(listing).to_contain_text("CSU + Freie Wähler")
                if code == "ES":
                    page.evaluate("scrollTo(0, 0)")
                    page.screenshot(
                        path=str(output / "politics-overview-desktop.png"),
                        full_page=True,
                    )
                    directory.get_by_role("searchbox").fill("Vox")
                    expect(listing.locator("[data-government-region]")).to_have_count(4)
                    listing.get_by_role("button").first.click()
                    expect(directory.get_by_role("link")).to_have_count(1)
                    directory.get_by_role("button", name="查看全部地區").click()
                    directory.get_by_role("searchbox").fill("")
                    page.get_by_label("政治風險圖層").get_by_role(
                        "button", name="綜合監測", exact=True
                    ).click()
                    expect(
                        page.get_by_role("complementary", name="政治風險概況")
                    ).to_be_visible()
                    page.get_by_label("政治地圖區域").select_option(region_id)
                    expect(
                        page.locator(f'[data-political-detail="{region_id}"]')
                    ).to_be_visible()
                    page.get_by_role("button", name="查看此區執政資料與來源").click()
                    expect(directory.get_by_role("link").first).to_be_visible()
                    directory.get_by_role("button", name="查看全部地區").click()
                    expect(page.get_by_label("政治地圖區域")).to_have_value("")
                expect(page.get_by_role("region", name="執政黨圖例")).to_be_visible()
                page.locator("#political-governance > summary").click()
                expect(current.locator("tbody tr")).to_have_count(
                    len(review["politics"])
                )
                history = (
                    page.locator("details")
                    .filter(
                        has=page.locator("summary").filter(has_text="地方政治歷史快照")
                    )
                    .first
                )
                history.locator("summary").first.click()
                expect(
                    history.get_by_text("原記錄日期：2026-08-30", exact=False)
                ).to_be_visible()
                expected_rows = len(
                    fixture["regional_structure"]["markets"][code]["administration"][
                        "regions"
                    ]
                )
                expect(history.locator("tbody tr")).to_have_count(expected_rows)
                if code == "ES":
                    page.screenshot(
                        path=str(output / "politics-updated-desktop.png"),
                        full_page=True,
                    )
                workspace.get_by_role("button", name="區域與產業", exact=True).click()
                print(
                    f"PASS {code}: companies, {len(review['economics'])} economics releases, {len(review['politics'])} current + {expected_rows} historic political records",
                    flush=True,
                )
            expect(
                page.get_by_role("region", name="區域地圖概覽", exact=True)
            ).to_be_visible()
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(
                path=str(output / "regional-overview-desktop.png"), full_page=True
            )
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            navigation.get_by_role("button", name="區域地圖", exact=True).click()
            expect(
                page.get_by_role("region", name="區域地圖概覽", exact=True)
            ).to_be_visible()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            page.get_by_role("region", name="區域地圖概覽", exact=True).screenshot(
                path=str(output / "map-overview-mobile.png")
            )
            page.get_by_text("展開各區數值比較", exact=True).click()
            page.get_by_role("region", name="區域地圖概覽", exact=True).get_by_role(
                "button"
            ).first.click()
            expect(page.get_by_role("region", name="所選區域核實資料")).to_be_visible()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            page.get_by_role("region", name="所選區域核實資料").screenshot(
                path=str(output / "map-facts-mobile.png")
            )
            selected_id = page.get_by_label("地圖區域", exact=True).input_value()
            page.get_by_role("button", name="查看此區政治資料", exact=True).click()
            expect(page.get_by_label("政治地圖區域")).to_have_value(selected_id)
            page.get_by_role("button", name="查看此區首長名冊", exact=True).click()
            expect(
                page.get_by_role("table", name="本次核對政治首長", exact=True).locator(
                    "tbody tr"
                )
            ).to_have_count(1)
            page.get_by_role("button", name="顯示完整首長名冊", exact=True).click()
            expect(
                page.get_by_role("table", name="本次核對政治首長", exact=True).locator(
                    "tbody tr"
                )
            ).to_have_count(
                len(fixture["regional_review"]["markets"]["ES"]["politics"])
            )
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            page.screenshot(path=str(output / "politics-mobile.png"), full_page=True)
            for code, label, region, political_count in [
                ("FR", "法國", "stat:FRY1", 1),
                ("IT", "義大利", "Trentino-Alto Adige", 2),
            ]:
                page.get_by_role("navigation", name="國家選擇").get_by_role(
                    "button", name=f"{label} {code}", exact=True
                ).click()
                workspace.get_by_role("button", name="區域與產業", exact=True).click()
                selector = page.get_by_label("地圖區域", exact=True)
                if code == "IT":
                    region = next(
                        item["id"]
                        for item in json.loads(
                            (ROOT / "public/maps/reference-it.json").read_text()
                        )["regions"]
                        if item["name"] == region
                    )
                selector.select_option(region)
                page.get_by_role("button", name="查看此區政治資料", exact=True).click()
                expect(page.get_by_label("政治地圖區域")).to_have_value(region)
                page.get_by_role("button", name="查看此區首長名冊", exact=True).click()
                expect(
                    page.get_by_role("table", name="本次核對政治首長").locator(
                        "tbody tr"
                    )
                ).to_have_count(political_count)
            assert not errors, errors
            print("PASS mobile inventory/politics; no page errors", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
