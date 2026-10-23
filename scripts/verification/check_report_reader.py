"""Exercise the real ReportsView with synthetic API responses and no database writes.

Run with ./run.sh python -m scripts.verification.check_report_reader while Vite
is running on port 7110. Screenshots and the disposable HTML stay in docs/qa/.
"""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/qa/report-reader"
TITLE = "September CPI: Well, well, well"
THEME = {
    "id": "theme-cpi",
    "report_id": "barclays-cpi",
    "country": "US",
    "title": "通膨降溫與利率路徑",
    "driver": "Fixture: inflation moderation",
    "research_recommendation": "觀察後續數據，保留原文條件。",
    "recommended_expression": "介面驗證範例，不代表交易建議。",
    "original_paragraph": "Fixture quotation: core CPI was 2.0% year on year.",
    "broker_id": "barclays",
    "broker_name": "Barclays Live",
    "broker_badge_class": "bg-slate-100",
    "date": "2026-10-23",
    "phase_id": "bull_steepening",
    "horizon": "1m",
    "risk_catalyst": "後續通膨數據",
}


def fixtures():
    reports = [
        {
            "id": "barclays-cpi",
            "title": TITLE + " (opens in a new tab)",
            "source_name": "Barclays Live",
            "source_url": "https://example.test/research/cpi",
            "report_date": "2026-10-24",
            "published_date": "2026-10-23",
            "report_cadence": "daily",
            "asset_class": "macro",
            "pdf_filename": "synthetic-cpi-report.pdf",
            "pdf_size": 351000,
            "version": 1,
            "author": "Research desk",
            "body": "Synthetic original report.\n" + "Original evidence 2.0%.\n" * 80,
            "zero_inference_json": json.dumps(
                {
                    "core_conclusion": "最新核心通膨低於預期，價格壓力持續放緩。研究觀點仍須以原文條件與後續資料為依據。此為介面驗證範例。",
                    "key_arguments_and_data": [
                        "核心 CPI 年增率：2.0%；整體 CPI 年增率：2.2%。",
                        "市場預期：核心 CPI 2.3%，整體 CPI 2.4%。",
                        "數值與比較基準完整保留，方便逐項查核。",
                        "關注後續政策會議與價格分項變化。",
                    ],
                    "strategy_recommendations": "觀察後續數據；原文條件未滿足前維持既有研究判斷。",
                    "quote_evidence": "The latest core inflation print unexpectedly fell, with downside surprises broadly based.",
                },
                ensure_ascii=False,
            ),
            "trading_themes_json": json.dumps([THEME], ensure_ascii=False),
        },
        {
            "id": "weekly",
            "title": "Global rates weekly: A longer view of policy and government bond supply",
            "source_name": "HSBC Research",
            "published_date": "2026-10-22",
            "report_date": "2026-10-23",
            "report_cadence": "weekly",
            "asset_class": "bond",
            "body": "Weekly original text.",
            "child_reports_json": json.dumps(
                [
                    {
                        "id": "child",
                        "title": "Treasury auction details",
                        "body": "Synthetic auction details",
                    }
                ]
            ),
        },
        {
            "id": "child",
            "title": "Treasury auction details",
            "parent_report_id": "weekly",
            "source_name": "Desk",
            "report_tier": "deep_dive",
            "body": "Synthetic auction details",
        },
    ]
    summary = json.loads(reports[0]["zero_inference_json"])
    summary["tables"] = [
        {
            "id": "synthetic-yields",
            "type": "yield",
            "title": "利率統計（驗證範例）",
            "columns": [
                {"key": "tenor", "label": "期限", "type": "text"},
                {"key": "yield", "label": "殖利率", "type": "number"},
            ],
            "rows": [{"tenor": "2Y", "yield": 2.0}, {"tenor": "10Y", "yield": 2.2}],
        }
    ]
    reports[0]["zero_inference_json"] = json.dumps(summary, ensure_ascii=False)
    for i in range(28):
        reports.append(
            {
                "id": f"desk-{i}",
                "title": f"研究觀察 {i + 1:02d}：全球利率、通膨與政策路徑的中期展望與市場數據追蹤",
                "source_name": "Desk",
                "published_date": "2026-10-21",
                "report_date": "2026-10-21",
                "body": "Synthetic desk report",
                "report_cadence": "daily",
                "asset_class": "bond",
            }
        )
    return reports


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    html = OUTPUT / "fixture.html"
    html.write_text(
        '<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>研報 UI 驗證</title><div id="root"></div><script type="module" src="/tests/support/report_reader_fixture.tsx"></script></html>',
        encoding="utf-8",
    )
    state = {
        "reports": fixtures(),
        "pending": None,
        "mutations": [],
    }
    errors, checks = [], []

    def check(message):
        checks.append(message)
        print(message, flush=True)

    heatmap = {
        "macro_themes": [],
        "strategy_themes": [],
        "country_focus_matrix": {},
        "broker_views": [],
        "market_takeaways": {
            "headline": "Fixture",
            "top_macro_drivers": [],
            "top_trade_expressions": [],
        },
        "thematic_timeline": {
            "periods": [],
            "paradigm_shifts": [],
            "timeline_items": [THEME],
        },
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(), headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            reduced_motion="reduce",
            accept_downloads=True,
        )
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            request = route.request
            path = urlparse(request.url).path
            if request.method == "GET":
                if path == "/api/reports":
                    route.fulfill(json={"items": state["reports"]})
                elif path == "/api/trading-themes":
                    route.fulfill(json={"items": [THEME]})
                elif path.startswith("/api/reports/heatmap"):
                    route.fulfill(json=heatmap)
                elif path == "/api/crawler/status":
                    route.fulfill(json={})
                elif path.endswith("/pdf"):
                    route.fulfill(
                        body=b"%PDF-1.4\n%%EOF",
                        content_type="application/pdf",
                        headers={
                            "Content-Disposition": 'attachment; filename="fixture.pdf"'
                        },
                    )
                elif path == "/api/reports/export":
                    route.fulfill(
                        body="Synthetic export",
                        headers={
                            "Content-Disposition": 'attachment; filename="fixture.txt"'
                        },
                    )
                else:
                    route.fulfill(
                        status=503, json={"error": "Isolated fixture endpoint"}
                    )
                return
            state["mutations"].append(
                {
                    "method": request.method,
                    "path": path,
                    "body": request.post_data_json if request.post_data else None,
                }
            )
            if path == "/api/reports/download-barclays-pdf":
                state["pending"] = route
            elif path == "/api/brokers/sync":
                route.fulfill(
                    json={
                        "status": "no_results",
                        "state": "completed",
                        "total_added": 0,
                    }
                )
            elif path == "/api/reports/clear":
                data = request.post_data_json if request.post_data else None
                ids = (
                    data["report_ids"]
                    if data
                    else [item["id"] for item in state["reports"]]
                )
                state["reports"] = [
                    item for item in state["reports"] if item["id"] not in ids
                ]
                route.fulfill(json={"status": "success"})
            elif request.method == "DELETE":
                state["reports"] = [
                    item
                    for item in state["reports"]
                    if item["id"] != path.rsplit("/", 1)[-1]
                ]
                route.fulfill(json={"status": "success"})
            else:
                raise AssertionError(f"Unexpected mutation: {path}")

        context.route("**/api/**", api)
        context.route(
            "https://example.test/**",
            lambda route: route.fulfill(body="Synthetic original"),
        )
        url = (
            os.environ.get("READER_TEST_BASE_URL", "http://127.0.0.1:7110")
            + "/docs/qa/report-reader/fixture.html"
        )

        def database():
            page.get_by_role("button", name=re.compile("^研報資料庫")).click()
            expect(page.locator(".reader-report-row")).to_have_count(
                len(state["reports"])
            )

        def open_report(title):
            page.locator(".reader-row-title").get_by_role(
                "button", name=title, exact=True
            ).click()

        print("Opening isolated reader fixture", flush=True)
        page.goto(url)
        database()
        page.screenshot(path=str(OUTPUT / "initial.png"))
        expect(page.locator(".report-reader")).to_have_attribute("data-wide", "true")
        expect(page.locator(".reader-heading h2")).to_have_text(TITLE)
        expect(page.locator(".reader-filters")).to_have_count(0)
        assert (
            page.locator(".reader-row-title").first.evaluate(
                "el => getComputedStyle(el).fontSize"
            )
            == "14px"
        )
        assert (
            page.locator(".reader-summary").evaluate(
                "el => getComputedStyle(el).fontSize"
            )
            == "16px"
        )
        expect(page.locator(".reader-summary table")).to_have_count(1)
        check(
            "readable title/summary, original statistics table and display-only title cleanup"
        )

        splitter = page.get_by_role("separator", name="調整研報清單寬度")
        splitter.focus()
        splitter.press("ArrowRight")
        expect(splitter).to_have_attribute("aria-valuenow", "39")
        page.reload()
        database()
        expect(splitter).to_have_attribute("aria-valuenow", "39")
        splitter = page.get_by_role("separator", name="調整研報清單寬度")
        box = splitter.bounding_box()
        page.mouse.move(box["x"] + 6, box["y"] + 100)
        page.mouse.down()
        page.mouse.move(box["x"] + 140, box["y"] + 100, steps=8)
        page.mouse.up()
        assert float(splitter.get_attribute("aria-valuenow")) > 39
        splitter.dblclick()
        expect(splitter).to_have_attribute("aria-valuenow", "38")
        check("keyboard/pointer resizing, persistence and double-click reset")

        page.get_by_role("button", name="篩選", exact=True).click()
        filters = page.locator(".reader-filters")
        assert (
            filters.bounding_box()["height"]
            <= page.locator(".reader-list-panel").bounding_box()["height"] * 0.35 + 1
        )
        filters.get_by_role("button", name="Barclays Live", exact=True).click()
        expect(page.locator(".reader-report-row")).to_have_count(1)
        page.get_by_role("button", name=re.compile("^篩選")).click()
        expect(filters).to_have_count(0)
        expect(page.locator(".reader-report-row")).to_have_count(1)
        page.get_by_role("button", name="清除篩選").click()
        page.get_by_role("textbox", name="搜尋研報").fill("Global rates weekly")
        expect(page.locator(".reader-report-row")).to_have_count(1)
        page.get_by_role("textbox", name="搜尋研報").fill("")
        check("filter height cap, filter persistence on collapse, clearing and search")

        more = page.locator(".reader-heading").get_by_role(
            "button", name="更多", exact=True
        )
        more.click()
        page.keyboard.press("Escape")
        expect(more).to_be_focused()
        more.press("ArrowDown")
        expect(page.get_by_role("menuitem", name="更新券商報告")).to_be_focused()
        page.keyboard.press("Escape")
        check("menu keyboard navigation, Escape and restored focus")

        with page.expect_download():
            page.get_by_role("link", name="下載 PDF", exact=True).click()
        with page.expect_popup() as popup:
            page.get_by_role("link", name="開啟原文（另開新分頁）").click()
        popup.value.close()
        page.get_by_role("button", name="清單工具").click()
        with page.expect_download():
            page.get_by_role("menuitem", name="匯出 CSV").click()
        more.click()
        page.get_by_role("menuitem", name="文件資訊", exact=True).click()
        expect(page.locator(".reader-document-info")).to_have_attribute("open", "")
        expect(page.locator(".reader-document-info")).to_contain_text(
            "synthetic-cpi-report.pdf"
        )
        check("download, original link, export and document metadata")

        more.click()
        page.get_by_role("menuitem", name="將原版 PDF 存入本機").click()
        expect(page.locator(".reader-progress")).to_contain_text("正在將原版 PDF")
        state["pending"].fulfill(
            status=503, json={"message": "隔離測試：PDF 暫時無法取得"}
        )
        expect(
            page.locator(".reader-detail-panel").get_by_role("alert")
        ).to_contain_text("PDF 暫時無法取得")
        more.click()
        page.get_by_role("menuitem", name="更新券商報告", exact=True).click()
        expect(page.locator(".reader-detail-panel").get_by_role("alert")).to_have_count(
            0
        )
        assert state["mutations"][-1]["body"]["broker_id"] == "barclays"
        check("pending PDF status, visible failure, recovery and broker routing")

        detail = page.locator(".reader-detail-panel")
        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="研報原文", exact=True
        ).click()
        detail.evaluate("el => el.scrollTop = 600")
        assert detail.evaluate("el => el.scrollTop") > 0
        assert (
            page.locator(".reader-tabs").bounding_box()["y"]
            >= detail.bounding_box()["y"] - 1
        )
        open_report(
            "Global rates weekly: A longer view of policy and government bond supply"
        )
        expect(page.locator(".original-text-view")).to_be_visible()
        assert page.locator(".original-text-view").evaluate("el => el.scrollTop") == 0
        expect(page.get_by_role("button", name="PDF 尚未取得")).to_be_disabled()
        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="關聯專題 1"
        ).click()
        expect(detail).to_contain_text("Treasury auction details")
        open_report(TITLE)
        expect(
            page.get_by_role("navigation", name="研報內容").get_by_role(
                "button", name="摘要", exact=True
            )
        ).to_have_attribute("aria-pressed", "true")
        check(
            "sticky tabs, reader scroll reset, missing PDF, child tabs and empty-state fallback"
        )

        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="交易主題 1"
        ).click()
        expect(detail).to_contain_text(THEME["title"])
        more.click()
        page.get_by_role("menuitem", name="全部展開", exact=True).click()
        expect(page.locator(".reader-summary")).to_be_visible()
        expect(page.locator(".report-original")).to_be_visible()
        check("theme content and expand-all actions")

        page.get_by_role("button", name=re.compile("^報告交易主題")).click()
        page.get_by_role("button", name=re.compile("主題時間軸")).click()
        page.get_by_role("button", name=re.compile("在研報庫中查看細節")).click()
        expect(page.locator("[data-highlighted-theme=true]")).to_be_visible()
        expect(
            page.get_by_role("navigation", name="研報內容").get_by_role(
                "button", name="交易主題 1"
            )
        ).to_have_attribute("aria-pressed", "true")
        check("theme timeline opens the matching report, tab and highlighted theme")

        # Snapshot only synthetic content, with the normal summary view restored.
        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="摘要", exact=True
        ).click()
        if page.locator(".reader-document-info").get_attribute("open") is not None:
            page.locator(".reader-document-info summary").click()
        page.locator(".reader-detail-panel").evaluate("el => el.scrollTop = 0")
        for width, height in [(1440, 900), (1920, 1080)]:
            page.set_viewport_size({"width": width, "height": height})
            expect(page.locator(".report-reader")).to_have_attribute(
                "data-wide", "true"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(OUTPUT / f"desktop-{width}.png"))
        check("1440 and 1920 desktop layouts without horizontal overflow")

        for width, height in [(834, 1112), (390, 844)]:
            page.set_viewport_size({"width": width, "height": height})
            expect(page.locator(".report-reader")).to_have_attribute(
                "data-wide", "false"
            )
            if page.get_by_role("button", name="返回清單").is_visible():
                page.get_by_role("button", name="返回清單").click()
            scroll = page.locator(".reader-list-scroll")
            scroll.evaluate("el => el.scrollTop = 600")
            target = page.locator(".reader-row-title button").nth(7)
            target.scroll_into_view_if_needed()
            before = scroll.evaluate("el => el.scrollTop")
            target.click()
            expect(page.locator(".reader-heading h2")).to_be_focused()
            page.screenshot(path=str(OUTPUT / f"detail-{width}.png"))
            page.get_by_role("button", name="返回清單").click()
            expect(target).to_be_focused()
            assert scroll.evaluate("el => el.scrollTop") == before
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(OUTPUT / f"list-{width}.png"))
        check("tablet/mobile navigation, retained list position and no overflow")

        page.set_viewport_size({"width": 1440, "height": 900})
        page.locator(".reader-list-scroll").evaluate("el => el.scrollTop = 0")
        page.on("dialog", lambda dialog: dialog.accept())
        first = page.locator(".reader-report-row").first
        first.get_by_role("button", name=re.compile("^研報操作：")).click()
        page.get_by_role("menuitem", name="刪除此篇研報").click()
        expect(page.locator(".reader-report-row")).to_have_count(30)
        for row in page.locator(".reader-report-row").all()[:2]:
            row.get_by_role("checkbox").check()
        page.get_by_role("button", name="刪除選取", exact=True).click()
        expect(page.locator(".reader-report-row")).to_have_count(28)
        assert len(state["mutations"][-1]["body"]["report_ids"]) == 2
        check(
            "single and batch deletion preserve explicit confirmation and selected IDs"
        )

        assert not errors, errors
        result = {"checks": checks, "page_errors": errors, "synthetic_only": True}
        (OUTPUT / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        context.close()
        browser.close()
    html.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
