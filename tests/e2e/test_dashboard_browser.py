"""Verify current UI workflows without changing working data or broker sessions."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def main():
    # Apply the same schema migrations as normal API startup to the isolated copy.
    from backend.storage.sqlite_store import init_databases

    init_databases()
    output = ROOT / "docs" / "qa" / "project-cleanup"
    output.mkdir(parents=True, exist_ok=True)
    checks = []
    errors = []
    state = {
        "offline": False,
        "reports_failed": False,
        "crawler_result": None,
        "crawler_actions": [],
        "reconnect_calls": 0,
        "connection_override": None,
        "poll_failures": 0,
        "report_reads": 0,
        "refresh_posts": [],
        "refresh_busy_polls": 0,
    }
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    api = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.on("pageerror", lambda error: errors.append(str(error)))

                active_routes = set()

                def handle_api(route):
                    parsed = urlparse(route.request.url)
                    if parsed.path == "/api/reports":
                        state["report_reads"] += 1
                    if state["offline"]:
                        route.abort()
                    elif (
                        parsed.path == "/api/refresh" and route.request.method == "POST"
                    ):
                        state["refresh_posts"].append(route.request.post_data_json)
                        if len(state["refresh_posts"]) == 1:
                            route.fulfill(
                                status=409,
                                json={
                                    "error": "每日刷新執行中，請等候完成。",
                                    "code": "refresh_busy",
                                    "job_id": "busy-data-job",
                                    "message": "正在更新 Bloomberg 市場資料",
                                },
                            )
                        else:
                            route.fulfill(
                                status=202, json={"job_id": "queued-reports-job"}
                            )
                    elif parsed.path == "/api/refresh/busy-data-job":
                        state["refresh_busy_polls"] += 1
                        route.fulfill(
                            json={
                                "id": "busy-data-job",
                                "status": "running"
                                if state["refresh_busy_polls"] == 1
                                else "offline",
                                "message": "數據工作進度",
                            }
                        )
                    elif parsed.path == "/api/refresh/queued-reports-job":
                        route.fulfill(
                            json={
                                "id": "queued-reports-job",
                                "status": "success",
                                "message": "券報更新完成",
                            }
                        )
                    elif parsed.path == "/api/crawler/jobs/recovery-job":
                        if state["poll_failures"]:
                            state["poll_failures"] -= 1
                            route.abort()
                        else:
                            route.fulfill(
                                json={
                                    "job_id": "recovery-job",
                                    "state": "completed",
                                    "status": "success",
                                    "added": 0,
                                    "message": "原工作已接續完成",
                                }
                            )
                    elif parsed.path == "/api/connection/reconnect":
                        state["reconnect_calls"] += 1
                        state["connection_override"] = {
                            "connected": state["reconnect_calls"] > 1,
                            "checking": False,
                            "message": (
                                "Bloomberg 已重新連線"
                                if state["reconnect_calls"] > 1
                                else "Windows 尚未啟動，請啟動後再重連"
                            ),
                        }
                        route.fulfill(
                            status=202,
                            json={
                                "connection": {
                                    "connected": False,
                                    "checking": True,
                                    "message": "正在重新連線",
                                }
                            },
                        )
                    elif parsed.path == "/api/health" and state["connection_override"]:
                        route.fulfill(
                            json={
                                "status": "ok",
                                "connection": state["connection_override"],
                            }
                        )
                    elif state["reports_failed"] and parsed.path == "/api/reports":
                        route.fulfill(
                            status=503, json={"error": "Isolated broker error"}
                        )
                    elif state["crawler_result"] and parsed.path == "/api/crawler/run":
                        action = route.request.post_data_json
                        state["crawler_actions"].append(action)
                        route.fulfill(
                            json={
                                **state["crawler_result"],
                                "broker_id": action["broker_id"],
                            }
                        )
                    else:
                        response = route.fetch(
                            url=api
                            + parsed.path
                            + ("?" + parsed.query if parsed.query else ""),
                            timeout=60000,
                        )
                        if (
                            state["crawler_result"]
                            and parsed.path == "/api/crawler/status"
                        ):
                            payload = response.json()
                            payload["last_job"] = state["crawler_result"]
                            route.fulfill(json=payload)
                        else:
                            route.fulfill(response=response)

                def route_api(route):
                    active_routes.add(route.request)
                    try:
                        handle_api(route)
                    finally:
                        active_routes.discard(route.request)

                page.route("**/api/**", route_api)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_text("最新已核實經濟數據", exact=True).wait_for(
                    timeout=60000
                )
                page.get_by_role("button", name="更新券報", exact=True).click()
                page.get_by_text(
                    "正在更新：正在等候其他更新，完成後自動更新券報：數據工作進度",
                    exact=True,
                ).wait_for()
                assert page.get_by_role(
                    "button", name="更新券報中…", exact=True
                ).is_disabled()
                page.screenshot(path=str(output / "refresh-waiting.png"))
                page.get_by_text("券報更新已完成，報告已重載。", exact=True).wait_for(
                    timeout=60000
                )
                page.screenshot(path=str(output / "refresh-completed.png"))
                assert len(state["refresh_posts"]) == 2
                assert all(
                    p["include_brokers"] and not p["include_data"]
                    for p in state["refresh_posts"]
                )
                checks.append(
                    "report refresh waits for data and then completes its own job"
                )
                for name in [
                    "總覽",
                    "國際政治與互動",
                    "國家市場地圖",
                    "商品反應",
                    "目前部位",
                    "Trade Sheet",
                    "報告與 Commentary",
                    "每日複盤",
                    "資料管理",
                ]:
                    page.get_by_role("button", name=name, exact=True).first.click()
                    page.wait_for_timeout(100)
                    assert (
                        "資料介面暫時無法使用" not in page.locator("body").inner_text()
                    )
                    checks.append("navigation: " + name)

                page.get_by_role(
                    "button", name="國家市場地圖", exact=True
                ).first.click()
                countries = [
                    "美國 US",
                    "英國 UK",
                    "歐元區 EA",
                    "德國 DE",
                    "法國 FR",
                    "義大利 IT",
                    "西班牙 ES",
                ]
                tabs = [
                    "Macro",
                    "央行",
                    "央行預測路徑",
                    "Rates與財政",
                    "區域與產業",
                    "政治風險地圖",
                    "能源風險",
                    "Calendar",
                ]
                for country in countries:
                    page.get_by_role("button", name=country, exact=True).click()
                    for tab in tabs:
                        page.get_by_role("navigation", name="國家工作區").get_by_role(
                            "button", name=tab, exact=True
                        ).click()
                        page.wait_for_timeout(100)
                        assert (
                            page.get_by_role("navigation", name="國家工作區")
                            .get_by_role("button", name=tab, exact=True)
                            .get_attribute("aria-pressed")
                            == "true"
                        )
                        checks.append(country + ": " + tab)

                page.get_by_role("button", name="英國 UK", exact=True).click()
                page.get_by_role("navigation", name="國家工作區").get_by_role(
                    "button", name="Macro", exact=True
                ).click()
                page.get_by_role(
                    "button", name="如何將這些指標結合起來看", exact=True
                ).click()
                checks.append("macro integration guide")
                page.get_by_role("button", name="指標資料", exact=True).click()
                from backend.validation.data_audit import verified_checks_snapshot

                key, proof = max(
                    (
                        (key, value)
                        for key, value in verified_checks_snapshot().items()
                        if key[:2] == ("UK", "CPIH_UK")
                    ),
                    key=lambda pair: pair[0][2:],
                )
                card = page.locator(f'[data-observation-id="{":".join(key)}"]')
                assert (
                    f"{proof[0]:g}" in card.inner_text() and key[2] in card.inner_text()
                )
                checks.append(
                    "verified observation retains value, period and provenance"
                )

                page.get_by_role("button", name="每日複盤", exact=True).first.click()
                page.get_by_label("複盤日期", exact=True).fill("2030-02-01")
                page.get_by_label("判斷與市場反應", exact=True).fill(
                    "Cleanup browser diary"
                )
                page.get_by_role("button", name="保存人工紀錄", exact=True).click()
                page.get_by_text(
                    "人工紀錄已保存；未產生行情估值。", exact=True
                ).wait_for(timeout=60000)
                diary = page.locator("article").filter(has_text="Cleanup browser diary")
                diary.get_by_role("button", name="編輯紀錄", exact=True).click()
                page.get_by_role("button", name="盤前打卡", exact=True).click()
                page.get_by_text("盤前打卡完成", exact=True).wait_for()
                page.get_by_role("button", name="盤後打卡", exact=True).click()
                page.get_by_text("盤後打卡完成", exact=True).wait_for()
                checks.append("manual diary save, edit and both check-ins")

                page.get_by_role(
                    "button", name="報告與 Commentary", exact=True
                ).first.click()
                for label in ["市場共識與策略", "報告交易主題", "研報資料庫"]:
                    page.get_by_role("button", name=label).first.click()
                    page.wait_for_timeout(150)
                    checks.append("research: " + label)

                state["crawler_result"] = dict(
                    status="partial",
                    state="completed",
                    broker_id="all",
                    results=[
                        dict(
                            status="needs_login",
                            broker_id="barclays",
                            coverage_complete=False,
                            message="需要重新登入",
                            issues=[
                                dict(
                                    stage="listing",
                                    code="auth_required",
                                    message="券商登入已失效",
                                    action="完成登入後重試",
                                )
                            ],
                        ),
                        dict(
                            status="success",
                            broker_id="ms",
                            coverage_complete=True,
                            added=2,
                            message="更新完成，已保留兩份報告",
                        ),
                    ],
                )
                page.reload()
                page.get_by_role(
                    "button", name="報告與 Commentary", exact=True
                ).first.click()
                assert page.get_by_role("region", name="券商更新結果").count() == 0
                page.get_by_role("button", name="爬蟲狀態", exact=True).click()
                results = page.get_by_role("region", name="券商更新結果").first
                results.get_by_text("需要重新登入", exact=True).wait_for(timeout=60000)
                assert "更新完成，已保留兩份報告" in results.inner_text()
                results.locator("summary").first.click()
                assert "auth_required" in results.inner_text()
                checks.append(
                    "broker failure reason and successful peer remain visible after reload"
                )
                results.get_by_role("button", name="重試更新", exact=True).first.click()
                page.wait_for_function(
                    "() => !Array.from(document.querySelectorAll('button')).some(b=>b.textContent==='重試更新' && b.disabled)"
                )
                assert state["crawler_actions"][-1]["broker_id"] == "barclays"
                assert state["crawler_actions"][-1]["mode"] == "live"
                checks.append("broker recovery action targets the failed broker")
                for result in state["crawler_result"]["results"]:
                    result.update(
                        status="error", coverage_complete=False, message="尚未完成檢查"
                    )
                page.reload()
                page.get_by_role(
                    "button", name="報告與 Commentary", exact=True
                ).first.click()
                page.get_by_role("button", name="爬蟲狀態", exact=True).click()
                results.get_by_text("尚未完成檢查", exact=True).first.wait_for(
                    timeout=60000
                )
                assert results.get_by_text("涵蓋尚未完整", exact=True).count() == 2
                checks.append("all broker failures remain incomplete after reload")
                state["crawler_result"] = None

                page.get_by_role("button", name="資料管理", exact=True).first.click()
                page.get_by_text("資料品質稽核", exact=True).wait_for(timeout=60000)
                with page.expect_download() as download:
                    page.get_by_role(
                        "button", name="下載完整觀測核實清單 CSV", exact=True
                    ).click()
                assert Path(download.value.path()).stat().st_size > 1000
                checks.append("data-quality CSV download")

                page.get_by_role("button", name="總覽", exact=True).first.click()
                page.screenshot(path=str(output / "desktop.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                page.reload()
                page.get_by_text("最新已核實經濟數據", exact=True).wait_for(
                    timeout=60000
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth + 1"
                )
                page.screenshot(path=str(output / "mobile.png"), full_page=True)
                checks.append("desktop and mobile layout")

                state["reports_failed"] = True
                page.reload()
                page.get_by_text("最新已核實經濟數據", exact=True).wait_for(
                    timeout=60000
                )
                assert page.locator("[data-observation-id]").count() > 0
                checks.append("report failure keeps verified market data available")
                state["reports_failed"] = False
                state["offline"] = True
                page.reload()
                page.get_by_text("資料介面暫時無法使用", exact=True).wait_for(
                    timeout=60000
                )
                assert page.locator("[data-observation-id]").count() == 0
                checks.append("API outage clears stale market values")
                state["offline"] = False
                page.get_by_role("button", name="重新連線本機服務", exact=True).click()
                page.get_by_text("最新已核實經濟數據", exact=True).wait_for(
                    timeout=60000
                )
                assert page.locator("[data-observation-id]").count() > 0
                assert page.get_by_text("資料介面暫時無法使用", exact=True).count() == 0
                checks.append(
                    "manual API reconnect restores data and clears prior error"
                )
                page.get_by_role("button", name="資料管理", exact=True).first.click()
                page.get_by_text("來源連線與更新工作", exact=True).wait_for()
                reconnect = page.get_by_role(
                    "button", name="重新連線 Bloomberg", exact=True
                )
                reconnect.click()
                page.locator('[aria-label="連線控制"] output').get_by_text(
                    "Windows 尚未啟動，請啟動後再重連", exact=True
                ).wait_for()
                assert reconnect.is_enabled()
                reconnect.click()
                page.locator('[aria-label="連線控制"] output').get_by_text(
                    "Bloomberg 已重新連線", exact=True
                ).wait_for()
                assert (
                    page.get_by_text(
                        "本機 API：ok · 行情連線：已連線（仍須逐筆核實） · Bloomberg 已重新連線",
                        exact=True,
                    ).count()
                    == 1
                )
                assert state["reconnect_calls"] == 2
                assert reconnect.is_enabled()
                checks.append(
                    "Bloomberg reconnect shows cause, permits another attempt and recovers"
                )
                with page.expect_response("**/api/crawler/status"):
                    page.get_by_role(
                        "button", name="報告與 Commentary", exact=True
                    ).first.click()
                state["crawler_result"] = {
                    "job_id": "recovery-job",
                    "state": "running",
                    "status": "running",
                }
                state["poll_failures"] = 3
                before_actions = len(state["crawler_actions"])
                page.get_by_role("button", name="每日更新研報", exact=True).click()
                resume = page.get_by_role("button", name="重新取得爬蟲進度", exact=True)
                resume.wait_for(timeout=20000)
                before_reads = state["report_reads"]
                state["crawler_result"] = {
                    "job_id": "recovery-job",
                    "state": "completed",
                    "status": "success",
                    "message": "原工作已接續完成",
                }
                resume.click()
                page.get_by_text(
                    "完成: 原工作已接續完成（新增 0 篇，更新 0 篇）", exact=True
                ).first.wait_for(timeout=20000)
                page.wait_for_function(
                    "() => !Array.from(document.querySelectorAll('button')).some(b => b.textContent === '重新取得爬蟲進度')"
                )
                assert len(state["crawler_actions"]) == before_actions + 1
                assert state["report_reads"] > before_reads
                checks.append(
                    "interrupted crawler polling resumes one job and reloads reports"
                )
                assert not errors, errors
            finally:
                if "page" in locals() and not page.is_closed():
                    deadline = time.monotonic() + 65
                    while active_routes and time.monotonic() < deadline:
                        page.wait_for_timeout(50)
                    assert not active_routes, "API route handlers did not finish"
                    page.goto("about:blank")
                    page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    result = {"checks": checks, "page_errors": errors, "isolated_databases": True}
    (output / "browser-results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print(f"Passed {len(checks)} browser checks; no page errors.")


if __name__ == "__main__":
    main()
