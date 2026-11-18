"""Citi's requested feeds, using observed portal metadata and native scrolls."""

from __future__ import annotations

import re
import subprocess
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from lxml import html

from backend.crawlers.bofa_edge import edge_launch_options
from backend.crawlers.citi_sources import (
    FX_URL,
    RATES_URL,
    article_identity,
    public_url,
)
from backend.crawlers.home_reports import (
    bounded_json,
    check_response,
    process_rows,
    request_pdf,
    row_date,
)
from backend.crawlers.sync_state import CrawlFailure, issue

DOWNLOAD_HOSTS = frozenset(
    {
        "www.citivelocity.com",
        "citivelocity.com",
        "content.citivelocity.com",
        "ir.citi.com",
    }
)
RATES_SCRIPT = r"""() => {
 const result={};
 for(const [section,label] of [['global_desk_strategy','Global Desk Strategy'],['rates_weekly','Rates Weekly']]){
  const heading=[...document.querySelectorAll('span.title')].find(e=>e.textContent.trim()===label);
  const root=heading?.closest('.cpb-portlet-flag.citi-portlet');
  if(!root)continue;
  root.setAttribute('data-citi-section',section);
  const portlets=[root,...root.querySelectorAll('[id]')].map(e=>e.id.replace(/-mount-point$/,'')).filter(id=>/^CV_RC_Publication_base_\d+$/.test(id));
  const rows=[...root.querySelectorAll('a[href*="/cv2/smartlink/"]')].map(a=>({title:a.textContent.trim(),href:a.href}));
  result[section]={portlets:[...new Set(portlets)],rows};
 }
 return result;
}"""
FX_SCRIPT = r"""() => {
 const root=document.querySelector('#fxcp-wire-techs');
 if(!root||!root.querySelector('.box-title')?.textContent.includes('Recent Quant and Flows Publications'))return null;
 return {rows:[...root.querySelectorAll('li')].map(li=>({title:li.querySelector('span.news')?.textContent.trim()||'',context:(li.querySelector('.day-time')?.getAttribute('data-original-title')||'')+' '+(li.querySelector('.txt-time')?.textContent||'')})).filter(r=>r.title)};
}"""


def _pdf_links(value):
    result = []
    if isinstance(value, str):
        parsed = urlsplit(value)
        if (
            parsed.scheme == "https"
            and parsed.hostname in DOWNLOAD_HOSTS
            and parsed.path.lower().endswith(".pdf")
        ):
            result.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            result.extend(_pdf_links(v))
    elif isinstance(value, list):
        for v in value:
            result.extend(_pdf_links(v))
    return list(dict.fromkeys(result))


def _meta(record, fx=False):
    stamp = record.get("timestamp") if fx else record.get("timeInMilliseconds")
    if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or stamp <= 0:
        return None
    title = record.get("title") if fx else record.get("headline")
    if not isinstance(title, str) or not title.strip():
        return None
    url = record.get("link") if fx else ""
    return dict(
        title=title.strip(),
        published_at=datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat(),
        id=str(record.get("id", "")),
        type=record.get("type", ""),
        doc_url=record.get("docUrl", ""),
        file_type=record.get("fileType", ""),
        link=public_url(url) if fx else "",
        article_url=url if fx else "",
        attachments=_pdf_links(record.get("attachs" if fx else "attachments", [])),
    )


class FeedCapture:
    """Keep only report metadata; never save trackingToken or user configuration."""

    def __init__(self):
        self.rates = {}
        self.rates_errors = {}
        self.wire = {}
        self.wire_batches = []
        self.error = None

    def response(self, response):
        parsed = urlsplit(response.url)
        if parsed.hostname not in {"www.citivelocity.com", "citivelocity.com"}:
            return
        rate = parsed.path.startswith("/marketbuzz-publication-service/publication/")
        wire = parsed.path == "/cvfxwire/rss/GetWireFeed"
        if not rate and not wire:
            return
        portlet = None
        try:
            if rate:
                request = response.request.post_data_json or {}
                config = request.get("config", {})
                config = config.get("config", config)
                portlet = config.get("portletId")
            check_response(response)
            data = response.json()
            if rate:
                portlet = data.get("portletId") or portlet
                docs = data.get("docs")
                if not portlet or not isinstance(docs, list):
                    raise CrawlFailure("response_changed")
                if data.get("isEntitled") is False:
                    raise CrawlFailure("access_denied")
                old = self.rates.setdefault(
                    portlet, dict(docs={}, more=None, ordered=False, generation=0)
                )
                old["ordered"] = (
                    old["ordered"] or config.get("params", {}).get("sortBy") == "Date"
                )
                for doc in docs:
                    meta = _meta(doc)
                    if meta:
                        old["docs"][meta["id"]] = meta
                old["more"] = data.get("hasMoreResults")
                old["generation"] += 1
            else:
                records = data.get("data", {}).get("articles")
                if not isinstance(records, list):
                    raise CrawlFailure("response_changed")
                try:
                    params = response.request.post_data_json or parse_qs(parsed.query)
                except Exception:
                    params = parse_qs(parsed.query)
                scalar = lambda key: (
                    params.get(key, [None])[0]
                    if isinstance(params.get(key), list)
                    else params.get(key)
                )
                try:
                    limit = int(scalar("endLimit"))
                except (TypeError, ValueError):
                    limit = None
                batch = dict(
                    count=len(records),
                    limit=limit,
                    target=scalar("category") == "CitiFX Quant|Flows & Positioning",
                    end=bool(limit and len(records) < limit),
                )
                self.wire_batches.append(batch)
                for doc in records:
                    meta = _meta(doc, True)
                    if meta:
                        identity = article_identity(meta["link"])
                        if identity:
                            self.wire[identity] = meta
        except Exception as exc:
            error = (
                exc
                if isinstance(exc, CrawlFailure)
                else CrawlFailure("response_changed")
            )
            if rate:
                if portlet:
                    self.rates_errors[portlet] = error
            else:
                self.error = error


def _auth_check(page):
    if re.search(r"/(?:login|signin|logon)(?:[/?#]|$)", page.url, re.I):
        raise CrawlFailure("auth_required")
    for frame in page.frames:
        try:
            if frame.locator("input[type=password]:visible").count():
                raise CrawlFailure("auth_required")
        except CrawlFailure:
            raise
        except Exception:
            continue


def _wait(page, capture, getter, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if capture.error:
            raise capture.error
        _auth_check(page)
        result = getter()
        if result:
            return result
        page.wait_for_timeout(300)
    raise CrawlFailure("page_changed")


def _rates_snapshot(page, capture, section):
    for frame in page.frames:
        if (
            "/CompositePageService/page/MarketBuzz/Rates_Overview_New_Beta"
            not in frame.url
        ):
            continue
        value = bounded_json(frame, RATES_SCRIPT).get(section)
        if not value:
            continue
        for portlet in value["portlets"]:
            if portlet in capture.rates_errors:
                raise capture.rates_errors[portlet]
        if not value["rows"]:
            continue
        packets = [capture.rates[p] for p in value["portlets"] if p in capture.rates]
        if not packets:
            continue
        metadata = {
            key: meta for packet in packets for key, meta in packet["docs"].items()
        }
        rows = []
        for row in value["rows"]:
            identity = article_identity(row["href"])
            meta = metadata.get(identity.partition(":")[2])
            if not meta:
                return None
            if (
                re.sub(r"\s+", " ", row["title"]).strip()
                != re.sub(r"\s+", " ", meta["title"]).strip()
            ):
                raise CrawlFailure("response_changed")
            rows.append(
                dict(
                    row,
                    href=public_url(row["href"]),
                    source_section=section,
                    listed_at=meta["published_at"],
                    context=meta["published_at"],
                    metadata=meta,
                )
            )
        return frame, value, packets, rows
    return None


def _text(content):
    document = html.fromstring(content)
    if document.xpath('//input[translate(@type,"PASSWORD","password")="password"]'):
        raise CrawlFailure("auth_required")
    if re.search(
        r"(?:access (?:denied|restricted)|(?:log|sign) in to (?:view|access))",
        document.text_content()[:2000],
        re.I,
    ):
        raise CrawlFailure("auth_required")
    for el in document.xpath("//script|//style|//form|//noscript"):
        el.drop_tree()
    for el in document.iter():
        if el.tag in {"p", "div", "tr", "h1", "h2", "h3", "h4", "br", "li"}:
            el.tail = (el.tail or "") + "\n"
        elif el.tag in {"td", "th"}:
            el.tail = (el.tail or "") + "\t"
    return document.text_content().strip(), document


RESEARCH_READY_SCRIPT = """() => document.readyState !== 'loading' &&
 (document.querySelector('.body_sec')?.textContent.trim().length || 0) > 80 &&
 (document.querySelector('#disclosures .body')?.textContent.trim().length || 0) > 200"""


def rendered_research(context, row):
    """Use the authenticated official rendition when its advertised PDF is gone."""
    page = context.new_page()
    try:
        page.goto(row["href"], wait_until="commit", timeout=30000)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            _auth_check(page)
            for frame in page.frames:
                if "/rendition/eppublic/documentService/" not in frame.url:
                    continue
                if frame.locator(".CIRHeadline").count() and frame.evaluate(
                    RESEARCH_READY_SCRIPT
                ):
                    normalize = lambda v: re.sub(r"[^a-z0-9]", "", v.lower())
                    heading = (
                        frame.locator(".CIRTitle").first.inner_text()
                        + " "
                        + frame.locator(".CIRHeadline").first.inner_text()
                    )
                    if normalize(heading) != normalize(row["title"]):
                        raise CrawlFailure("pdf_invalid")
                    # Author cards and related-report panels hydrate separately
                    # and are not part of this publication's original.
                    text, _ = _text(frame.locator("#innerContentPane").inner_html())
                    return dict(
                        schema="citi-web-v1",
                        title=row["title"],
                        source_url=row["href"],
                        source_section=row["source_section"],
                        published_at=row["metadata"]["published_at"],
                        text=text,
                    )
            page.wait_for_timeout(300)
        raise CrawlFailure("page_changed")
    finally:
        page.close()


def fetch_original(context, row):
    meta = row["metadata"]
    # Attachments can be chart packs rather than this article's original.
    # Prefer the primary docUrl, or a "full report" link inside the article.
    urls = _pdf_links(meta.get("doc_url"))
    for url in urls:
        try:
            content = request_pdf(context, url)
        except CrawlFailure as exc:
            if exc.http_status not in (404, 410) or meta["type"] != "research":
                raise
            continue
        if content:
            return content
    if meta.get("type") == "research":
        return rendered_research(context, row)
    url = meta["doc_url"] or meta["article_url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS:
        raise CrawlFailure("response_changed")
    if (
        meta["doc_url"]
        and parsed.path != "/cv-content-web/common/id/" + meta["id"] + ".html"
    ):
        raise CrawlFailure("response_changed")
    response = context.request.get(url, timeout=45000)
    check_response(response)
    content = response.body()
    if content.startswith(b"%PDF-"):
        return content
    text, document = _text(content)
    for _ in range(3):
        frames = document.xpath("//iframe/@src")
        if not frames:
            break
        if len(frames) != 1:
            raise CrawlFailure("response_changed")
        inner = urlsplit(frames[0])
        if (
            inner.scheme != "https"
            or inner.hostname not in {"www.citivelocity.com", "citivelocity.com"}
            or not re.fullmatch(
                r"/cv-content-web/storage/id/[A-Za-z0-9_-]+\.html", inner.path
            )
        ):
            raise CrawlFailure("response_changed")
        response = context.request.get(frames[0], timeout=45000)
        check_response(response)
        content = response.body()
        inner_text, document = _text(content)
        text += "\n" + inner_text
    if document.xpath('//input[@type="password"]') or re.search(
        r"^\s*(?:log in|sign in|login)\b", text, re.I
    ):
        raise CrawlFailure("auth_required")
    full_links = document.xpath(
        '//a[contains(translate(string(.),"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"full report")]/@href'
    )
    for link in full_links:
        if _pdf_links(link):
            pdf = request_pdf(context, link)
            if pdf:
                return pdf
            raise CrawlFailure("pdf_missing")
    return dict(
        schema="citi-web-v1",
        title=row["title"],
        source_url=row["href"],
        source_section=row["source_section"],
        published_at=meta["published_at"],
        text=text,
    )


def scan_rates(run, context, page, capture, section):
    previous = None
    for _ in range(1000):
        frame, value, packets, rows = _wait(
            page, capture, lambda: _rates_snapshot(page, capture, section)
        )
        run.window["scope_resolved"] = True
        signature = tuple(r["href"] for r in rows)
        if signature == previous and not all(p["more"] is False for p in packets):
            raise CrawlFailure("coverage_incomplete")
        process_rows(run, {"rows": rows}, lambda row: fetch_original(context, row))
        stamps = [r["listed_at"] for r in rows]
        ordered = all(a >= b for a, b in zip(stamps, stamps[1:])) and all(
            p["ordered"] for p in packets
        )
        ended = all(p["more"] is False for p in packets)
        boundary = run.args.target_date or run.window["start_date"]
        old = all(row_date(r) < boundary for r in rows[-min(10, len(rows)) :])
        if ended or (ordered and old):
            run.window.setdefault("source_coverage", {})[section] = {
                "complete": True,
                "ordered": ordered,
                "rows": len(rows),
            }
            run.checkpoint()
            return
        previous = signature
        generation = sum(p["generation"] for p in packets)
        run.stage = "pagination"
        run.checkpoint()
        scroll = frame.locator(
            f'[data-citi-section="{section}"] .lpl-common-publications.card-view-wrapper'
        ).first
        scroll.evaluate("(e)=>e.scrollTop=e.scrollHeight")

        def changed():
            current = _rates_snapshot(page, capture, section)
            return (
                current
                if current
                and (
                    sum(p["generation"] for p in current[2]) > generation
                    and (
                        tuple(r["href"] for r in current[3]) != signature
                        or all(p["more"] is False for p in current[2])
                    )
                )
                else None
            )

        _wait(page, capture, changed, 45)
    raise CrawlFailure("coverage_incomplete")


def _wire_snapshot(page, capture):
    value = bounded_json(page, FX_SCRIPT)
    if not value or not value["rows"]:
        return None
    rows = []
    for row in value["rows"]:
        matches = [m for m in capture.wire.values() if m["title"] == row["title"]]
        if len(matches) != 1:
            # Duplicate headlines are disambiguated by the site's absolute date tooltip.
            from backend.crawlers.citi_originals import publication_time

            try:
                stamp = publication_time(row["context"])
                matches = [
                    m
                    for m in matches
                    if abs(
                        (
                            datetime.fromisoformat(m["published_at"]) - stamp
                        ).total_seconds()
                    )
                    < 65
                ]
            except ValueError:
                return None
        if len(matches) != 1:
            return None
        meta = matches[0]
        row.update(
            href=meta["link"],
            listed_at=meta["published_at"],
            context=meta["published_at"],
            source_section="fx_wire_quants",
            metadata=meta,
        )
        rows.append(row)
    return rows


def scan_fx(run, context, page, capture):
    page.goto(FX_URL, wait_until="commit", timeout=30000)
    rows = _wait(page, capture, lambda: _wire_snapshot(page, capture))
    run.window["scope_resolved"] = True
    # Let the source's historical feed response finish before freezing membership.
    for _ in range(12):
        before = len(capture.wire)
        page.wait_for_timeout(500)
        current = _wire_snapshot(page, capture)
        if current:
            rows = current
        if len(capture.wire_batches) >= 2 and len(capture.wire) == before:
            break
    process_rows(run, {"rows": rows}, lambda row: fetch_original(context, row))
    target_batches = [b for b in capture.wire_batches if b["target"]]
    stamps = [r["listed_at"] for r in rows]
    ordered = all(a >= b for a, b in zip(stamps, stamps[1:]))
    boundary = run.args.target_date or run.window["start_date"]
    through_window = bool(
        target_batches
        and ordered
        and all(row_date(r) < boundary for r in rows[-min(10, len(rows)) :])
    )
    end = any(batch["end"] for batch in target_batches) or through_window
    run.window.setdefault("source_coverage", {})["fx_wire_quants"] = {
        "complete": end,
        "rows": len(rows),
        "ordered": ordered,
        "basis": (
            "requested_feed_through_window_boundary"
            if through_window
            else "official_feed_end"
        ),
        "batches": target_batches,
    }
    run.checkpoint()
    if not end:
        raise CrawlFailure("coverage_incomplete")


def run_citi(run):
    from playwright.sync_api import sync_playwright

    from backend.crawlers.portal_worker import persistent

    run.restore_progress()
    with (
        sync_playwright() as pw,
        persistent(
            pw,
            run.root,
            False,
            browser_options=edge_launch_options(),
            profile_name="edge-profile",
        ) as context,
    ):
        page = context.new_page()
        capture = FeedCapture()
        page.on("response", capture.response)
        for section in ["fx_wire_quants", "global_desk_strategy", "rates_weekly"]:
            try:
                if section == "fx_wire_quants":
                    scan_fx(run, context, page, capture)
                else:
                    if section == "global_desk_strategy":
                        page.goto(RATES_URL, wait_until="commit", timeout=30000)
                    scan_rates(run, context, page, capture, section)
            except CrawlFailure as exc:
                if exc.code in {"auth_required", "rate_limited", "browser_error"}:
                    raise
                run.problem(exc.code, detail="Citi source: " + section)
        run.complete = all(
            run.window.get("source_coverage", {}).get(s, {}).get("complete")
            for s in ["fx_wire_quants", "global_desk_strategy", "rates_weekly"]
        )


def login_citi(root):
    from playwright.sync_api import sync_playwright

    from backend.crawlers.portal_worker import persistent

    try:
        with (
            sync_playwright() as pw,
            persistent(
                pw,
                root,
                False,
                browser_options=edge_launch_options(),
                profile_name="edge-profile",
            ) as context,
        ):
            page = context.new_page()
            capture = FeedCapture()
            page.on("response", capture.response)
            page.goto(FX_URL, wait_until="commit", timeout=30000)
            _wait(page, capture, lambda: _wire_snapshot(page, capture))
        return dict(
            status="success",
            message="Citi 登入已驗證並保存，可更新指定研究來源。",
            items=[],
            issues=[],
        )
    except CrawlFailure as exc:
        if exc.code != "auth_required":
            raise
    subprocess.Popen(
        [edge_launch_options()["executable_path"], RATES_URL],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dict(
        status="needs_login",
        message="請在 Edge 登入 Citi，按 Citi 登入橋接保存 Cookie 後重試。",
        items=[],
        issues=[issue("citi", "login", "auth_required")],
    )
