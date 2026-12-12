"""Use synthetic sovereign data and a disposable copy of the dashboard API."""

from tests.support.database_sandbox import ensure_test_database

sandbox = ensure_test_database()

import os
import threading
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market import desk_indicators as d
from backend.market.positioning import CONTRACTS
from backend.runtime import browser_launch_options
from backend.storage.sqlite_store import SHARED_DB, connect, init_databases

MARKETS = {
    "UK": "英國",
    "EA": "歐元區",
    "DE": "德國",
    "FR": "法國",
    "IT": "義大利",
    "ES": "西班牙",
}


def seed():
    assert os.environ["RATES_TESTING"] == "1" and SHARED_DB.parent == sandbox
    init_databases()
    with connect(SHARED_DB) as conn:
        d._prepare(conn)
        conn.execute("DELETE FROM desk_indicators")

    end = date(2025, 9, 30)
    stamp = end.isoformat()
    weeks = [
        dict(
            date=(end - timedelta(weeks=156 - i)).isoformat(),
            oi=1000,
            positions=dict(
                funds=[0, i],
                managers=[i, 0],
                dealers=[0, 0],
                other=[0, 0],
                nonreportable=[0, 0],
            ),
            long4=32.5,
            short4=25,
        )
        for i in range(157)
    ]
    contracts = [
        dict(code=code, name=name, history=weeks) for code, name in CONTRACTS.items()
    ]
    d._save("positioning", dict(asOf=stamp, contracts=contracts))
    rows = [
        dict(
            date=day.isoformat(),
            fitted=[4.2 - age / 100] * 10,
            premium=[0.2 - age / 100] * 10,
            expected=[4] * 10,
        )
        for age in range(40, -1, -1)
        if (day := end - timedelta(days=age)).weekday() < 5
    ]
    d._save("term-premium", dict(asOf=stamp, rows=rows))
    sales = [
        dict(
            auction=stamp,
            announcement="2025-09-25",
            issue="2025-10-01",
            close="13:00",
            cusip=code,
            kind="Nominal",
            tenor=tenor,
            reopening=False,
            offer=40_000_000_000,
            result=True,
            rate=3.75,
            cover=2.51,
            indirect=60,
            direct=20,
            dealer=20,
        )
        for tenor, code in [("10Y", "TEST00010"), ("2Y", "TEST00002")]
    ]
    d._save("bond-supply", dict(asOf=stamp, observedOn=stamp, rows=sales))
    residents = [
        dict(
            code=code,
            name=name,
            history=[
                dict(holding=stock, net=0, valuation=0),
                dict(holding=stock + net, net=net, valuation=0),
            ],
        )
        for code, name, stock, net in [
            ("99996", "全部境外投資人", 300000, 9000),
            ("99990", "境外官方機構", 100000, 3000),
            ("99991", "境外非官方機構", 200000, 6000),
            ("46302", "台灣", 120000, 4500),
        ]
    ]
    d._save(
        "treasury-flows",
        dict(asOf=stamp, months=["2025-08", "2025-09"], residents=residents),
    )

    issuers = {}
    for i, market in enumerate(MARKETS, 1):
        issuers[market] = [dict(holding=1000, net=i * 1000, valuation=0)]
        url = "https://example.com/"
        rows = [
            dict(
                auction=stamp,
                instrument=market,
                tenor=term,
                isin=market + "TEST" + term,
                maturity=None,
                result=True,
                awarded=3,
                bids=6,
                cover=2,
                rate=3.5,
                url=url,
            )
            for term in ("2Y", "10Y")
        ]
        d._save(
            "bond-supply-" + market.lower(),
            dict(asOf=stamp, rows=rows, source=market, url=url, note=""),
        )
    d._save("foreign-flows", dict(asOf=stamp, months=["2025-09"], issuers=issuers))
    d._save(
        "euro-flows",
        dict(
            asOf=stamp,
            months=["2025-09"],
            issuers={k: [dict(net=-1000, status="E")] for k in MARKETS if k != "UK"},
        ),
    )


def exercise(page):
    def button(title):
        return page.get_by_role("button", name=title, exact=True).first

    def table(title):
        return page.get_by_role("table", name=title, exact=True)

    def refresh(source):
        with page.expect_response(
            lambda r: r.request.method == "POST"
            and urlparse(r.url).path == "/api/desk/indicators/" + source
        ) as response:
            button("更新資料").click()
        assert response.value.ok and response.value.request.post_data_json == {}
        assert response.value.json()["source"] == source
        expect(button("更新資料")).to_be_enabled()

    button("Market Positioning").click()
    futures = table("美債期貨部位")
    expect(futures.locator("tbody tr")).to_have_count(6)
    expect(futures).to_contain_text("空方擁擠")
    futures.get_by_role("button", name="5Y", exact=True).click()
    page.get_by_label("投資人類別").select_option("managers")
    page.get_by_label("分位比較期").select_option("52")
    expect(futures).to_contain_text("多方擁擠")
    button("多空口數").click()
    expect(page.get_by_role("heading", name="5Y · 資產管理人")).to_be_visible()
    expect(table("各類投資人淨部位")).to_contain_text("+156")
    refresh("positioning")

    button("Term Premium").click()
    expect(table("各天期期限溢酬").locator("tbody tr")).to_have_count(10)
    tenor = page.get_by_label("ACM 天期")
    tenor.select_option("5")
    expect(tenor).to_have_value("5")
    refresh("term-premium")

    expect(button("Bond Supply & Demand")).to_have_count(0)
    button("國家市場地圖").click()
    button("美國 US").click()
    page.get_by_role("navigation", name="國家工作區").get_by_role(
        "button", name="財政", exact=True
    ).click()
    button("發債與標售").click()
    expect(page.get_by_role("region", name="公債供需與資金流")).to_be_visible()
    expect(page.get_by_role("region", name="國債發行、到期與購債")).to_be_visible()
    expect(table("標售結果")).to_contain_text("TEST00010")
    page.get_by_label("標售券別與天期").select_option("2Y")
    expect(table("標售結果")).to_contain_text("TEST00002")
    refresh("bond-supply")
    button("跨境資金流").click()
    flow = table("境外投資人資金流")
    expect(flow).to_contain_text("台灣")
    page.get_by_label("TIC 投資人或市場").select_option("46302")
    expect(page.get_by_role("heading", name="台灣 · 美國中長期公債")).to_be_visible()
    expect(flow.locator("tbody tr").filter(has_text="台灣")).to_contain_text("+4.500")
    refresh("treasury-flows")

    for i, (market, label) in enumerate(MARKETS.items(), 1):
        button(f"{label} {market}").click()
        expect(table("標售結果")).to_contain_text(market + "TEST10Y")
        expect(table("標售結果")).not_to_contain_text("TEST00002")
        page.get_by_label("標售券別與天期").select_option(market + " · 2Y")
        expect(table("標售結果").locator("tbody tr")).to_have_count(1)
        if market == "DE":
            refresh("bond-supply-de")
        button("跨境資金流").click()
        expect(table("發行市場資金流")).to_contain_text(f"+{i}.000")
        if market == "UK":
            expect(button("全部境外投資人 · EUR")).to_have_count(0)
            refresh("foreign-flows")
        else:
            button("全部境外投資人 · EUR").click()
            expect(table("發行市場資金流")).to_contain_text("-1.000")
            if market == "DE":
                refresh("euro-flows")
    page.set_viewport_size({"width": 390, "height": 844})
    for action, title in [("公債標售", "標售結果"), ("跨境資金流", "發行市場資金流")]:
        button(action).click()
        expect(table(title)).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ), title
    button("美國 US").click()
    for action, title in [
        ("公債標售", "標售結果"),
        ("跨境資金流", "境外投資人資金流"),
        ("Term Premium", "各天期期限溢酬"),
        ("Market Positioning", "美債期貨部位"),
    ]:
        button(action).click()
        expect(table(title)).to_be_visible()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ), title


def main():
    seed()
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors = []

    def proxy(route):
        parsed = urlparse(route.request.url)
        url = f"http://127.0.0.1:{server.server_port}" + parsed.path
        if parsed.query:
            url += "?" + parsed.query
        route.fulfill(response=route.fetch(url=url, timeout=60000))

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1480, "height": 1000})
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route("**/api/**", proxy)
                page.goto("http://127.0.0.1:7110/", wait_until="domcontentloaded")
                exercise(page)
                page.wait_for_load_state("networkidle", timeout=90000)
                page.unroute_all(behavior="wait")
                assert not errors, errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
