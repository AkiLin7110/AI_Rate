"""Exercise Citi source/asset filtering and faithful saved web originals."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT
from backend.storage.sqlite_store import init_databases


def main():
    init_databases()
    reports = [
        dict(
            id="synthetic-citi-fx",
            title="Synthetic CitiFX Quant Original",
            source_name="Citi",
            source_url="https://www.citivelocity.com/fxcp/#/wire/123",
            asset_class="fx",
            report_tier="regular",
            original_format="html",
        ),
        dict(
            id="synthetic-citi-desk",
            title="Synthetic Citi Desk Commentary",
            source_name="Citi",
            asset_class="bond",
            report_tier="regular",
            original_format="html",
        ),
        dict(
            id="synthetic-citi-weekly",
            title="Synthetic Citi Rates Weekly",
            source_name="Citi",
            asset_class="bond",
            report_tier="weekly",
            report_cadence="weekly",
            original_format="html",
        ),
        dict(
            id="synthetic-bofa",
            title="Synthetic BofA FOREX",
            source_name="BofA",
            asset_class="forex",
            report_tier="regular",
        ),
    ]
    for report in reports:
        report.update(
            published_date="2026-11-16",
            report_date="2026-11-16",
            body=report["title"]
            + "\nCiti Markets\nComplete synthetic original body. END-OF-ORIGINAL",
            pdf_available=False,
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    api = f"http://127.0.0.1:{server.server_port}"
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**browser_launch_options(), headless=True)
            page = None
            try:
                page = browser.new_page(viewport=dict(width=1440, height=1050))
                page.on("pageerror", lambda error: errors.append(str(error)))

                def handle(route):
                    parsed = urlsplit(route.request.url)
                    if parsed.path == "/api/reports":
                        route.fulfill(json={"items": reports})
                    elif parsed.path.rsplit("/", 1)[-1] in {r["id"] for r in reports}:
                        report = next(
                            (
                                r
                                for r in reports
                                if r["id"] == parsed.path.rsplit("/", 1)[-1]
                            ),
                            None,
                        )
                        route.fulfill(json={"item": report})
                    elif route.request.method != "GET":
                        route.abort()
                    else:
                        # Forward the request itself. A second fetch/fulfill can
                        # outlive React's cancelled startup requests on teardown.
                        route.continue_(
                            url=api
                            + parsed.path
                            + ("?" + parsed.query if parsed.query else ""),
                        )

                page.route("**/api/**", handle)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role("button", name="報告與 Commentary", exact=True).click()
                try:
                    page.get_by_role("button", name="研報資料庫").click(timeout=15000)
                except Exception:
                    print("Browser errors:", errors)
                    output = ROOT / "docs/qa/citi"
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(
                        path=str(output / "failed-filters.png"), full_page=True
                    )
                    raise
                page.locator(".reader-report-row").filter(
                    has_text="Synthetic CitiFX Quant Original"
                ).wait_for()
                page.get_by_role("button", name="篩選", exact=True).click()
                sources = page.get_by_role("group", name="券商來源（可複選）")
                assets = page.get_by_role("group", name="資產類別（可複選）")
                sources.get_by_role("button", name="Citi", exact=True).click()
                assert page.locator(".reader-report-row").count() == 3
                assets.get_by_role("button", name="外匯／EM", exact=True).click()
                assert page.locator(".reader-report-row").count() == 1
                page.get_by_role(
                    "button", name="Synthetic CitiFX Quant Original", exact=True
                ).click()
                page.get_by_role("button", name="研報原文", exact=True).click()
                page.get_by_text(
                    "此篇為官方網頁原文，已保存全文。", exact=True
                ).wait_for()
                assert page.get_by_text("END-OF-ORIGINAL", exact=False).count() > 0
                assert page.get_by_text("尚未取得原版 PDF", exact=False).count() == 0
                assert (
                    page.get_by_role("button", name="重新取得 PDF", exact=True).count()
                    == 0
                )
                output = ROOT / "docs/qa/citi"
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / "web-original.png"), full_page=True)
                assets.get_by_role("button", name="外匯／EM", exact=True).click()
                assets.get_by_role("button", name="債券利率", exact=True).click()
                assert page.locator(".reader-report-row").count() == 2
                page.get_by_role("button", name="週報", exact=True).click()
                assert page.locator(".reader-report-row").count() == 1
                assert (
                    page.get_by_role(
                        "button", name="Synthetic Citi Rates Weekly", exact=True
                    ).count()
                    == 1
                )
                assert not errors, errors
                print(
                    "PASS: Citi source, FX/bond sections, weekly filter, full saved web original and no misleading PDF controls"
                )
            finally:
                if page:
                    page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


if __name__ == "__main__":
    main()
