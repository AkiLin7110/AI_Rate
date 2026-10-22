"""Automated local-app regression on disposable data, without broker logins."""

import json
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

AUDIT_DATE = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d")
from playwright.sync_api import sync_playwright
from reportlab.pdfgen.canvas import Canvas

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import backend.api.http_server as app
import backend.storage.sqlite_store as database
from backend.research.pdf_validation import report_pdf_matches
from backend.runtime import browser_launch_options
from backend.settings import ROOT, RUNTIME_DIR

(RUNTIME_DIR / "logs/qa").mkdir(parents=True, exist_ok=True)

checks, errors = [], []
state = {"heatmap": "success", "consensus": "success"}


def main():
    live = database.SHARED_DB
    with sqlite3.connect(f"file:{live}?mode=ro", uri=True) as conn:
        before = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    with tempfile.TemporaryDirectory(prefix="consensus-browser-") as temporary:
        folder = Path(temporary)
        clone = folder / "rates_workspace.sqlite3"
        with (
            sqlite3.connect(f"file:{live}?mode=ro", uri=True) as src,
            sqlite3.connect(clone) as dst,
        ):
            src.backup(dst)
        uploads = folder / "uploads"
        uploads.mkdir()
        for pdf in app.REPORT_UPLOAD_DIR.glob("*.pdf"):
            shutil.copy2(pdf, uploads / pdf.name)
        app.SHARED_DB = database.SHARED_DB = clone
        app.REPORT_UPLOAD_DIR = uploads
        day = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
        stamp = f"{day}T08:05:00+08:00"
        with sqlite3.connect(clone) as conn:
            candidates = conn.execute(
                "SELECT id,title,source_url,pdf_filename FROM reports WHERE pdf_filename!='' AND source_url!='' ORDER BY published_date DESC,id"
            ).fetchall()
            fixtures = [
                row
                for row in candidates
                if report_pdf_matches(uploads / row[3], row[3])
            ][:3]
            assert len(fixtures) == 3
            conn.execute(
                "UPDATE reports SET created_at=?,updated_at=? WHERE id=?",
                (stamp, stamp, fixtures[0][0]),
            )
            for fixture in fixtures[1:]:
                conn.execute(
                    "UPDATE reports SET created_at=?,updated_at=? WHERE id=?",
                    ("2026-10-01T00:00:00Z", stamp, fixture[0]),
                )
            conn.execute(
                "INSERT OR REPLACE INTO daily_refresh_items(job_id,refresh_day,refreshed_at,country,entity_key,change_type,payload_json) VALUES(?,?,?,?,?,?,?)",
                (
                    "isolated-today-report",
                    day,
                    stamp,
                    "GLOBAL",
                    "report:" + fixtures[2][0],
                    "changed",
                    json.dumps({"kind": "report", "source_url": fixtures[2][2]}),
                ),
            )

        class Handler(app.ApiHandler):
            def do_GET(self):
                if (
                    self.path.startswith("/api/reports/consensus")
                    and state["consensus"] == "503"
                ):
                    self._send({"error": "Isolated consensus unavailable"}, 503)
                    return
                if self.path.startswith("/api/reports/heatmap"):
                    if state["heatmap"] == "409":
                        self._send({"error": "Isolated heatmap 409"}, 409)
                        return
                    if state["heatmap"] == "timeout":
                        time.sleep(18)
                super().do_GET()

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        target = f"http://127.0.0.1:{http.server_port}"
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    **browser_launch_options(), headless=True
                )
                page = browser.new_page(
                    viewport={"width": 1440, "height": 1000}, reduced_motion="reduce"
                )
                page.on("pageerror", lambda error: errors.append(str(error)))

                def route_api(route):
                    parsed = urlparse(route.request.url)
                    response = route.fetch(
                        url=target
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else ""),
                        timeout=60000,
                    )
                    if parsed.path == "/api/reports/consensus" and response.ok:
                        state["consensus_payload"] = response.json()
                    try:
                        route.fulfill(response=response)
                    except Exception:
                        if state["heatmap"] != "timeout":
                            raise

                page.route("**/api/**", route_api)
                page.goto(
                    "http://127.0.0.1:7110/?verify=consensus-regression",
                    wait_until="domcontentloaded",
                )
                page.get_by_role(
                    "heading", name="最新已核實經濟數據", exact=True
                ).wait_for(timeout=60000)
                page.get_by_role(
                    "button", name="報告與 Commentary", exact=True
                ).first.click()
                page.get_by_role(
                    "heading", name="市場 Consensus → 交易焦點", exact=True
                ).wait_for(timeout=60000)
                panel = page.get_by_test_id("research-consensus")
                panel.locator("article").first.wait_for(timeout=60000)
                payload = state["consensus_payload"]
                assert f'分析日 {payload["as_of"]}' in panel.inner_text()
                if payload["stale_days"] is not None and payload["stale_days"] > 3:
                    assert "最新可讀研報距分析日" in panel.inner_text()
                else:
                    assert "最新可讀研報距分析日" not in panel.inner_text()
                checks.append(
                    "default consensus view and data-dependent freshness warning"
                )
                today = panel.get_by_test_id("today-research")
                today.wait_for()
                assert day in today.inner_text()
                for category, fixture in zip(
                    ("new", "record_updated", "changed"), fixtures
                ):
                    today.get_by_label("今日研報類別").select_option(category)
                    assert today.locator(
                        f'li[data-report-id="{fixture[0]}"]'
                    ).is_visible()
                    assert today.locator("li").count() > 0
                checks.append(
                    "today list distinguishes ingestion, unverified retouch and receipt-confirmed change"
                )
                today.get_by_label("今日研報類別").select_option("published")
                if payload["today_reports"]["published_count"] == 0:
                    assert today.locator("li").count() == 0
                    assert "沒有紀錄不代表已完成今日刷新" in today.inner_text()
                else:
                    assert (
                        today.locator("li").count()
                        == payload["today_reports"]["published_count"]
                    )
                checks.append("publication-only filter and honest empty-state handling")
                today.get_by_label("今日研報類別").select_option("new")
                today.locator(f'li[data-report-id="{fixtures[0][0]}"]').get_by_role(
                    "button"
                ).click()
                page.get_by_role("heading", name="研報完整內文", exact=True).wait_for()
                page.get_by_role("button", name="市場共識與策略", exact=True).click()
                today = panel.get_by_test_id("today-research")
                today.wait_for(timeout=60000)
                checks.append(
                    "today report opens the matching full-text library record"
                )
                state["consensus"] = "503"
                page.get_by_role("button", name="重新整理共識", exact=True).click()
                page.get_by_role("alert").filter(
                    has_text="Isolated consensus unavailable"
                ).wait_for()
                state["consensus"] = "success"
                page.get_by_role("button", name="重新載入共識", exact=True).click()
                panel.locator("article").first.wait_for(timeout=60000)
                checks.append("consensus service failure is visible and retry recovers")
                regional = panel.get_by_test_id("regional-consensus")
                regional.wait_for()
                assert "在庫研報期間" in regional.inner_text()
                if payload["stale_days"] is not None and payload["stale_days"] > 3:
                    assert "尚不足以確認今天的市場共識" in regional.inner_text()
                assert (
                    regional.get_by_test_id("regional-consensus-matrix")
                    .locator("[data-market]")
                    .count()
                    == 6
                )
                target_wind = regional.get_by_test_id("regional-wind").first
                identity = target_wind.get_attribute("data-row-id")
                target_wind.click()
                assert (
                    page.get_by_label("共識市場", exact=True).input_value()
                    == identity.split("-")[0]
                )
                page.wait_for_function(
                    '(id) => document.activeElement.id === "consensus-" + id',
                    arg=identity,
                )
                target_wind.click()
                page.wait_for_function(
                    '(id) => document.activeElement.id === "consensus-" + id',
                    arg=identity,
                )
                checks.append(
                    "six-region comparison and repeatable drill-down focuses the matching detail"
                )
                for width in (1440, 390):
                    page.set_viewport_size(
                        {"width": width, "height": 1000 if width == 1440 else 844}
                    )
                    page.get_by_label("共識市場", exact=True).select_option("US")
                    today.get_by_label("今日研報類別").select_option("all")
                    today.screenshot(
                        path=str(
                            ROOT
                            / f"data/audits/research_consensus_today_fixture_{width}_{AUDIT_DATE}.png"
                        ),
                        style='header.sticky, nav[aria-label="主要功能行動版"] { position: static !important; }',
                    )
                    assert "台北" in today.inner_text() and "發布" in today.inner_text()
                    checks.append(
                        f"{width}px today report timestamps, publication dates and filters"
                    )
                    headings = panel.get_by_role("heading", level=3).all_text_contents()
                    assert headings and all(
                        heading.startswith("美國 ·") for heading in headings
                    )
                    winds = panel.get_by_test_id("consensus-wind")
                    assert winds.count() == len(headings)
                    for wind in winds.all():
                        assert -70 <= float(wind.get_attribute("data-angle")) <= 70
                        if wind.get_attribute("data-reading") in ("待確認", "雙向分歧"):
                            assert wind.get_attribute("data-needle") == "false"
                    checks.append(
                        f"{width}px source-vote wind indicators and neutral insufficient/tied states"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth + 1"
                    )
                    regional.get_by_test_id("regional-wind").first.click()
                    page.wait_for_function(
                        '(id) => document.activeElement.id === "consensus-" + id',
                        arg=identity,
                    )
                    assert page.locator(f"#consensus-{identity}").bounding_box()[
                        "y"
                    ] >= (120 if width == 390 else 80)
                    checks.append(
                        f"{width}px drill-down detail stays below sticky navigation"
                    )
                    regional.screenshot(
                        path=str(
                            ROOT
                            / f"data/audits/research_consensus_regional_{width}_{AUDIT_DATE}.png"
                        ),
                        style='header.sticky, nav[aria-label="主要功能行動版"] { position: static !important; }',
                    )
                    checks.append(
                        f"{width}px all-region comparison remains visible while detail market is filtered"
                    )
                    page.screenshot(
                        path=str(
                            ROOT
                            / f"data/audits/research_consensus_regional_page_{width}_{AUDIT_DATE}.png"
                        )
                    )
                    winds.first.locator("..").locator("..").locator("..").screenshot(
                        path=str(
                            ROOT
                            / f"data/audits/research_consensus_regional_detail_{width}_{AUDIT_DATE}.png"
                        )
                    )
                    checks.append(
                        f"{width}px country filter and no horizontal overflow"
                    )
                page.set_viewport_size({"width": 1440, "height": 1000})
                panel.locator("summary").filter(has_text="3. 查看支持").first.click()
                assert panel.locator("blockquote").count() > 0
                panel.get_by_role(
                    "button", name="查看這篇研報", exact=True
                ).first.click()
                page.get_by_role("heading", name="研報完整內文", exact=True).wait_for()
                assert "undefined" not in page.locator("body").inner_text()
                checks.append("source evidence opens matching full-text report")
                page.get_by_role("button", name="日報", exact=True).click()
                daily = page.locator("h4").count()
                assert daily > 0
                page.get_by_role("button", name="週報", exact=True).click()
                assert page.locator("h4").count() > 0
                checks.append("daily and weekly library filters retain results")
                page.get_by_role("button", name="全部報告", exact=True).click()
                page.get_by_placeholder("搜尋標題、內文、標籤...").fill(
                    "no-matching-report-fixture"
                )
                assert page.get_by_text("無符合條件之研報", exact=True).is_visible()
                page.get_by_placeholder("搜尋標題、內文、標籤...").fill("")
                checks.append("empty search state")
                page.get_by_role("button", name="新增研報", exact=True).click()
                page.get_by_role("textbox", name="報告來源網站", exact=True).fill(
                    "Isolated Test Desk"
                )
                page.get_by_role("textbox", name="來源網址", exact=True).fill(
                    "https://example.com/research-fixture"
                )
                page.get_by_role("textbox", name="標題", exact=True).fill(
                    "Isolated PDF commentary fixture"
                )
                page.get_by_role("textbox", name="推論", exact=True).fill(
                    "Manual note retained after extraction"
                )
                pdf = folder / "fixture.pdf"
                canvas = Canvas(str(pdf))
                canvas.drawString(
                    20,
                    740,
                    "Original fixture: inflation and growth can affect Treasury yields and market pricing.",
                )
                canvas.save()
                page.locator("input[type=file]").set_input_files(str(pdf))
                page.get_by_text("已擷取 1 頁", exact=False).wait_for(timeout=30000)
                assert (
                    page.get_by_role("textbox", name="推論", exact=True).input_value()
                    == "Manual note retained after extraction"
                )
                assert (
                    "[Page 1]"
                    in page.get_by_role(
                        "textbox", name="Markdown內容", exact=True
                    ).input_value()
                )
                page.get_by_role("button", name="保存報告", exact=True).click()
                page.get_by_role(
                    "button", name=f"研報資料庫 {before + 1}", exact=True
                ).wait_for(timeout=30000)
                checks.append(
                    "PDF upload, numbered extraction, manual-note retention and save in clone"
                )
                page.get_by_role(
                    "button", name=re.compile(r"^報告交易主題(?: \d+)?$")
                ).click()
                page.get_by_role("button", name="重新整理主題", exact=True).wait_for(
                    timeout=30000
                )
                state["heatmap"] = "409"
                page.get_by_role("button", name="重新整理主題", exact=True).click()
                page.get_by_text("Isolated heatmap 409", exact=True).wait_for()
                checks.append("409 shows error and retry rather than endless spinner")
                state["heatmap"] = "timeout"
                page.get_by_role("button", name="重新載入", exact=True).click()
                page.get_by_text(
                    "HeatMap 載入超過 15 秒，請確認本機 API 後再重試。", exact=True
                ).wait_for(timeout=30000)
                checks.append("15-second timeout terminates loading")
                state["heatmap"] = "success"
                page.get_by_role("button", name="重新載入", exact=True).click()
                page.get_by_role("button", name="重新整理主題", exact=True).wait_for(
                    timeout=30000
                )
                checks.append("retry recovers after service failure")
                assert not errors, errors
                page.unroute_all(behavior="ignoreErrors")
                browser.close()
        finally:
            http.shutdown()
            http.server_close()
    with sqlite3.connect(f"file:{live}?mode=ro", uri=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == before
    checks.append("live report count unchanged")
    output = {"checks": checks, "page_errors": errors}
    (
        RUNTIME_DIR / f"logs/qa/research_consensus_today_browser_{AUDIT_DATE}.json"
    ).write_text(json.dumps(output, ensure_ascii=False, indent=2))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
