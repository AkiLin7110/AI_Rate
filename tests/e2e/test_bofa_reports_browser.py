"""Exercise report-library filters with synthetic BofA/legacy reports only."""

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
            id="synthetic-liquid",
            title="Liquid Insight: Synthetic funding update",
            source_name="BofA",
            asset_class="fx_swap",
            report_tier="regular",
        ),
        dict(
            id="synthetic-weekly",
            title="Global FX weekly: Synthetic dollar update",
            source_name="BofA",
            asset_class="forex",
            report_tier="weekly",
            report_cadence="weekly",
        ),
        dict(
            id="synthetic-legacy",
            title="Synthetic EM daily",
            source_name="HSBC",
            asset_class="fx",
            report_tier="regular",
            report_cadence="daily",
        ),
    ]
    for report in reports:
        report.update(
            published_date="2026-11-16",
            report_date="2026-11-16",
            body="Synthetic fixture; no account data",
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
                    output = ROOT / "docs/qa/bofa"
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(
                        path=str(output / "failed-filters.png"), full_page=True
                    )
                    raise
                page.locator(".reader-report-row").filter(
                    has_text="Synthetic funding update"
                ).wait_for()
                page.get_by_role("button", name="篩選", exact=True).click()
                assets = page.get_by_role("group", name="資產類別（可複選）")
                sources = page.get_by_role("group", name="券商來源（可複選）")
                sources.get_by_role("button", name="BofA", exact=True).click()
                assets.get_by_role("button", name="FX Swap", exact=True).click()
                page.get_by_role(
                    "button",
                    name="Liquid Insight: Synthetic funding update",
                    exact=True,
                ).wait_for()
                assert page.locator(".reader-report-row").count() == 1
                assets.get_by_role("button", name="FX Swap", exact=True).click()
                assets.get_by_role("button", name="FOREX", exact=True).click()
                page.get_by_role(
                    "button",
                    name="Global FX weekly: Synthetic dollar update",
                    exact=True,
                ).click()
                assert page.locator(".reader-report-row").count() == 1
                page.get_by_role("button", name="週報", exact=True).click()
                assert page.locator(".reader-report-row").count() == 1
                output = ROOT / "docs/qa/bofa"
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / "report-filters.png"), full_page=True)
                page.get_by_role("button", name="全部", exact=True).click()
                assets.get_by_role("button", name="全部資產", exact=True).click()
                sources.get_by_role("button", name="全部來源 (3)", exact=True).click()
                assets.get_by_role("button", name="外匯／EM", exact=True).click()
                page.get_by_role(
                    "button", name="Synthetic EM daily", exact=True
                ).wait_for()
                assert page.locator(".reader-report-row").count() == 1
                assert not errors, errors
                print(
                    "PASS: BofA source, FX Swap/FOREX independent filters, weekly classification, legacy FX/EM, no browser errors"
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
