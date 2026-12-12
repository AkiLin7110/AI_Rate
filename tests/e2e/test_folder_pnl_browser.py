"""Exercise report selection, refresh, missing data and mobile layout offline."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT
from backend.storage.sqlite_store import init_databases
from backend.workspace import folder_pnl
from tests.unit.backend.test_folder_pnl import write_report


def main():
    init_databases()
    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary)
        folder = source / folder_pnl.FOLDER_NAME
        write_report(folder, "2026-12-08", include_holdings=True)
        with patch.object(folder_pnl, "SOURCE_ROOT", source):
            server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            output = ROOT / "docs" / "qa" / "folder-pnl"
            output.mkdir(parents=True, exist_ok=True)
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        **browser_launch_options(), headless=True
                    )
                    page = browser.new_page(viewport={"width": 1500, "height": 1100})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))

                    def route_api(route):
                        parsed = urlparse(route.request.url)
                        if parsed.path.startswith(
                            ("/api/positions", "/api/position-groups")
                        ):
                            route.fulfill(
                                response=route.fetch(
                                    url=base
                                    + parsed.path
                                    + ("?" + parsed.query if parsed.query else "")
                                )
                            )
                        else:
                            route.fulfill(
                                status=503, json={"error": "Isolated workspace"}
                            )

                    page.route("**/api/**", route_api)
                    page.goto(base, wait_until="domcontentloaded")
                    page.get_by_role(
                        "button", name="績效表現", exact=True
                    ).first.click()
                    expect(
                        page.get_by_role(
                            "heading", name="績效表現", level=2, exact=True
                        )
                    ).to_be_visible()
                    panel = page.get_by_role("region", name="Curve 組合總覽")
                    selector = panel.get_by_label("組合損益來源", exact=True)
                    as_of = panel.get_by_label("組合統計日期", exact=True)
                    as_of.fill("2026-12-08")
                    periods = ("Daily", "Weekly", "Monthly", "Yearly")
                    selector_x = selector.bounding_box()["x"]
                    for label in ("BBG 估算", "手動登錄"):
                        selector.select_option(label=label)
                        for period in periods:
                            card = panel.get_by_role(
                                "article", name=f"{period} 部位損益", exact=True
                            )
                            expect(card).to_be_visible()
                        expect(as_of).to_have_value("2026-12-08")
                        assert abs(selector.bounding_box()["x"] - selector_x) <= 1

                    selector.select_option(label="人工帳本")
                    reports = panel.get_by_role("region", name="人工帳本資料夾損益")
                    murex = reports.get_by_role(
                        "article", name="Murex 交易簿 Daily", exact=True
                    )
                    expect(murex.get_by_text("+10.00", exact=True)).to_be_visible()
                    expect(
                        reports.get_by_role(
                            "article", name="債券損益 Daily", exact=True
                        ).get_by_text("+2.00", exact=True)
                    ).to_be_visible()
                    holdings = reports.get_by_role("region", name="帳本持倉")
                    expect(as_of).to_have_value("2026-12-08")
                    assert abs(selector.bounding_box()["x"] - selector_x) <= 1
                    expect(holdings).to_be_visible()
                    holdings_top = holdings.bounding_box()["y"]
                    for label in ("Murex 交易簿", "債券損益"):
                        for period in periods:
                            card = reports.get_by_role(
                                "article", name=f"{label} {period}", exact=True
                            )
                            expect(card).to_be_visible()
                            box = card.bounding_box()
                            assert box["y"] + box["height"] <= holdings_top
                    expect(
                        holdings.get_by_role(
                            "article", name="Murex 持有筆數"
                        ).get_by_text("15 筆", exact=True)
                    ).to_be_visible()
                    expect(
                        holdings.get_by_role(
                            "article", name="債券持有組合數"
                        ).get_by_text("1 組", exact=True)
                    ).to_be_visible()
                    trades = holdings.get_by_role("table", name="Murex 帳本持倉明細")
                    expect(trades.locator("tbody tr")).to_have_count(12)
                    holdings.get_by_role(
                        "button", name="下一頁持倉", exact=True
                    ).click()
                    expect(trades.locator("tbody tr")).to_have_count(3)
                    holdings.get_by_label("帳本持倉交易簿").select_option("BOOK")
                    expect(trades.locator("tbody tr")).to_have_count(12)
                    holdings.get_by_label("帳本持倉範圍").select_option("review")
                    expect(trades.locator("tbody tr")).to_have_count(2)
                    expect(
                        trades.get_by_text("已過表列到期日但仍為 LIVE", exact=True)
                    ).to_be_visible()
                    holdings.get_by_label("帳本持倉範圍").select_option("held")
                    holdings.get_by_label("帳本持倉商品類別").select_option(
                        "Bond Future"
                    )
                    expect(trades.locator("tbody tr")).to_have_count(12)
                    holdings.screenshot(path=str(output / "holdings-desktop.png"))
                    reports.get_by_text("查看債券損益組成", exact=True).click()
                    expect(reports.get_by_text("資金成本", exact=True)).to_have_count(2)
                    reports.screenshot(path=str(output / "desktop.png"))

                    as_of.fill("2026-12-07")
                    expect(
                        reports.get_by_text("所選日以前尚無損益報表。", exact=False)
                    ).to_be_visible()
                    as_of.fill("2026-12-09")
                    expect(
                        reports.get_by_text(
                            "所選日沒有報表，以下顯示 2026-12-08 報表日的績效。",
                            exact=True,
                        )
                    ).to_be_visible()
                    write_report(folder, "2026-12-08", daily=21, include_holdings=True)
                    panel.get_by_role("button", name="重新整理總覽", exact=True).click()
                    expect(murex.get_by_text("+21.00", exact=True)).to_be_visible()

                    page.set_viewport_size({"width": 390, "height": 844})
                    page.wait_for_function(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                    reports.screenshot(path=str(output / "mobile.png"))
                    holdings.screenshot(path=str(output / "holdings-mobile.png"))
                    stale = write_report(
                        folder, "2026-12-08", daily=33, include_holdings=True
                    )
                    stale.rename(folder / "20261209_mpl.xlsx")
                    panel.get_by_role("button", name="重新整理總覽", exact=True).click()
                    expect(reports.get_by_role("alert")).to_contain_text("與檔名")
                    expect(murex.get_by_text("+33.00", exact=True)).to_be_visible()
                    expect(
                        reports.get_by_role(
                            "article", name="債券損益 Daily", exact=True
                        ).get_by_text("尚無資料", exact=True)
                    ).to_be_visible()
                    (folder / "20261209_mpl.xlsx").unlink()
                    write_report(
                        folder, "2026-12-08", daily=None, include_holdings=True
                    )
                    panel.get_by_role("button", name="重新整理總覽", exact=True).click()
                    expect(reports.get_by_role("alert")).to_contain_text("缺少有效數值")
                    expect(murex).to_have_count(0)
                    assert not errors, errors
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()
    print(
        "Folder P&L desktop/mobile, source separation, refresh and error checks passed"
    )


if __name__ == "__main__":
    main()
