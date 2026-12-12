"""Check restored regional content with saved snapshots and no business-data writes."""

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from backend.market.region_maps import reference_maps
from backend.settings import ROOT
from tests.e2e.test_macro_heatmap_browser import workspace_fixture


def main():
    fixture = workspace_fixture()
    reviewed = json.loads((ROOT / "config/verified_regional_industry.json").read_text())
    maps = reference_maps()
    snapshots = json.loads((ROOT / "config/regional_structure.json").read_text())
    for code, market in reviewed["markets"].items():
        market["map"] = maps[code]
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
                os.environ.get("RATES_TEST_FRONTEND_URL", "http://127.0.0.1:7110/")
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
                navigation.get_by_role(
                    "button", name="原先有哪些內容", exact=True
                ).click()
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
                expect(equity_card).to_contain_text(
                    "待核實" if code == "FR" else "已恢復"
                )
                page.get_by_role(
                    "button", name="查看地方執政／反對黨", exact=True
                ).click()
                expect(
                    page.get_by_text("原記錄日期：2026-08-30", exact=False)
                ).to_be_visible()
                expected_rows = len(
                    fixture["regional_structure"]["markets"][code]["administration"][
                        "regions"
                    ]
                )
                expect(page.locator("tbody tr")).to_have_count(expected_rows)
                navigation.get_by_role("button", name="區域經濟帳", exact=True).click()
                expect(
                    page.get_by_text("歷史快照已恢復 · 待逐列核實", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role("img", name=f"{label}人口占比熱度地圖", exact=True)
                ).to_be_visible()
                if code == "UK":
                    expect(
                        page.get_by_role(
                            "link", name="ONS 修訂公告（2026-12-12 回查）", exact=False
                        )
                    ).to_be_visible()
                navigation.get_by_role(
                    "button", name="原先有哪些內容", exact=True
                ).click()
                print(
                    f"PASS {code}: inventory, politics {expected_rows} rows, regional geometry",
                    flush=True,
                )
            page.screenshot(path=str(output / "inventory-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            page.get_by_role("button", name="查看地方執政／反對黨", exact=True).click()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            page.screenshot(path=str(output / "politics-mobile.png"), full_page=True)
            assert not errors, errors
            print("PASS mobile inventory/politics; no page errors", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
