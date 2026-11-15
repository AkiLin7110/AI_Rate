"""Independent daily scan: numeric example, dated sources, filters and retry."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
import time
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market import daily_anomalies as daily
from backend.runtime import browser_launch_options
from backend.settings import ROOT
from backend.storage.sqlite_store import init_databases


def main():
    init_databases()
    day = date.fromisoformat(daily.previous_session())
    days, cursor = [], day
    while len(days) < 22:
        if cursor.weekday() < 5:
            days.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    days.reverse()
    points = [
        dict(
            observation_date=d,
            value=4 + (i % 2) * 0.01 if i < 21 else 4.05,
            source="bloomberg",
        )
        for i, d in enumerate(days)
    ]
    items = [
        dict(
            country=c,
            series_id=s,
            name=name,
            ticker=s,
            unit="pct",
            kind="yield",
            tenor="10Y",
            points=22,
        )
        for c, s, name in [
            ("UK", "test-uk", "UK daily anomaly"),
            ("US", "test-us", "US normal"),
            ("FR", "test-fr", "FR missing"),
        ]
    ]
    report = dict(
        id="test-news",
        title="Daily UK Test News",
        report_type="BBG News",
        published_date=day.isoformat() + "T15:30:00",
        source_url="https://example.com/test-news",
        body="UK gilt yields rose after inflation news changed the expected policy rate path.",
    )
    state = dict(fail=False, unavailable=False)

    def history(country, series):
        if series == "test-fr":
            return []
        if series == "test-us":
            return [{**p, "value": 4 + (i % 2) * 0.01} for i, p in enumerate(points)]
        return points

    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    output = ROOT / "docs/qa/daily-anomalies"
    output.mkdir(parents=True, exist_ok=True)
    errors, active = [], set()
    try:
        with (
            patch.object(daily.backtesting, "catalog", return_value=items),
            patch.object(daily.backtesting, "_history", side_effect=history),
            patch.object(
                daily,
                "dated_reports",
                side_effect=lambda _: (
                    ([], "unavailable", False)
                    if state["unavailable"]
                    else ([report], "ok", False)
                ),
            ),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport=dict(width=1440, height=1000))
            page.on("pageerror", lambda e: errors.append(str(e)))

            def route_api(route):
                active.add(route.request)
                try:
                    parsed = urlparse(route.request.url)
                    if parsed.path == "/api/market/daily-anomalies" and state["fail"]:
                        route.fulfill(
                            status=503, json={"error": "測試掃描來源暫時失敗"}
                        )
                        return
                    response = route.fetch(
                        url=f"http://127.0.0.1:{server.server_port}"
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else ""),
                        timeout=60000,
                    )
                    route.fulfill(response=response)
                finally:
                    active.discard(route.request)

            page.route("**/api/**", route_api)
            try:
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role(
                    "button", name="每日異常掃描", exact=True
                ).first.click()
                detail = page.get_by_role("region", name="每日異常明細")
                expect(detail).to_contain_text("5.00 倍", timeout=60000)
                expect(page.get_by_label("平均日跳動倍數")).to_have_value("2")
                expect(detail).to_contain_text("異常門檻為 2.00 bp")
                expect(detail).to_contain_text("+5.00 bp")
                expect(detail).to_contain_text("Daily UK Test News")
                expect(detail).to_contain_text(day.isoformat() + "T15:30:00")
                expect(detail.get_by_role("link", name="開啟來源")).to_have_attribute(
                    "href", "https://example.com/test-news"
                )
                expect(detail.locator("svg[aria-label]")).to_be_visible()
                page.screenshot(path=str(output / "desktop.png"), full_page=True)
                page.get_by_label("異常結果篩選").select_option("unavailable")
                expect(page.get_by_role("region", name="每日異常明細")).to_contain_text(
                    "基準不足"
                )
                page.get_by_label("異常結果篩選").select_option("all")
                page.get_by_label("異常掃描國家").select_option("US")
                page.get_by_role("button", name="US normal", exact=True).click()
                expect(detail).to_contain_text("門檻內")
                expect(detail).to_contain_text("本次未找到當日相關內文")
                page.get_by_label("異常掃描國家").select_option("all")
                page.get_by_label("異常結果篩選").select_option("anomalies")
                page.get_by_label("平均日跳動倍數").fill("6")
                page.get_by_role("button", name="重新掃描每日異常", exact=True).click()
                expect(
                    page.get_by_text(
                        "此篩選沒有異常商品；可查看全部商品或待補資料。", exact=True
                    )
                ).to_be_visible(timeout=60000)
                page.get_by_label("平均日跳動倍數").fill("2")
                state["fail"] = True
                page.get_by_role("button", name="重新掃描每日異常", exact=True).click()
                expect(page.get_by_role("alert")).to_contain_text("HTTP 503")
                expect(detail).to_have_count(0)
                state["fail"] = False
                state["unavailable"] = True
                page.get_by_role("button", name="重試每日掃描", exact=True).click()
                expect(detail).to_contain_text("來源庫暫時無法讀取", timeout=60000)
                expect(detail).to_contain_text("5.00 倍")
                page.set_viewport_size(dict(width=390, height=844))
                page.screenshot(path=str(output / "mobile.png"), full_page=True)
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth + 1"
                )
                assert not errors, errors
                print(
                    "Passed daily anomaly numeric/source/filter/retry/mobile browser checks",
                    flush=True,
                )
            finally:
                deadline = time.monotonic() + 65
                while active and time.monotonic() < deadline:
                    page.wait_for_timeout(50)
                assert not active
                page.goto("about:blank")
                page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
