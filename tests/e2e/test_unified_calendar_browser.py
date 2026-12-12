"""Exercise unified Calendar filters, sourced events and date precision on the live app."""

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    output = ROOT / "docs/qa/unified-calendar"
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**browser_launch_options(), headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1050})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:7110/", wait_until="networkidle")
            page.get_by_role("button", name="國家市場地圖", exact=True).first.click()
            workspace = page.get_by_role("navigation", name="國家工作區")
            workspace.get_by_role("button", name="Calendar", exact=True).click()
            calendar = page.get_by_role("region", name="統一事件 Calendar", exact=True)
            market = calendar.get_by_label("Calendar 國家", exact=True)
            category = calendar.get_by_label("Calendar 事件類型", exact=True)
            month = calendar.get_by_label("Calendar 月份", exact=True)
            grid = calendar.get_by_label("事件日期月曆", exact=True)
            index = calendar.get_by_role("list", name="已核實事件排程索引", exact=True)
            cards = calendar.get_by_label("本月確切日期事件", exact=True)

            market.select_option("all")
            expect(index.locator("li")).to_have_count(123)
            for event_type in [
                "economic",
                "central-bank",
                "fiscal",
                "auction",
                "election",
                "wages",
            ]:
                category.select_option(event_type)
                assert index.locator("a").count() > 0, event_type
            chips = calendar.get_by_role("group", name="事件類型快速篩選")
            auction = chips.get_by_role("button", name="標售", exact=True)
            auction.click()
            expect(category).to_have_value("auction")
            expect(auction).to_have_attribute("aria-pressed", "true")
            auction.click()
            expect(category).to_have_value("all")
            expect(auction).to_have_attribute("aria-pressed", "false")
            category.select_option("all")
            for code in ["US", "UK", "EA", "DE", "FR", "IT", "ES"]:
                market.select_option(code)
                assert index.locator("a").count() > 0, code
            market.select_option("all")
            assert cards.bounding_box()["height"] <= 600, "monthly detail must scroll"
            assert grid.locator("span[title]").first.bounding_box()["height"] <= 32, (
                "cell title must clamp"
            )
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(
                path=str(output / "all-market-december.png"), full_page=True
            )

            # A shared policy meeting is one event, visible on both actual meeting days.
            market.select_option("DE")
            category.select_option("central-bank")
            expect(index.locator("li")).to_have_count(9)
            expect(index).not_to_contain_text("FOMC")
            for date in ["2026-12-16", "2026-12-17"]:
                grid.get_by_role(
                    "button", name=f"{date}，1 筆已核實事件", exact=True
                ).click()
                expect(cards).to_contain_text("ECB 貨幣政策會議與決議")
                expect(cards).to_contain_text("2026-12-16 ～ 2026-12-17")
            expect(cards.get_by_role("link")).to_have_attribute(
                "href",
                "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html",
            )
            market.select_option("all")
            expect(
                index.locator("li").filter(has_text="2026-12-16 ～ 2026-12-17")
            ).to_have_count(1)

            # Release date, not the reference period; multiple indicators remain distinct.
            market.select_option("ES")
            category.select_option("economic")
            month.fill("2027-01")
            grid.get_by_role(
                "button", name="2027-01-29，3 筆已核實事件", exact=True
            ).click()
            expect(cards.locator("article")).to_have_count(3)
            expect(cards).to_contain_text("GDP 初值")
            expect(cards.get_by_role("link").first).to_have_attribute(
                "href", "https://www.ine.es/dynt3/Calendario/es/calenHTML.htm?q=2027"
            )
            calendar.screenshot(path=str(output / "es-economic-filter.png"))

            market.select_option("UK")
            category.select_option("fiscal")
            month.fill("2026-12")
            grid.get_by_role(
                "button", name="2026-12-22，1 筆已核實事件", exact=True
            ).click()
            expect(cards).to_contain_text("公共財政")
            expect(cards.get_by_role("link")).to_have_attribute(
                "href",
                "https://www.ons.gov.uk/releases/publicsectorfinancesuknovember2026",
            )

            # A cancelled auction never survives in the grid or the admitted index.
            market.select_option("ES")
            category.select_option("auction")
            expect(
                grid.get_by_role(
                    "button", name="2026-12-17，0 筆已核實事件", exact=True
                )
            ).to_be_visible()
            expect(index).not_to_contain_text("2026-12-17")
            calendar.locator("summary").filter(has_text="未入曆與取消項目").click()
            expect(calendar.get_by_label("未入曆項目", exact=True)).to_contain_text(
                "已取消"
            )
            calendar.screenshot(path=str(output / "es-cancelled-auction.png"))

            market.select_option("FR")
            category.select_option("election")
            month.fill("2027-04")
            grid.get_by_role(
                "button", name="2027-04-17，1 筆已核實事件", exact=True
            ).click()
            expect(cards).to_contain_text("部分海外地區")
            grid.get_by_role(
                "button", name="2027-04-18，1 筆已核實事件", exact=True
            ).click()
            expect(cards).to_contain_text("本土")

            market.select_option("DE")
            category.select_option("wages")
            month.fill("2026-12")
            expect(
                grid.get_by_role(
                    "button", name="2026-12-01，0 筆已核實事件", exact=True
                )
            ).to_be_visible()
            expect(
                calendar.get_by_role("region", name="僅月份排程", exact=True)
            ).to_contain_text("Deutsche Post")
            market.select_option("FR")
            expect(index).to_contain_text("尚無已收錄的核實日期")

            # A new top-level country selection resets the country filter to that market.
            page.get_by_role("navigation", name="國家選擇").get_by_role(
                "button", name="英國 UK", exact=True
            ).click()
            expect(market).to_have_value("UK")
            expect(category).to_have_value("all")
            calendar.get_by_role("button", name="清除篩選", exact=True).click()
            expect(market).to_have_value("all")
            expect(index.locator("li")).to_have_count(123)

            page.set_viewport_size({"width": 390, "height": 844})
            market.select_option("UK")
            category.select_option("central-bank")
            month.fill("2027-02")
            grid.get_by_role(
                "button", name="2027-02-04，1 筆已核實事件", exact=True
            ).click()
            expect(cards).to_contain_text("BoE MPC")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "mobile overflow"
            assert grid.locator("span[title]").first.bounding_box()["height"] <= 32, (
                "mobile title must clamp"
            )
            page.evaluate("scrollTo(0, 0)")
            page.screenshot(
                path=str(output / "mobile-filters-and-day.png"), full_page=True
            )
            page.reload(wait_until="networkidle")
            expect(
                page.get_by_role("button", name="國家市場地圖", exact=True).first
            ).to_be_visible()
            assert not errors, errors
            print(
                "PASS live unified Calendar: seven markets, six types, shared/multi-day meetings, sources, cancellation, precision and mobile",
                flush=True,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
