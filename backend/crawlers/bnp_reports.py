"""Markets360's observed official research feed; personal slinks stay in memory."""

from __future__ import annotations

import re
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from backend.crawlers.bnp_sources import HOME_URL, classify, public_url
from backend.crawlers.bofa_edge import edge_launch_options
from backend.crawlers.home_reports import check_response, process_rows
from backend.crawlers.sync_state import CrawlFailure, exception_code, issue

FEED_PATH = "/contentportal/research-service/v1.1/research_documents"
FEED_URL = "https://markets360.bnpparibas.com" + FEED_PATH


def document_row(record):
    """Whitelist report metadata; do not retain user, author or tracking fields."""
    try:
        identity = str(record["id"])
        title = record["title"].strip()
        stamp = parsedate_to_datetime(record["publishDate"])
        tags = record["tags"]
        if not re.fullmatch(r"\d+", identity) or not title or not stamp.tzinfo:
            raise ValueError()
        if record.get("publicationClass") not in {"RESEARCH", "COMMENTARY"}:
            raise ValueError()
        labels = classify(
            dict(
                source_asset_classes=tags["assetClasses"],
                source_publication_types=tags["publicationTypes"],
            )
        )
        link = record.get("documentLink", "")
        parsed = urlsplit(link)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "markets360.bnpparibas.com"
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or not parsed.path.startswith("/evo/slink/")
        ):
            raise ValueError()
        return (
            dict(
                title=title,
                article_id="bnp:" + identity,
                report_type=(
                    "Commentary"
                    if record["publicationClass"] == "COMMENTARY"
                    else "Research"
                ),
                href=public_url(link),
                listed_at=stamp.astimezone(timezone.utc).isoformat(),
                publication_date=stamp.date().isoformat(),
                context=stamp.isoformat(),
                **labels,
            ),
            link,
        )
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise CrawlFailure("response_changed") from None


class FeedCapture:
    def __init__(self):
        self.query = None
        self.error = None

    def response(self, response):
        parsed = urlsplit(response.url)
        if parsed.hostname != "markets360.bnpparibas.com" or parsed.path != FEED_PATH:
            return
        try:
            check_response(response)
            data = response.json()
            if not isinstance(data.get("researchDocuments"), list):
                raise CrawlFailure("response_changed")
            query = response.request.post_data_json
            # Build our own request below. No user-specific request state is saved.
            if not isinstance(query, dict) or query.get("domain") != "RESEARCH":
                raise CrawlFailure("response_changed")
            self.query = True
        except Exception as exc:
            self.error = (
                exc
                if isinstance(exc, CrawlFailure)
                else CrawlFailure("response_changed")
            )


def ready(page, capture, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if capture.error:
            raise capture.error
        if (
            urlsplit(page.url).hostname == "ssologin.bnpparibas.com"
            or page.locator('input[type="password"]:visible').count()
        ):
            raise CrawlFailure("auth_required")
        if capture.query:
            return
        page.wait_for_timeout(300)
    raise CrawlFailure("page_changed")


def query_for(run, offset):
    # Explicit dates freeze membership; featured cards are not date-ordered.
    start = run.window["start"]
    end = run.window["end"]
    if run.args.target_date:
        day = date.fromisoformat(run.args.target_date)
        zone = timezone(timedelta(hours=8))
        # PDF cover date is authoritative. Include cross-day timestamps and
        # subsequent uploads through the frozen scan end, then check the PDF.
        start = datetime.combine(
            day - timedelta(days=1), datetime.min.time(), zone
        ).isoformat()
    return dict(
        domain="RESEARCH",
        searchText=None,
        startIdx=offset or None,
        numOfEntries=48,
        publicationTypes=[],
        issuers=[],
        tickers=[],
        regions=[],
        countries=[],
        assetClasses=[],
        themes=[],
        subThemes=[],
        authors=[],
        languages=["English"],
        startDate=start,
        endDate=end,
        industryGroups=[],
        currentTimeZone="Asia/Taipei",
        creditType=None,
        quantModels=[],
    )


def fetch_original(context, link):
    for attempt in range(2):
        try:
            response = context.request.get(link, timeout=90000)
            check_response(response)
            break
        except Exception as exc:
            transient = exception_code(exc) == "timeout" or getattr(
                exc, "http_status", None
            ) in {500, 502, 503, 504}
            if attempt or not transient:
                raise
    if urlsplit(response.url).hostname == "ssologin.bnpparibas.com":
        raise CrawlFailure("auth_required")
    content = response.body()
    if content.startswith(b"%PDF-"):
        return content
    # A successful HTML login/error page is never accepted as a research original.
    if re.search(
        rb'input[^>]+type=["\']password|(?:sign|log) in to', content[:16000], re.I
    ):
        raise CrawlFailure("auth_required")
    raise CrawlFailure("pdf_missing")


def scan_feed(run, context):
    offset, seen, expected_total = 0, set(), None
    for _ in range(1000):
        run.stage = "listing" if not offset else "pagination"
        run.checkpoint()
        response = context.request.put(
            FEED_URL, data=query_for(run, offset), timeout=45000
        )
        check_response(response)
        try:
            data = response.json()
            total, records = data["totalHit"], data["researchDocuments"]
            if (
                isinstance(total, bool)
                or not isinstance(total, int)
                or total < 0
                or not isinstance(records, list)
                or len(records) > 48
            ):
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise CrawlFailure("response_changed") from None
        if expected_total is not None and total != expected_total:
            raise CrawlFailure("coverage_incomplete")
        expected_total = total
        run.window["scope_resolved"] = True
        if not records:
            if offset < total:
                raise CrawlFailure("coverage_incomplete")
            omitted = max(0, total - len(seen))
            run.window["source_coverage"] = dict(
                research=dict(
                    rows=len(seen),
                    total=total,
                    offset=offset,
                    complete=True,
                    not_returned=omitted,
                    basis="official_returned_records_terminal_empty_page",
                )
            )
            if omitted:
                # Do not advance the global successful-coverage cursor past
                # entries whose identity and availability remain unknown.
                run.window["cursor_safe"] = False
                run.issues.append(
                    {
                        **issue("bnp", "listing", "coverage_incomplete", skipped=True),
                        "code": "source_omitted",
                        "message": "官方索引總數與實際回傳數不同",
                        "detail": f"官方索引 {total} 筆、實際回傳 {len(seen)} 筆；{omitted} 筆未回傳。本次僅涵蓋實際回傳清單，未推進完整回查起點。",
                        "action": "可在 Markets360 核對未回傳的條目；未將它們計為下載成功。",
                        "retryable": False,
                    }
                )
            run.complete = True
            run.checkpoint()
            return
        if offset >= total:
            raise CrawlFailure("coverage_incomplete")
        rows, links = [], {}
        for record in records:
            row, link = document_row(record)
            rows.append(row)
            links[row["article_id"]] = link
        identities = {row["article_id"] for row in rows}
        if len(identities) != len(records) or identities & seen:
            raise CrawlFailure("coverage_incomplete")
        seen.update(identities)
        process_rows(
            run,
            {"rows": rows},
            lambda row: fetch_original(context, links[row["article_id"]]),
        )
        # API offsets index the unfiltered hit set. The native UI advances by
        # visible length and repeats trailing records when the server omits hits.
        # Observed: 0/48 have no overlap; 0/45 repeat three publications.
        offset += 48
        run.window["source_coverage"] = dict(
            research=dict(rows=len(seen), total=total, offset=offset, complete=False)
        )
        run.checkpoint()
    raise CrawlFailure("coverage_incomplete")


def run_bnp(run):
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
        page.goto(HOME_URL, wait_until="commit", timeout=30000)
        ready(page, capture)
        scan_feed(run, context)


def login_bnp(root):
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
            page.goto(HOME_URL, wait_until="commit", timeout=30000)
            ready(page, capture)
        return dict(
            status="success",
            message="BNP 登入已驗證並保存，可更新 Markets360 研究。",
            items=[],
            issues=[],
        )
    except CrawlFailure as exc:
        if exc.code != "auth_required":
            raise
    subprocess.Popen(
        [edge_launch_options()["executable_path"], HOME_URL],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dict(
        status="needs_login",
        message="請在 Edge 登入 BNP，按 BNP 登入橋接保存 Cookie 後重試。",
        items=[],
        issues=[issue("bnp", "login", "auth_required")],
    )
