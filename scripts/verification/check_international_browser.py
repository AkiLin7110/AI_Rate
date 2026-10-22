"""Exercise international cards, tabs and API recovery with disposable databases."""

import json
import tempfile
import threading
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import backend.api.http_server as app
import backend.workspace.workspace_projection  # noqa: F401 - Preload before snapshot path redirection.
from backend.runtime import browser_launch_options
from backend.settings import RUNTIME_DIR

OUTPUT = RUNTIME_DIR / "logs/qa"
OUTPUT.mkdir(parents=True, exist_ok=True)
checks = []
errors = []
state = {"offline": False}
with tempfile.TemporaryDirectory(prefix="international-browser-") as temporary:
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.ApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    target = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **browser_launch_options(), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1100})
                page.on("pageerror", lambda error: errors.append(str(error)))

                def route_api(route):
                    if state["offline"]:
                        route.abort()
                        return
                    parsed = urlparse(route.request.url)
                    response = route.fetch(
                        url=target
                        + parsed.path
                        + ("?" + parsed.query if parsed.query else ""),
                        timeout=60000,
                    )
                    route.fulfill(response=response)

                page.route("**/api/**", route_api)
                page.goto(
                    "http://127.0.0.1:7110/?verify=international",
                    wait_until="domcontentloaded",
                )
                page.get_by_text("最新已核實經濟數據", exact=True).wait_for(
                    timeout=60000
                )
                page.get_by_role("button", name="國際政治與互動", exact=True).click()
                heading = page.get_by_role(
                    "heading", name="俄羅斯伊爾庫茨克疑似鼠疫事件", exact=True
                )
                heading.wait_for()
                card = page.locator("article").filter(has=heading)
                snapshot = page.request.get(
                    target + "/api/trader-workspace", timeout=60000
                ).json()
                themes = snapshot["international_events"]["themes"]
                expected = next(
                    row
                    for row in themes
                    if row["id"] == "russia-irkutsk-suspected-plague"
                )
                assert len(themes) == 7
                assert expected["status"] == "未證實／持續查證"
                checks.append(
                    "real API returns seven themes and the unconfirmed Russia status"
                )
                for width in [1440, 768, 390, 320]:
                    page.set_viewport_size({"width": width, "height": 1100})
                    page.get_by_role("tab", name="跨境風險", exact=True).click()
                    assert page.locator("article").count() == len(themes)
                    assert card.count() == 1
                    content = card.inner_text()
                    assert "來源已核對" in content
                    for text in [
                        expected["summary"],
                        expected["status"],
                        expected["verification_scope"],
                        expected["next_catalyst"],
                        *expected["first_move"],
                        *expected["rates_transmission"],
                    ]:
                        assert text in content, text
                    links = card.get_by_role("link")
                    assert links.count() == 2
                    for source in expected["sources"]:
                        link = links.filter(has_text=source["name"])
                        assert link.get_attribute("href") == source["url"]
                        assert link.get_attribute("target") == "_blank"
                        assert "noreferrer" in link.get_attribute("rel")
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth + 1"
                    ), width
                    if width < 640:
                        assert (
                            heading.bounding_box()["width"]
                            > card.bounding_box()["width"] * 0.7
                        )
                    card.screenshot(
                        path=str(OUTPUT / f"international_russia_{width}_20261011.png")
                    )
                    checks.append(
                        f"{width}px: unique card, complete text, source links and no horizontal overflow"
                    )
                    for tab_name, text in [
                        ("伊朗與荷莫茲", "Desk 監測順序"),
                        ("El Niño", "NOAA 官方狀態"),
                        ("全球行事曆", "已核對全球行事曆"),
                        ("存底與干預", "市場干預制度"),
                    ]:
                        tab = page.get_by_role("tab", name=tab_name, exact=True)
                        tab.click()
                        assert tab.get_attribute("aria-selected") == "true"
                        page.get_by_text(text, exact=True).wait_for()
                        assert heading.count() == 0
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= window.innerWidth + 1"
                        ), (width, tab_name)
                    checks.append(
                        f"{width}px: all international tabs preserve their existing content"
                    )
                state["offline"] = True
                page.reload(wait_until="domcontentloaded")
                page.get_by_role("button", name="國際政治與互動", exact=True).click()
                page.get_by_text("已核實資料暫時無法載入", exact=True).wait_for(
                    timeout=60000
                )
                assert heading.count() == 0
                checks.append("API outage removes the previously loaded event card")
                state["offline"] = False
                page.get_by_role("button", name="重新連線", exact=True).click()
                heading.wait_for(timeout=60000)
                checks.append(
                    "reconnect reloads the current event without duplicate cards"
                )
                assert not errors, errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

result = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "checks": checks,
    "page_errors": errors,
    "isolated_databases": True,
}
(OUTPUT / "international_browser_20261011.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2) + "\n"
)
print(json.dumps(result, ensure_ascii=False))
