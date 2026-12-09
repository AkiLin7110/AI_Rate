"""P&L workflow with isolated positions and explicit dated daily flows."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.runtime import browser_launch_options
from backend.settings import ROOT, SHARED_DB
from backend.storage.sqlite_store import connect, init_databases, insert_position
from backend.workspace.position_groups import create as create_group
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
        positions = {}
        for external, currency, status, country in [
            ("PNL-A", "USD", "active", "US"),
            ("PNL-B", "USD", "closed", "UK"),
            ("PNL-C", "GBP", "active", "UK"),
            ("PNL-D", "USD", "active", "US"),
            ("PNL-E", "EUR", "active", "US"),
            ("PNL-F", "GBP", "active", "UK"),
        ]:
            positions[external] = insert_position(
                conn,
                dict(
                    external_position_id=external,
                    book="P&L Test",
                    country=country,
                    currency=currency,
                    status=status,
                    trade_date="2026-01-01",
                    ticker=external,
                    asset_class="bond",
                    entry_price=99,
                    notional=1000000 if external == "PNL-A" else 0,
                    details=(
                        {
                            "bbg_valuation": dict(
                                model="price_per_100",
                                ticker="TESTBOND Govt",
                                field="PX_LAST",
                                effective_from="2026-01-01",
                            )
                        }
                        if external == "PNL-A"
                        else {}
                    ),
                ),
            )

        create_group(
            conn, dict(name="P&L curve", position_ids=[positions["PNL-A"]["id"]])
        )

    with connect(SHARED_DB) as conn:
        conn.execute("DELETE FROM reports")
        conn.execute(
            """INSERT INTO reports(id,report_date,report_type,title,body,source_name,source_url,published_date,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                "e2e-pnl-source",
                "2026-11-06",
                "Research Daily",
                "Test rates commentary",
                "US bond yields rose after inflation surprised higher. This is an isolated test source.",
                "Test research",
                "https://example.com/rates",
                "2026-11-06",
                "2026-11-06",
                "2026-11-06",
            ),
        )

    def seed(external, day, realized, unrealized=0, carry=0, fees=0, other=0):
        record_pnl(
            dict(
                position_id=positions[external]["id"],
                pnl_date=day,
                realized=realized,
                unrealized_change=unrealized,
                carry=carry,
                fees=fees,
                other=other,
            )
        )

    seed("PNL-A", "2026-11-02", 100, 20, 5, 2, -3)
    seed("PNL-A", "2026-11-06", 10, 20, 2, 1, -1)
    seed("PNL-B", "2026-11-06", 40, -10, 0, 5)
    seed("PNL-C", "2026-11-06", 1000)
    seed("PNL-A", "2026-10-30", -15)
    seed("PNL-A", "2026-01-02", 1000)
    seed("PNL-A", "2026-09-01", 200)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    errors = []
    fail_summary = False
    fail_explanation = False
    hold_explanation = False
    delayed_explanation = []
    hold_bbg_summary = False
    delayed_bbg_summary = []
    poll_state = {"failures": 0, "starts": 0, "ids": set()}
    history_gate = threading.Event()
    history_gate.set()

    def bbg_history(*args, **kwargs):
        if not history_gate.wait(timeout=20):
            raise TimeoutError("Test history gate timed out")
        return [
            dict(ticker="TESTBOND Govt", date=d, value=v)
            for d, v in [
                ("2026-01-02", 98),
                ("2026-01-05", 99),
                ("2026-10-30", 99.5),
                ("2026-11-02", 100),
                ("2026-11-03", 101),
                ("2026-11-05", 102),
                ("2026-11-06", 101.5),
            ]
        ]

    try:
        with (
            patch(
                "backend.workspace.position_bbg.connection_status",
                return_value={"connected": True},
            ),
            patch(
                "backend.workspace.position_bbg._historical_rows",
                side_effect=bbg_history,
            ),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 1100})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def route_api(route):
                    parsed = urlparse(route.request.url)
                    if parsed.path == "/api/positions/pnl/bloomberg/refresh":
                        poll_state["starts"] += 1
                    if parsed.path.startswith("/api/refresh/"):
                        poll_state["ids"].add(parsed.path)
                        if poll_state["failures"]:
                            poll_state["failures"] -= 1
                            route.abort()
                            return
                    if parsed.path.endswith("/explanation") and hold_explanation:
                        delayed_explanation.append(
                            (
                                route,
                                route.fetch(
                                    url=base + parsed.path + "?" + parsed.query
                                ),
                            )
                        )
                        return
                    if parsed.path.endswith("/explanation") and fail_explanation:
                        route.fulfill(
                            status=503, json={"error": "Explanation test unavailable"}
                        )
                        return
                    if not parsed.path.startswith(
                        ("/api/positions", "/api/position-groups", "/api/refresh/")
                    ):
                        route.fulfill(status=503, json={"error": "Isolated workspace"})
                    elif (
                        hold_bbg_summary
                        and parsed.path == "/api/positions/pnl/bloomberg"
                    ):
                        delayed_bbg_summary.append(
                            (
                                route,
                                route.fetch(
                                    url=base + parsed.path + "?" + parsed.query
                                ),
                            )
                        )
                    elif (
                        fail_summary
                        and route.request.method == "GET"
                        and parsed.path == "/api/positions/pnl"
                    ):
                        route.fulfill(
                            status=503, json={"error": "P&L test unavailable"}
                        )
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
                closed_row = (
                    page.get_by_role("region", name="持倉清單")
                    .locator("tbody tr")
                    .filter(has_text="PNL-B")
                )
                expect(closed_row).to_contain_text("已關閉")
                closed_row.get_by_role("button", name="編輯部位", exact=True).click()
                page.get_by_label("成交價格／利率", exact=True).fill("4.1")
                page.get_by_label(
                    "平倉利率（%，利率 DV01 適用，可留空）", exact=True
                ).fill("4.2")
                page.get_by_label("BBG 估值方式", exact=True).select_option(
                    "yield_dv01"
                )
                page.get_by_label("BBG 實際商品代碼", exact=True).fill(
                    "TESTRATE Curncy"
                )
                page.get_by_label("目前規模適用起日", exact=True).fill("2026-01-01")
                page.get_by_label("整筆部位每 bp 的 DV01", exact=True).fill("1000")
                page.get_by_role("button", name="保存部位", exact=True).click()
                expect(closed_row.get_by_text("4.1%", exact=True)).to_be_visible()
                expect(closed_row.get_by_text("4.2%", exact=True)).to_be_visible()
                expect(
                    closed_row.get_by_text("-10,000.00 USD", exact=True)
                ).to_be_visible()
                page.reload(wait_until="domcontentloaded")
                page.get_by_role("button", name="績效表現", exact=True).first.click()
                expect(
                    closed_row.get_by_text("-10,000.00 USD", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role("region", name="Bloomberg 部位損益")
                ).to_have_count(0)
                expect(
                    page.get_by_text("逐筆估算與待補資料", exact=True)
                ).to_have_count(0)
                bbg_panel = page.get_by_role("region", name="Curve 組合總覽")
                bbg_group = bbg_panel.get_by_role("article", name="P&L curve")
                bbg_panel.get_by_label("組合統計日期", exact=True).fill("2026-11-06")
                bbg_panel.get_by_role(
                    "button", name="更新 BBG 行情", exact=True
                ).click()
                expect(
                    bbg_group.get_by_text("-5,000.00", exact=True).first
                ).to_be_visible(timeout=15000)
                expect(
                    bbg_group.get_by_text("+20,000.00", exact=True).first
                ).to_be_visible()
                expect(
                    bbg_group.get_by_text("+30,000.00", exact=True).first
                ).to_be_visible()
                overview = bbg_panel.get_by_role("region", name="部位期間總覽")
                overview.get_by_label("部位總覽幣別", exact=True).select_option("USD")
                expect(
                    overview.get_by_role("article", name="Daily 部位損益").get_by_text(
                        "-5,000.00", exact=True
                    )
                ).to_be_visible()
                expect(
                    overview.get_by_role("article", name="Weekly 部位損益").get_by_text(
                        "+20,000.00", exact=True
                    )
                ).to_be_visible()
                expect(
                    overview.get_by_role(
                        "article", name="Monthly 部位損益"
                    ).get_by_text("+20,000.00", exact=True)
                ).to_be_visible()
                expect(
                    overview.get_by_role("article", name="Yearly 部位損益").get_by_text(
                        "+30,000.00", exact=True
                    )
                ).to_be_visible()
                expect(
                    overview.get_by_text("部分小計", exact=False).first
                ).to_be_visible()
                chart = overview.get_by_role("region", name="累積損益圖")
                expect(chart.get_by_text("+30,000.00", exact=True)).to_be_visible()
                ranking = overview.get_by_role("region", name="部位損益排行")
                ranking.get_by_role("button", name="PNL-A 獲利原因", exact=True).click()
                explanation = page.get_by_role(
                    "dialog", name="PNL-A 損益原因", exact=True
                )
                expect(explanation).to_contain_text("+20,000.00")
                expect(explanation).to_contain_text("Test rates commentary")
                expect(explanation).to_contain_text("交易方向與因果仍待核對")
                expect(explanation).to_contain_text("發布：2026-11-06")
                expect(
                    explanation.get_by_role("link", name="開啟來源")
                ).to_have_attribute("href", "https://example.com/rates")
                page.keyboard.press("Escape")
                expect(explanation).to_have_count(0)
                ranking.get_by_label("部位排行期間", exact=True).select_option("day")
                ranking.get_by_label("部位排行期間", exact=True).select_option("week")
                hold_explanation = True
                ranking.get_by_role("button", name="PNL-A 獲利原因", exact=True).click()
                expect(
                    explanation.get_by_text("讀取損益與來源中…", exact=True)
                ).to_be_visible()
                for _ in range(40):
                    if delayed_explanation:
                        break
                    page.wait_for_timeout(50)
                assert delayed_explanation, "Explanation request was not captured"
                explanation.get_by_role("button", name="關閉", exact=True).click()
                hold_explanation = False
                ranking.get_by_label("部位排行期間", exact=True).select_option("day")
                fail_explanation = True
                ranking.get_by_role("button", name="PNL-A 損益原因", exact=True).click()
                expect(explanation.get_by_role("alert")).to_contain_text(
                    "Explanation test unavailable"
                )
                fail_explanation = False
                explanation.get_by_role("button", name="重新讀取", exact=True).click()
                expect(explanation).to_contain_text("-5,000.00")
                for old_route, old_response in delayed_explanation:
                    old_route.fulfill(response=old_response)
                delayed_explanation.clear()
                expect(explanation).not_to_contain_text("+20,000.00")
                explanation.get_by_role("button", name="關閉", exact=True).click()
                expect(explanation).to_have_count(0)
                ranking.get_by_label("部位排行順序", exact=True).select_option("loss")
                expect(ranking.locator("li").first).to_contain_text("PNL-A")
                expect(ranking.locator("li").first).to_contain_text("-5,000.00")
                overview.get_by_label("部位總覽幣別", exact=True).select_option("GBP")
                expect(overview.get_by_text("待取得損益", exact=True)).to_have_count(4)
                expect(ranking.get_by_text("PNL-A", exact=True)).to_have_count(0)
                overview.get_by_label("部位總覽幣別", exact=True).select_option("USD")
                # An old summary response must not replace a newer running job.
                hold_bbg_summary = True
                history_gate.clear()
                with page.expect_request("**/api/positions/pnl/bloomberg?**"):
                    bbg_panel.get_by_label("組合統計日期", exact=True).fill(
                        "2026-11-05"
                    )
                page.wait_for_timeout(100)
                assert delayed_bbg_summary
                refresh = bbg_panel.get_by_role(
                    "button", name="更新 BBG 行情", exact=True
                )
                previous_starts = poll_state["starts"]
                poll_state["ids"].clear()
                poll_state["failures"] = 3
                with page.expect_response("**/api/positions/pnl/bloomberg/refresh"):
                    refresh.click()
                expect(refresh).to_be_disabled()
                hold_bbg_summary = False
                for pending_route, pending_response in delayed_bbg_summary:
                    pending_route.fulfill(response=pending_response)
                expect(refresh).to_be_disabled()
                expect(
                    bbg_panel.get_by_role("alert").filter(has_text="正在自動重試")
                ).to_be_visible(timeout=15000)
                expect(refresh).to_be_disabled()
                history_gate.set()
                expect(
                    bbg_panel.get_by_text("+10,000.00", exact=True).first
                ).to_be_visible(timeout=15000)
                expect(
                    overview.get_by_role("article", name="Daily 部位損益").get_by_text(
                        "+10,000.00", exact=True
                    )
                ).to_be_visible()
                expect(refresh).to_be_enabled()
                expect(bbg_panel.get_by_role("alert")).to_have_count(0)
                assert poll_state["starts"] == previous_starts + 1
                assert len(poll_state["ids"]) == 1
                bbg_panel.screenshot(path=str(ROOT / "tmp" / "position-pnl-bbg.png"))
                bbg_panel.get_by_label("組合統計日期", exact=True).fill("2026-11-06")
                expect(
                    bbg_panel.get_by_text("-5,000.00", exact=True).first
                ).to_be_visible()
                bbg_panel.get_by_role("button", name="今天", exact=True).click()
                expect(
                    overview.get_by_role("article", name="Daily 部位損益")
                ).to_contain_text("最近有效日 2026-11-06")
                page.get_by_text(
                    "人工損益登錄／匯入（選用，與 BBG 估算分開）", exact=True
                ).click()
                panel = page.get_by_role("region", name="部位損益統計")
                expect(panel.get_by_text("Weekly 損益", exact=False)).to_be_visible()
                day_input = panel.get_by_label("損益統計日期", exact=True)
                day_input.fill("2026-11-06")
                expect(panel.get_by_text("+55.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("+175.00", exact=True).first).to_be_visible()
                expect(
                    panel.get_by_text("Monthly 損益", exact=False).first
                ).to_be_visible()
                expect(panel.get_by_text("+1,360.00", exact=True).first).to_be_visible()
                panel.get_by_role("button", name="每月損益", exact=True).click()
                expect(panel.get_by_text("2026-01", exact=True)).to_be_visible()
                panel.get_by_role("button", name="每年損益", exact=True).click()
                expect(
                    panel.get_by_text("2026 年至 2026-11-06", exact=True)
                ).to_be_visible()
                panel.get_by_role("button", name="損益組成", exact=True).click()
                panel.get_by_label("損益組成期間", exact=True).select_option("year")
                expect(
                    panel.get_by_text("合計 +1,360.00 USD", exact=True)
                ).to_be_visible()
                panel.get_by_label("損益組成期間", exact=True).select_option("month")
                expect(
                    panel.get_by_text("合計 +175.00 USD", exact=True)
                ).to_be_visible()
                panel.get_by_label("損益組成期間", exact=True).select_option("week")
                expect(panel.get_by_text("1 筆待登錄", exact=True)).to_be_visible()
                # All positions are visible by default; filters retain both lifecycles.
                holdings = page.get_by_role("region", name="持倉清單")
                state_filter = holdings.get_by_label("顯示部位狀態", exact=True)
                expect(state_filter).to_have_value("all")
                expect(holdings.locator("tbody tr")).to_have_count(6)
                state_filter.select_option("active")
                expect(holdings.locator("tbody tr")).to_have_count(5)
                state_filter.select_option("closed")
                expect(holdings.locator("tbody tr")).to_have_count(1)
                state_filter.select_option("all")
                panel.get_by_label("損益統計幣別", exact=True).select_option("GBP")
                expect(panel.get_by_text("+1,000.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("+55.00", exact=True).first).to_have_count(0)
                panel.get_by_label("損益統計幣別", exact=True).select_option("USD")
                panel.get_by_text("登錄／更正每日損益", exact=True).click()
                editor = panel.get_by_role("form", name="每日損益登錄")
                editor.get_by_label("損益登錄部位", exact=True).select_option(
                    positions["PNL-A"]["id"]
                )
                expect(editor.get_by_label("本日已實現價差", exact=True)).to_have_value(
                    "10"
                )
                expect(
                    editor.get_by_label("本日未實現評價變動", exact=True)
                ).to_have_value("20")
                editor.get_by_label("本日已實現價差", exact=True).fill("15")
                editor.get_by_role("button", name="保存每日損益", exact=True).click()
                expect(panel.get_by_text("+60.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("+180.00", exact=True).first).to_be_visible()
                expect(
                    editor.get_by_text("每日損益已保存。", exact=True)
                ).to_be_visible()
                # A correction with unchanged net still refreshes every component input.
                editor.get_by_label("本日已實現價差", exact=True).fill("17")
                editor.get_by_label("本日未實現評價變動", exact=True).fill("18")
                editor.get_by_role("button", name="保存每日損益", exact=True).click()
                expect(editor.get_by_label("本日已實現價差", exact=True)).to_have_value(
                    "17"
                )
                panel.get_by_text("匯入每日損益 CSV", exact=True).click()
                panel.get_by_label("每日損益 CSV 內容", exact=True).fill(
                    "external_position_id,pnl_date,realized,unrealized_change,carry,fees,other\nPNL-A,2026-11-06,20,20,2,1,-1\n"
                )
                panel.get_by_role("button", name="預覽每日損益匯入", exact=True).click()
                expect(panel.get_by_text("預覽 1 筆損益", exact=False)).to_be_visible()
                expect(panel.get_by_text("+60.00", exact=True).first).to_be_visible()
                panel.get_by_role("button", name="確認匯入每日損益", exact=True).click()
                expect(panel.get_by_text("+65.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("+185.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("已匯入 1 筆損益", exact=True)).to_be_visible()
                # Closing a holding must preserve its recorded historical P&L.
                row = (
                    page.get_by_role("table")
                    .locator("tbody tr")
                    .filter(has_text="PNL-A")
                )
                row.get_by_role("button", name="關閉部位", exact=True).click()
                expect(page.get_by_role("table").locator("tbody tr")).to_have_count(6)
                expect(row).to_contain_text("已關閉")
                expect(panel.get_by_text("+65.00", exact=True).first).to_be_visible()
                panel.get_by_role("button", name="損益組成", exact=True).click()
                expect(
                    panel.get_by_text("合計 +185.00 USD", exact=True)
                ).to_be_visible()
                expect(
                    panel.get_by_text("交易成本（扣除）", exact=True)
                ).to_be_visible()
                expect(panel.get_by_text("-8.00", exact=True).first).to_be_visible()
                panel.get_by_label("損益分解方式", exact=True).select_option("country")
                expect(panel.get_by_text("+160.00", exact=True).first).to_be_visible()
                expect(panel.get_by_text("+25.00", exact=True).first).to_be_visible()
                panel.get_by_label("損益組成期間", exact=True).select_option("day")
                expect(panel.get_by_text("合計 +65.00 USD", exact=True)).to_be_visible()
                panel.get_by_role("button", name="每週損益", exact=True).click()
                expect(
                    panel.get_by_text(
                        "2026-10-26 ～ 2026-11-01 · 1 個登錄日", exact=True
                    )
                ).to_be_visible()
                panel.get_by_text("登錄／更正每日損益", exact=True).click()
                panel.get_by_text("匯入每日損益 CSV", exact=True).click()
                panel.scroll_into_view_if_needed()
                page.screenshot(path=str(ROOT / "tmp" / "position-pnl-desktop.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                for label in [
                    "每日損益",
                    "每週損益",
                    "每月損益",
                    "每年損益",
                    "損益組成",
                ]:
                    panel.get_by_role("button", name=label, exact=True).click()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), label
                page.screenshot(
                    path=str(ROOT / "tmp" / "position-pnl-mobile.png"), full_page=True
                )
                # Missing next-week data is never a copied prior-week P&L or fake zero.
                day_input.fill("2026-11-09")
                expect(panel.get_by_text("尚無日損益紀錄", exact=True)).to_have_count(
                    0
                )  # active D still needs an entry
                expect(panel.get_by_text("尚未登錄", exact=True).first).to_be_visible()
                fail_summary = True
                panel.get_by_role("button", name="更新損益", exact=True).click()
                expect(panel.get_by_role("alert")).to_contain_text(
                    "P&L test unavailable"
                )
                expect(panel.get_by_text("Daily 損益", exact=False)).to_have_count(0)
                fail_summary = False
                panel.get_by_role("button", name="更新損益", exact=True).click()
                expect(panel.get_by_text("Daily 損益", exact=False)).to_be_visible()
                # A selected holding that leaves this currency cannot remain a hidden save target.
                page.set_viewport_size({"width": 1600, "height": 1100})
                panel.get_by_label("損益統計幣別", exact=True).select_option("GBP")
                panel.get_by_text("登錄／更正每日損益", exact=True).click()
                editor = panel.get_by_role("form", name="每日損益登錄")
                editor.get_by_label("損益登錄部位", exact=True).select_option(
                    positions["PNL-C"]["id"]
                )
                page.get_by_role("table").locator("tbody tr").filter(
                    has_text="PNL-C"
                ).get_by_role("button", name="編輯部位", exact=True).click()
                page.get_by_label("幣別", exact=True).fill("USD")
                page.get_by_role("button", name="保存部位", exact=True).click()
                expect(editor.get_by_label("損益登錄部位", exact=True)).to_have_value(
                    positions["PNL-F"]["id"]
                )
                editor.get_by_role("button", name="保存每日損益", exact=True).click()
                expect(panel.get_by_text("0.00", exact=True).first).to_be_visible()
                # Removing the last EUR holding recovers the summary without navigation.
                panel.get_by_label("損益統計幣別", exact=True).select_option("EUR")
                page.get_by_role("table").locator("tbody tr").filter(
                    has_text="PNL-E"
                ).get_by_role("button", name="編輯部位", exact=True).click()
                page.get_by_label("幣別", exact=True).fill("USD")
                page.get_by_role("button", name="保存部位", exact=True).click()
                expect(panel.get_by_label("損益統計幣別", exact=True)).to_have_value(
                    "USD"
                )
                expect(panel.get_by_label("損益統計幣別", exact=True)).to_be_enabled()
                assert not errors, errors
                print(
                    "PASS: daily/weekly/monthly/yearly P&L, closed trades, currencies, composition, corrections, CSV, missing/error states and mobile"
                )
            finally:
                page.unroute_all(behavior="ignoreErrors")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
