"""Verify confirmed Calendar dates and sourced political context using the real API."""

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    output = ROOT / "docs/qa/calendar-party-context"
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
            workspace.get_by_role("button", name="Calendar", exact=True).click()
            calendar = page.get_by_role("region", name="統一事件 Calendar", exact=True)
            expect(calendar).to_be_visible()
            calendar.get_by_label("Calendar 國家", exact=True).select_option("all")
            calendar.get_by_label("Calendar 事件類型", exact=True).select_option(
                "wages"
            )
            monthly = calendar.get_by_role("region", name="僅月份排程", exact=True)
            expect(monthly).to_contain_text("Deutsche Post")
            days = calendar.get_by_label("事件日期月曆", exact=True)
            expect(
                days.get_by_role(
                    "button", name="2026-12-01，0 筆已核實事件", exact=True
                )
            ).to_be_visible()
            assert days.get_by_role("button").count() == 31
            index = calendar.get_by_role("list", name="已核實事件排程索引", exact=True)
            expect(index.locator("li")).to_have_count(12)
            expect(index).not_to_contain_text("ECB wage tracker")
            expect(index).not_to_contain_text("Istat")
            calendar.screenshot(path=str(output / "live-calendar-month-only.png"))
            index.get_by_role(
                "button", name="查看 UAW–Ford 協約到期 的月份", exact=True
            ).click()
            expect(calendar.get_by_label("Calendar 月份", exact=True)).to_have_value(
                "2028-04"
            )
            days.get_by_role(
                "button", name="2028-04-30，1 筆已核實事件", exact=True
            ).click()
            exact_events = calendar.get_by_label("本月確切日期事件", exact=True)
            expect(exact_events).to_contain_text("UAW–Ford")
            expect(exact_events.get_by_role("link")).to_have_attribute(
                "href",
                "https://uaw.org/wp-content/uploads/2023/11/Ford-Changed-Pages-2023.pdf",
            )
            calendar.screenshot(path=str(output / "live-calendar-exact-day.png"))
            workspace.get_by_role("button", name="政治風險地圖", exact=True).click()
            cases = {
                "US": ("美國", "Donald J. Trump", 51),
                "UK": ("英國", "Andy Burnham", 3),
                "EA": ("歐元區", "Ursula von der Leyen", 21),
                "DE": ("德國", "Friedrich Merz", 16),
                "FR": ("法國", "Sébastien Lecornu", 18),
                "IT": ("義大利", "Giorgia Meloni", 21),
                "ES": ("西班牙", "Pedro Sánchez", 19),
            }
            context = page.get_by_role("region", name="政治架構與執政在野", exact=True)
            for code, (name, leader, count) in cases.items():
                countries.get_by_role(
                    "button", name=f"{name} {code}", exact=True
                ).click()
                expect(context).to_be_visible()
                expect(context).to_contain_text(leader)
                expect(context).to_contain_text("2026-12-12")
                expect(context.get_by_role("link").first).to_be_visible()
                expect(page.get_by_label("政治地圖區域", exact=True)).to_have_value("")
                expect(
                    page.get_by_role(
                        "complementary",
                        name="各成員國執政黨" if code == "EA" else "各行政區執政黨",
                    )
                ).to_be_visible()
                table = page.get_by_role("table", name="本次核對政治首長", exact=True)
                expect(table).to_have_count(0)
                page.locator("#political-governance > summary").click()
                expect(table).to_be_visible()
                expect(table.locator("tbody tr")).to_have_count(count)
                if code == "UK":
                    expect(table).to_contain_text("Sinn Féin / DUP")
                if code == "EA":
                    expect(context).to_contain_text("其他主要議會黨團")
                    expect(table).to_contain_text("無黨籍")
                if code == "FR":
                    expect(table).to_contain_text("Jean-Paul Fereira")
                    row = table.locator("tbody tr").filter(has_text="Jean-Paul Fereira")
                    expect(row).to_contain_text("待逐筆核實")
                    context.screenshot(path=str(output / "live-fr-national.png"))
                if code == "ES":
                    expect(context).to_contain_text("看守")
                    context.screenshot(path=str(output / "live-es-caretaker.png"))
                print(
                    f"PASS {code}: national structure/current-party roles and {count} regional/member-country rows",
                    flush=True,
                )
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "political page mobile overflow"
            context.screenshot(path=str(output / "live-mobile-politics.png"))
            workspace.get_by_role("button", name="Calendar", exact=True).click()
            calendar.get_by_label("Calendar 國家", exact=True).select_option("all")
            calendar.get_by_label("Calendar 事件類型", exact=True).select_option(
                "wages"
            )
            calendar.get_by_label("Calendar 月份", exact=True).fill("2028-04")
            days.get_by_role(
                "button", name="2028-04-30，1 筆已核實事件", exact=True
            ).click()
            expect(exact_events).to_contain_text("UAW–Ford")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), "calendar mobile overflow"
            calendar.screenshot(path=str(output / "live-mobile-calendar.png"))
            assert not errors, errors
            print(
                "PASS real API Calendar day/month precision, seven political contexts and mobile; no page errors",
                flush=True,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
