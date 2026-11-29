"""Real frozen FX results through HTTP and the built app; no live data/orders."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import csv
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market.fx_swap_dashboard import snapshot
from backend.runtime import browser_launch_options
from backend.settings import ROOT


def formatted(value, digits=2, suffix=""):
    if value is None:
        return "—"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:,.{digits}f}{suffix}"


def main():
    initial = snapshot()
    assert (
        initial["status"] == "ready"
    ), "Generate the frozen monetary model before this integration test"
    output = ROOT / "docs/qa/fx-strategy-dashboard"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    opener = build_opener(ProxyHandler({}))
    errors, requests, compared = [], [], []
    mode = {"value": "ready"}

    def expected(selection):
        with opener.open(
            base + "/api/fx-liquidity/strategy-backtests?" + urlencode(selection),
            timeout=30,
        ) as response:
            data = json.loads(response.read())
        assert data["status"] == "ready"
        return data

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            page = browser.new_page(
                viewport={"width": 1512, "height": 1080}, accept_downloads=True
            )
            page.on("pageerror", lambda error: errors.append(str(error)))

            def route_api(route):
                url = urlparse(route.request.url)
                target = url.path == "/api/fx-liquidity/strategy-backtests"
                if target:
                    requests.append(
                        dict(method=route.request.method, query=parse_qs(url.query))
                    )
                if target and mode["value"] == "error":
                    route.fulfill(
                        status=500,
                        content_type="application/json",
                        body=json.dumps(dict(error="dashboard-test-temporary-failure")),
                    )
                    return
                response = route.fetch(
                    url=base + url.path + ("?" + url.query if url.query else ""),
                    timeout=180000,
                )
                try:
                    if target and mode["value"] in {"unavailable", "partial"}:
                        data = response.json()
                        if mode["value"] == "unavailable":
                            data = dict(
                                status="unavailable",
                                selection=data["selection"],
                                options=data["options"],
                                strategies=[],
                                comparison=[],
                                detail=None,
                                reason="測試：回測來源缺失",
                            )
                        else:
                            data["detail"]["summary"].update(
                                total_net_pnl_usd=None,
                                max_drawdown_pct=None,
                                daily_nav_sharpe_252=None,
                                complete_nav=False,
                            )
                            data["detail"]["daily"][-1].update(
                                daily_pnl_usd=None,
                                net_nav_usd=None,
                                cumulative_net_pnl_usd=None,
                            )
                            data["detail"]["monthly"][-1].update(
                                net_pnl_usd=None, complete=False
                            )
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps(data),
                        )
                    else:
                        route.fulfill(response=response)
                except PlaywrightError:
                    pass  # Superseded requests are deliberately aborted.

            page.route("**/api/**", route_api)
            try:
                page.goto(base + "/", wait_until="domcontentloaded")
                page.get_by_role(
                    "button", name="FX Swap 流動性", exact=True
                ).first.click()
                page.get_by_role("tab", name="策略回測 Dashboard", exact=True).click()
                dashboard = page.locator(".fx-monetary-backtest")
                expect(
                    dashboard.get_by_role("heading", name="FX Swap 策略回測 Dashboard")
                ).to_be_visible()
                expect(
                    dashboard.get_by_label("回測策略").locator("option")
                ).to_have_count(8, timeout=60000)
                selectors = dict(
                    strategy=dashboard.get_by_label("回測策略"),
                    horizon=dashboard.get_by_label("回測持有期"),
                    spread_multiplier=dashboard.get_by_label("回測價差倍數"),
                    stub_shift_bp=dashboard.get_by_label("回測短端位移"),
                )

                def assert_metrics(data):
                    summary = data["detail"]["summary"]
                    last_day = data["detail"]["daily"][-1]
                    last_month = data["detail"]["monthly"][-1]
                    values = {
                        "累計淨損益 USD": formatted(summary["total_net_pnl_usd"]),
                        "最新日損益 USD": formatted(last_day["daily_pnl_usd"]),
                        "最新月損益 USD": formatted(last_month["net_pnl_usd"]),
                        "MDD 最大回撤": formatted(summary["max_drawdown_pct"], 5, "%"),
                        "交易次數": str(
                            summary["signals"] - summary["rejected_entries"]
                        ),
                        "Sharpe Ratio": formatted(summary["daily_nav_sharpe_252"], 3),
                    }
                    for label, value in values.items():
                        expect(
                            dashboard.get_by_role("article", name=label, exact=True)
                            .locator("p")
                            .nth(1)
                        ).to_have_text(value, timeout=60000)
                    expect(
                        dashboard.get_by_role("figure", name="累計損益圖，美元")
                    ).to_have_attribute(
                        "data-points", str(len(data["detail"]["daily"]))
                    )
                    expect(
                        dashboard.get_by_role("figure", name="每月損益圖，美元")
                    ).to_have_attribute(
                        "data-points", str(len(data["detail"]["monthly"]))
                    )

                selection = initial["selection"].copy()
                assert_metrics(expected(selection))
                dashboard.scroll_into_view_if_needed()
                page.screenshot(path=str(output / "desktop.png"))
                monthly_chart = dashboard.get_by_role("figure", name="每月損益圖，美元")
                monthly_chart.scroll_into_view_if_needed()
                for color in ("#18977b", "#cf6541"):
                    assert monthly_chart.locator(f'path[fill="{color}"]').count() > 0
                page.screenshot(path=str(output / "daily-monthly.png"))
                print("default metrics and three charts passed", flush=True)
                for strategy in initial["strategies"]:
                    selection["strategy"] = strategy["id"]
                    selectors["strategy"].select_option(strategy["id"])
                    data = expected(selection)
                    assert_metrics(data)
                    compared.append(
                        dict(
                            strategy=strategy["id"],
                            net_pnl_usd=data["detail"]["summary"]["total_net_pnl_usd"],
                        )
                    )
                print("all eight strategy cards and metrics passed", flush=True)
                for name, value in (
                    ("strategy", "rv_EUR_NZD_month_turn"),
                    ("horizon", "10"),
                    ("spread_multiplier", "3"),
                    ("stub_shift_bp", "-25"),
                ):
                    selectors[name].select_option(value)
                    selection[name] = value
                data = expected(selection)
                assert_metrics(data)
                dashboard.get_by_role(
                    "button", name="查看EUR／AUD · 月底相對價值", exact=True
                ).click()
                selection["strategy"] = "rv_EUR_AUD_month_turn"
                data = expected(selection)
                assert_metrics(data)
                expect(selectors["strategy"]).to_have_value(selection["strategy"])

                daily_range = dashboard.get_by_label("每日顯示範圍")
                last_month = data["detail"]["monthly"][-1]
                daily_range.select_option(last_month["month"])
                expect(
                    dashboard.get_by_role("figure", name="每日損益圖，美元")
                ).to_have_attribute("data-points", str(last_month["observations"]))
                assert_metrics(data)  # Display filter cannot change full-period KPIs.
                daily_range.select_option("all")
                details_tabs = dashboard.get_by_role("tablist", name="回測明細類型")
                daily_tab = details_tabs.get_by_role("tab", name="每日損益", exact=True)
                daily_tab.focus()
                daily_tab.press("ArrowRight")
                month_tab = details_tabs.get_by_role("tab", name="每月損益", exact=True)
                expect(month_tab).to_be_focused()
                expect(month_tab).to_have_attribute("aria-selected", "true")
                panel = dashboard.locator('[role="tabpanel"]')
                assert panel.get_attribute("id") == month_tab.get_attribute(
                    "aria-controls"
                )
                assert panel.get_attribute(
                    "aria-labelledby"
                ) == month_tab.get_attribute("id")
                month_tab.press("End")
                trade_tab = details_tabs.get_by_role("tab", name="逐筆交易", exact=True)
                expect(trade_tab).to_be_focused()
                trade_tab.press("ArrowLeft")
                expect(month_tab).to_be_focused()
                month_tab.press("Home")
                expect(daily_tab).to_be_focused()
                for kind, title, expected_count in (
                    ("daily", "每日損益", len(data["detail"]["daily"])),
                    ("monthly", "每月損益", len(data["detail"]["monthly"])),
                    ("trades", "逐筆交易", len(data["detail"]["trades"])),
                ):
                    dashboard.get_by_role("tablist", name="回測明細類型").get_by_role(
                        "tab", name=title, exact=True
                    ).click()
                    with page.expect_download() as download_info:
                        dashboard.get_by_role(
                            "button", name=f"下載{title} CSV", exact=True
                        ).click()
                    path = output / f"download-{kind}.csv"
                    download_info.value.save_as(path)
                    with path.open(encoding="utf-8-sig", newline="") as stream:
                        rows = list(csv.DictReader(stream))
                    assert len(rows) == expected_count, (
                        kind,
                        len(rows),
                        expected_count,
                    )
                    if kind in ("daily", "monthly"):
                        field = "daily_pnl_usd" if kind == "daily" else "net_pnl_usd"
                        assert (
                            abs(
                                sum(float(row[field]) for row in rows)
                                - data["detail"]["summary"]["total_net_pnl_usd"]
                            )
                            < 1e-6
                        )
                detail = dashboard.get_by_role("tabpanel", name="逐筆交易", exact=True)
                closed = detail.get_by_role("row").filter(has_text="已平倉").first
                closed.locator("summary").click()
                expect(closed).to_contain_text("Near")
                expect(closed).to_contain_text("Far")
                expect(closed).to_contain_text("續作")
                print(
                    "scenario selectors, display filter, CSV reconciliation and rolled contracts passed",
                    flush=True,
                )

                # Deliver a delayed real response even after caller abort to test
                # the React generation guard, not only network cancellation.
                page.evaluate("""() => {
                  window.__fxOriginalFetch=window.fetch;
                  window.__fxDelayStarted=false;window.__fxDelayCompleted=false;
                  window.fetch=async (...args) => {
                    const url=new URL(String(args[0]),location.href);
                    const response=await window.__fxOriginalFetch(...args);
                    if(url.pathname.endsWith('/strategy-backtests') && url.searchParams.get('horizon')==='1'){
                      const body=await response.text();window.__fxDelayStarted=true;
                      return new Promise(resolve=>setTimeout(()=>{window.__fxDelayCompleted=true;resolve(new Response(body,{status:response.status,headers:response.headers}));},800));
                    }
                    return response;
                  };
                }""")
                selectors["horizon"].select_option("1")
                page.wait_for_function("window.__fxDelayStarted", timeout=30000)
                selectors["horizon"].select_option("3")
                selection["horizon"] = "3"
                data = expected(selection)
                assert_metrics(data)
                page.wait_for_function("window.__fxDelayCompleted")
                assert_metrics(data)
                page.evaluate("window.fetch=window.__fxOriginalFetch")

                for value in ("error", "unavailable", "partial"):
                    mode["value"] = value
                    dashboard.get_by_role(
                        "button", name="重新讀取結果", exact=True
                    ).click()
                    if value == "error":
                        expect(dashboard.get_by_role("alert")).to_contain_text(
                            "dashboard-test-temporary-failure", timeout=30000
                        )
                        expect(dashboard.get_by_role("article")).to_have_count(0)
                    elif value == "unavailable":
                        expect(dashboard.get_by_role("status")).to_contain_text(
                            "回測來源缺失", timeout=30000
                        )
                        expect(dashboard.get_by_role("article")).to_have_count(0)
                    else:
                        expect(
                            dashboard.get_by_role("article", name="累計淨損益 USD")
                            .locator("p")
                            .nth(1)
                        ).to_have_text("—", timeout=30000)
                        expect(
                            dashboard.get_by_role("article", name="Sharpe Ratio")
                            .locator("p")
                            .nth(1)
                        ).to_have_text("—")
                    mode["value"] = "ready"
                    dashboard.get_by_role(
                        "button", name="重新讀取結果", exact=True
                    ).click()
                    assert_metrics(data)
                print(
                    "stale requests, error, unavailable and null states passed",
                    flush=True,
                )

                for name, value in (
                    ("horizon", "5"),
                    ("spread_multiplier", "1"),
                    ("stub_shift_bp", "0"),
                ):
                    selectors[name].select_option(value)
                    selection[name] = value
                data = expected(selection)
                assert_metrics(data)
                page.evaluate("document.documentElement.classList.add('dark')")
                dashboard.scroll_into_view_if_needed()
                chart = dashboard.get_by_role("figure", name="累計損益圖，美元")
                chart.scroll_into_view_if_needed()
                bounds = chart.bounding_box()
                chart.hover(position={"x": bounds["width"] * 0.6, "y": 100})
                expect(chart.locator(".recharts-tooltip-wrapper")).to_be_visible(
                    timeout=5000
                )
                page.screenshot(path=str(output / "dark-tooltip.png"))
                panel_background = dashboard.locator(".desk-panel").first.evaluate(
                    "el=>getComputedStyle(el).backgroundColor"
                )
                assert panel_background not in (
                    "rgb(255, 255, 255)",
                    "rgba(0, 0, 0, 0)",
                )
                page.evaluate("document.documentElement.classList.remove('dark')")
                page.set_viewport_size({"width": 390, "height": 844})
                dashboard.scroll_into_view_if_needed()
                page.screenshot(path=str(output / "mobile.png"))
                overflow = page.evaluate(
                    """() => ({width:innerWidth, scroll:document.documentElement.scrollWidth,
                    nodes:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1)
                    .slice(0,25).map(e=>({tag:e.tagName,cls:e.className,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right}))})"""
                )
                assert overflow["scroll"] <= overflow["width"], overflow
                page.screenshot(path=str(output / "mobile.png"))
                for name in ("回測策略", "回測持有期", "回測價差倍數", "回測短端位移"):
                    field = dashboard.get_by_label(name)
                    field.scroll_into_view_if_needed()
                    box = field.bounding_box()
                    assert box and box["x"] >= 0 and box["x"] + box["width"] <= 390, (
                        name,
                        box,
                    )
                assert_metrics(data)
                assert not errors, errors
                assert requests and all(r["method"] == "GET" for r in requests)
                result = dict(
                    passed=True,
                    source="real_frozen_backtest_via_HTTP",
                    strategies_compared=compared,
                    scenario_switches=True,
                    daily_monthly_csv_reconcile=True,
                    roll_contracts=True,
                    stale_response_guard=True,
                    error_unavailable_null_states=True,
                    dark_tooltip=True,
                    mobile_390px=True,
                    detail_tabs_keyboard=True,
                    page_errors=errors,
                    readonly_GET_requests=len(requests),
                )
                (output / "results.json").write_text(
                    json.dumps(result, ensure_ascii=False, indent=2)
                )
                print(json.dumps(result, ensure_ascii=False), flush=True)
            finally:
                page.unroute_all(behavior="ignoreErrors")
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
