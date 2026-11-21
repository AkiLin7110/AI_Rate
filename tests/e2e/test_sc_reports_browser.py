"""SC source, both asset memberships and reader broker routing in the real UI."""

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
    reports = []
    for identity, asset, labels in [
        ("sc-fx", "fx", ["FX"]),
        ("sc-rate", "bond", ["Rate"]),
        ("sc-cross", "multi_asset", ["FX", "Rate"]),
        ("other", "fx", []),
    ]:
        reports.append(
            dict(
                id=identity,
                title="Synthetic " + identity,
                source_name="Standard Chartered" if identity != "other" else "Citi",
                source_url=(
                    "https://research.sc.com/research/api/application/static/reports/123"
                    if identity != "other"
                    else "https://www.citivelocity.com/"
                ),
                asset_class=asset,
                source_asset_classes=[dict(id=v.lower(), label=v) for v in labels],
                source_publication_types=[dict(id="OTG", label="On the Ground")],
                published_date="2026-11-20",
                report_date="2026-11-20",
                body="Complete synthetic original. END-OF-ORIGINAL",
                original_format="html",
                pdf_available=False,
            )
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    api = f"http://127.0.0.1:{server.server_port}"
    errors, jobs = [], []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport=dict(width=1440, height=1050))
            page.on("pageerror", lambda error: errors.append(str(error)))

            def handle(route):
                parsed = urlsplit(route.request.url)
                if parsed.path == "/api/reports":
                    route.fulfill(json={"items": reports})
                elif parsed.path.rsplit("/", 1)[-1] in {r["id"] for r in reports}:
                    route.fulfill(
                        json={
                            "item": next(
                                r
                                for r in reports
                                if r["id"] == parsed.path.rsplit("/", 1)[-1]
                            )
                        }
                    )
                elif parsed.path in {"/api/brokers/sync", "/api/crawler/run"}:
                    jobs.append(route.request.post_data_json)
                    route.fulfill(
                        json={
                            "status": "no_results",
                            "items": [],
                            "message": "Synthetic check complete",
                        }
                    )
                elif route.request.method != "GET":
                    route.abort()
                else:
                    route.continue_(
                        url=api
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else "")
                    )

            page.route("**/api/**", handle)
            try:
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                page.get_by_role("button", name="報告與 Commentary", exact=True).click()
                page.get_by_role("button", name="研報資料庫").click()
                page.get_by_role("button", name="篩選", exact=True).click()
                sources = page.get_by_role("group", name="券商來源（可複選）")
                assets = page.get_by_role("group", name="資產類別（可複選）")
                sources.get_by_role("button", name="渣打", exact=True).click()
                assert page.locator(".reader-report-row").count() == 3
                assets.get_by_role("button", name="外匯／EM", exact=True).click()
                assert page.locator(".reader-report-row").count() == 2
                page.get_by_role(
                    "button", name="Synthetic sc-cross", exact=True
                ).click()
                page.locator("summary").filter(has_text="文件資訊").click()
                page.get_by_text("On the Ground", exact=True).last.wait_for()
                # Menu actions must route to this publisher, not the default broker.
                page.get_by_role("region", name="研報閱讀區").get_by_role(
                    "button", name="更多", exact=True
                ).click()
                page.get_by_role("menuitem", name="更新券商報告", exact=True).click()
                page.wait_for_timeout(300)
                assert len(jobs) == 1 and jobs[0]["broker_id"] == "sc", jobs
                assets.get_by_role("button", name="外匯／EM", exact=True).click()
                assets.get_by_role("button", name="債券利率", exact=True).click()
                assert page.locator(".reader-report-row").count() == 2
                assert (
                    page.get_by_role(
                        "button", name="Synthetic sc-cross", exact=True
                    ).count()
                    == 1
                )
                output = ROOT / "docs/qa/sc"
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(
                    path=str(output / "reports-fixture.png"), full_page=True
                )
                assert not errors, errors
                print(
                    "PASS: SC source / FX / Rate filters, cross-listed single original, publication metadata, and reader update routes to SC"
                )
            finally:
                page.unroute_all(behavior="wait")
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


if __name__ == "__main__":
    main()
