"""Exercise the UK nine-region map and Macro wage calendars against the real API."""

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    output = ROOT / "docs/qa/uk-map-wage-calendar"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**browser_launch_options(), headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1050})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
            page.get_by_role("button", name="國家市場地圖", exact=True).first.click()
            countries = page.get_by_role("navigation", name="國家選擇")
            workspace = page.get_by_role("navigation", name="國家工作區")
            countries.get_by_role("button", name="英國 UK", exact=True).click()
            workspace.get_by_role("button", name="區域與產業", exact=True).click()
            page.get_by_role("navigation", name="區域與產業內容").get_by_role(
                "button", name="區域地圖", exact=True
            ).click()
            block = page.locator('[data-region-map="UK"]')
            svg = block.locator('[data-map-geometry="UK"]')
            expect(svg).to_be_visible()
            expect(svg).to_have_attribute("viewBox", "200 0 240 360")
            expect(svg.locator("path")).to_have_count(12)
            expect(svg.locator("[data-uk-region-label]")).to_have_count(9)
            expect(svg.locator('[data-color-status="value"]')).to_have_count(12)
            expect(page.get_by_label("地圖區域", exact=True)).to_have_value("")
            expect(block).to_contain_text("Office for National Statistics")
            key = page.get_by_label("英格蘭九區圖例", exact=True)
            expect(key.get_by_role("button")).to_have_count(9)
            for name in [
                "North East",
                "North West",
                "Yorkshire and The Humber",
                "East Midlands",
                "West Midlands",
                "East of England",
                "London",
                "South East",
                "South West",
            ]:
                key.get_by_role("button", name=name, exact=False).click()
                facts = page.get_by_role("region", name="所選區域核實資料", exact=True)
                expect(
                    facts.get_by_role("heading", name=name, exact=True)
                ).to_be_visible()
                expect(
                    facts.get_by_role("region", name="區域 GDP 或 GVA").locator(
                        "article"
                    )
                ).to_have_count(1)
                expect(facts.get_by_role("region", name="區域政治")).to_contain_text(
                    "尚無與此選區對應"
                )
            page.get_by_role("button", name="返回區域概覽", exact=True).click()
            block.screenshot(path=str(output / "live-uk-nine-regions.png"))
            svg.screenshot(path=str(output / "live-uk-map-geometry.png"))
            workspace.get_by_role("button", name="Macro", exact=True).click()
            categories = page.get_by_role("navigation", name="經濟數據分類")
            surveys = categories.get_by_role("button", name="調查", exact=True)
            wages = categories.get_by_role(
                "button", name="調薪協商排程與慣例", exact=True
            )
            labels = categories.get_by_role("button").all_text_contents()
            assert labels[labels.index("調查") + 1] == "調薪協商排程與慣例"
            expect(
                page.get_by_role("button", name="調薪協商排程與慣例", exact=True)
            ).to_have_count(1)
            wages.click()
            expect(wages).to_have_attribute("aria-pressed", "true")
            expect(surveys).to_have_attribute("aria-pressed", "false")
            categories.screenshot(path=str(output / "live-macro-category-nav.png"))
            panel = page.get_by_role("region", name="調薪協商排程與慣例", exact=True)
            samples = {
                "US": "60 日",
                "UK": "NHS 2027/28",
                "EA": "日期待核實",
                "DE": "2027-03",
                "FR": "企業薪酬協商",
                "IT": "2027-01-28",
                "ES": "REGCON",
            }
            for code, text in samples.items():
                names = {
                    "US": "美國",
                    "UK": "英國",
                    "EA": "歐元區",
                    "DE": "德國",
                    "FR": "法國",
                    "IT": "義大利",
                    "ES": "西班牙",
                }
                panel.get_by_role(
                    "button", name=f"查看{names[code]}調薪協商", exact=True
                ).click()
                expect(
                    panel.get_by_role(
                        "heading",
                        name=f"{names[code]} · 調薪協商排程與慣例",
                        exact=True,
                    )
                ).to_be_visible()
                expect(
                    panel.get_by_role("list", name="調薪協商排程", exact=True)
                ).to_contain_text(text)
                expect(
                    panel.get_by_role("table", name="七市場調薪協商慣例").locator(
                        "tbody tr"
                    )
                ).to_have_count(7)
                expect(panel).to_contain_text("2026-12-12")
                assert panel.get_by_role("link").count() >= 2
                print(
                    f"PASS {code}: Macro wage schedule, source links and cross-market navigation",
                    flush=True,
                )
                if code == "DE":
                    panel.screenshot(path=str(output / "live-de-wage-calendar.png"))
            page.get_by_role("button", name="指標資料", exact=True).click()
            expect(panel).to_have_count(0)
            wages.click()
            surveys.click()
            expect(surveys).to_have_attribute("aria-pressed", "true")
            expect(wages).to_have_attribute("aria-pressed", "false")
            expect(panel).to_have_count(0)
            wages.click()
            panel.get_by_role("button", name="查看英國調薪協商", exact=True).click()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "mobile page overflow"
            surveys_bounds, wages_bounds = surveys.bounding_box(), wages.bounding_box()
            assert abs(surveys_bounds["y"] - wages_bounds["y"]) <= 1
            assert surveys_bounds["x"] < wages_bounds["x"]
            categories.screenshot(
                path=str(output / "live-mobile-macro-category-nav.png")
            )
            panel.screenshot(path=str(output / "live-mobile-wage-calendar.png"))
            workspace.get_by_role("button", name="區域與產業", exact=True).click()
            page.get_by_role("navigation", name="區域與產業內容").get_by_role(
                "button", name="區域地圖", exact=True
            ).click()
            expect(svg.locator("[data-uk-region-label]")).to_have_count(9)
            key.get_by_role("button", name="London", exact=False).click()
            expect(page.get_by_role("region", name="所選區域核實資料")).to_contain_text(
                "London"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            block.screenshot(path=str(output / "live-mobile-uk-map.png"))
            svg.scroll_into_view_if_needed()
            bounds = svg.locator(
                '[data-uk-region-label="TLI"], [data-uk-region-label="TLJ"]'
            ).evaluate_all(
                "labels => labels.map(label => { const r = label.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; })"
            )
            a, b = bounds
            assert (
                a["right"] <= b["left"]
                or b["right"] <= a["left"]
                or a["bottom"] <= b["top"]
                or b["bottom"] <= a["top"]
            ), "London and South East labels overlap"
            svg.screenshot(path=str(output / "live-mobile-uk-geometry.png"))
            assert not errors, errors
            print(
                "PASS real API: nine English boundaries, 12 GVA regions, mobile map and calendar; no page errors",
                flush=True,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
