"""Verify reader geometry and interactions using intercepted synthetic data only.

Run with a Vite server and ./run.sh python -m scripts.verification.check_reader_layout.
READER_TEST_BASE_URL overrides the default http://127.0.0.1:7110 preview.
"""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

from backend.runtime import browser_launch_options
from scripts.verification.check_original_report import synthetic_pdf
from scripts.verification.check_report_reader import fixtures

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/qa/reader-layout"
BASE_URL = os.environ.get("READER_TEST_BASE_URL", "http://127.0.0.1:7110")
HEIGHT_KEY = "rates.report-reader.extra-height"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    html = OUTPUT / "fixture.html"
    html.write_text(
        '<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div><script type="module" src="/tests/support/report_reader_fixture.tsx"></script></html>',
        encoding="utf-8",
    )
    reports = fixtures()
    for report in reports[:2]:
        report.update(pdf_available=True, body="Original evidence.\n" * 200)
    pdf = synthetic_pdf()
    state = {"pdf_error": False}
    checks, errors = [], []

    def check(message):
        checks.append(message)
        print(message, flush=True)

    def api(route):
        assert route.request.method == "GET", "Business writes are forbidden"
        path = urlparse(route.request.url).path
        if path == "/api/reports":
            route.fulfill(json={"items": reports})
        elif path.endswith("/pdf"):
            if state["pdf_error"]:
                route.fulfill(status=404, json={"error": "Synthetic missing PDF"})
            else:
                route.fulfill(body=pdf, content_type="application/pdf")
        elif path in ("/api/crawler/status", "/api/trading-themes"):
            route.fulfill(json={"items": []})
        else:
            route.fulfill(status=503, json={"error": "Isolated fixture endpoint"})

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(), headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script(
            "window.readerLayoutErrors = []; window.addEventListener('error', event => window.readerLayoutErrors.push(event.message));"
        )
        context.route("**/api/**", api)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(15000)
        page.set_default_navigation_timeout(60000)

        def open_reader():
            page.goto(
                BASE_URL + "/docs/qa/reader-layout/fixture.html",
                wait_until="domcontentloaded",
            )
            page.get_by_role("button", name=re.compile("^研報資料庫")).click()
            expect(page.locator(".reader-report-row")).to_have_count(len(reports))

        def original():
            page.get_by_role("navigation", name="研報內容").get_by_role(
                "button", name="研報原文", exact=True
            ).click()
            expect(page.locator(".original-pdf-frame")).to_be_visible()

        def settled():
            page.evaluate(
                "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
            )

        def height(locator):
            return locator.bounding_box()["height"]

        open_reader()
        shell = page.locator(".report-reader-shell")
        reader = page.locator(".report-reader")
        left = page.locator(".reader-list-panel")
        right = page.locator(".reader-detail-panel")
        handle = page.get_by_role("separator", name="調整研報區高度")
        listing = page.locator(".reader-list-scroll")
        original()
        settled()
        auto_height = height(shell)
        visible = listing.evaluate("""el => {
          const box = el.getBoundingClientRect();
          return [...el.querySelectorAll('article')].filter(row => {
            const r = row.getBoundingClientRect();
            return r.top >= box.top - 1 && r.bottom <= box.bottom + 1;
          }).length;
        }""")
        assert visible >= 5, visible
        assert abs(shell.bounding_box()["y"] + auto_height - 880) < 2
        assert abs(height(left) - height(right)) < 1
        page.wait_for_timeout(1200)  # Allow the browser's native PDF process to paint.
        page.screenshot(path=str(OUTPUT / "desktop.png"))
        check(
            f"1440x900: {visible} full rows, equal panel heights, fills remaining viewport"
        )

        page.evaluate("""() => {
          const banner = document.createElement('aside');
          banner.id = 'layout-banner'; banner.style.height = '80px';
          banner.textContent = 'Synthetic alert';
          document.querySelector('.report-reader-shell').before(banner);
        }""")
        page.wait_for_function(
            "h => document.querySelector('.report-reader-shell').clientHeight < h - 70",
            arg=auto_height,
        )
        page.locator("#layout-banner").evaluate("el => el.style.height = '120px'")
        page.wait_for_function(
            "h => document.querySelector('.report-reader-shell').clientHeight < h - 110",
            arg=auto_height,
        )
        page.locator("#layout-banner").evaluate("el => el.remove()")
        page.wait_for_function(
            "h => Math.abs(document.querySelector('.report-reader-shell').clientHeight - h) < 2",
            arg=auto_height,
        )
        check("inserted, resized and removed alert banners update the available height")

        frame = page.locator(".original-pdf-frame")
        pdf_height = height(frame)
        handle.focus()
        for _ in range(5):
            handle.press("ArrowDown")
        settled()
        assert abs(height(shell) - auto_height - 200) < 2
        assert height(frame) >= pdf_height + 195
        assert abs(height(left) - height(right)) < 1
        assert page.evaluate("key => localStorage.getItem(key)", HEIGHT_KEY) == "200"
        page.evaluate("window.scrollBy(0, 120)")
        settled()
        assert abs(height(shell) - auto_height - 200) < 2
        page.reload()
        page.get_by_role("button", name=re.compile("^研報資料庫")).click()
        original()
        settled()
        assert abs(height(shell) - auto_height - 200) < 2
        check(
            "keyboard height adjustment grows the PDF, survives reload and stays stable during scrolling"
        )

        handle.press("Home")
        settled()
        page.evaluate("document.body.style.paddingBottom = '400px'")
        handle.scroll_into_view_if_needed()
        page.evaluate("window.scrollBy(0, 250)")
        box = handle.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 10)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 170, steps=8)
        page.mouse.up()
        settled()
        assert abs(height(shell) - auto_height - 160) < 3
        handle.dblclick()
        settled()
        assert abs(height(shell) - auto_height) < 2
        page.evaluate("document.body.style.paddingBottom = ''")
        check(
            "pointer drag increases both panels; double-click restores automatic height"
        )

        handle.press("ArrowDown")
        handle.press("ArrowDown")
        settled()
        toggle = page.locator(".original-focus-toggle")
        text_switch = page.get_by_label("原文閱讀器", exact=True).get_by_role(
            "button", name="文字", exact=True
        )
        text_switch.click()
        text = page.locator(".original-text-view")
        text.evaluate("el => el.scrollTop = 220")
        listing.evaluate("el => el.scrollTop = 250")
        right.evaluate("el => el.scrollTop = 180")
        settled()
        normal_panel_scroll = right.evaluate("el => el.scrollTop")
        list_width = left.bounding_box()["width"]
        normal_height = height(shell)
        normal_text_height = height(text)
        frame.evaluate("el => el.dataset.instance = 'retained'")
        src = frame.get_attribute("src")
        toggle.click()
        settled()
        expect(page.get_by_role("dialog", name="專注研報閱讀")).to_be_visible()
        assert page.locator("main > header").evaluate("el => el.inert")
        assert abs(height(reader) - 876) < 2
        assert reader.bounding_box()["x"] == 12
        assert height(text) > normal_text_height
        expect(toggle).to_be_focused()
        expect(left).to_be_hidden()
        assert text.evaluate("el => el.scrollTop") == 220
        page.screenshot(path=str(OUTPUT / "focused.png"))
        page.keyboard.press("Escape")
        settled()
        expect(left).to_be_visible()
        expect(toggle).to_be_focused()
        assert not page.locator("main > header").evaluate("el => el.inert")
        assert abs(height(shell) - normal_height) < 2
        assert abs(left.bounding_box()["width"] - list_width) < 1
        assert listing.evaluate("el => el.scrollTop") == 250
        assert abs(right.evaluate("el => el.scrollTop") - normal_panel_scroll) < 2
        assert text.evaluate("el => el.scrollTop") == 220
        expect(frame).to_have_attribute("data-instance", "retained")
        assert frame.get_attribute("src") == src
        toggle.click()
        toggle.click()
        settled()
        expect(left).to_be_visible()
        check(
            "focus fills the window; Escape and exit restore height, width, focus and reading positions without remounting PDF"
        )

        for width, screen_height in [(1440, 650), (1000, 700), (390, 844)]:
            page.set_viewport_size({"width": width, "height": screen_height})
            settled()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if width == 390:
                expect(handle).to_have_count(0)
                assert (
                    abs(
                        height(shell)
                        - max(
                            420,
                            screen_height
                            - shell.bounding_box()["y"]
                            - page.evaluate("scrollY")
                            - 20,
                        )
                    )
                    < 2
                )
            expect(toggle).to_be_visible()
            toggle.click()
            settled()
            assert abs(height(reader) - screen_height + 24) < 2
            toggle.click()
            settled()
            page.screenshot(path=str(OUTPUT / f"viewport-{width}.png"))
        check(
            "short desktop, wrapping tablet toolbar and mobile retain usable controls; mobile ignores saved extra height"
        )

        page.set_viewport_size({"width": 1440, "height": 900})
        page.get_by_role("button", name="篩選", exact=True).click()
        settled()
        assert height(listing) > 100
        expect(page.locator(".reader-filters")).to_be_visible()
        page.get_by_role("button", name="篩選", exact=True).click()
        state["pdf_error"] = True
        page.locator(".reader-row-title button").nth(1).click()
        original_tab = page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="研報原文", exact=True
        )
        original_tab.click()
        expect(page.locator(".original-notice")).to_contain_text(
            "Synthetic missing PDF"
        )
        expect(page.locator(".original-text-view")).to_be_visible()
        assert page.locator(".original-toolbar").bounding_box()["y"] + height(
            page.locator(".original-toolbar")
        ) < right.bounding_box()["y"] + height(right)
        check(
            "expanded filters leave scrollable results; PDF errors retain text and accessible toolbar"
        )

        assert page.evaluate("window.readerLayoutErrors") == []
        context.close()
        state["pdf_error"] = False
        no_storage = browser.new_context(viewport={"width": 1440, "height": 900})
        no_storage.add_init_script(
            "Storage.prototype.getItem = () => { throw new Error('disabled'); }; Storage.prototype.setItem = () => { throw new Error('disabled'); };"
        )
        no_storage.route("**/api/**", api)
        page = no_storage.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        open_reader()
        no_store_handle = page.get_by_role("separator", name="調整研報區高度")
        before = height(page.locator(".report-reader-shell"))
        no_store_handle.press("ArrowDown")
        settled()
        assert abs(height(page.locator(".report-reader-shell")) - before - 40) < 2
        check("storage-disabled browsers still resize normally")
        no_storage.close()
        browser.close()
    assert not errors, errors
    (OUTPUT / "result.json").write_text(
        json.dumps(
            {"checks": checks, "page_errors": errors}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    html.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
