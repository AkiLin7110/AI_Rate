"""Read-only visual checks of CPI provenance in the existing local dashboard."""

import json
import sys
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

from backend.settings import ROOT, RUNTIME_DIR

sys.path.insert(0, str(ROOT))
from backend.runtime import browser_launch_options

(RUNTIME_DIR / "logs/qa").mkdir(parents=True, exist_ok=True)

with urlopen("http://localhost:8765/api/trader-workspace") as response:
    workspace = json.load(response)
series = {
    row["series_id"]: row
    for row in workspace["series"]
    if row["series_id"] in {"CPI_US_ALL", "CPI_US_CORE"}
}
assert set(series) == {"CPI_US_ALL", "CPI_US_CORE"}
checks = []
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(
        **browser_launch_options(),
        headless=True,
    )
    page = browser.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    for width, height in [(1440, 1100), (390, 844)]:
        page.set_viewport_size({"width": width, "height": height})
        page.goto("http://localhost:7110/", wait_until="domcontentloaded")
        page.get_by_text("最新已核實經濟數據", exact=True).wait_for(timeout=60000)
        for view in ["總覽", "國家市場地圖"]:
            page.get_by_role("button", name=view, exact=True).first.click()
            if view == "國家市場地圖":
                page.get_by_role("button", name="美國 US", exact=True).click()
                page.get_by_role("button", name="Macro", exact=True).click()
            for sid, row in series.items():
                latest = row["latest"]
                meta = latest["official_series"]
                box = page.locator(f'[data-cpi-source="{meta["series_id"]}"]')
                box.wait_for(timeout=30000)
                text = box.inner_text()
                for expected in [
                    meta["series_id"],
                    "美國勞工統計局",
                    "未季節調整",
                    "去年同月",
                    "小數一位",
                    latest["release_vintage"],
                    "不是原始公告日",
                ]:
                    assert expected in text, (width, view, sid, expected)
                card = page.locator(f'[data-observation-id="{latest["id"]}"]')
                assert latest["period"] in card.inner_text()
                assert latest["verified_at"] == meta["snapshot_date"]
                assert latest["verified_at"] in card.inner_text()
                assert f'{latest["value"]:g}' in card.inner_text()
                for label, key in [
                    ("BLS 歷史數據", "data_url"),
                    ("BLS 原始 API", "api_url"),
                    ("BLS CPI 新聞公報", "release_url"),
                ]:
                    link = box.get_by_role("link", name=label, exact=False)
                    assert link.get_attribute("href") == meta[key]
                    assert link.get_attribute("target") == "_blank"
                checks.append(
                    f"{width}px / {view} / {sid}: value, period, series, method, snapshot and three official links"
                )
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth+1"
            )
            checks.append(f"{width}px / {view}: no page overflow")
        page.locator('[data-cpi-source="CUUR0000SA0"]').scroll_into_view_if_needed()
        page.screenshot(
            path=str(RUNTIME_DIR / f"logs/qa/us_cpi_sources_{width}_20261009.png")
        )
    browser.close()
assert not errors, errors
audit = {
    "checks": checks,
    "page_errors": errors,
    "latest": {sid: row["latest"] for sid, row in series.items()},
}
(RUNTIME_DIR / "logs/qa/us_cpi_sources_browser_20261009.json").write_text(
    json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
)
print(json.dumps({"checks": len(checks), "page_errors": errors}))
