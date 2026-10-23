"""Collect original research from authenticated home feeds, with honest coverage.

Only observed next/view-all controls are followed. No guessed REST pagination or
subscription parameters, and no title-series whitelist, establish membership.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from backend.crawlers.sync_state import (
    CrawlFailure,
    exception_code,
    issue,
    read_state,
    window_for,
)

HOME_URLS = {
    "barclays": "https://live.barcap.com/BU/",
    "jpm": "https://markets.jpmorgan.com/jpmm/#homepage",
    "ms": "https://ny.matrix.ms.com/eqr/research/portal/home/global",
    "nomura": "https://www.nomuranow.com/research/m/Home",
    "anz": "https://research.anz.com/all_research",
    "hsbc": "https://www.research.hsbc.com/ibcom/in/reach/servlet/ReachHome",
}

# Kept independent of the browser backend so real DOM fixtures exercise it.
SNAPSHOT_SCRIPT = r"""(broker) => {
  const patterns = {
    barclays: /publication-viewer|\/go\/publications\//i,
    jpm: /GPS-\d+-\d+|research\/publications\/\d+/i,
    ms: /\/article\/webapp\//i,
    nomura: /\/japi\/publication\//i,
    hsbc: /\/R\/\d+\//i,
    anz: /\/file\/|\/publication|\/research\/|\/document|cloudfront|singletrack/i,
  };
  const visible = e => !!(e.getClientRects().length) && getComputedStyle(e).visibility !== 'hidden';
  document.querySelectorAll('[data-rates-next]').forEach(e => e.removeAttribute('data-rates-next'));
  const rows = [];
  for (const a of document.querySelectorAll('a')) {
    const title = (a.innerText || a.getAttribute('aria-label') || '').trim();
    const href = a.href || '';
    const card = a.closest('tr, article, .card, .research-card, .search-result-card, .publication, li') || a.parentElement;
    const context = (card?.innerText || '').trim();
    const anzCard = broker === 'anz' && a.closest('main, #all_research, .research-list, .search-results') && /\b20\d{2}\b|\d{1,2}[- /](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/i.test(context);
    if (!visible(a) || title.length < 4 || /^(pdf|download|read more|view|next|previous)$/i.test(title)) continue;
    if (!patterns[broker].test(href) && !anzCard) continue;
    if (a.closest('header, nav, footer') || /action=print/i.test(href)) continue;
    a.setAttribute('data-rates-report', String(rows.length));
    const time = card?.querySelector('time');
    rows.push({title, href: /^https?:/i.test(href) && !href.endsWith('#') ? href : '',
      context, listed_at: card?.getAttribute('data-updated-at') || card?.getAttribute('data-published-at') || time?.getAttribute('datetime') || '',
      version: card?.getAttribute('data-version') || '',
      asset_label: card?.getAttribute('data-asset-class') || card?.querySelector('.asset-class, .research-category')?.innerText || '',
      element: String(rows.length)});
  }
  const text = document.body?.innerText || '';
  const authenticated = !!document.querySelector('a[href*="logout" i], a[href*="signout" i]');
  const password = Array.from(document.querySelectorAll('input[type=password]')).some(visible);
  const controls = Array.from(document.querySelectorAll('a,button')).filter(visible);
  let next = controls.find(e => {
    const t = (e.innerText || e.getAttribute('aria-label') || '').trim();
    if (e.disabled || e.getAttribute('aria-disabled') === 'true' || e.closest('.disabled')) return false;
    if (e.tagName === 'A' && (!e.getAttribute('href') || e.getAttribute('href') === '#')) return false;
    const paging = e.closest('.pagination, .pager, [class*="pagination"], [aria-label*="pagination" i], [role="navigation"]') || /(?:page(?:number|num|no|index)?|start|offset|cursor)=/i.test(e.getAttribute('href') || '') || /\bPage\s*\d/i.test(e.parentElement?.innerText || '');
    return /^(load more|show more|more reports|載入更多|顯示更多)$/i.test(t) ||
      ((paging || e.getAttribute('rel') === 'next') && /^(next|next page|下一頁|下一页|›|»|next\s*>|>)$/i.test(t));
  });
  if (!next) {
    const current = document.querySelector('.pagination .active, .pagination [aria-current=page], [aria-current=page]');
    const number = parseInt(current?.innerText || '', 10);
    const container = current?.closest('.pagination, .pager, [class*="pagination"], nav') || current?.parentElement;
    if (container && Number.isFinite(number)) next = Array.from(container.querySelectorAll('a,button')).find(e => visible(e) && !e.disabled && (e.innerText || '').trim() === String(number + 1));
  }
  if (next) next.setAttribute('data-rates-next', 'true');
  const researchHome = broker === 'jpm' ? controls.find(e => e.tagName === 'BUTTON' && /^OPEN RESEARCH HOMEPAGE$/i.test((e.innerText || '').trim())) : null;
  if (researchHome) researchHome.setAttribute('data-rates-research-home', 'true');
  const viewAll = controls.filter(e => e.tagName === 'A' && /^(view all|all reports|view all research)$/i.test((e.innerText || '').trim()) && e.href && !e.href.endsWith('#') && !e.closest('header,nav,footer'))
    .map(e => ({href:e.href, context:(e.parentElement?.parentElement?.innerText || '').slice(0,500)}));
  const selected = Array.from(document.querySelectorAll('[aria-selected=true], [aria-pressed=true], select option:checked')).map(e => (e.innerText || '').trim()).filter(Boolean);
  if (/IN MY SUBSCRIPTIONS/i.test(text)) selected.push('In My Subscriptions');
  const total = text.match(/(?:of|total:?|共)\s*([\d,]+)\s*(?:reports|results|publications|筆)/i) || text.match(/([\d,]+)\s+results\.\s*Showing/i);
  return {rows, password, authenticated, selected,
    login: password || (!authenticated && /^(sign in|log in|login|登入)/im.test(text.slice(0,1800))),
    empty: /no (?:research|reports|results|publications)(?: found| available)?|沒有符合|查無資料/i.test(text),
    end: /no more (?:reports|results|publications)|end of results|已顯示所有|沒有更多/i.test(text),
    total: total ? Number(total[1].replaceAll(',','')) : null,
    ordered: selected.some(t => /newest|most recent|date.*descending|最新|日期.*新/i.test(t)) || Array.from(document.querySelectorAll('[aria-sort=descending]')).some(e => /date|publish|update|日期/i.test(e.innerText || '')),
    next:!!next, research_home:!!researchHome, view_all:viewAll, title:document.title};
}"""


def source_identity(broker, href):
    parsed = urlsplit(href)
    query = parse_qs(parsed.query)
    if broker == "barclays" and query.get("pubId"):
        return query["pubId"][0]
    if broker == "jpm":
        match = re.search(r"GPS-\d+-\d+", href)
        if match:
            return match[0]
    return parsed.path.rstrip("/") if href else ""


def bounded_json(page, expression, arg=None, timeout=10000):
    """Bound DOM reads even while the site replaces its execution context."""
    handle = page.wait_for_function(
        f"arg => JSON.stringify(({expression})(arg))", arg=arg, timeout=timeout
    )
    try:
        return json.loads(handle.json_value())
    finally:
        handle.dispose()


def listed_timestamp(row):
    raw = row.get("listed_at", "")
    if not re.search(r"[T ]\d{2}:\d{2}", raw):
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except ValueError:
        return None


def row_date(row):
    from backend.crawlers.portal_worker import date_from_text, normalize_date

    raw = row.get("listed_at", "")
    timestamp = listed_timestamp(row)
    if timestamp:
        return timestamp.astimezone(timezone(timedelta(hours=8))).date().isoformat()
    return normalize_date(raw) or date_from_text(row.get("context", ""))


def row_signature(row):
    context = re.sub(
        r"\b\d+\s*(?:minutes?|hours?|days?|weeks?|[smhdw])\s*(?:ago)?\b",
        "",
        row.get("context", ""),
        flags=re.I,
    )
    value = [
        row["title"],
        row.get("listed_at", ""),
        re.sub(r"\s+", " ", context).strip(),
    ]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def in_window(row, window):
    timestamp = listed_timestamp(row)
    if timestamp:
        end = datetime.fromisoformat(window["end"])
        if timestamp > end:
            return False
        if not window.get("target_date"):
            return datetime.fromisoformat(window["start"]) <= timestamp
    value = row_date(row)
    if not value:
        return True
    # Explicit publication date is checked against the PDF after downloading.
    if window.get("target_date"):
        return True
    return (
        window.get("start_date", window["start"][:10])
        <= value
        <= window.get("end_date", window["end"][:10])
    )


def check_response(response):
    status = response.status
    if status == 401:
        raise CrawlFailure("auth_required", status)
    if status == 403:
        raise CrawlFailure("access_denied", status)
    if status == 429:
        raise CrawlFailure("rate_limited", status)
    if status >= 400:
        raise CrawlFailure("network_error", status)


def request_pdf(context, url):
    if not url.startswith("https://"):
        return None
    for attempt in range(2):
        try:
            response = context.request.get(url, timeout=45000)
            check_response(response)
            content = response.body()
            return content if content.startswith(b"%PDF-") else None
        except Exception as exc:
            if attempt or exception_code(exc) != "timeout":
                raise
    return None
