"""Verify the country overview is a summary with working links into detailed tabs."""

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    output = ROOT / "docs/qa/country-overview"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**browser_launch_options(), headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1050})
            page.on("pageerror", lambda error: errors.append(str(error)))
            # The dashboard polls background jobs; readiness is the visible app UI.
            page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
            page.get_by_role("button", name="國家市場地圖", exact=True).first.click()
            countries = page.get_by_role("navigation", name="國家選擇")
            tabs = page.get_by_role("navigation", name="國家工作區")
            summary = page.get_by_role("region", name="本國重點摘要", exact=True)
            categories = page.get_by_role("navigation", name="經濟數據分類")
            for code, name in {
                "US": "美國",
                "UK": "英國",
                "EA": "歐元區",
                "DE": "德國",
                "FR": "法國",
                "IT": "義大利",
                "ES": "西班牙",
            }.items():
                countries.get_by_role(
                    "button", name=f"{name} {code}", exact=True
                ).click()
                expect(
                    summary.get_by_role(
                        "heading", name=f"{name} · 本國重點摘要", exact=True
                    )
                ).to_be_visible()
                expect(summary.locator("[data-overview-category]")).to_have_count(4)
                expect(categories).to_have_count(0)
                assert summary.locator(".recharts-wrapper").count() == 0
                assert (
                    summary.get_by_label("本國刷新變更摘要", exact=True)
                    .locator("li")
                    .count()
                    <= 5
                )
                assert (
                    summary.get_by_label("近期事件摘要", exact=True)
                    .locator("li")
                    .count()
                    <= 4
                )
                if code == "DE" and summary.locator("[data-overview-decision]").count():
                    expect(
                        summary.locator("[data-overview-decision]")
                    ).to_have_attribute("data-overview-decision", "EA")
                    expect(summary).to_contain_text("ECB 歐元區共通政策")
                print(
                    f"PASS {code}: four summary anchors and bounded country-specific sections",
                    flush=True,
                )
            countries.get_by_role("button", name="美國 US", exact=True).click()
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(path=str(output / "desktop-summary.png"), full_page=True)

            # Each overview card opens the correct full Macro category.
            for label in ["通膨", "成長", "就業", "薪資"]:
                summary.get_by_role(
                    "button", name=f"查看{label}完整資料", exact=True
                ).click()
                expect(
                    tabs.get_by_role("button", name="Macro", exact=True)
                ).to_have_attribute("aria-pressed", "true")
                expect(
                    categories.get_by_role("button", name=label, exact=True)
                ).to_have_attribute("aria-pressed", "true")
                assert page.locator("[data-observation-id]").count() > 0
                expect(summary).to_have_count(0)
                tabs.get_by_role("button", name="總覽", exact=True).click()
                expect(summary).to_be_visible()

            # Previous Macro subviews must not swallow a summary deep link.
            tabs.get_by_role("button", name="Macro", exact=True).click()
            page.get_by_role(
                "button", name="如何將這些指標結合起來看", exact=True
            ).click()
            tabs.get_by_role("button", name="總覽", exact=True).click()
            summary.get_by_role("button", name="查看通膨完整資料", exact=True).click()
            expect(
                page.get_by_role("button", name="指標資料", exact=True)
            ).to_have_attribute("aria-pressed", "true")
            expect(categories).to_be_visible()
            tabs.get_by_role("button", name="總覽", exact=True).click()
            summary.get_by_role("button", name="開啟完整 Calendar", exact=True).click()
            expect(
                page.get_by_role("region", name="統一事件 Calendar", exact=True)
            ).to_be_visible()
            expect(page.get_by_label("Calendar 國家", exact=True)).to_have_value("US")
            tabs.get_by_role("button", name="總覽", exact=True).click()
            summary.get_by_role("button", name="查看央行決議與分析", exact=True).click()
            expect(
                tabs.get_by_role("button", name="央行", exact=True)
            ).to_have_attribute("aria-pressed", "true")
            expect(
                page.get_by_role("heading", name="央行決議、投票與官方發言", exact=True)
            ).to_be_visible()

            tabs.get_by_role("button", name="總覽", exact=True).click()
            countries.get_by_role("button", name="英國 UK", exact=True).click()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "summary mobile overflow"
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(path=str(output / "mobile-summary.png"), full_page=True)
            summary.get_by_role("button", name="查看薪資完整資料", exact=True).click()
            expect(
                categories.get_by_role("button", name="薪資", exact=True)
            ).to_have_attribute("aria-pressed", "true")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "Macro mobile overflow"
            page.get_by_role("button", name="總覽", exact=True).first.click()
            expect(categories).to_be_visible()
            expect(summary).to_have_count(0)
            assert not errors, errors
            print(
                "PASS real API overview/Macro separation, deep links, global overview and mobile; no page errors",
                flush=True,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
