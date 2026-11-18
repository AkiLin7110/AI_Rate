"""BofA Mercury's two requested Periodic series and original PDFs.

Follow the actual 'read more reports' and 'go to Next page' controls. Mercury
mixes Conference Call rows into a series archive: membership alone is not enough.
"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.crawlers.bofa_edge import edge_launch_options, request_edge_session
from backend.crawlers.bofa_series import HOME_URL, SERIES, report_identity, series_name
from backend.crawlers.home_reports import (
    bounded_json,
    check_response,
    process_rows,
    request_pdf,
    row_signature,
)
from backend.crawlers.sync_state import CrawlFailure

SNAPSHOT_SCRIPT = r"""() => {
  const visible = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  document.querySelectorAll('[data-bofa-report],[data-bofa-series],[data-bofa-next]').forEach(e => {
    e.removeAttribute('data-bofa-report'); e.removeAttribute('data-bofa-series'); e.removeAttribute('data-bofa-next');
  });
  const rows = [];
  for (const a of document.querySelectorAll('a')) {
    const label = (a.getAttribute('aria-label') || a.getAttribute('title') || a.innerText || '').replace(/\s+/g,' ').trim();
    const m = label.match(/(?:^|\s)Report title (.*?) with report sub title (.*?)(?: opens in a new window)?$/i);
    if (!m || !visible(a)) continue;
    const card = a.closest('tr') || a.parentElement;
    a.setAttribute('data-bofa-report', String(rows.length));
    rows.push({title: m[1].trim() + ': ' + m[2].trim(), series:m[1].trim(),
      context:card?.innerText || '', href:'', element:String(rows.length)});
  }
  for (const a of document.querySelectorAll('a[href*="submitMorePage"]')) {
    let href = a.getAttribute('href');
    try { href = decodeURIComponent(decodeURIComponent(href)); } catch {}
    const m = href.match(/submitMorePage\(\s*['"]\d+['"]\s*,\s*['"]([^'"]+)['"]/i);
    if (m && visible(a)) a.setAttribute('data-bofa-series', m[1].trim().toLowerCase());
  }
  const text = document.body?.innerText || '';
  const page = text.match(/PAGE\s*(\d+)\s*\/\s*(\d+)/i);
  const next = [...document.querySelectorAll('a')].find(a => visible(a) &&
    /^(go to )?next page$/i.test((a.getAttribute('aria-label') || a.getAttribute('title') || a.innerText || '').trim()) &&
    a.getAttribute('aria-disabled') !== 'true' && !a.closest('.disabled'));
  if (next) next.setAttribute('data-bofa-next', 'true');
  const password = [...document.querySelectorAll('input[type=password]')].some(visible);
  return {rows, password, login:password || /\/login_page/i.test(location.pathname),
    current:page ? Number(page[1]) : null, last:page ? Number(page[2]) : null,
    next:!!next, empty:/\b0\s+Documents\b|no reports found/i.test(text)};
}"""


def snapshot(page):
    value = bounded_json(page, SNAPSHOT_SCRIPT, timeout=15000)
    for row in value["rows"]:
        # Available before Mercury opens its signed report URL. Keep this alias
        # unchanged after fetch so frozen-scan caches and document rows agree.
        row["listing_id"] = "bofa-listing:" + row_signature(row)
    return value


def wait_listing(page, previous=None, archive=False):
    until = time.monotonic() + 30
    last_seen, stable = None, 0
    while time.monotonic() < until:
        value = snapshot(page)
        if value["login"]:
            raise CrawlFailure("auth_required")
        signature = (
            value["current"],
            tuple((r["title"], r["context"]) for r in value["rows"]),
        )
        stable = stable + 1 if signature == last_seen else 0
        last_seen = signature
        if (
            (value["rows"] or value["empty"])
            and signature != previous
            and stable >= 2
            and (not archive or value["current"] is not None)
        ):
            return value, signature
        page.wait_for_timeout(250)
    raise CrawlFailure("page_changed")


def _pdf_url(url):
    parsed = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() != "cmd"]
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query + [("cmd", "PDF")]),
            "",
        )
    )


def fetch_pdf(run, context, listing, row):
    """Open Mercury's actual report control, rather than inventing report IDs."""
    opened, downloads = [], []

    def downloaded(download):
        downloads.append(download)

    def new_page(page):
        opened.append(page)
        page.on("download", downloaded)

    context.on("page", new_page)
    listing.on("download", downloaded)
    original_url = listing.url
    try:
        listing.locator(f'[data-bofa-report="{row["element"]}"]').click(
            timeout=15000, no_wait_after=True
        )
        until = time.monotonic() + 30
        while time.monotonic() < until:
            if downloads:
                download = downloads[0]
                if not report_identity(download.url):
                    raise CrawlFailure("pdf_invalid")
                row["href"] = download.url
                return Path(download.path()).read_bytes()
            if opened and report_identity(opened[-1].url):
                break
            if listing.url != original_url and report_identity(listing.url):
                break
            listing.wait_for_timeout(200)
        report = opened[-1] if opened else listing
        href = report.url
        if not report_identity(href):
            raise CrawlFailure("auth_required" if "login" in href else "pdf_missing")
        row["href"] = href
        content = request_pdf(context, href)
        if content:
            return content
        report.wait_for_load_state("domcontentloaded", timeout=30000)
        if report.locator('input[type="password"]:visible').count():
            raise CrawlFailure("auth_required")
        # Mercury uses different web-heading layouts between report templates.
        # The list title and original PDF metadata/content establish the series
        # in HomeRun.accept/validate_artifact; a decorative h1 is not evidence.
        pdf = report.get_by_role("link", name="PDF", exact=True).first
        pdf_href = pdf.get_attribute("href", timeout=15000)
        if not report_identity(pdf_href):
            raise CrawlFailure("pdf_missing")
        # The report's PDF control adds cmd=PDF, as observed on both examples.
        content = request_pdf(context, _pdf_url(pdf_href))
        if not content:
            raise CrawlFailure("pdf_missing")
        return content
    finally:
        context.remove_listener("page", new_page)
        listing.remove_listener("download", downloaded)
        for page in opened:
            if not page.is_closed():
                page.close()
        if listing.url != original_url:
            listing.goto(original_url, wait_until="domcontentloaded", timeout=45000)
            wait_listing(listing)


def scan_series(run, context, page, name):
    response = page.goto(HOME_URL, wait_until="domcontentloaded", timeout=45000)
    if response:
        check_response(response)
    wait_listing(page)
    more = page.locator(f'[data-bofa-series="{name.lower()}"]')
    if not more.count():
        raise CrawlFailure("coverage_incomplete")
    more.first.click(timeout=15000)
    value, signature = wait_listing(page, archive=True)
    visited = set()
    expected_page = 1
    while True:
        run.stage = "listing"
        if signature in visited or value["current"] != expected_page:
            raise CrawlFailure("coverage_incomplete")
        visited.add(signature)
        # Only the actual publication title qualifies; Conference Calls in the
        # Liquid Insight archive never reach the downloader or ingest layer.
        selected = []
        for row in value["rows"]:
            if series_name(row["series"]) == name:
                selected.append(row)
            else:
                run.counts["discovered"] += 1
                run.counts["skipped"] += 1
                run.document(row, "skipped", "outside_requested_series")
        process_rows(
            run, {"rows": selected}, lambda row: fetch_pdf(run, context, page, row)
        )
        run.checkpoint()
        run.stage = "pagination"
        if not value["next"]:
            if value["current"] == value["last"] and value["last"]:
                return
            raise CrawlFailure("coverage_incomplete")
        page.locator('[data-bofa-next="true"]').first.click(timeout=15000)
        expected_page += 1
        value, signature = wait_listing(page, signature, archive=True)


def verify_session(playwright, root):
    """Cookie receipt is not authentication: verify the actual research list."""
    from backend.crawlers.portal_worker import persistent

    with persistent(
        playwright,
        root,
        False,
        browser_options=edge_launch_options(),
        profile_name="edge-profile",
    ) as context:
        page = context.new_page()
        response = page.goto(HOME_URL, wait_until="domcontentloaded", timeout=30000)
        if response:
            check_response(response)
        wait_listing(page)


def ensure_session(playwright, root, on_stage=lambda stage: None, *, sync_first=False):
    """Reuse, sync normal Edge, then renew its SSO, each with real validation."""
    for mode in (
        ("snapshot", "refresh") if sync_first else (None, "snapshot", "refresh")
    ):
        try:
            if mode:
                on_stage("edge_sso" if mode == "refresh" else "edge_session")
                request_edge_session(root, mode)
            on_stage("login")
            verify_session(playwright, root)
            return mode or "saved"
        except CrawlFailure as exc:
            if exc.code != "auth_required" or mode == "refresh":
                raise


def run_bofa(run):
    from playwright.sync_api import sync_playwright

    from backend.crawlers.portal_worker import persistent

    run.restore_progress()

    def stage(value):
        run.stage = value
        run.checkpoint()

    with sync_playwright() as pw:
        run.window["login_method"] = ensure_session(pw, run.root, stage)
        with persistent(
            pw,
            run.root,
            False,
            browser_options=edge_launch_options(),
            profile_name="edge-profile",
        ) as context:
            page = context.new_page()
            for name in SERIES:
                scan_series(run, context, page, name)
            run.window["scope_resolved"] = True
            run.complete = True


def login_bofa(root):
    """Complete the automatic bridge and validate before reporting success."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        method = ensure_session(pw, root, sync_first=True)
    return dict(
        status="success",
        message="BofA 自動登入完成，已確認可讀取研究列表。",
        login_method=method,
        items=[],
        issues=[],
    )
