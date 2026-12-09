"""Exercise global news, theme analysis and pagination with offline API data."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import re
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.api.http_server import ApiHandler
from backend.market import market_brief as brief
from backend.runtime import browser_launch_options
from backend.settings import ROOT
from backend.storage.sqlite_store import init_databases
from tests.unit.backend.test_market_brief import NOW, feed
from tests.unit.backend.test_market_news_impacts import media_feed, source


def main():
    init_databases()
    with tempfile.TemporaryDirectory() as temporary:
        rows = []
        for index in range(14):
            content = media_feed(
                title=f"Japan inflation and UK interest rates story {index}"
            ).replace(b"/example?", f"/example{index}?".encode())
            rows.extend(brief.parse_feed(content, source("reuters-news"), NOW))
        rows.extend(
            brief.parse_feed(
                media_feed("bloomberg-markets", "ECB policy guidance"),
                source("bloomberg-markets"),
                NOW,
            )
        )
        rows.extend(
            brief.parse_feed(feed(title="Fed policy decision"), source("fed-news"), NOW)
        )
        receipts = {
            entry["id"]: dict(
                attempted_at=NOW.isoformat(),
                last_success=NOW.isoformat(),
                item_count=sum(row["source_id"] == entry["id"] for row in rows),
            )
            for entry in brief.SOURCES
        }
        receipts["bbc-world"].update(
            error="Public source unavailable", last_success="2026-12-01T00:00:00+00:00"
        )

        def fetch(entry):
            if entry["id"] == "bbc-world":
                raise RuntimeError("Public source unavailable")
            return [
                row.copy() for row in rows if row["source_id"] == entry["id"]
            ], "offline-test"

        with (
            patch.object(brief, "CACHE", Path(temporary) / "brief.json"),
            patch.object(brief, "now", return_value=NOW),
            patch.object(brief, "fetch_feed", side_effect=fetch) as download,
            patch.object(brief, "local_reports", return_value=[]),
            patch.object(brief.products, "load_product_histories", return_value={}),
            patch.object(brief, "_refresh", {"running": False, "message": "idle"}),
        ):
            brief.write_cache(
                dict(
                    version=1,
                    items=rows,
                    sources=receipts,
                    refreshed_at=NOW.isoformat(),
                )
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            output = ROOT / "docs" / "qa" / "global-market-news"
            output.mkdir(parents=True, exist_ok=True)
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        **browser_launch_options(), headless=True
                    )
                    page = browser.new_page(viewport={"width": 1500, "height": 1000})
                    page.clock.install(time=NOW)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))

                    def route_api(route):
                        parsed = urlparse(route.request.url)
                        if parsed.path.startswith("/api/market-brief"):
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
                        "button", name="每日市場快訊", exact=True
                    ).first.click()
                    news = page.get_by_role(
                        "region", name="Global 每日消息", exact=True
                    )
                    expect(news.get_by_role("article")).to_have_count(12)
                    expect(page.get_by_text("第 1 / 2 頁", exact=True)).to_be_visible()
                    overview = page.get_by_role("region", name="跨資產影響整理")
                    expect(overview).to_contain_text("16 則新聞")
                    page.get_by_role("button", name="下一頁", exact=True).click()
                    expect(news.get_by_role("article")).to_have_count(4)
                    page.get_by_label("新聞來源篩選").select_option(
                        "Bloomberg · Markets"
                    )
                    expect(news.get_by_role("article")).to_have_count(1)
                    expect(
                        news.get_by_role("link", name="新聞原文", exact=True)
                    ).to_have_count(1)
                    page.get_by_label("新聞來源篩選").select_option(
                        "Federal Reserve · 公告"
                    )
                    expect(
                        news.get_by_role("link", name="官方消息原文", exact=True)
                    ).to_have_count(1)
                    page.get_by_label("新聞來源篩選").select_option("Reuters")
                    expect(news.get_by_role("article")).to_have_count(12)
                    card = news.get_by_role("article").first
                    expect(
                        card.get_by_role("link", name="新聞連結（經 Google News）")
                    ).to_have_attribute(
                        "href",
                        re.compile(
                            r"^https://news\.google\.com/rss/articles/example\d+\?oc=5$"
                        ),
                    )
                    card.get_by_text(
                        "利率、債券及匯率影響 · 條件分析", exact=True
                    ).click()
                    expect(card).to_contain_text("僅標題")
                    expect(card).to_contain_text("文字線索：inflation")
                    expect(card).to_contain_text("當日行情待補")
                    expect(card).not_to_contain_text("+0.00")
                    page.screenshot(path=str(output / "desktop.png"), full_page=False)
                    page.get_by_label("影響主題篩選").select_option("inflation")
                    expect(overview).to_contain_text("14 則新聞")
                    page.get_by_role("tab", name="EUR 1", exact=True).click()
                    euro = page.get_by_role("region", name="EUR 每日消息")
                    expect(euro.get_by_role("article")).to_have_count(1)
                    expect(euro).to_contain_text("ECB policy guidance")
                    page.get_by_role("tab", name="Asia 14", exact=True).click()
                    expect(
                        page.get_by_text("亞洲行情目前僅提供 USD/JPY", exact=False)
                    ).to_be_visible()
                    expect(
                        page.get_by_role("region", name="Asia 每日消息").get_by_role(
                            "article"
                        )
                    ).to_have_count(12)
                    page.get_by_role("button", name="更新快訊", exact=True).click()
                    expect(
                        page.get_by_text("已檢查 10 個新聞來源；1 個失敗", exact=True)
                    ).to_be_visible(timeout=15000)
                    assert download.call_count == len(brief.SOURCES)
                    sources = page.get_by_role("region", name="快訊來源與更新狀態")
                    expect(sources).to_contain_text("Public source unavailable")
                    expect(sources).to_contain_text("資料過期")
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.wait_for_function(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                    page.screenshot(path=str(output / "mobile.png"), full_page=False)
                    assert not errors, errors
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()
    print(
        "Global market news desktop/mobile, filters, conditional analysis, provenance, pagination and failed refresh checks passed"
    )


if __name__ == "__main__":
    main()
