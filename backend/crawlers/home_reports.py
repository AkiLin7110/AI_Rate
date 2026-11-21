"""Collect original research from authenticated home feeds, with honest coverage.

Only observed next/view-all controls establish membership; no guessed REST
pagination or subscription parameters. BofA delegates to its requested two-series
allowlist; the other brokers retain their complete homepage research scope.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from backend.crawlers.sync_state import (
    CrawlFailure,
    exception_code,
    exception_detail,
    issue,
    read_state,
    window_for,
)

HOME_URLS = {
    "sc": "https://research.sc.com/research/api/application/static/",
    "bnp": "https://markets360.bnpparibas.com/contentportal/portal-content-service/markets360",
    "citi": "https://www.citivelocity.com/fxcp/#/wire-quants",
    "bofa": "https://markets.ml.com/researchlibrary/global-fx-strategy",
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
    // Screen-reader hints are not part of the title; Barclays cards also wrap the summary in the link.
    let title = (a.innerText || a.getAttribute('aria-label') || '').replace(/\(opens in a new tab\)/gi, '').trim();
    if (broker === 'barclays') title = title.split('\n').map(s => s.trim()).find(Boolean) || '';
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


def barclays_pub_id(href):
    """pubId of a Barclays link; feature links carry it as contentPubID=FC<pubId>."""
    query = parse_qs(urlsplit(href).query)
    if query.get("pubId"):
        return query["pubId"][0]
    match = re.fullmatch(r"FC([0-9a-f]{24})", query.get("contentPubID", [""])[0], re.I)
    return match[1] if match else ""


def source_identity(broker, href):
    if broker == "sc":
        from backend.crawlers.sc_sources import article_identity

        return article_identity(href)
    if broker == "bnp":
        from backend.crawlers.bnp_sources import public_url

        clean = public_url(href)
        return "bnp-slink:" + clean.rsplit("/", 1)[-1] if "/evo/slink/" in clean else ""
    if broker == "citi":
        from backend.crawlers.citi_sources import article_identity

        return article_identity(href)
    if broker == "bofa":
        from backend.crawlers.bofa_series import report_identity

        return report_identity(href)
    parsed = urlsplit(href)
    if broker == "barclays" and barclays_pub_id(href):
        return barclays_pub_id(href)
    if broker == "jpm":
        match = re.search(r"GPS-\d+-\d+", href)
        if match:
            return match[0]
    return parsed.path.rstrip("/") if href else ""


def row_identity(broker, row):
    if broker == "bnp" and re.fullmatch(r"bnp:\d+", str(row.get("article_id", ""))):
        return row["article_id"]
    if broker == "bofa" and row.get("listing_id"):
        return row["listing_id"]
    return source_identity(broker, row.get("href", ""))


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
    if "source_asset_classes" in row or "source_publication_types" in row:
        value.extend(
            [
                row.get("source_asset_classes", []),
                row.get("source_publication_types", []),
            ]
        )
    if "publication_date" in row:
        value.append(row["publication_date"])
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


BARCLAYS_SEARCH_URL = "https://live.barcap.com/RSX/content-archive/v1/REST/publication/search?responseDetailLevel=STANDARD"


def barclays_pdf_links(context, pub_id):
    """Official PDF links for one homepage publication, looked up by its pubId.

    An unfiltered search returns only the newest page of the whole archive, so
    older reports in the lookback window would never match.
    """
    response = context.request.get(
        BARCLAYS_SEARCH_URL + "&pubId=" + quote(pub_id), timeout=30000
    )
    check_response(response)
    try:
        publications = response.json()["data"]["publications"]
        if not isinstance(publications, list):
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        raise CrawlFailure("response_changed") from None
    return [
        "https://live.barcap.com/PRC/servlets/dv.search?docID=" + str(d["docId"])
        for publication in publications
        if str(publication.get("basicInfo", {}).get("pubId")) == pub_id
        for d in publication.get("documents", [])
        if d.get("docId") and d.get("mediaType") == "application/pdf"
    ]


class HomeRun:
    def __init__(self, broker, root, args):
        self.broker, self.root, self.args = broker, Path(root), args
        self.started = datetime.now(timezone.utc).isoformat()
        self.scope = "home-v2:" + HOME_URLS[broker]
        if broker == "bofa":
            self.scope = "bofa-series-v2:Liquid Insight|Global FX Weekly"
        if broker == "citi":
            self.scope = (
                "citi-feeds-v1:fx_wire_quants|global_desk_strategy|rates_weekly"
            )
        if broker == "bnp":
            self.scope = "bnp-research-v1:English|official-asset-class|publication-type"
        if broker == "sc":
            self.scope = "sc-feeds-v1:FX|Rates|ENG|TRAD_CHN"
        self.window = window_for(
            broker, self.scope, self.started, args.target_date, args.keyword
        )
        self.window["scope_resolved"] = False
        self.items, self.issues, self.seen = [], [], set()
        self.counts = dict(
            discovered=0, downloaded=0, duplicates=0, skipped=0, failed=0
        )
        self.complete = False
        self.stage = "browser"
        self.current_report = None
        self.source_records = {}
        self.documents = {}

    def document(self, row, disposition, reason="", item=None):
        from backend.crawlers.sync_state import safe_text, safe_url

        href = row.get("href") or (item or {}).get("source_url", "")
        identity = row_identity(self.broker, row) or row["title"] + row.get(
            "context", ""
        )
        key = identity + ":" + row.get("version", "")
        self.documents[key] = dict(
            article_id=source_identity(self.broker, href) or identity,
            version=row.get("version", ""),
            title=safe_text(row["title"]),
            url=safe_url(href),
            listed_at=row.get("listed_at", ""),
            disposition=disposition,
            reason=reason,
            published_date=(item or {}).get("published_date", ""),
            sha256=Path((item or {}).get("path", "")).stem if item else "",
        )

    def restore_progress(self):
        """Resume an unfinished scan; completed scans recheck the overlap afresh."""
        if self.args.target_date or self.args.keyword:
            return
        previous = read_state(self.broker)
        if previous.get("scope_key") != self.scope:
            return
        saved = json.loads(previous.get("result_json") or "{}")
        saved = saved.get("resume_state", saved)
        if saved.get("coverage_complete"):
            return
        frozen = saved.get("window", {})
        if not saved.get("source_records") or frozen.get("scope_key") != self.scope:
            return
        try:
            age = datetime.fromisoformat(self.started) - datetime.fromisoformat(
                frozen["end"]
            )
        except (KeyError, ValueError, TypeError):
            return
        if age < timedelta(0) or age > timedelta(hours=24):
            return
        # A retry continues one frozen scan, so an expensive feed can finish
        # within several 15-minute slices. The next ordinary scan rechecks every
        # unversioned PDF in the overlap, and frozen scans expire after 24 hours.
        self.window = dict(frozen, continuation=True, requested_end=self.started)
        for record in saved.get("source_records", []):
            item = record.get("item", {})
            path = Path(item.get("path", "")).resolve()
            if (
                not path.is_relative_to((self.root / "downloads").resolve())
                or not path.is_file()
            ):
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            suffix = (
                ".web.json"
                if self.broker == "citi" and item.get("original_format") == "html"
                else ".pdf"
            )
            if path.name != digest + suffix:
                continue
            self.source_records[record["identity"]] = record

    def remember(self, row, item):
        identity = row_identity(self.broker, row)
        if identity:
            self.source_records[identity] = dict(
                identity=identity,
                version=row.get("version", ""),
                signature=row_signature(row),
                item=item,
            )

    def problem(self, code, row=None, skipped=False, http_status=None, detail=""):
        row = row or {}
        self.issues.append(
            issue(
                self.broker,
                self.stage,
                code,
                title=row.get("title", ""),
                url=row.get("href", HOME_URLS[self.broker]),
                http_status=http_status,
                detail=detail,
                skipped=skipped,
            )
        )
        self.counts["skipped" if skipped else "failed"] += 1

    def checkpoint(self):
        path = Path(self.args.result).with_suffix(".checkpoint.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.result(), ensure_ascii=False), encoding="utf-8")
        temp.replace(path)

    def accept(self, row, content):
        if self.broker == "citi" and isinstance(content, dict):
            from backend.crawlers.citi_originals import accept_web_original

            return accept_web_original(self, row, content)
        from backend.crawlers.portal_worker import (
            is_relevant_report,
            keyword_matches,
            prepare_item,
        )
        from backend.crawlers.recurring_reports import is_media_companion, verified_date
        from backend.crawlers.sync_state import safe_url

        if self.broker == "bofa" and not is_relevant_report(self.broker, row["title"]):
            raise CrawlFailure("pdf_invalid")

        if is_media_companion(content):
            self.document(row, "skipped", "media_companion")
            self.counts["skipped"] += 1
            self.issues.append(
                {
                    **issue(
                        self.broker,
                        "download",
                        "pdf_invalid",
                        title=row["title"],
                        url=row.get("href", ""),
                        skipped=True,
                    ),
                    "code": "media_companion",
                    "message": "音訊／影片附頁，已略過",
                    "action": "",
                    "retryable": False,
                }
            )
            return
        date_fallback = (
            row_date(row) if self.broker == "citi" or not row.get("listed_at") else ""
        )
        if self.broker in {"bnp", "sc"}:
            date_fallback = row.get("publication_date") or row_date(row)
        published = verified_date(content, "", date_fallback)
        if self.args.target_date and published != self.args.target_date:
            self.document(row, "skipped", "publication_date_filter")
            self.counts["skipped"] += 1
            return
        if published > self.window["end_date"]:
            raise CrawlFailure("pdf_invalid")
        if (
            not self.args.target_date
            and not row_date(row)
            and published < self.window["start_date"]
        ):
            self.document(row, "skipped", "outside_window")
            self.counts["skipped"] += 1
            return
        if not keyword_matches(row["title"], self.args.keyword):
            self.document(row, "skipped", "keyword_filter")
            self.counts["skipped"] += 1
            return
        digest = hashlib.sha256(content).hexdigest()
        dest = self.root / "downloads" / (digest + ".pdf")
        if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
            temporary = dest.with_suffix(".part")
            temporary.write_bytes(content)
            temporary.replace(dest)
        item = prepare_item(
            self.broker,
            dict(
                path=str(dest),
                title=row["title"],
                published_date=published,
                source_url=safe_url(row.get("href", "")),
                article_id=(
                    row.get("article_id", "")
                    if self.broker in {"bnp", "sc"}
                    else source_identity(self.broker, row.get("href", ""))
                ),
                version=row.get("version", ""),
                **(
                    {
                        "report_type": row.get("report_type", "Research"),
                        "source_section": row.get("source_section", ""),
                    }
                    if self.broker in {"bnp", "sc"}
                    else {}
                ),
                listed_at=row.get("listed_at", ""),
                asset_class=asset_class(row.get("asset_label", "")),
                **(
                    {
                        field: row.get(field, [])
                        for field in (
                            "source_asset_classes",
                            "source_publication_types",
                        )
                    }
                    if self.broker in {"bnp", "sc"}
                    else {}
                ),
                **(
                    {
                        "source_section": row.get("source_section"),
                        "original_format": "pdf",
                    }
                    if self.broker == "citi"
                    else {}
                ),
            ),
        )
        # Verify before checkpointing; the coordinator imports these even on timeout.
        from backend.crawlers.crawler_jobs import validate_artifact

        validate_artifact(self.broker, item)
        if self.broker in {"bnp", "sc"}:
            if self.broker == "sc":
                from backend.crawlers.sc_sources import (
                    merge_classification as merge_taxonomy,
                )
            else:
                from backend.crawlers.bnp_sources import merge_taxonomy

            for existing in self.items:
                if existing["path"] == item["path"]:
                    existing.update(merge_taxonomy(existing, item))
                    item = existing
                    break
        if any(i["path"] == item["path"] for i in self.items):
            self.counts["duplicates"] += 1
            self.document(row, "duplicate", "same_pdf_hash", item)
        else:
            self.items.append(item)
            self.counts["downloaded"] += 1
            self.document(row, "downloaded", item=item)
        self.remember(row, item)
        self.checkpoint()

    def result(self):
        failures = [i for i in self.issues if not i.get("skipped")]
        complete = self.complete and not failures
        status = "success" if complete else "partial" if self.items else "error"
        if failures and failures[0]["code"] == "auth_required" and not self.items:
            status = "needs_login"
        if complete and not self.items:
            status = "no_results"
        message = (
            "檢查完成，沒有新報告"
            if complete and not self.items
            else "更新完成" if complete else "檢查尚未完成；已保留下載成果"
        )
        return dict(
            status=status,
            message=message,
            items=self.items,
            issues=self.issues,
            counts=self.counts,
            coverage_complete=complete,
            window=self.window,
            source_view=HOME_URLS[self.broker],
            live_validation="verified" if complete else "pending",
            stage=self.stage,
            current_report=self.current_report,
            source_records=list(self.source_records.values()),
            documents=list(self.documents.values()),
        )


def excluded_kind(title):
    if re.search(r"\b(podcast|webcast|webinar|video|replay|invitation)\b", title, re.I):
        return "media"
    if re.search(r"\bbrochure\b", title, re.I):
        return "non_research"
    if re.fullmatch(
        r"\s*(?:investor charter|privacy policy|terms of use|important disclosures|disclaimer|analyst directory)\s*",
        title,
        re.I,
    ):
        return "non_research"
    return ""


def asset_class(label):
    label = str(label).strip().lower()
    if re.search(r"equity|equities|股票", label):
        return "equity"
    if re.search(r"fixed income|credit|rates|bond|債券|利率", label):
        return "bond"
    if re.search(r"\bfx\b|foreign exchange|外匯", label):
        return "fx"
    if re.search(r"economic|macro|總經", label):
        return "macro"
    if re.search(r"multi.asset|commodity|commodities|跨資產", label):
        return "multi_asset"
    return "unclassified"


def fetch_playwright_pdf(run, context, page, row, listing_page=None):
    import time

    broker, href = run.broker, row.get("href", "")
    deadline = time.monotonic() + 120

    def download(url):
        from backend.crawlers.sync_state import safe_url

        if time.monotonic() > deadline:
            raise CrawlFailure("timeout")
        run.current_report = dict(title=row["title"], url=safe_url(url))
        run.checkpoint()
        return request_pdf(context, url)

    if broker in {"hsbc", "nomura"} and href:
        content = download(href)
        if content:
            return content
    if broker == "barclays" and href:
        # The homepage establishes membership; the API supplies the PDF without
        # loading each article page.
        pub_id = barclays_pub_id(href)
        for link in barclays_pdf_links(context, pub_id) if pub_id else []:
            content = download(link)
            if content:
                return content
    if not href and broker == "anz":
        return fetch_anz_pdf(run, context, listing_page or page, row)
    if not href:
        raise CrawlFailure("pdf_missing")
    response = page.goto(href, wait_until="domcontentloaded", timeout=45000)
    if response:
        check_response(response)
    if broker == "ms":
        native = page.locator('a[href*="/rendition/pdf/"]').first
        try:
            native.wait_for(state="attached", timeout=20000)
        except Exception as exc:
            if exception_code(exc) != "timeout":
                raise
            text = page.locator("body").text_content(timeout=5000) or ""
            if re.search(
                r"access (?:restricted|denied)|not entitled", text[:2000], re.I
            ):
                raise CrawlFailure("access_denied") from None
            if re.search(r"sign in to|log in to", text[:2000], re.I):
                raise CrawlFailure("auth_required") from None
            raise CrawlFailure("pdf_missing") from None
        pdf_url = native.get_attribute("href", timeout=5000)
        content = download(urljoin(page.url, pdf_url or ""))
        if content:
            return content
        raise CrawlFailure("pdf_missing")
    else:
        page.wait_for_timeout(1200)
    if broker == "nomura":
        try:
            page.locator(
                '#pdf-download-btn, #pdf-download-container a, a[href*=".file"]'
            ).first.wait_for(state="attached", timeout=15000)
        except Exception as exc:
            if exception_code(exc) != "timeout":
                raise
    text = (page.locator("body").text_content(timeout=5000) or "")[:2000]
    if re.search(
        r"no pdf (?:version )?available|pdf (?:version )?(?:is )?not available|html[- ]only|僅提供網頁",
        text,
        re.I,
    ):
        raise CrawlFailure("no_pdf")
    if re.search(
        r"access (?:restricted|denied)|not entitled|not authorized", text, re.I
    ):
        raise CrawlFailure("access_denied")
    if page.locator('input[type="password"]:visible').count() or re.search(
        r"sign in to|log in to", text, re.I
    ):
        raise CrawlFailure("auth_required")
    # Widget/auth/analytics frames are not research content. Their unfinished
    # navigations can block DOM queries for minutes; collect the main document's
    # native links and iframe/embed source URLs instead.
    links = bounded_json(
        page,
        "() => Array.from(document.querySelectorAll('a[href], iframe[src], embed[src], object[data]')).map(e=>e.href||e.src||e.data).filter(Boolean)",
        timeout=5000,
    )
    nomura_links = (
        bounded_json(
            page,
            "() => Array.from(document.querySelectorAll('#pdf-download-btn, #pdf-download-container a')).map(e=>e.href).filter(Boolean)",
            timeout=5000,
        )
        if broker == "nomura"
        else []
    )
    candidates = list(nomura_links)
    for link in links:
        if any(
            s in link.lower()
            for s in [
                ".pdf",
                ".file",
                "/rendition/pdf/",
                "docid=",
                "/file/",
                "download",
            ]
        ):
            candidates.append(urljoin(page.url, link))
        source = parse_qs(urlsplit(link).query).get("src", [])
        candidates.extend(source)
    for link in dict.fromkeys(candidates):
        if broker == "ms" and "/rendition/pdf/" not in link:
            continue
        content = download(link)
        if content:
            return content
    buttons = page.locator(
        'button[aria-label*="pdf" i], button[title*="pdf" i], a[download]'
    ).or_(
        page.get_by_role(
            "button", name=re.compile(r"^(download(?: pdf)?|pdf|下載(?: PDF)?)$", re.I)
        )
    )
    if buttons.count():
        try:
            with page.expect_download(timeout=15000) as download:
                buttons.first.click(timeout=10000)
            path = download.value.path()
            if path and Path(path).read_bytes().startswith(b"%PDF-"):
                return Path(path).read_bytes()
        except Exception as exc:
            if exception_code(exc) not in {"timeout", "internal_error"}:
                raise
    if broker == "anz":
        return fetch_anz_pdf(run, context, listing_page or page, row)
    raise CrawlFailure("pdf_missing")


def fetch_anz_pdf(run, context, page, row):
    """Keep the existing ANZ preview/download flow without a series whitelist."""
    from backend.crawlers.portal_worker import BASE, load_module

    module = load_module("home_anz", BASE / "anz/report_downloader.py")
    # Legacy diagnostics include arbitrary HTML and signed URLs; keep only the
    # structured safe failure returned by this adapter.
    module.dump_page_diagnostics = lambda *a, **k: "未保存登入頁內容"
    config = module.load_config()
    config.update(
        target_titles=[row["title"]],
        output_dir=str(run.root / "downloads"),
        debug_dir=str(run.root / "logs/debug"),
        logs_dir=str(run.root / "logs"),
        run_log_dir=str(run.root / "logs/run"),
        summary_dir=str(run.root / "logs/summary"),
        manifest_path_abs=str(run.root / "state/history.json"),
    )
    module.ensure_dirs(config)
    published = row_date(row)
    if not published:
        raise CrawlFailure("pdf_missing")
    anchor = page.locator(f'a[data-rates-report="{row["element"]}"]')
    match = dict(row, link=anchor, matched_date=published)
    module.get_fresh_match_for_title = lambda *a, **k: match
    import io
    from contextlib import redirect_stdout

    with redirect_stdout(io.StringIO()):
        outcome = module.process_one_match(
            context,
            page,
            config,
            match,
            published,
            {"downloaded": {}},
            False,
            module.expected_date_variants(datetime.fromisoformat(published).date()),
        )
    path = outcome.get("path") or outcome.get("saved_path")
    if not path or not Path(path).is_file():
        raise CrawlFailure("pdf_missing")
    return Path(path).read_bytes()


def process_rows(run, snapshot, fetch):
    from backend.crawlers.portal_worker import keyword_matches

    dates = []
    for row in snapshot["rows"]:
        if row.get("listed_at"):
            run.window["date_basis"] = "listing_or_publication"
        value = row_date(row)
        if value:
            dates.append(value)
        identity = row_identity(run.broker, row) or row["title"] + row.get(
            "context", ""
        )
        key = identity, row.get("version", "")
        if key in run.seen:
            continue
        run.seen.add(key)
        run.counts["discovered"] += 1
        run.document(row, "pending")
        kind = row.get("excluded_kind") or excluded_kind(row["title"])
        if kind:
            run.document(row, "skipped", kind)
            run.counts["skipped"] += 1
            run.issues.append(
                {
                    **issue(
                        run.broker,
                        "listing",
                        "pdf_invalid",
                        title=row["title"],
                        url=row.get("href", ""),
                        skipped=True,
                    ),
                    "code": kind,
                    "message": "非原始研究 PDF，已略過",
                    "action": "",
                    "retryable": False,
                }
            )
            continue
        if not in_window(row, run.window) or not keyword_matches(
            row["title"], run.args.keyword
        ):
            run.counts["skipped"] += 1
            run.document(
                row,
                "skipped",
                (
                    "outside_window"
                    if not in_window(row, run.window)
                    else "keyword_filter"
                ),
            )
            continue
        cached = run.source_records.get(identity)
        if (
            cached
            and (row.get("version") or run.window.get("continuation"))
            and cached.get("version", "") == row.get("version", "")
            and cached.get("signature") == row_signature(row)
        ):
            if not any(i["path"] == cached["item"]["path"] for i in run.items):
                run.items.append(cached["item"])
                run.counts["duplicates"] += 1
            run.document(
                row,
                "duplicate",
                (
                    "verified_official_version"
                    if row.get("version")
                    else "same_frozen_scan"
                ),
                cached["item"],
            )
            run.checkpoint()
            continue
        run.stage = "download"
        from backend.crawlers.sync_state import safe_url

        run.current_report = dict(title=row["title"], url=safe_url(row.get("href", "")))
        run.checkpoint()
        try:
            content = fetch(row)
            run.stage = "validation"
            run.accept(row, content)
        except Exception as exc:
            code = exception_code(exc)
            if code == "internal_error" and isinstance(exc, ValueError):
                code = "pdf_invalid"
            run.problem(
                code,
                row,
                skipped=code in {"access_denied", "no_pdf"},
                http_status=getattr(exc, "http_status", None),
                detail=f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else code}",
            )
            run.document(
                row,
                "skipped" if code in {"access_denied", "no_pdf"} else "failed",
                code,
            )
            run.checkpoint()
            if code in {"auth_required", "rate_limited", "browser_error"}:
                raise CrawlFailure(code) from None
    return dates


def wait_home_snapshot(page, broker, minimum=3, previous_rows=None):
    previous, stable, snapshot = None, 0, None
    for observation in range(30):
        snapshot = bounded_json(page, SNAPSHOT_SCRIPT, broker)
        if snapshot["login"]:
            return snapshot
        signature = tuple((r.get("href"), r["title"]) for r in snapshot["rows"])
        stable = stable + 1 if signature == previous else 0
        previous = signature
        if (
            observation >= minimum
            and stable >= 3
            and (snapshot["rows"] or snapshot["empty"])
            and (previous_rows is None or tuple(sorted(signature)) != previous_rows)
        ):
            return snapshot
        page.wait_for_timeout(1000)
    return snapshot


def run_playwright(run):
    from playwright.sync_api import sync_playwright

    from backend.crawlers.portal_worker import persistent

    with sync_playwright() as pw, persistent(pw, run.root, False) as context:
        page, detail = context.new_page(), context.new_page()
        run.stage = "listing"
        run.checkpoint()
        response = page.goto(
            HOME_URLS[run.broker], wait_until="domcontentloaded", timeout=45000
        )
        if response:
            check_response(response)
        snapshot = wait_home_snapshot(page, run.broker, minimum=10)
        # Select only an actually offered newest-date option, never infer the
        # ordering from a heading such as "LATEST RESEARCH".
        for select in page.locator("select").all():
            options = select.locator("option").evaluate_all(
                "es=>es.map(e=>({label:e.label,value:e.value}))"
            )
            newest = next(
                (
                    o
                    for o in options
                    if re.search(
                        r"newest|most recent|date.*descending|最新", o["label"], re.I
                    )
                ),
                None,
            )
            if newest:
                select.select_option(newest["value"])
                page.wait_for_timeout(1200)
        # Wait for hydration rather than mistaking a JavaScript shell for an empty feed.
        snapshot = wait_home_snapshot(page, run.broker)
        if snapshot["login"]:
            raise CrawlFailure("auth_required")
        selected = "|".join(sorted(snapshot.get("selected", [])))
        run.scope += ":" + selected
        run.window = window_for(
            run.broker, run.scope, run.started, run.args.target_date, run.args.keyword
        )
        run.restore_progress()
        known_pages, followed = set(), set()
        total_seen = set()
        oldest = None
        for _ in range(500):
            if snapshot["login"]:
                raise CrawlFailure("auth_required")
            if not snapshot["rows"] and not snapshot["empty"]:
                raise CrawlFailure("page_changed")
            signature = tuple(
                sorted((r.get("href", ""), r["title"]) for r in snapshot["rows"])
            )
            page_key = (
                page.url,
                snapshot.get("total"),
                snapshot.get("next"),
                signature,
            )
            if page_key in known_pages:
                run.problem("coverage_incomplete", detail="分頁沒有帶來新的研究項目")
                break
            known_pages.add(page_key)
            total_seen.update(signature)
            dates = process_rows(
                run,
                snapshot,
                lambda row: fetch_playwright_pdf(
                    run, context, detail, row, listing_page=page
                ),
            )
            if dates:
                oldest = min([oldest] + dates) if oldest else min(dates)
            run.stage = "pagination"
            boundary = run.args.target_date or run.window["start_date"]
            # Only an observed end/total proves exhaustion; an old featured card
            # does not prove a date boundary for the independently paged feed.
            exhausted = (
                snapshot["end"]
                or snapshot["empty"]
                or (
                    snapshot.get("total") is not None
                    and len(total_seen) >= snapshot["total"]
                )
            )
            dated_boundary = (
                snapshot.get("ordered")
                and len(dates) == len(snapshot["rows"])
                and bool(dates)
                and max(dates) < boundary
            )
            if dated_boundary:
                run.complete = True
                break
            if snapshot["next"]:
                page.locator('[data-rates-next="true"]').first.click(timeout=15000)
                snapshot = wait_home_snapshot(page, run.broker, previous_rows=signature)
                continue
            choices = [
                v
                for v in snapshot["view_all"]
                if v["href"] not in followed
                and urlsplit(v["href"]).netloc == urlsplit(HOME_URLS[run.broker]).netloc
            ]
            # View-all must be visibly associated with the same latest feed.
            choices = [
                v
                for v in choices
                if re.search(
                    r"latest|subscription|research|reports", v["context"], re.I
                )
            ]
            if choices:
                choice = choices[0]
                followed.add(choice["href"])
                if (
                    selected
                    and "subscription" in selected.lower()
                    and "subscription"
                    not in (choice["context"] + choice["href"]).lower()
                ):
                    run.problem(
                        "coverage_incomplete", detail="完整列表未能確認沿用首頁訂閱範圍"
                    )
                    break
                page.goto(choice["href"], wait_until="domcontentloaded", timeout=45000)
                snapshot = wait_home_snapshot(page, run.broker)
                continue
            # An explicitly ended list is complete even when its oldest issue is recent.
            if exhausted:
                run.complete = True
            else:
                run.problem(
                    "coverage_incomplete",
                    detail=f"未找到可驗證的列表結尾；要求回查至 {boundary}；最早可見 {oldest or '未知'}",
                )
            break
        else:
            run.problem("coverage_incomplete", detail="分頁未能確認結束")


def jpm_snapshots(driver):
    snapshots = []

    def visit(path, depth=0):
        snapshot = driver.execute_script(
            "return (" + SNAPSHOT_SCRIPT + ")(arguments[0]);", "jpm"
        )
        snapshot["frame_path"] = path
        snapshots.append(snapshot)
        if depth >= 5:
            return
        for index in range(len(driver.find_elements("tag name", "iframe"))):
            try:
                frame = driver.find_elements("tag name", "iframe")[index]
                driver.switch_to.frame(frame)
                visit(path + [index], depth + 1)
            finally:
                driver.switch_to.parent_frame()

    driver.switch_to.default_content()
    visit([])
    driver.switch_to.default_content()
    return snapshots


def jpm_frame(driver, path):
    driver.switch_to.default_content()
    for index in path:
        driver.switch_to.frame(driver.find_elements("tag name", "iframe")[index])


def wait_jpm_snapshots(driver, minimum=3):
    import time

    previous, stable, snapshots = None, 0, []
    for observation in range(30):
        snapshots = jpm_snapshots(driver)
        if any(s["login"] for s in snapshots):
            break
        signature = tuple(
            (tuple(s["frame_path"]), tuple((r["href"], r["title"]) for r in s["rows"]))
            for s in snapshots
        )
        stable = stable + 1 if signature == previous else 0
        previous = signature
        if (
            observation >= minimum
            and stable >= 3
            and any(s["rows"] or s["empty"] for s in snapshots)
        ):
            break
        time.sleep(1)
    return snapshots


def run_jpm_home(run):
    """Page the feed and checkpoint each original PDF through the existing downloader."""
    import time

    from backend.crawlers.portal_worker import BASE, load_module

    module = load_module("home_jpm", BASE / "jpmorgan/report_downloader.py")
    module.PROFILE_DIR = run.root / "profile"
    module.DOWNLOAD_DIR = run.root / "downloads"
    module.HISTORY_PATH = run.root / "state/jpm_download_history.json"
    module.log = lambda *a: None
    driver = module.build_driver(headless=True)
    try:
        run.stage = "listing"
        driver.get(HOME_URLS["jpm"])
        snapshots = wait_jpm_snapshots(driver, minimum=12)
        selected = "|".join(sorted({v for s in snapshots for v in s["selected"]}))
        run.scope += ":" + selected
        run.window = window_for(
            "jpm", run.scope, run.started, run.args.target_date, run.args.keyword
        )
        run.restore_progress()

        def fetch(row):
            listing_window = driver.current_window_handle
            driver.switch_to.new_window("tab")
            try:
                # Homepage cards concatenate series and subtitle; the article's
                # h1 often contains only the series. Match identity through its
                # official link, then validate the full title against the PDF.
                module.open_article(driver, row["href"], "")
                info = module.current_article_info(driver)
                doc = info.get("doc_id") or source_identity("jpm", row["href"])
                if not re.fullmatch(r"GPS-\d+-\d+", doc):
                    raise CrawlFailure("pdf_missing")
                path = module.try_direct_pdf_download(
                    driver, doc, row_date(row), time.time()
                )
                if path is None:
                    raise CrawlFailure("pdf_missing")
                return Path(path).read_bytes()
            finally:
                driver.close()
                driver.switch_to.window(listing_window)
                driver.switch_to.default_content()

        collected, signatures, followed, per_frame = {}, set(), set(), {}
        for _ in range(500):
            if any(s["login"] for s in snapshots):
                raise CrawlFailure("auth_required")
            relevant = [s for s in snapshots if s["rows"] or s["empty"]]
            if not relevant:
                raise CrawlFailure("page_changed")
            for snapshot in relevant:
                key = tuple(snapshot["frame_path"])
                identities = per_frame.setdefault(key, set())
                for row in snapshot["rows"]:
                    identity = source_identity("jpm", row["href"])
                    collected[identity] = row
                    identities.add(identity)
            process_rows(
                run,
                {"rows": [r for snapshot in relevant for r in snapshot["rows"]]},
                fetch,
            )
            signature = tuple(sorted(collected))
            if signature in signatures:
                run.problem(
                    "coverage_incomplete", detail="JPM 分頁沒有帶來新的研究項目"
                )
                break
            signatures.add(signature)
            run.stage = "pagination"
            boundary = run.args.target_date or run.window["start_date"]
            if all(
                s.get("ordered")
                and s["rows"]
                and all(row_date(r) and row_date(r) < boundary for r in s["rows"])
                for s in relevant
            ):
                run.complete = True
                break
            next_frames = [s for s in relevant if s["next"]]
            if next_frames:
                for snapshot in next_frames:
                    jpm_frame(driver, snapshot["frame_path"])
                    driver.find_element(
                        "css selector", '[data-rates-next="true"]'
                    ).click()
                time.sleep(1.5)
                snapshots = wait_jpm_snapshots(driver, minimum=8)
                continue
            research_home = next((s for s in relevant if s.get("research_home")), None)
            if research_home and "research_home" not in followed:
                followed.add("research_home")
                jpm_frame(driver, research_home["frame_path"])
                handles = set(driver.window_handles)
                driver.find_element(
                    "css selector", '[data-rates-research-home="true"]'
                ).click()
                for _ in range(15):
                    new_handles = set(driver.window_handles) - handles
                    if new_handles:
                        driver.switch_to.window(new_handles.pop())
                        break
                    time.sleep(1)
                time.sleep(3)
                snapshots = wait_jpm_snapshots(driver, minimum=8)
                continue
            choices = [
                v
                for s in relevant
                for v in s["view_all"]
                if v["href"] not in followed
                and urlsplit(v["href"]).netloc == urlsplit(HOME_URLS["jpm"]).netloc
            ]
            if choices:
                followed.add(choices[0]["href"])
                driver.switch_to.default_content()
                driver.get(choices[0]["href"])
                time.sleep(1.5)
                snapshots = wait_jpm_snapshots(driver, minimum=8)
                continue
            run.complete = all(
                s["end"]
                or s["empty"]
                or (
                    s.get("total") is not None
                    and len(per_frame[tuple(s["frame_path"])]) >= s["total"]
                )
                or (
                    s.get("ordered")
                    and s["rows"]
                    and all(row_date(r) and row_date(r) < boundary for r in s["rows"])
                )
                for s in relevant
            )
            if not run.complete:
                run.problem(
                    "coverage_incomplete",
                    detail="JPM 列表未提供可驗證的結尾；仍會處理已發現報告",
                )
            break
        else:
            run.problem("coverage_incomplete", detail="JPM 分頁未能確認結束")

    finally:
        driver.quit()


def run_home(broker, root, args):
    run = HomeRun(broker, root, args)
    try:
        if broker == "jpm":
            run_jpm_home(run)
        elif broker == "bofa":
            from backend.crawlers.bofa_reports import run_bofa

            run_bofa(run)
        elif broker == "citi":
            from backend.crawlers.citi_reports import run_citi

            run_citi(run)
        elif broker == "bnp":
            from backend.crawlers.bnp_reports import run_bnp

            run_bnp(run)
        elif broker == "sc":
            from backend.crawlers.sc_reports import run_sc

            run_sc(run)
        else:
            run_playwright(run)
    except Exception as exc:
        code = exception_code(exc)
        if not any(i["code"] == code and not i.get("skipped") for i in run.issues):
            run.problem(
                code,
                http_status=getattr(exc, "http_status", None),
                detail=exception_detail(exc),
            )
    run.checkpoint()
    return run.result()


def login_home(broker, root):
    """A visible, broker-owned browser; never borrow an Edge/Chrome profile."""
    import time

    try:
        if broker == "bofa":
            from backend.crawlers.bofa_reports import login_bofa

            return login_bofa(root)
        if broker == "citi":
            from backend.crawlers.citi_reports import login_citi

            return login_citi(root)
        if broker == "bnp":
            from backend.crawlers.bnp_reports import login_bnp

            return login_bnp(root)
        if broker == "sc":
            from backend.crawlers.sc_reports import login_sc

            return login_sc(root)
        if broker == "jpm":
            from backend.crawlers.portal_worker import BASE, load_module

            module = load_module(
                "login_home_jpm", BASE / "jpmorgan/report_downloader.py"
            )
            module.PROFILE_DIR = Path(root) / "profile"
            module.log = lambda *a: None
            driver = module.build_driver()
            try:
                driver.get(HOME_URLS[broker])
                until = time.monotonic() + 180
                while time.monotonic() < until:
                    snapshot = driver.execute_script(
                        "return (" + SNAPSHOT_SCRIPT + ")(arguments[0]);", broker
                    )
                    if not snapshot["password"] and (
                        snapshot["rows"] or snapshot["authenticated"]
                    ):
                        return dict(
                            status="success",
                            message="登入狀態已保存，請按重試更新研究報告",
                            items=[],
                            issues=[],
                        )
                    time.sleep(1)
            finally:
                driver.quit()
        else:
            from playwright.sync_api import sync_playwright

            from backend.crawlers.portal_worker import persistent

            with sync_playwright() as pw, persistent(pw, Path(root), True) as context:
                page = context.new_page()
                response = page.goto(
                    HOME_URLS[broker], wait_until="domcontentloaded", timeout=45000
                )
                if response:
                    check_response(response)
                until = time.monotonic() + 180
                while time.monotonic() < until:
                    snapshot = page.evaluate(SNAPSHOT_SCRIPT, broker)
                    if not snapshot["password"] and (
                        snapshot["rows"] or snapshot["authenticated"]
                    ):
                        return dict(
                            status="success",
                            message="登入狀態已保存，請按重試更新研究報告",
                            items=[],
                            issues=[],
                        )
                    page.wait_for_timeout(1000)
        failure = issue(
            broker,
            "login",
            "auth_required",
            detail="登入視窗等待180秒後尚未確認研究列表",
        )
    except Exception as exc:
        failure = issue(
            broker,
            "login",
            exception_code(exc),
            detail=exception_detail(exc),
            http_status=getattr(exc, "http_status", None),
        )
    return dict(
        status="needs_login" if failure["code"] == "auth_required" else "error",
        message=failure["message"],
        items=[],
        issues=[failure],
    )
