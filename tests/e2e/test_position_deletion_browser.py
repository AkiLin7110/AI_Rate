"""Delete active, closed and execution-backed holdings, then restore without data loss."""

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
from backend.workspace.position_executions import save
from backend.workspace.position_groups import create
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
        group = create(conn, dict(name="Deletion curve"))
        positions = []
        for ticker, status in [
            ("Delete active", "active"),
            ("Delete closed", "closed"),
            ("Delete ledger", "active"),
        ]:
            positions.append(
                insert_position(
                    conn,
                    dict(
                        external_position_id=ticker.replace(" ", "-"),
                        group_id=group["id"],
                        book="Test",
                        trade_date="2026-01-02",
                        country="US",
                        currency="USD",
                        ticker=ticker,
                        asset_class="bond",
                        direction=1,
                        status=status,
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
    save(
        dict(
            position_id=positions[2]["id"],
            action="open",
            rate=4,
            dv01=1000,
            fees=0,
            executed_at="2026-11-02T09:00",
        )
    )
    for position, value in zip(positions, [10, 20, 30]):
        record_pnl(
            dict(
                position_id=position["id"],
                pnl_date="2026-11-06",
                realized=value,
                unrealized_change=0,
            )
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    output = ROOT / "docs" / "qa" / "position-deletion"
    output.mkdir(parents=True, exist_ok=True)
    fail_delete = False
    hold_positions = False
    held_positions = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**browser_launch_options(), headless=True)
            page = browser.new_page(viewport={"width": 1600, "height": 1100})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def route_api(route):
                nonlocal hold_positions
                parsed = urlparse(route.request.url)
                if (
                    hold_positions
                    and route.request.method == "GET"
                    and parsed.path == "/api/positions"
                    and parsed.query == "status=all"
                ):
                    hold_positions = False
                    held_positions.append(
                        (
                            route,
                            route.fetch(url=base + parsed.path + "?" + parsed.query),
                        )
                    )
                elif fail_delete and route.request.method == "DELETE":
                    route.fulfill(
                        status=503, json={"error": "Temporary deletion unavailable"}
                    )
                elif not parsed.path.startswith(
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
            page.get_by_role("button", name="目前部位", exact=True).first.click()
            panel = page.get_by_role("region", name="Curve 組合總覽")
            panel.get_by_label("組合統計日期", exact=True).fill("2026-11-06")
            panel.get_by_label("組合損益來源", exact=True).select_option("manual")
            group_card = panel.get_by_role("article", name="Deletion curve")
            expect(group_card.get_by_text("+60.00", exact=True).first).to_be_visible()
            holdings = page.get_by_role("region", name="持倉清單")
            rows = holdings.locator("tbody tr")
            expect(rows).to_have_count(3)
            active = rows.filter(has_text="Delete active")
            active.get_by_role("button", name="刪除部位", exact=True).click()
            dialog = page.get_by_role("dialog", name="確認刪除部位")
            expect(dialog).to_contain_text("Delete-active")
            dialog.get_by_role("button", name="取消", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(rows).to_have_count(3)
            active.get_by_role("button", name="刪除部位", exact=True).click()
            fail_delete = True
            dialog.get_by_role("button", name="確認刪除", exact=True).click()
            expect(dialog.get_by_role("alert")).to_contain_text(
                "Temporary deletion unavailable"
            )
            expect(rows).to_have_count(3)
            fail_delete = False
            dialog.get_by_role("button", name="確認刪除", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(rows).to_have_count(2)
            expect(group_card.get_by_text("+50.00", exact=True).first).to_be_visible()
            state = holdings.get_by_label("顯示部位狀態", exact=True)
            state.select_option("deleted")
            expect(rows).to_have_count(1)
            expect(rows.first).to_contain_text("Delete active")
            expect(
                rows.get_by_role("button", name="編輯部位", exact=True)
            ).to_have_count(0)
            rows.get_by_role("button", name="復原部位", exact=True).click()
            expect(rows).to_have_count(0)
            state.select_option("all")
            expect(rows).to_have_count(3)
            expect(group_card.get_by_text("+60.00", exact=True).first).to_be_visible()
            # A fill save may have an older holdings read in flight while another
            # holding is deleted. Release that old read last; it must not resurrect B.
            group_card.get_by_text("展開各腿與逐批成交", exact=True).click()
            summary = group_card.get_by_text(
                "Delete ledger · Long／Receive · 持倉中", exact=True
            )
            summary.click()
            summary.locator("..").get_by_text("新增逐批成交", exact=True).click()
            fill_form = group_card.get_by_role("form", name="Delete ledger 逐批成交")
            fill_form.get_by_label("成交動作", exact=True).select_option("add")
            fill_form.get_by_label("本批成交利率（%）", exact=True).fill("4.1")
            fill_form.get_by_label("本批 DV01（原幣／bp）", exact=True).fill("100")
            hold_positions = True
            with page.expect_response(
                lambda response: response.request.method == "POST"
                and response.url.endswith("/api/position-executions")
            ):
                fill_form.get_by_role("button", name="保存逐批成交", exact=True).click()
            rows.filter(has_text="Delete closed").get_by_role(
                "button", name="刪除部位", exact=True
            ).click()
            dialog.get_by_role("button", name="確認刪除", exact=True).click()
            expect(dialog).not_to_be_visible()
            expect(rows).to_have_count(2)
            assert len(held_positions) == 1
            old_route, old_response = held_positions.pop()
            old_route.fulfill(response=old_response)
            expect(
                fill_form.get_by_role("button", name="保存逐批成交", exact=True)
            ).to_be_enabled()
            expect(rows).to_have_count(2)
            expect(rows.filter(has_text="Delete closed")).to_have_count(0)
            for ticker in ("Delete ledger",):
                row = rows.filter(has_text=ticker)
                if ticker == "Delete ledger":
                    expect(
                        row.get_by_role("button", name="關閉部位", exact=True)
                    ).to_have_count(0)
                row.get_by_role("button", name="刪除部位", exact=True).click()
                dialog.get_by_role("button", name="確認刪除", exact=True).click()
                expect(dialog).not_to_be_visible()
            expect(rows).to_have_count(1)
            expect(group_card.get_by_text("+10.00", exact=True).first).to_be_visible()
            page.reload(wait_until="domcontentloaded")
            page.get_by_role("button", name="目前部位", exact=True).first.click()
            expect(rows).to_have_count(1)
            state.select_option("deleted")
            expect(rows).to_have_count(2)
            rows.filter(has_text="Delete ledger").get_by_role(
                "button", name="復原部位", exact=True
            ).click()
            expect(rows).to_have_count(1)
            state.select_option("all")
            expect(rows).to_have_count(2)
            page.set_viewport_size({"width": 390, "height": 844})
            rows.filter(has_text="Delete active").get_by_role(
                "button", name="刪除部位", exact=True
            ).click()
            expect(dialog).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            dialog.screenshot(path=str(output / "mobile-confirm.png"))
            page.keyboard.press("Escape")
            expect(dialog).not_to_be_visible()
            expect(rows).to_have_count(2)
            state.select_option("deleted")
            holdings.screenshot(path=str(output / "deleted.png"))
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print(
        "PASS: active/closed/ledger deletion, cancel, retry, totals exclusion, trash, restore, persistence and mobile"
    )


if __name__ == "__main__":
    main()
