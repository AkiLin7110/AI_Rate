"""Standard Chartered's observed FX / Rates search and original PDF endpoints."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from backend.crawlers.bofa_edge import edge_launch_options
from backend.crawlers.home_reports import check_response, process_rows
from backend.crawlers.sc_sources import BASE_URL, HOME_URL, SOURCE_URLS, classify
from backend.crawlers.sync_state import CrawlFailure, exception_code, issue

SEARCH_URL = "https://research.sc.com/research/api/common/global/search/"
SOURCE_CODES = {"fx": "FX", "rates": "RATES"}
MEDIA_TYPES = {"INVITE", "VIDEO_VIEW", "PODCAST"}


def check_login_packet(data):
    # Observed HTTP-200 response from the gateway without authenticated cookies.
    if not isinstance(data, dict):
        return
    gateway = data.get("payloadResponse")
    if isinstance(gateway, dict) and any(
        isinstance(error, dict)
        and error.get("errorCode") in {"SEC-COMM-A-ONL-302", "SEC-COMM-S-ONL-306"}
        for error in gateway.get("errorResponse", [])
    ):
        raise CrawlFailure("auth_required")


def document_row(record, section):
    """Keep official membership, not abstracts, author details or entitlements."""
    try:
        payload = record["payload"]
        identity = str(payload["reportId"])
        title = payload["title"].strip()
        stamp = datetime.fromisoformat(
            payload["publishedDateTime"].replace("Z", "+00:00")
        )
        codes = payload["assetClassCodes"]
        publication = payload["publicationType"]
        if (
            record["entityType"] != "report"
            or not re.fullmatch(r"[1-9]\d*", identity)
            or not title
            or len(title) > 2000
            or not stamp.tzinfo
            or not isinstance(codes, list)
            or SOURCE_CODES[section] not in codes
            or payload["languageCode"] not in {"ENG", "TRAD_CHN"}
            or publication["code"] == "TOP_WKLY_RDS"
        ):
            raise ValueError()
        labels = classify(
            dict(
                source_asset_classes=[
                    label
                    for code, label in [("FX", "FX"), ("RATES", "Rate")]
                    if code in codes
                ],
                source_publication_types=[
                    dict(id=publication["code"], label=publication["name"])
                ],
            )
        )
        return dict(
            title=title,
            article_id="sc:" + identity,
            href=BASE_URL + "/static/reports/" + identity,
            listed_at=stamp.astimezone(timezone.utc).isoformat(),
            publication_date=stamp.date().isoformat(),
            context=stamp.isoformat(),
            report_type="Research",
            excluded_kind=(
                "media_companion" if publication["code"] in MEDIA_TYPES else ""
            ),
            **labels,
        )
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise CrawlFailure("response_changed") from None


def utc_timestamp(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not stamp.tzinfo:
        raise ValueError("日期缺少時區")
    return (
        stamp.astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def query_bounds(run):
    start = run.window["start"]
    if run.args.target_date:
        day = datetime.fromisoformat(run.args.target_date).replace(tzinfo=timezone.utc)
        # Cover dates may precede a delayed upload; verify the PDF after fetching.
        start = (day - timedelta(days=1)).isoformat()
    return utc_timestamp(start), utc_timestamp(run.window["end"])


def query_for(run, section):
    start, end = query_bounds(run)
    return dict(
        expression="*",
        resultSetLimit=25,
        includePayload=True,
        filterExpression=(
            f"entityType:report AND (payload.assetClassCodes:({SOURCE_CODES[section]}) "
            "AND payload.languageCode:(ENG OR TRAD_CHN)) "
            "AND NOT payload.publicationType.code:TOP_WKLY_RDS "
            f"AND payload.publishedDateTime:[{start} TO {end}]"
        ),
        sortBy=[dict(fieldName="payload.publishedDateTime", direction="Desc")],
        fields=["payload.title", "payload.abstract.html", "payload.pdfText"],
        dapPolicy="NextGen",
    )


def search_packet(context, query, marker=None):
    # Continuation markers are opaque and remain in memory, never in checkpoints.
    body = (
        query
        if marker is None
        else dict(continuationMarker=marker, searchRequest=query, dapPolicy="NextGen")
    )
    response = context.request.post(
        SEARCH_URL + ("newSearch" if marker is None else "continueSearch"),
        data=body,
        timeout=45000,
    )
    check_response(response)
    if not getattr(response, "url", SEARCH_URL).startswith(SEARCH_URL):
        raise CrawlFailure("auth_required")
    try:
        data = response.json()
        check_login_packet(data)
        total, records, count = data["hits"], data["results"], data["count"]
        if (
            isinstance(total, bool)
            or not isinstance(total, int)
            or total < 0
            or not isinstance(records, list)
            or len(records) > query["resultSetLimit"]
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count != len(records)
        ):
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        raise CrawlFailure("response_changed") from None
    return total, records


def fetch_original(context, row):
    identity = row["article_id"].partition(":")[2]
    if not re.fullmatch(r"[1-9]\d*", identity):
        raise CrawlFailure("response_changed")
    url = BASE_URL + "/protected/rp/api/data/render/" + identity
    for attempt in range(2):
        try:
            response = context.request.get(url, timeout=90000)
            check_response(response)
            break
        except Exception as exc:
            transient = exception_code(exc) == "timeout" or getattr(
                exc, "http_status", None
            ) in {500, 502, 503, 504}
            if attempt or not transient:
                raise
    parsed = urlsplit(response.url)
    if parsed.hostname != "research.sc.com" or "/static" in parsed.path:
        raise CrawlFailure("auth_required")
    content = response.body()
    if content.startswith(b"%PDF-"):
        return content
    if re.search(
        rb'input[^>]+type=["\']password|(?:sign|log) ?in', content[:16000], re.I
    ):
        raise CrawlFailure("auth_required")
    raise CrawlFailure("pdf_missing")


def scan_feed(run, context):
    coverage = run.window["source_coverage"] = {}
    for section in SOURCE_URLS:
        run.stage = "listing"
        query = query_for(run, section)
        start, end = query_bounds(run)
        seen, marker, expected, last_stamp = set(), None, None, None
        coverage[section] = dict(rows=0, complete=False)
        for _ in range(500):
            run.stage = "listing"
            total, records = search_packet(context, query, marker)
            if expected is not None and total != expected:
                raise CrawlFailure("coverage_incomplete")
            expected = total
            run.window["scope_resolved"] = True
            rows = [document_row(record, section) for record in records]
            identities = {row["article_id"] for row in rows}
            if (
                len(identities) != len(rows)
                or identities & seen
                or len(seen) + len(rows) > total
                or (not rows and len(seen) != total)
            ):
                raise CrawlFailure("coverage_incomplete")
            for row in rows:
                stamp = utc_timestamp(row["listed_at"])
                if (last_stamp and stamp > last_stamp) or not (start <= stamp <= end):
                    raise CrawlFailure("coverage_incomplete")
                last_stamp = stamp
            seen.update(identities)
            process_rows(run, {"rows": rows}, lambda row: fetch_original(context, row))
            complete = len(seen) == total
            coverage[section] = dict(rows=len(seen), total=total, complete=complete)
            run.checkpoint()
            if complete:
                break
            marker = records[-1].get("continuationMarker")
            if not isinstance(marker, list) or not marker or len(marker) > 20:
                raise CrawlFailure("coverage_incomplete")
        else:
            raise CrawlFailure("coverage_incomplete")
    run.complete = True
    run.checkpoint()


def run_sc(run):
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
        scan_feed(run, context)


def login_sc(root):
    from types import SimpleNamespace

    from playwright.sync_api import sync_playwright

    from backend.crawlers.portal_worker import persistent

    try:
        now = datetime.now(timezone.utc)
        probe = SimpleNamespace(
            window=dict(
                start=(now - timedelta(days=1)).isoformat(), end=now.isoformat()
            ),
            args=SimpleNamespace(target_date=""),
        )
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
            for section in SOURCE_URLS:
                search_packet(context, query_for(probe, section))
        return dict(
            status="success",
            message="渣打登入已驗證並保存，可更新 FX／Rates 研究。",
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
        message="請在 Edge 登入渣打，按渣打登入橋接保存 Cookie 後重試。",
        items=[],
        issues=[issue("sc", "login", "auth_required")],
    )
