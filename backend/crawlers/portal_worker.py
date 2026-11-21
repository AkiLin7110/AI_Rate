"""Isolated adapters for the existing downloaders; writes a per-run result only."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.runtime import browser_launch_options
from backend.settings import DATA_DIR, ROOT, SHARED_DB

BASE = ROOT / "integrations" / "brokers"
PORTALS = {
    "barclays": "https://live.barcap.com/",
    "hsbc": "https://www.research.hsbc.com/ibcom/",
}

# Series labels classify research; homepage membership determines live scope.
REPORT_SERIES = {
    "barclays": {
        "daily": (
            "money markets",
            "rates strategy",
            "economic research",
            "market strategy",
        ),
        "weekly": ("weekly", "week ahead", "chart of the week"),
    },
    "jpm": {
        "daily": ("daily economic brief", "us treasury market daily"),
        "weekly": ("global data watch", "weekly prospects", "week ahead", "weekly"),
    },
    "ms": {
        "daily": ("global macro commentary", "morning", "daily"),
        "weekly": ("sunday start", "weekly", "week ahead"),
    },
    "nomura": {
        "daily": ("us daily commentary", "daily"),
        "weekly": ("weekly", "week ahead", "week in review"),
    },
    "anz": {
        "daily": ("australian morning focus", "nz morning focus"),
        "weekly": ("weekly", "week ahead"),
    },
    "hsbc": {
        "daily": ("precious metals daily", "daily", "morning", "day ahead"),
        "weekly": ("weekly", "week ahead", "week in review"),
    },
}

EXCLUDED_REPORT_TERMS = (
    "investor charter",
    "compliance",
    "disclosure",
    "disclaimer",
    "terms of use",
    "privacy",
    "prospectus",
    "grievance",
    "corporate access",
    "analyst access",
    "webinar",
    "replay",
    "invitation",
    "invite",
    "reminder",
    "directory",
    "starting soon",
    "webcast",
    "survey - please vote",
)
MACRO_RATES_TERMS = (
    "macro",
    "economic",
    "economics",
    "rates",
    "treasury",
    "fixed income",
    "money market",
    "central bank",
    "inflation",
    "fx",
    "foreign exchange",
    "government bond",
    "sovereign",
    "credit",
    "morning focus",
    "market strategy",
)


def normalize_date(raw):
    """Return YYYY-MM-DD for common portal date values."""
    value = str(raw or "").strip()
    if not value:
        return ""
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", value)
    if iso:
        try:
            return date.fromisoformat(iso.group(1)).isoformat()
        except ValueError:
            return ""
    cleaned = re.sub(r"\s+", " ", value).strip()
    for fmt in (
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d-%b-%Y",
        "%d-%b-%y",
        "%B %d %Y",
        "%b %d %Y",
        "%m/%d/%Y",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def report_cadence(broker, title):
    """Classify an approved recurring publication as daily or weekly."""
    lowered = re.sub(r"\s+", " ", str(title or "")).strip().lower()
    if not lowered or any(term in lowered for term in EXCLUDED_REPORT_TERMS):
        return ""
    if broker == "bofa":
        from backend.crawlers.bofa_series import series_name

        return "weekly" if series_name(title) == "Global FX Weekly" else ""
    if broker == "ms" and re.match(r"^[a-z]+\s+\d{1,2}:", lowered):
        # Global Macro Commentary issues use headlines such as
        # "September 21: Oil Reprieve Lifts Risk".
        return "daily"
    series = REPORT_SERIES.get(broker, {})
    if any(term in lowered for term in series.get("weekly", ())):
        return "weekly"
    if any(term in lowered for term in series.get("daily", ())):
        return "daily"
    return ""


def is_relevant_report(broker, title, keyword=""):
    lowered = re.sub(r"\s+", " ", str(title or "")).strip().lower()
    if not lowered or any(term in lowered for term in EXCLUDED_REPORT_TERMS):
        return False
    if keyword and not keyword_matches(title, keyword):
        return False
    if broker == "bofa":
        from backend.crawlers.bofa_series import series_name

        return bool(series_name(title))
    # Series/cadence classify research; they must never define its eligibility.
    return True


def date_in_scope(raw_date, target_date="", today=None, lookback_days=14):
    published = normalize_date(raw_date)
    if target_date:
        return published == target_date
    if not published:
        return True  # PDFs receive a second date check after download.
    current = today or date.today()
    try:
        candidate = date.fromisoformat(published)
    except ValueError:
        return False
    return current - timedelta(days=lookback_days) <= candidate <= current


def prepare_item(broker, item):
    item = dict(item)
    item["published_date"] = normalize_date(item.get("published_date"))
    if broker == "citi":
        from backend.crawlers.citi_sources import classify

        item = classify(item)
    if broker == "bnp":
        from backend.crawlers.bnp_sources import classify

        item = classify(item)
    if broker == "sc":
        from backend.crawlers.sc_sources import classify

        item = classify(item)
    cadence = item.get("cadence") or report_cadence(broker, item.get("title", ""))
    if broker == "bofa":
        from backend.crawlers.bofa_series import SERIES, series_name

        name = series_name(item.get("title"))
        if not name:
            raise ValueError("BofA 僅收錄 Liquid Insight 與 Global FX Weekly")
        item["asset_class"] = SERIES[name]
        cadence = "weekly" if name == "Global FX Weekly" else ""
    item["cadence"] = cadence
    if (
        broker not in {"bofa", "citi", "bnp", "sc"}
        and "precious metals" in item.get("title", "").lower()
    ):
        item["asset_class"] = "multi_asset"
    item["report_tier"] = "weekly" if cadence == "weekly" else "regular"
    item["tags"] = ", ".join(filter(None, (broker, cadence)))
    return item


def date_from_text(text):
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    patterns = (
        r"\b(20\d{2}-\d{2}-\d{2})\b",
        r"\b(\d{1,2}-[A-Za-z]{3}-\d{2,4})\b",
        r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+20\d{2})\b",
        r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+20\d{2})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, value, re.I)
        if match:
            parsed = normalize_date(match.group(1))
            if parsed:
                return parsed
    return ""


def load_module(name, path):
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_json(path, default):
    return (
        json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default
    )


def paths(broker):
    root = DATA_DIR / "crawlers" / broker
    root.mkdir(parents=True, exist_ok=True)
    for child in ["downloads", "logs", "state", "profile"]:
        (root / child).mkdir(exist_ok=True)
    return root


def _source_identity(broker, url):
    """Return a stable publication identity while discarding tracking only."""
    value = str(url or "").strip()
    if not value:
        return ""
    parsed = urlsplit(value)
    if broker == "sc":
        from backend.crawlers.sc_sources import public_url

        return public_url(value)
    if broker == "citi":
        from backend.crawlers.citi_sources import public_url

        return public_url(value)
    if broker == "bofa":
        from backend.crawlers.bofa_series import public_report_url

        return public_report_url(value)
    if broker in {"ms", "nomura"}:
        query = ""
    else:
        query = urlencode(
            sorted(
                (key, val)
                for key, val in parse_qsl(parsed.query, keep_blank_values=True)
                if not key.lower().startswith("utm_")
                and key.lower() not in {"ch", "cid", "source"}
            )
        )
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            query,
            "",
        )
    )


def _valid_local_pdf(path):
    try:
        if not path.is_file() or path.stat().st_size <= 100:
            return False
        with path.open("rb") as handle:
            return handle.read(5) == b"%PDF-"
    except OSError:
        return False


def downloaded_report_index(broker, root, database_path=None, reports_dir=None):
    """Index reports whose validated local PDF still exists.

    Inventory protects the download directory; the database protects reports
    already promoted to the dashboard. Missing files are deliberately not
    treated as downloaded so a later run can repair them.
    """
    sources, issues = set(), set()

    def remember(source_url, title, published_date, path):
        if not _valid_local_pdf(Path(path)):
            return
        source = _source_identity(broker, source_url)
        if source:
            sources.add(source)
        normalized_title = re.sub(r"\s+", " ", str(title or "")).strip().lower()
        published = normalize_date(published_date)
        if normalized_title and published:
            issues.add((normalized_title, published))

    inventory = read_json(Path(root) / "inventory.json", {})
    for item in inventory.get("items", []):
        remember(
            item.get("source_url"),
            item.get("title"),
            item.get("published_date"),
            item.get("path", ""),
        )

    db_path = Path(database_path) if database_path else SHARED_DB
    upload_dir = Path(reports_dir) if reports_dir else DATA_DIR / "uploads" / "reports"
    try:
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute(
                "SELECT source_url,title,published_date,pdf_filename FROM reports WHERE id LIKE ?",
                (f"download-{broker}-%",),
            ).fetchall()
        for source_url, title, published_date, filename in rows:
            if filename:
                remember(
                    source_url, title, published_date, upload_dir / Path(filename).name
                )
    except (sqlite3.Error, OSError):
        pass
    return {"sources": sources, "issues": issues}


def was_report_downloaded(index, broker, source_url="", title="", published_date=""):
    source = _source_identity(broker, source_url)
    if source and source in index["sources"]:
        return True
    normalized_title = re.sub(r"\s+", " ", str(title or "")).strip().lower()
    published = normalize_date(published_date)
    return bool(
        normalized_title
        and published
        and (normalized_title, published) in index["issues"]
    )


@contextmanager
def persistent(
    playwright, root, login, *, browser_options=None, profile_name="profile"
):
    # Explicitly persist session cookies too; Chrome profile alone can discard
    # cookies without an expiry when the browser closes.
    state_path = root / "state/browser-state.json"
    state = read_json(state_path, {})
    context = playwright.chromium.launch_persistent_context(
        str(root / profile_name),
        **(browser_options or browser_launch_options()),
        headless=not login,
        accept_downloads=True,
    )
    try:
        context.add_cookies(state.get("cookies", []))
        if state.get("origins"):
            context.add_init_script(
                "const savedOrigins = "
                + json.dumps(state["origins"])
                + "; for (const o of savedOrigins) { if (location.origin === o.origin) { for (const v of o.localStorage || []) localStorage.setItem(v.name,v.value); }}"
            )
        yield context
    finally:
        try:
            context.storage_state(path=str(state_path))
            state_path.chmod(0o600)
        finally:
            context.close()


def run_existing(broker, root, args):
    from playwright.sync_api import sync_playwright

    if broker in ("ms", "nomura") and args.mode == "live":
        from backend.crawlers.recurring_reports import run_recurring

        return run_recurring(broker, root, args)
    if broker in ("ms", "nomura"):
        folder = "morgan_stanley" if broker == "ms" else "nomura"
        filename = "report_downloader.py"
        m = load_module("adapter_" + broker, BASE / folder / filename)
        config = m.load_config()
        config.update(
            download_dir=str(root / "downloads"),
            log_dir=str(root / "logs"),
            state_dir=str(root / "state"),
            user_data_dir=str(root / "profile"),
            history_file=str(root / "state/history.json"),
            session_init_timeout_ms=180000,
        )
        m.ensure_dirs(config)
        target = (
            date.fromisoformat(args.target_date)
            if args.target_date
            else m.get_previous_business_day()
        )
        if broker == "ms":
            m.get_previous_business_day = lambda *a: target
        with sync_playwright() as pw:
            with persistent(pw, root, args.mode == "login") as ctx:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                if not m.ensure_session_ready(
                    page, config, init_session=args.mode == "login"
                ):
                    return "needs_login", "請在登入模式完成券商驗證。", []
                if args.mode == "login":
                    return "success", "登入狀態已保存。", []
    if broker == "anz":
        m = load_module("adapter_anz", BASE / "anz/report_downloader.py")
        config = m.load_config()
        config.update(
            storage_state_path_abs=str(root / "state/storage.json"),
            logs_dir=str(root / "logs"),
            debug_dir=str(root / "logs/debug"),
            run_log_dir=str(root / "logs/run"),
            summary_dir=str(root / "logs/summary"),
            output_dir=str(root / "downloads"),
            manifest_path_abs=str(root / "state/history.json"),
        )
        m.ensure_dirs(config)
        target = m.get_today_in_taipei(args.target_date or None)
        with sync_playwright() as pw:
            with persistent(pw, root, args.mode == "login") as ctx:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(config["search_url"], wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                if args.mode == "login":
                    import time

                    until = time.monotonic() + 180
                    while time.monotonic() < until:
                        if m.validate_logged_in_results_page(page, config).ok:
                            return "success", "登入狀態已保存。", []
                        page.wait_for_timeout(1000)
                    return "needs_login", "登入尚未完成。", []
                if not m.validate_logged_in_results_page(page, config).ok:
                    return "needs_login", "ANZ 登入已過期或尚未建立。", []
                # Search daily and weekly families. Weekly issues can be several
                # days old, so live mode scans a 14-day publication window.
                config.setdefault(
                    "target_titles",
                    [
                        "Australian Morning Focus",
                        "NZ Morning Focus",
                        "ANZ Weekly",
                        "ANZ Research Weekly",
                        "About the Week Ahead",
                        "New Zealand Weekly Focus",
                    ],
                )
                search_terms = (
                    [args.keyword]
                    if args.keyword
                    else config.get(
                        "search_terms", ["morning focus", "weekly", "week ahead"]
                    )
                )
                days = (
                    [target]
                    if args.target_date
                    else [target - timedelta(days=i) for i in range(14)]
                )
                variants_by_date = {
                    variant.lower(): d.isoformat()
                    for d in days
                    for variant in m.expected_date_variants(d)
                }
                variants = list(variants_by_date)
                matches = []
                base_url = config["search_url"].split("?")[0]
                from urllib.parse import quote_plus

                for term in search_terms:
                    url = f"{base_url}?search={quote_plus(term)}"
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_timeout(1800)
                    for match in m.find_matching_results(page, config, variants):
                        if not match.get("matched_date") or not is_relevant_report(
                            "anz", match["title"], args.keyword
                        ):
                            continue
                        match = dict(
                            match,
                            search_url=url,
                            published_date=variants_by_date.get(
                                match["matched_date"].lower(), ""
                            ),
                        )
                        matches.append(match)
                unique_matches = {}
                for match in matches:
                    unique_matches[(match["title"], match["published_date"])] = match
                matches = list(unique_matches.values())
                manifest = m.load_manifest(config)
                downloaded = downloaded_report_index("anz", root)
                records, failures, skipped, failure_details = [], 0, 0, []
                for match in matches:
                    try:
                        published = match["published_date"]
                        source_url = match.get("href") or match["search_url"]
                        if was_report_downloaded(
                            downloaded, "anz", source_url, match["title"], published
                        ):
                            skipped += 1
                            continue
                        match_variants = m.expected_date_variants(
                            date.fromisoformat(published)
                        )
                        page.goto(match["search_url"], wait_until="domcontentloaded")
                        page.wait_for_timeout(2500)
                        fresh = [
                            r
                            for r in m.find_matching_results(
                                page, config, match_variants
                            )
                            if r.get("matched_date") and r["title"] == match["title"]
                        ]
                        if not fresh:
                            failures += 1
                            failure_details.append(
                                f"{match['title']} {published}: 搜尋結果重開後找不到同一期報告"
                            )
                            continue
                        outcome = m.process_one_match(
                            ctx,
                            page,
                            config,
                            fresh[0],
                            published,
                            manifest,
                            True,
                            match_variants,
                        )
                        if outcome.get("status") == "failed":
                            failure_details.append(
                                f"{match['title']} {published}: {outcome.get('reason', 'PDF 下載失敗')}"
                            )
                        m.save_manifest(config, manifest)
                    except Exception as exc:
                        failures += 1
                        failure_details.append(
                            f"{match['title']} {match['published_date']}: {type(exc).__name__}: {str(exc).splitlines()[0][:140]}"
                        )
                        continue
                    entry = manifest.get("downloaded", {}).get(
                        m.make_report_key(match["title"], match["published_date"]), {}
                    )
                    if entry.get("path"):
                        records.append(
                            prepare_item(
                                "anz",
                                dict(
                                    path=entry["path"],
                                    title=match["title"],
                                    published_date=match["published_date"],
                                    source_url=match.get("href") or match["search_url"],
                                ),
                            )
                        )
                    else:
                        failures += 1
                message = f"下載紀錄 {len(records)} 篇，略過已下載 {skipped} 篇，失敗 {failures} 篇。"
                if failure_details:
                    message += " " + "；".join(failure_details[:3])
                return (
                    (
                        "partial"
                        if failures and records
                        else (
                            "error"
                            if failures
                            else "success" if records else "no_results"
                        )
                    ),
                    message,
                    records,
                )
    raise ValueError(broker)


def keyword_matches(title, keyword):
    return not keyword or any(
        k.strip().lower() in title.lower() for k in keyword.split(",") if k.strip()
    )


def run_jpm(root, args):
    # Legacy downloader now obtains local paths from this explicitly scoped env.
    m = load_module(
        "adapter_jpm",
        BASE / "jpmorgan/report_downloader.py",
    )
    if args.mode == "login":
        import time

        driver = m.build_driver()
        try:
            driver.get(m.ARTICLE_URL)
            until = time.monotonic() + 180
            while time.monotonic() < until:
                if (
                    "Daily Economic Brief" in driver.title
                    or "Daily Economic Brief"
                    in driver.find_element("tag name", "body").text
                ):
                    return "success", "登入狀態已保存。", []
                time.sleep(1)
            return "needs_login", "登入尚未完成。", []
        finally:
            driver.quit()
    from backend.crawlers.recurring_reports import run_jpm_recurring

    return run_jpm_recurring(m, root, args)


def pdf_publication_date(content):
    """Only use an explicit date line, never a date merely mentioned in prose."""
    import io
    import re

    from pypdf import PdfReader

    text = PdfReader(io.BytesIO(content)).pages[0].extract_text() or ""
    # Only the cover/header is evidence; never scan a prose date in the body.
    for line in text.splitlines():
        line = line.strip().replace("\xa0", " ")
        line = re.sub(r"^(?:Published|Released|Date)\s*:\s*", "", line, flags=re.I)
        line = re.sub(
            r"\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?\s*(?:GMT|UTC|EST|EDT)?$",
            "",
            line,
            flags=re.I,
        )
        if re.match(r"^\d{4}-\d{2}-\d{2}", line) and not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", line
        ):
            continue
        parsed = normalize_date(line)
        if parsed:
            return parsed
        # CitiFX Quant prints its cover date at the right of the series header.
        # Match only that branded header, never a date mentioned in prose.
        if "CitiFX Quant" in text[:200] and line.startswith("Market Commentary |"):
            header_date = re.search(r"\s{2,}(\d{1,2} [A-Za-z]+ 20\d{2})$", line)
            if header_date:
                parsed = normalize_date(header_date.group(1))
                if parsed:
                    return parsed
    return ""


def run_barclays(ctx, page, root, args):
    """Native authenticated Barclays REST API extractor with real PDF downloads."""
    import hashlib
    import time

    search_url = "https://live.barcap.com/RSX/content-archive/v1/REST/publication/search?responseDetailLevel=STANDARD&pageSize=100"

    def check_auth():
        try:
            r = ctx.request.get(search_url, timeout=15000)
            if r.ok:
                j = (
                    r.json()
                    if r.headers.get("content-type", "").startswith("application/json")
                    else {}
                )
                return bool(j.get("data", {}).get("publications"))
        except Exception:
            pass
        return False

    if args.mode == "login":
        until = time.monotonic() + 180
        page.goto(
            "https://live.barcap.com/", wait_until="domcontentloaded", timeout=45000
        )
        while time.monotonic() < until:
            if check_auth():
                return "success", "登入狀態已保存。", []
            page.wait_for_timeout(1000)
        return "needs_login", "登入尚未完成。", []

    if not check_auth():
        page.goto(
            "https://live.barcap.com/", wait_until="domcontentloaded", timeout=45000
        )
        page.wait_for_timeout(3000)
        if not check_auth():
            return "needs_login", "未進入已登入的研究列表，請執行登入模式。", []

    resp = ctx.request.get(search_url, timeout=30000)
    data = resp.json() if resp.ok else {}
    pubs = data.get("data", {}).get("publications", [])
    downloaded = downloaded_report_index("barclays", root)
    items, failures, skipped = [], 0, 0
    seen = set()

    for p in pubs:
        basic = p.get("basicInfo", {})
        pub_id = basic.get("pubId")
        if not pub_id or pub_id in seen:
            continue
        seen.add(pub_id)
        pub_date = normalize_date(basic.get("pubDate"))
        titles = p.get("titles", [])
        title = (titles[0].get("value") if titles else "Barclays Research").strip()

        if not is_relevant_report("barclays", title, args.keyword):
            continue
        if not date_in_scope(pub_date, args.target_date):
            continue

        docs = p.get("documents", [])
        pdf_doc = next(
            (d for d in docs if d.get("mediaType") == "application/pdf"), None
        )
        if not pdf_doc or not pdf_doc.get("docId"):
            failures += 1
            continue

        doc_id = pdf_doc["docId"]
        pdf_url = f"https://live.barcap.com/PRC/servlets/dv.search?docID={doc_id}"
        source_url = f"https://live.barcap.com/BU/research/content/publication-viewer?pubId={pub_id}"
        if was_report_downloaded(downloaded, "barclays", source_url, title, pub_date):
            skipped += 1
            continue
        pdf_resp = ctx.request.get(pdf_url, timeout=45000)
        content = pdf_resp.body()
        if not pdf_resp.ok or not content.startswith(b"%PDF-"):
            failures += 1
            continue

        dest = root / "downloads" / f"{hashlib.sha256(content).hexdigest()}.pdf"
        if not dest.exists():
            dest.write_bytes(content)
        items.append(
            prepare_item(
                "barclays",
                dict(
                    path=str(dest),
                    title=title,
                    published_date=pub_date or pdf_publication_date(content),
                    source_url=source_url,
                ),
            )
        )

    return (
        (
            "partial"
            if failures and items
            else "error" if failures else "success" if items else "no_results"
        ),
        f"取得 {len(items)} 份 PDF，略過已下載 {skipped} 份，失敗 {failures}。",
        items,
    )


def run_portal(broker, root, args):
    """Authenticated portal discovery. Never print a web page as a PDF."""
    import hashlib
    import time
    from urllib.parse import urljoin, urlparse

    from playwright.sync_api import sync_playwright

    if broker == "barclays":
        with sync_playwright() as pw:
            with persistent(pw, root, args.mode == "login") as ctx:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                return run_barclays(ctx, page, root, args)
    if broker == "hsbc" and args.mode == "live":
        from backend.crawlers.recurring_reports import run_recurring

        return run_recurring(broker, root, args)
    config = read_json(root / "config.json", {})
    defaults = {
        "barclays": 'a[href*="publication-viewer"], a[href*="/go/publications/"], a[href$=".pdf"]',
        "hsbc": 'a[href*="/R/"], a[href$=".pdf"], a[href*="/report/"]',
    }
    config.setdefault("report_selector", defaults[broker])
    config.setdefault("ready_selector", config["report_selector"])
    portal = config.get("portal_url", PORTALS[broker])
    if urlparse(portal).scheme != "https":
        raise ValueError("portal_url must use HTTPS")
    with sync_playwright() as pw:
        with persistent(pw, root, args.mode == "login") as ctx:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(portal, wait_until="domcontentloaded", timeout=45000)
            ready_selector = config.get("ready_selector")

            def ready():
                if (
                    page.locator(
                        'input[type=password]:visible, input[name*="pass" i]:visible, #username:visible, input[name*="user" i]:visible'
                    ).count()
                    > 0
                ):
                    return False
                title = page.title().lower()
                if (
                    "login" in title
                    or "sign in" in title
                    or "登入" in title
                    or "404" in title
                ):
                    return False
                cur_url = page.url.lower()
                if "login" in cur_url or "404" in cur_url or "notfound" in cur_url:
                    return False
                if ready_selector and page.locator(ready_selector).count():
                    return True
                if (
                    page.locator(
                        'header, nav, input[type=search], a[href*="logout" i], a[href*="signout" i]'
                    ).count()
                    > 0
                ):
                    return True
                return False

            if args.mode == "login":
                until = time.monotonic() + 180
                while time.monotonic() < until:
                    if ready():
                        return "success", "登入狀態已保存。", []
                    page.wait_for_timeout(1000)
                return (
                    "needs_configuration" if not ready_selector else "needs_login",
                    (
                        "登入視窗已關閉；需設定可辨認研究列表的 ready_selector，才能確認登入完成。"
                        if not ready_selector
                        else "登入尚未完成。"
                    ),
                    [],
                )
            if not ready_selector:
                return (
                    "needs_configuration",
                    "請先設定研究列表 ready_selector 與 report_selector，完成入口驗證。",
                    [],
                )
            if not ready():
                return "needs_login", "未進入已登入的研究列表，請先執行登入模式。", []
            if not config.get("report_selector"):
                return "needs_configuration", "請設定研究報告連結 report_selector。", []
            candidates = page.locator(config["report_selector"]).evaluate_all("""
                els => els.map(e => {
                  let node = e, context = '';
                  for (let i=0; i<5 && node; i++, node=node.parentElement) {
                    const value = (node.innerText || '').trim();
                    if (value.length > context.length && value.length < 1200) context = value;
                  }
                  return {title:(e.innerText || e.getAttribute('title') || e.getAttribute('aria-label') || '').trim(),
                          href:e.href, date:e.getAttribute('data-date') || '', context};
                })
            """)
            downloaded = downloaded_report_index(broker, root)
            items, failures, skipped = [], 0, 0
            seen = set()
            for row in candidates[:50]:
                try:
                    if not row.get("href") or row["href"] in seen:
                        continue
                    seen.add(row["href"])
                    title = re.sub(r"\s+", " ", row.get("title") or "").strip()
                    if not is_relevant_report(broker, title, args.keyword):
                        continue
                    row_date = normalize_date(row.get("date")) or date_from_text(
                        row.get("context")
                    )
                    if not date_in_scope(row_date, args.target_date):
                        continue
                    url = urljoin(page.url, row.get("href") or "")
                    if urlparse(url).scheme != "https":
                        continue
                    if was_report_downloaded(downloaded, broker, url, title, row_date):
                        skipped += 1
                        continue
                    response = ctx.request.get(url, timeout=30000)
                    content = response.body()
                    if not response.ok or not content.startswith(b"%PDF-"):
                        # Visit article to discover its real PDF link; no print fallback.
                        page.goto(url, wait_until="domcontentloaded")
                        link = page.locator(
                            config.get(
                                "pdf_selector", 'a[href*=".pdf"], a[href*="download" i]'
                            )
                        ).first
                        if not link.count():
                            failures += 1
                            continue
                        pdf_url = urljoin(page.url, link.get_attribute("href") or "")
                        if urlparse(pdf_url).scheme != "https":
                            failures += 1
                            continue
                        response = ctx.request.get(pdf_url, timeout=30000)
                        content = response.body()
                    if not response.ok or not content.startswith(b"%PDF-"):
                        failures += 1
                        continue
                    published = row_date or pdf_publication_date(content)
                    if not date_in_scope(published, args.target_date):
                        continue
                    path = (
                        root
                        / "downloads"
                        / (hashlib.sha256(content).hexdigest() + ".pdf")
                    )
                    if not path.exists():
                        path.write_bytes(content)
                    items.append(
                        prepare_item(
                            broker,
                            dict(
                                path=str(path),
                                title=title,
                                published_date=published,
                                source_url=url,
                            ),
                        )
                    )
                except Exception:
                    failures += 1
                    continue
            return (
                (
                    "partial"
                    if failures and items
                    else (
                        "error"
                        if failures and not items
                        else "success" if items else "no_results"
                    )
                ),
                f"下載紀錄 {len(items)} 篇，略過已下載 {skipped} 篇，失敗 {failures} 篇。",
                items,
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--broker", required=True)
    parser.add_argument("--mode", choices=["live", "login"], default="live")
    parser.add_argument("--keyword", default="")
    parser.add_argument("--target-date", default="")
    parser.add_argument("--result", required=True)
    parser.add_argument("--exit-with-parent", action="store_true")
    args = parser.parse_args()
    if args.exit_with_parent:
        from backend.processes import exit_when_parent_closes_stdin

        exit_when_parent_closes_stdin()
    result = dict(status="error", message="下載器未完成", items=[])
    try:
        root = paths(args.broker)
        if args.mode == "live":
            from backend.crawlers.home_reports import run_home

            result = run_home(args.broker, root, args)
            Path(args.result).write_text(
                json.dumps(result, ensure_ascii=False), encoding="utf-8"
            )
            return 0 if result["status"] in ("success", "no_results", "partial") else 1
        if args.mode == "login":
            from backend.crawlers.home_reports import login_home

            result = login_home(args.broker, root)
            Path(args.result).write_text(
                json.dumps(result, ensure_ascii=False), encoding="utf-8"
            )
            return 0 if result["status"] == "success" else 1
    except ModuleNotFoundError:
        from backend.crawlers.sync_state import issue

        result.update(
            status="needs_dependency",
            message="缺少爬蟲套件",
            issues=[issue(args.broker, "browser", "dependency_missing")],
        )
    except Exception as exc:
        from backend.crawlers.sync_state import exception_code, exception_detail, issue

        failure = issue(
            args.broker, "login", exception_code(exc), detail=exception_detail(exc)
        )
        result.update(
            status="error",
            message=failure["message"],
            issues=[failure],
        )
    Path(args.result).write_text(
        json.dumps(result, ensure_ascii=False), encoding="utf-8"
    )
    return 0 if result["status"] in ("success", "no_results", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
