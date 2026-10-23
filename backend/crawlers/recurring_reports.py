"""Authenticated recurring research discovery, using observed broker portal links.

Each article has its own identity and publication date. Search snippets and local
filenames never establish a publication date. No HTML is converted to a PDF.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from backend.crawlers.portal_worker import (
    date_from_text,
    date_in_scope,
    downloaded_report_index,
    is_relevant_report,
    keyword_matches,
    normalize_date,
    pdf_publication_date,
    persistent,
    prepare_item,
    report_cadence,
    was_report_downloaded,
)


class NonResearchDocument(ValueError):
    """Audio/video companions are not full research reports."""


SELECTORS = {
    "ms": 'a.search-report-title[href*="/article/webapp/"]',
    "nomura": '.card a[href*="/japi/publication/"]',
    "hsbc": 'tr a[href*="/R/"]',
}


def article_identity(url):
    parsed = urlsplit(url)
    # MS tracking parameters and Nomura appname do not identify a new issue.
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def collect_cards(page, broker):
    return page.locator(SELECTORS[broker]).evaluate_all("""es => es.map(e => {
      const card = e.closest('tr, .card, .search-result-card') || e.parentElement;
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
      const parts = [];
      while (walker.nextNode()) parts.push(walker.currentNode.textContent);
      return {title:(e.textContent || '').trim(), href:e.href, context:parts.join(' ')};
    })""")


def queries(broker):
    if broker == "ms":
        return [
            (
                series,
                "https://ny.matrix.ms.com/eqr/research/portal/search?q="
                + quote(
                    json.dumps(
                        {
                            "searchedTexts": [series],
                            "searchedEntities": [],
                            "sortBy": "r",
                            "pn": 1,
                            "ps": 10,
                        }
                    )
                ),
            )
            for series in (
                "Global Macro Commentary",
                "European Economics Weekly",
                "The Weekly Worldview",
                "Sunday Start",
            )
        ]
    if broker == "nomura":
        return [
            (
                "US Daily Commentary",
                "https://www.nomuranow.com/research/m/Home?reportTitles.en=US%20Daily%20Commentary",
            ),
            ("weekly", "https://www.nomuranow.com/research/m/Home?q=weekly"),
        ]
    return [
        (
            q,
            "https://www.research.hsbc.com/ibcom/in/reach/servlet/Reach?searchbox="
            + quote(q),
        )
        for q in ("daily", "weekly", "week ahead")
    ]


def verified_date(content, article_date="", listing_date=""):
    """Cover date wins over portal upload date (which can differ by timezone)."""
    pdf_date = pdf_publication_date(content)
    published = pdf_date or normalize_date(article_date) or normalize_date(listing_date)
    if not published:
        raise ValueError("找不到可驗證的出版日期")
    return published


def is_media_companion(content):
    # MS can give a podcast companion the same web headline as the full report.
    # Its PDF cover, rather than the web title, identifies the publication type.
    from io import BytesIO

    from pypdf import PdfReader

    cover = PdfReader(BytesIO(content)).pages[0].extract_text() or ""
    return bool(
        re.search(
            r"(?im)^\s*(?:(?:podcast|video)\s*[|:]|play video with\b)", cover[:1000]
        )
    )


def direct_pdf(context, url):
    if not url.startswith("https://"):
        raise ValueError("PDF 連結必須使用 HTTPS")
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    for _ in range(2):
        try:
            response = context.request.get(url, timeout=45000)
            content = response.body()
            return content if response.ok and content.startswith(b"%PDF-") else None
        except PlaywrightTimeoutError:
            continue
    return None


def fetch_article(context, page, broker, row):
    # HSBC short report links resolve directly to the original PDF.
    if broker in ("hsbc", "nomura"):
        content = direct_pdf(context, row["href"])
        if content:
            return content, "", row["title"]
    page.goto(row["href"], wait_until="domcontentloaded", timeout=45000)
    selector = {
        "ms": 'a[href*="/rendition/pdf/"]',
        "nomura": "#pdf-download-btn",
        "hsbc": 'a[href*=".pdf"], a[href*="download" i]',
    }[broker]
    try:
        page.locator(selector).first.wait_for(state="attached", timeout=12000)
    except Exception:
        pass
    header = page.locator("body").inner_text()[:1400]
    if re.search(r"access (?:restricted|denied)|sign in to|log in to", header, re.I):
        raise ValueError("文章需要登入或未取得授權")
    if re.search(r"(?im)^\s*(?:podcast|video)\s*[|:]", header):
        raise NonResearchDocument("音訊或影片附頁")
    title = row["title"]
    if broker == "ms":
        series = row["series"]
        if series.lower() not in header.lower():
            raise ValueError("搜尋命中內容不是指定報告系列")
        title = (
            title if title.lower().startswith(series.lower()) else series + ": " + title
        )
    links = page.locator(selector).evaluate_all("es=>es.map(e=>e.href).filter(Boolean)")
    for href in dict.fromkeys(links):
        content = direct_pdf(context, href)
        if content:
            return content, date_from_text(header), title
    raise ValueError("官方文章未提供可取得的原始 PDF")


def run_recurring(broker, root, args):
    from playwright.sync_api import sync_playwright

    items, errors, seen, skipped = [], [], set(), 0
    downloaded = downloaded_report_index(broker, root)
    with sync_playwright() as pw, persistent(pw, root, False) as ctx:
        page = ctx.new_page()
        detail = ctx.new_page()
        for series, url in queries(broker):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                try:
                    page.locator(SELECTORS[broker]).first.wait_for(
                        state="attached", timeout=20000
                    )
                except Exception:
                    body = page.locator("body").inner_text()
                    if re.search(r"sign in|log in|login|登入", body[:2000], re.I):
                        return "needs_login", "登入失效；請完成券商登入。", items
                page.wait_for_timeout(1200)
                rows = collect_cards(page, broker)
                if not rows:
                    errors.append(series + "：未取得研究列表")
                for row in rows:
                    row["series"] = series
                    title = row["title"]
                    if broker == "ms":
                        title = (
                            title
                            if title.lower().startswith(series.lower())
                            else series + ": " + title
                        )
                    if not is_relevant_report(broker, title, args.keyword):
                        continue
                    key = article_identity(row["href"])
                    if key in seen:
                        continue
                    seen.add(key)
                    listing_date = date_from_text(row["context"])
                    # Unknown/relative dates are checked against the PDF, never guessed.
                    if listing_date:
                        if args.target_date:
                            # Upload date can cross midnight relative to the PDF cover.
                            if (
                                abs(
                                    (
                                        date.fromisoformat(listing_date)
                                        - date.fromisoformat(args.target_date)
                                    ).days
                                )
                                > 1
                            ):
                                continue
                        elif not date_in_scope(listing_date, lookback_days=15):
                            continue
                    if was_report_downloaded(
                        downloaded, broker, row["href"], title, listing_date
                    ):
                        skipped += 1
                        continue
                    try:
                        content, article_date, title = fetch_article(
                            ctx, detail, broker, row
                        )
                        if is_media_companion(content):
                            continue
                        published = verified_date(content, article_date, listing_date)
                        if not date_in_scope(published, args.target_date):
                            continue
                        if not keyword_matches(title, args.keyword):
                            continue
                        digest = hashlib.sha256(content).hexdigest()
                        dest = root / "downloads" / (digest + ".pdf")
                        if not dest.exists():
                            dest.write_bytes(content)
                        items.append(
                            prepare_item(
                                broker,
                                dict(
                                    path=str(dest),
                                    title=title,
                                    source_url=row["href"],
                                    published_date=published,
                                    cadence=report_cadence(broker, title),
                                ),
                            )
                        )
                        # Checkpoint validated downloads so a later query timeout loses no work.
                        Path(args.result).with_suffix(".checkpoint.json").write_text(
                            json.dumps({"items": items}, ensure_ascii=False)
                        )
                        print(f"{broker}: {published} {title}", flush=True)
                    except NonResearchDocument:
                        continue
                    except Exception as exc:
                        errors.append(
                            f"{title}: {type(exc).__name__}: {str(exc).splitlines()[0][:160]}"
                        )
            except Exception as exc:
                errors.append(f"{series}: {type(exc).__name__}")
    items = list({i["path"]: i for i in items}.values())
    (root / "logs/recurring-errors.json").write_text(
        json.dumps(errors, ensure_ascii=False, indent=2)
    )
    daily = sum(i["cadence"] == "daily" for i in items)
    weekly = sum(i["cadence"] == "weekly" for i in items)
    status = (
        "partial"
        if items and (errors or not daily or not weekly)
        else "success" if items else "error" if errors else "no_results"
    )
    message = f"日報 {daily} 篇；週報 {weekly} 篇；略過已下載 {skipped} 篇；未完成 {len(errors)} 筆。"
    if errors:
        message += " " + "；".join(errors[:3])
    return status, message, items


def run_jpm_recurring(module, root, args):
    """Discover past issues inside JPM's article iframe, including weekly series."""
    import time
    from datetime import datetime

    m = module
    queue = [(r["entry_url"], r["title_keyword"], 0) for r in m.REPORT_TARGETS]
    seen, items, errors, skipped = set(), [], [], 0
    downloaded = downloaded_report_index("jpm", root)
    history = m.load_history()
    driver = m.build_driver()
    try:
        while queue and len(seen) < 24:
            url, series, depth = queue.pop(0)
            doc_match = re.search(r"GPS-\d+-\d+", url)
            if not doc_match or doc_match.group() in seen:
                continue
            seen.add(doc_match.group())
            try:
                m.open_article(driver, url, series)
                info = m.current_article_info(driver)
                # Follow one current issue for each known series. Past Issues is
                # updated by JPM even when the entry article itself is historical.
                target = (
                    datetime.fromisoformat(args.target_date)
                    if args.target_date
                    else datetime.now()
                )
                found = m.find_target_from_past_issues(driver, target, series)
                latest = found if found.get("found") else found.get("latest")
                if latest and latest.get("href"):
                    queue.append((latest["href"], series, depth + 1))
                if depth == 0:
                    anchors = driver.execute_script(
                        """return Array.from(document.querySelectorAll('a[href]')).map(e=>({title:(e.textContent||'').trim(),href:e.href}));"""
                    )
                    for row in anchors:
                        if report_cadence(
                            "jpm", row["title"]
                        ) == "weekly" and is_relevant_report("jpm", row["title"]):
                            if re.search(r"GPS-\d+-\d+", row["href"]):
                                queue.append((row["href"], row["title"], 1))
                published = (
                    info["publish_date"].date().isoformat()
                    if info.get("publish_date")
                    else ""
                )
                title = info.get("title") or series
                if (
                    not published
                    or not date_in_scope(published, args.target_date)
                    or not keyword_matches(title, args.keyword)
                ):
                    continue
                if was_report_downloaded(downloaded, "jpm", url, title, published):
                    skipped += 1
                    continue
                doc_id = info.get("doc_id") or doc_match.group()
                entry = next(
                    (
                        r
                        for r in history
                        if r.get("doc_id") == doc_id
                        and Path(r.get("saved_path", "")).is_file()
                    ),
                    None,
                )
                path = (
                    Path(entry["saved_path"])
                    if entry
                    else m.try_direct_pdf_download(
                        driver, doc_id, published, time.time()
                    )
                )
                if path is None:
                    raise ValueError("官方 PDF 下載失敗")
                content = path.read_bytes()
                actual_date = verified_date(content, published)
                if not date_in_scope(actual_date, args.target_date):
                    continue
                dest = (
                    root / "downloads" / (hashlib.sha256(content).hexdigest() + ".pdf")
                )
                if not dest.exists():
                    dest.write_bytes(content)
                items.append(
                    prepare_item(
                        "jpm",
                        dict(
                            path=str(dest),
                            title=title,
                            published_date=actual_date,
                            source_url=url,
                        ),
                    )
                )
                if not entry:
                    history.append(
                        dict(
                            doc_id=doc_id,
                            publish_date=actual_date,
                            saved_path=str(dest),
                            report_key=title,
                            status="downloaded",
                        )
                    )
                    m.save_history(history)
                print(f"jpm: {actual_date} {title}", flush=True)
            except Exception as exc:
                errors.append(f"{series}: {type(exc).__name__}")
    finally:
        driver.quit()
    items = list({i["path"]: i for i in items}.values())
    (root / "logs/recurring-errors.json").write_text(
        json.dumps(errors, ensure_ascii=False, indent=2)
    )
    return (
        (
            "partial"
            if items and errors
            else "success" if items else "error" if errors else "no_results"
        ),
        f"取得 {len(items)} 篇；略過已下載 {skipped} 篇；失敗 {len(errors)} 筆。"
        + "；".join(errors[:3]),
        items,
    )
