"""Create a curve, inspect legs and preserve chronological fills on disposable data."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT, SHARED_DB
from backend.storage.sqlite_store import connect, init_databases, insert_position
from backend.workspace.position_pnl import record_pnl


def main():
    init_databases()
    with connect(SHARED_DB) as conn:
        for table in (
            "position_executions",
            "position_pnl_entries",
            "position_snapshots",
            "position_bbg_valuations",
            "positions",
            "position_groups",
        ):
            conn.execute(f"DELETE FROM {table}")
        positions = []
        for name, direction in [("Curve 2Y", 1), ("Curve 10Y", -1)]:
            positions.append(
                insert_position(
                    conn,
                    dict(
                        external_position_id=name.replace(" ", "-"),
                        book="Test",
                        ticker=name,
                        country="US",
                        currency="USD",
                        asset_class="bond",
                        trade_date="2026-01-02",
                        direction=direction,
                        entry_price=4,
                        details={
                            "bbg_valuation": dict(
                                model="yield_dv01",
                                ticker="TEST Curncy",
                                field="PX_LAST",
                                effective_from="2026-01-02",
                                dv01=1000,
                            )
                        },
                    ),
                )
            )
    for position, value in zip(positions, [100, -40]):
        record_pnl(
            dict(
                position_id=position["id"],
                pnl_date="2026-11-02",
                realized=value,
                unrealized_change=0,
            )
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs" / "qa" / "position-groups"
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport={"width": 1600, "height": 1100})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def route_api(route):
                parsed = urlparse(route.request.url)
                if not parsed.path.startswith(
                    (
                        "/api/positions",
                        "/api/position-groups",
                        "/api/position-executions",
                        "/api/refresh/",
                    )
                ):
                    route.fulfill(status=503, json={"error": "Isolated workspace"})
                else:
                    route.fulfill(
                        response=route.fetch(
                            url=base
                            + parsed.path
                            + ("?" + parsed.query if parsed.query else "")
                        )
                    )

            page.route("**/api/**", route_api)
            page.goto(base, wait_until="domcontentloaded")
            page.get_by_role("button", name="績效表現", exact=True).first.click()
            panel = page.get_by_role("region", name="Curve 組合總覽")
            panel.get_by_text("建立組合／選擇既有部位", exact=True).click()
            form = panel.get_by_role("form", name="建立 Curve 組合")
            form.get_by_label("組合名稱", exact=True).fill("US Curve test")
            for name in ("Curve 2Y", "Curve 10Y"):
                form.get_by_label(
                    f'加入 {name} {name.replace(" ","-")}', exact=True
                ).check()
            form.get_by_role("button", name="建立組合", exact=True).click()
            group = panel.get_by_role("article", name="US Curve test")
            expect(group).to_be_visible()
            code = group.locator("p").filter(has_text="CURVE-").first.inner_text()
            assert code.startswith("CURVE-")
            panel.get_by_label("組合統計日期", exact=True).fill("2026-11-02")
            panel.get_by_label("組合損益來源", exact=True).select_option("manual")
            expect(group.get_by_text("+60.00", exact=True).first).to_be_visible()
            overview = panel.get_by_role("region", name="部位期間總覽")
            expect(
                overview.get_by_role("article", name="Daily 部位損益").get_by_text(
                    "+60.00", exact=True
                )
            ).to_be_visible()
            group.get_by_text("展開各腿與逐批成交", exact=True).click()
            # The direct summary uniquely identifies the leg detail.
            leg_summary = group.get_by_text(
                "Curve 2Y · Long／Receive · 持倉中", exact=True
            )
            leg_summary.click()
            leg_summary.locator("..").get_by_text("新增逐批成交", exact=True).click()
            entry = group.get_by_role("form", name="Curve 2Y 逐批成交")

            def fill(action, rate, size, stamp):
                entry.get_by_label("成交動作", exact=True).select_option(action)
                entry.get_by_label("成交時間（台北）", exact=True).fill(stamp)
                entry.get_by_label("本批成交利率（%）", exact=True).fill(str(rate))
                entry.get_by_label("本批 DV01（原幣／bp）", exact=True).fill(str(size))
                entry.get_by_role("button", name="保存逐批成交", exact=True).click()

            fill("open", 4, 1000, "2026-11-02T09:00")
            expect(
                group.get_by_text("剩餘 DV01 1,000／bp", exact=False)
            ).to_be_visible()
            fill("add", 4.1, 1000, "2026-11-02T10:00")
            expect(group.get_by_text("加權成交利率 4.05%", exact=False)).to_be_visible()
            fill("close", 4.2, 2500, "2026-11-02T11:00")
            expect(entry.get_by_role("alert")).to_contain_text("不可超過")
            fill("reduce", 4.15, 500, "2026-11-02T11:00")
            expect(
                group.get_by_text("剩餘 DV01 1,500／bp", exact=False)
            ).to_be_visible()
            fill("close", 4.2, 1500, "2026-11-02T12:00")
            expect(group.get_by_text("2 腿 · 部分平倉", exact=True)).to_be_visible()
            expect(
                group.get_by_text("累計已平倉價差 -27,500.00 USD", exact=False)
            ).to_be_visible()
            expect(
                group.get_by_role("list", name="Curve 2Y 成交批次").locator("li")
            ).to_have_count(4)
            # Ledger closure does not add its estimate to the manual journal.
            expect(group.get_by_text("+60.00", exact=True).first).to_be_visible()
            page.reload(wait_until="domcontentloaded")
            page.get_by_role("button", name="績效表現", exact=True).first.click()
            panel.get_by_label("組合統計日期", exact=True).fill("2026-11-02")
            expect(group.get_by_text("-27,500.00", exact=True).first).to_be_visible()
            expect(group.locator("p").filter(has_text=code).first).to_be_visible()
            group.get_by_text("展開各腿與逐批成交", exact=True).click()
            group.get_by_text("Curve 2Y · Long／Receive · 已平倉", exact=True).click()
            expect(
                group.get_by_role("list", name="Curve 2Y 成交批次").locator("li")
            ).to_have_count(4)
            group.screenshot(path=str(output / "desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            # Recharts updates its container asynchronously after a viewport change.
            page.wait_for_function("document.documentElement.scrollWidth <= innerWidth")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            panel.screenshot(path=str(output / "mobile.png"))
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print(
        "PASS: curve creation, source totals, leg expansion, weighted fills, partial/full closure, rejection, persistence and mobile"
    )


if __name__ == "__main__":
    main()
