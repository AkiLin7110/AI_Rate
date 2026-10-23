"""PDF-first reader regression using synthetic reports and valid multi-page PDFs.

Run ./run.sh python -u -m scripts.verification.check_original_report with Vite on
port 7110. Every API response is intercepted; no business data or login is used.
"""

import io
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error, expect, sync_playwright
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from backend.runtime import browser_launch_options
from scripts.verification.check_report_reader import fixtures

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/qa/original-report"
BASE_URL = os.environ.get("READER_TEST_BASE_URL", "http://127.0.0.1:7110")


def synthetic_pdf():
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(595, 842))
    canvas.setTitle("Synthetic Research | September CPI")
    for page in range(1, 4):
        canvas.setFillColor(HexColor("#0369a1"))
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(48, 795, "RESEARCH DESK  /  UI VERIFICATION")
        canvas.setFillColor(HexColor("#0f172a"))
        canvas.setFont("Helvetica-Bold", 25)
        canvas.drawString(
            48,
            743,
            ["September CPI", "Markets and policy", "Original evidence"][page - 1],
        )
        canvas.setFont("Helvetica", 12)
        canvas.setFillColor(HexColor("#64748b"))
        canvas.drawString(48, 712, "Synthetic multi-page report - 23 October 2026")
        canvas.setStrokeColor(HexColor("#cbd5e1"))
        canvas.line(48, 691, 547, 691)
        canvas.setFillColor(HexColor("#334155"))
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(48, 653, "Inflation data and the outlook")
        canvas.setFont("Helvetica", 12)
        for index, line in enumerate(
            [
                "The original PDF preserves the broker's typography, figures and page layout.",
                "This document contains synthetic data for interface verification only.",
                "Core CPI: 2.0% year on year. Headline CPI: 2.2% year on year.",
                "Figures and the comparison basis remain visible in their original positions.",
            ]
        ):
            canvas.drawString(48, 620 - index * 23, line)
        canvas.setFillColor(HexColor("#f1f5f9"))
        canvas.rect(48, 425, 499, 50, fill=1, stroke=0)
        canvas.setFillColor(HexColor("#0f172a"))
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(65, 444, "Measure")
        canvas.drawString(310, 444, "Actual")
        canvas.drawString(435, 444, "Consensus")
        canvas.setFont("Helvetica", 12)
        for index, (label, actual, consensus) in enumerate(
            [("Core CPI", "2.0%", "2.3%"), ("Headline CPI", "2.2%", "2.4%")]
        ):
            y = 399 - index * 38
            canvas.drawString(65, y, label)
            canvas.drawString(310, y, actual)
            canvas.drawString(435, y, consensus)
            canvas.line(48, y - 14, 547, y - 14)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(48, 285, "Source evidence")
        canvas.setFont("Helvetica", 12)
        canvas.drawString(48, 255, "The latest core inflation print unexpectedly fell.")
        canvas.setFillColor(HexColor("#64748b"))
        canvas.setFont("Helvetica", 9)
        canvas.drawString(48, 43, "Synthetic material. No investment recommendation.")
        canvas.drawRightString(547, 43, f"Page {page} of 3")
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    html = OUTPUT / "fixture.html"
    html.write_text(
        '<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div><script type="module" src="/tests/support/report_reader_fixture.tsx"></script></html>',
        encoding="utf-8",
    )
    reports = fixtures()
    body = (
        "[Page 1]\nOriginal paragraph.\n"
        + "Preserved source evidence.\n" * 30
        + "\n[Page 2]\nTenor  Actual  Change\n2Y     2.00    -1.2\n10Y    2.20    +3.4\n\n[Page 3]\nFinal original paragraph."
    )
    reports[0].update(body=body, pdf_available=True)
    reports[1].update(pdf_available=True, pdf_filename="weekly.pdf", pdf_size=2000)
    reports[2].update(
        pdf_available=False, pdf_size=90000, pdf_filename="stale.pdf", body=""
    )
    state = {"modes": {}, "pending": [], "requests": []}
    checks, errors = [], []
    pdf = synthetic_pdf()

    def check(message):
        checks.append(message)
        print(message, flush=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_launch_options(), headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000}, reduced_motion="reduce"
        )
        context.add_init_script("""(() => {
          window.readerPdfUrls = {created: [], revoked: []};
          const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
          URL.createObjectURL = blob => { const url = create(blob); window.readerPdfUrls.created.push(url); return url; };
          URL.revokeObjectURL = url => { window.readerPdfUrls.revoked.push(url); return revoke(url); };
          Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {window.readerCopiedText = text;}}});
        })();""")

        def api(route):
            path = urlparse(route.request.url).path
            assert (
                route.request.method == "GET"
            ), "This test must not write business data"
            if path == "/api/reports":
                route.fulfill(json={"items": reports})
            elif path in ("/api/crawler/status", "/api/trading-themes"):
                route.fulfill(json={"items": []})
            elif path.endswith("/pdf"):
                report_id = path.split("/")[-2]
                mode = state["modes"].get(report_id, "valid")
                state["requests"].append(report_id)
                if mode == "hold":
                    state["pending"].append(route)
                elif mode == "404":
                    route.fulfill(status=404, json={"error": "原版 PDF 暫時無法取得"})
                elif mode == "html":
                    route.fulfill(
                        body="<html>Login required</html>", content_type="text/html"
                    )
                elif mode == "corrupt":
                    route.fulfill(
                        body=b"%PDF-1.7\ntruncated", content_type="application/pdf"
                    )
                else:
                    route.fulfill(
                        body=pdf,
                        content_type="application/pdf",
                        headers={
                            "Content-Disposition": 'inline; filename="synthetic-research.pdf"'
                        },
                    )
            else:
                route.fulfill(status=503, json={"error": "Isolated fixture"})

        context.route("**/api/**", api)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE_URL + "/docs/qa/original-report/fixture.html")
        page.get_by_role("button", name=re.compile("^研報資料庫")).click()
        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="研報原文", exact=True
        ).click()
        original = page.get_by_label("原文閱讀器", exact=True)
        frame = page.locator("iframe.original-pdf-frame")
        expect(frame).to_be_visible()
        expect(
            original.get_by_role("button", name="PDF", exact=True)
        ).to_have_attribute("aria-pressed", "true")
        assert frame.bounding_box()["height"] >= 360
        assert "download=" not in original.get_by_role(
            "link", name="另開 PDF（另開新分頁）"
        ).get_attribute("href")
        check("valid multi-page PDF loads inline by default at fit width")
        # Native PDF rendering happens asynchronously in the browser's PDF process.
        page.wait_for_timeout(1200)
        native = next(
            (f for f in page.frames if f.url.startswith("chrome-extension://")), None
        )
        assert native is not None, "The bundled Chromium PDF viewer must be available"
        expect(native.locator("#pageSelector")).to_have_value("1")
        page.screenshot(path=str(OUTPUT / "pdf-desktop.png"))
        page.set_viewport_size({"width": 834, "height": 1112})
        expect(original).to_be_visible()
        expect(page.get_by_role("button", name="返回清單")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 1000})
        check(
            "an actively read default report remains visible when the window becomes narrow"
        )
        frame.evaluate("el => el.dataset.originalInstance = 'preserved'")
        src = frame.get_attribute("src")
        original.get_by_role("button", name="文字", exact=True).click()
        text = page.get_by_role("region", name="研報原始文字")
        expect(text).to_be_visible()
        expect(page.locator(".original-page-label")).to_have_text(
            ["第 1 頁", "第 2 頁", "第 3 頁"]
        )
        expect(page.locator(".original-numeric-block")).to_contain_text(
            "2Y     2.00    -1.2"
        )
        text.evaluate("el => el.scrollTop = 300")
        original.get_by_role("button", name="PDF", exact=True).click()
        expect(frame).to_have_attribute("data-original-instance", "preserved")
        assert frame.get_attribute("src") == src
        original.get_by_role("button", name="文字", exact=True).click()
        assert text.evaluate("el => el.scrollTop") == 300
        original.get_by_role("button", name="複製內文", exact=True).click()
        assert page.evaluate("window.readerCopiedText") == body
        page.screenshot(path=str(OUTPUT / "text-desktop.png"))
        check(
            "PDF/text switches retain the same viewer and text position; original copy is exact"
        )

        original.get_by_role("button", name="PDF", exact=True).click()
        width_before = page.locator(".reader-list-panel").bounding_box()["width"]
        list_scroll = page.locator(".reader-list-scroll")
        list_scroll.evaluate("el => el.scrollTop = 250")
        original.get_by_role("button", name="專注閱讀", exact=True).click()
        expect(page.locator(".reader-list-panel")).to_be_hidden()
        assert frame.bounding_box()["width"] > width_before + 300
        expect(frame).to_have_attribute("data-original-instance", "preserved")
        page.screenshot(path=str(OUTPUT / "pdf-focused.png"))
        original.get_by_role("button", name="退出專注", exact=True).click()
        assert (
            page.locator(".reader-list-panel").bounding_box()["width"] == width_before
        )
        assert list_scroll.evaluate("el => el.scrollTop") == 250
        check(
            "focus mode expands the PDF and restores the exact list width and position"
        )

        native.locator("#pageSelector").fill("2")
        native.locator("#pageSelector").press("Enter")
        zoom = native.locator("input[aria-label]:not(#pageSelector)")
        zoom.fill("125%")
        zoom.press("Enter")
        expect(zoom).to_have_value("125%")
        original.get_by_role("button", name="文字", exact=True).click()
        original.get_by_role("button", name="PDF", exact=True).click()
        expect(native.locator("#pageSelector")).to_have_value("2")
        expect(zoom).to_have_value("125%")
        check(
            "native PDF page and zoom controls work and retain their state across text switches"
        )
        original.get_by_role("button", name="專注閱讀", exact=True).click()
        expect(native.locator("#pageSelector")).to_have_value("2")
        expect(zoom).to_have_value("125%")
        page.keyboard.press("Escape")
        expect(page.locator(".reader-list-panel")).to_be_visible()
        expect(native.locator("#pageSelector")).to_have_value("2")
        expect(zoom).to_have_value("125%")
        check("native PDF page and zoom also survive focus mode and Escape")

        def open_report(title):
            page.locator(".reader-row-title").get_by_role(
                "button", name=title, exact=True
            ).click()

        first_title = re.compile("^September CPI")
        weekly = reports[1]["title"]
        state["modes"]["weekly"] = "404"
        open_report(weekly)
        expect(original.get_by_role("alert")).to_contain_text("暫時無法取得")
        expect(page.locator(".original-text-view")).to_be_visible()
        assert src.split("#")[0] in page.evaluate("window.readerPdfUrls.revoked")
        state["modes"]["weekly"] = "corrupt"
        original.get_by_role("button", name="重試 PDF").click()
        expect(original.get_by_role("alert")).to_contain_text("不完整或格式損壞")
        state["modes"]["weekly"] = "html"
        original.get_by_role("button", name="重試 PDF").click()
        expect(original.get_by_role("alert")).to_contain_text("未回傳 PDF")
        state["modes"]["weekly"] = "valid"
        original.get_by_role("button", name="重試 PDF").click()
        expect(frame).to_be_visible()
        expect(original.get_by_role("alert")).to_have_count(0)
        assert frame.get_attribute("src") != src
        assert "#page=1" in frame.get_attribute("src")
        check("404, truncated PDF and HTML errors fall back to text; retry recovers")

        open_report("Treasury auction details")
        expect(page.locator(".original-empty")).to_be_visible()
        assert "child" not in state["requests"]
        expect(page.get_by_role("button", name="PDF 尚未取得")).to_be_disabled()
        page.screenshot(path=str(OUTPUT / "missing-pdf.png"))
        check(
            "verified missing PDF overrides stale attachment fields and handles empty text"
        )

        original.get_by_role("button", name="重試 PDF").click()
        expect(frame).to_be_visible()
        check(
            "explicit retry loads a newly acquired PDF even when old metadata says unavailable"
        )

        state["modes"]["barclays-cpi"] = "hold"
        open_report(first_title)
        expect(page.locator(".original-loading")).to_be_visible()
        open_report(weekly)
        expect(frame).to_be_visible()
        for route in state["pending"]:
            try:
                route.fulfill(body=pdf, content_type="application/pdf")
            except Error:
                pass  # The browser correctly cancelled the old report request.
        expect(frame).to_have_attribute("title", "原版 PDF：" + weekly)
        state["modes"]["barclays-cpi"] = "valid"
        open_report(first_title)
        expect(frame).to_be_visible()
        check(
            "fast report changes cancel stale requests and never attach a previous PDF"
        )

        for width, height in [(1920, 1080), (834, 1112), (390, 844)]:
            page.set_viewport_size({"width": width, "height": height})
            expect(
                original.get_by_role("link", name="另開 PDF（另開新分頁）")
            ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with page.expect_popup() as popup:
                original.get_by_role("link", name="另開 PDF（另開新分頁）").click()
            popup.value.close()
            page.screenshot(path=str(OUTPUT / f"pdf-{width}.png"))
        check("desktop, tablet and mobile layouts keep an external PDF reading option")

        unsupported = browser.new_context(viewport={"width": 1440, "height": 1000})
        unsupported.add_init_script(
            "Object.defineProperty(Navigator.prototype, 'pdfViewerEnabled', {get: () => false});"
        )
        unsupported.route("**/api/**", api)
        fallback = unsupported.new_page()
        fallback.on("pageerror", lambda error: errors.append(str(error)))
        fallback.goto(BASE_URL + "/docs/qa/original-report/fixture.html")
        fallback.get_by_role("button", name=re.compile("^研報資料庫")).click()
        fallback.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="研報原文", exact=True
        ).click()
        expect(fallback.locator(".original-notice")).to_contain_text("不支援內嵌 PDF")
        expect(fallback.locator(".original-text-view")).to_be_visible()
        expect(fallback.locator("iframe.original-pdf-frame")).to_have_count(0)
        check(
            "browsers without an embedded viewer use the original text with a clear notice"
        )
        unsupported.close()

        page.get_by_role("navigation", name="研報內容").get_by_role(
            "button", name="摘要", exact=True
        ).click()
        page.wait_for_function(
            "window.readerPdfUrls.created.every(url => window.readerPdfUrls.revoked.includes(url))"
        )
        check("every document object URL is released when its reader unmounts")
        page.close()
        assert not errors, errors
        result = {"checks": checks, "page_errors": errors, "synthetic_only": True}
        (OUTPUT / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        context.close()
        browser.close()
    html.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
