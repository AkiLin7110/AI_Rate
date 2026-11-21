"""Exercise BNP official source classifications with synthetic reports."""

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

    def bnp(identity, asset, kind, weekly=False):
        return dict(
            id=identity,
            title="Synthetic " + identity,
            source_name="BNP Paribas",
            source_url="https://markets360.bnpparibas.com/contentportal/portal-content-service/markets360",
            asset_class=(
                "bond" if asset == "RATES" else "fx" if asset == "FX" else "multi_asset"
            ),
            report_cadence="weekly" if weekly else "",
            report_tier="weekly" if weekly else "regular",
            source_asset_classes=[dict(id=asset, label=asset)],
            source_publication_types=[dict(id=kind, label=kind)],
            original_format="html",
        )

    reports = [
        bnp("BNP-Rates-Periodical", "RATES", "PERIODICAL"),
        bnp("BNP-Weekly", "RATES", "PERIODICAL", True),
        bnp("BNP-FX-Trade", "FX", "TRADE IDEA"),
        bnp("BNP-Commodity-Data", "COMMODITIES", "DATA WATCH"),
        bnp("BNP-Future-Type", "RATES", "NEW TYPE"),
        dict(
            id="other-citi",
            title="Other Citi report",
            source_name="Citi",
            asset_class="bond",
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
                    output = ROOT / "docs/qa/bnp"
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(
                        path=str(output / "failed-filters.png"), full_page=True
                    )
                    raise
                page.locator(".reader-report-row").filter(
                    has_text="BNP-Rates-Periodical"
                ).wait_for()
                page.get_by_role("button", name="篩選", exact=True).click()
                sources = page.get_by_role("group", name="券商來源（可複選）")
                assets = page.get_by_role("group", name="官方 Asset Class（可複選）")
                types = page.get_by_role("group", name="Publication Type（可複選）")
                sources.get_by_role("button", name="BNP Paribas", exact=True).click()
                assert page.locator(".reader-report-row").count() == 5
                assets.get_by_role("button", name="RATES", exact=True).click()
                assert page.locator(".reader-report-row").count() == 3
                types.get_by_role("button", name="PERIODICAL", exact=True).click()
                assert page.locator(".reader-report-row").count() == 2
                page.get_by_role("button", name="週報", exact=True).click()
                assert page.locator(".reader-report-row").count() == 1
                assert (
                    page.get_by_role(
                        "button", name="Synthetic BNP-Weekly", exact=True
                    ).count()
                    == 1
                )
                page.get_by_role("button", name="全部", exact=True).click()
                types.get_by_role("button", name="全部出版類型", exact=True).click()
                types.get_by_role("button", name="TRADE IDEA", exact=True).click()
                assert page.locator(".reader-report-row").count() == 0
                page.get_by_role("button", name="清除篩選", exact=True).click()
                assert page.locator(".reader-report-row").count() == 6
                sources.get_by_role("button", name="BNP Paribas", exact=True).click()
                types.get_by_role("button", name="NEW TYPE", exact=True).click()
                assert page.locator(".reader-report-row").count() == 1
                page.get_by_role(
                    "button", name="Synthetic BNP-Future-Type", exact=True
                ).click()
                page.locator("summary").filter(has_text="文件資訊").click()
                page.get_by_text("NEW TYPE", exact=True).last.wait_for()
                output = ROOT / "docs/qa/bnp"
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(
                    path=str(output / "official-classification.png"), full_page=True
                )
                assert not errors, errors
                print(
                    "PASS: BNP official asset/type AND+OR filters, PERIODICAL independent of weekly cadence, unknown type visible, clear filters, and original metadata"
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
