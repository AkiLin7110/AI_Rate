"""Source-linked research hypotheses, with conservative point-in-time filtering."""

import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

from backend.research.consensus_analysis import market_for
from backend.research.pdf_validation import report_pdf_matches
from backend.settings import DATA_DIR, SHARED_DB

FACTORS = {
    "央行政策／利率路徑": r"central bank|\bfed\b|\becb\b|\bboe\b|policy|rate cuts?|rate hikes?|央行|降息|升息",
    "通膨／薪資": r"inflation|\bcpi\b|\bpce\b|wages?|通膨|薪資",
    "成長／就業": r"growth|recession|\bgdp\b|employment|payroll|成長|就業|衰退",
    "供給／期限溢價": r"issuance|auction|bond supply|term premium|fiscal deficit|發債|標售|期限溢價",
    "流動性／資金流": r"liquidity|funding|flows?|positioning|流動性|資金流|融資",
    "信用／獲利": r"default|downgrade|credit risk|earnings|profits?|違約|獲利|評級",
}
ASSET_TERMS = {
    "yield": r"yield|rates?|duration|treasur|gilt|bund|\bois\b|\birs\b|利率|公債|殖利率",
    "curve": r"curve|steepen|flatten|\d+s\d+s|曲線|趨陡|趨平",
    "cross_country": r"spread|relative|versus|\bvs\b|利差|相對",
    "swap_spread": r"swap spread|swap-spread|asset.swap|交換利差",
    "equity": r"equities|equity|stocks?|earnings|股市|股票|獲利",
    "fx": r"\bfx\b|currenc|exchange rate|dollar|euro|sterling|匯率|美元|歐元|英鎊",
    "fx_swap": r"fx swaps?|foreign.exchange swaps?|forward points?|swap points?|遠期點|外匯交換|換匯點|遠期匯率",
    "credit": r"credit|\boas\b|\bcds\b|default|corporate bond|信用|違約|公司債",
}
DURATION = r"persist|structural|temporary|transitory|one.off|until|remain|continue|持續|結構性|暫時|一次性|直到|消退"


def _day(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _normalized(text):
    return re.sub(r"\s+", "", text).casefold()


def original_excerpt(row, uploads, page_cache=None):
    """Only expose text that can actually be located in an available original PDF."""
    from pypdf import PdfReader

    filename = str(row.get("pdf_filename") or "")
    if not filename or Path(filename).name != filename:
        return None
    path = Path(uploads) / filename
    try:
        quote = str(row.get("original_paragraph") or "").strip().rstrip("…")
        if len(quote) < 32:
            return None
        cache = page_cache if page_cache is not None else {}
        if filename not in cache:
            if len(cache) >= 20:
                return None
            cache[filename] = []
            if not report_pdf_matches(path, filename):
                return None
            cache[filename] = [
                _normalized(page.extract_text() or "")
                for page in PdfReader(str(path), strict=False).pages[:50]
            ]
        for index, text in enumerate(cache[filename]):
            if _normalized(quote) in text:
                return dict(quote=quote, page=index + 1)
    except Exception:
        # A broken research original must not prevent viewing a market backtest.
        return None
    return None


def _matched_market(paragraph, tags, item, countries):
    market = market_for(paragraph, tags)
    if market in countries:
        return market
    if item.get("kind") != "cross_country":
        return None
    # Explicit bilateral passages are more useful than a single-country tag.
    patterns = {
        "US": r"\bUS\b|United States|treasur|\bfed\b|fomc",
        "UK": r"\bUK\b|United Kingdom|gilt|\bboe\b|sterling",
        "EA": r"euro area|eurozone|\becb\b",
        "DE": r"german|germany|\bbunds?\b",
        "FR": r"france|french|\boats?\b",
        "IT": r"italy|italian|\bbtps?\b",
        "ES": r"spain|spanish|bonos",
        "JP": r"japan|japanese|\bboj\b|\bjgb",
        "CA": r"canada|canadian|\bboc\b",
        "AU": r"australia|australian|\brba\b",
        "NZ": r"new zealand|\brbnz\b",
    }
    mentioned = {
        c for c, pattern in patterns.items() if re.search(pattern, paragraph, re.I)
    }
    legs = {leg["country"] for leg in item.get("legs", [])} or set(
        item.get("countries", [])
    )
    if len(mentioned) >= 2 and legs and legs <= mentioned <= countries:
        return "／".join(sorted(mentioned))
    return None


def match_reasons(rows, item, as_of, read_excerpt):
    cutoff = _day(as_of)
    if cutoff is None:
        return dict(
            status="insufficient_evidence",
            as_of=as_of,
            evidence=[],
            persistence="unresolved",
        )
    countries = set(
        item.get("evidence_countries") or item.get("countries") or [item["country"]]
    )
    if countries & {"DE", "FR", "IT", "ES"}:
        countries.add("EA")
    evidence, seen = [], set()
    for row in rows:
        published = _day(row.get("published_date") or row.get("report_date"))
        # No reconstructed current text is silently treated as historical evidence.
        timestamps = [
            row.get(key)
            for key in (
                "report_created_at",
                "report_updated_at",
                "theme_created_at",
                "theme_updated_at",
            )
        ]
        if (
            published is None
            or not cutoff - timedelta(days=90) <= published <= cutoff
            or any(_day(t) is None or _day(t) > cutoff for t in timestamps)
        ):
            continue
        try:
            url = urlparse(str(row.get("source_url") or ""))
        except ValueError:
            continue
        if url.scheme not in ("http", "https") or not url.netloc:
            continue
        paragraph = str(row.get("original_paragraph") or "")
        market = _matched_market(paragraph, row.get("tags") or "", item, countries)
        if not market or not re.search(
            ASSET_TERMS[item.get("kind", "yield")], paragraph, re.I
        ):
            continue
        factors = [
            label
            for label, pattern in FACTORS.items()
            if re.search(pattern, paragraph, re.I)
        ]
        if not factors:
            continue
        found = read_excerpt(row)
        if not found:
            continue
        key = (row["report_id"], _normalized(found["quote"]))
        if key in seen:
            continue
        seen.add(key)
        duration = [
            s.strip()
            for s in re.split(r"(?<=[.!?。])\s+", found["quote"])
            if re.search(DURATION, s, re.I)
        ]
        evidence.append(
            dict(
                report_id=row["report_id"],
                report_title=row.get("report_title", ""),
                source_name=row.get("source_name", ""),
                source_url=row["source_url"],
                published_date=published.isoformat(),
                market=market,
                factors=factors,
                quote=found["quote"],
                page=found["page"],
                duration_quotes=duration,
                persistence="unresolved",
            )
        )
        if len(evidence) == 6:
            break
    return dict(
        status="research_hypotheses" if evidence else "insufficient_evidence",
        as_of=as_of,
        persistence="unresolved",
        evidence=evidence,
        report_count=len({e["report_id"] for e in evidence}),
    )


def review_reasons(item, as_of):
    if _day(as_of) is None:
        return match_reasons([], item, as_of, lambda row: None)
    try:
        with sqlite3.connect(SHARED_DB.as_uri() + "?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            rows = [
                dict(row)
                for row in conn.execute(
                    """SELECT t.report_id, t.original_paragraph, t.created_at AS theme_created_at,
                t.updated_at AS theme_updated_at, r.created_at AS report_created_at,
                r.updated_at AS report_updated_at, r.title AS report_title, r.tags,
                r.source_name, r.source_url, r.published_date, r.report_date, r.pdf_filename
                FROM trading_themes t JOIN reports r ON r.id=t.report_id
                WHERE COALESCE(NULLIF(r.published_date,''), r.report_date) <= ?
                ORDER BY COALESCE(NULLIF(r.published_date,''), r.report_date) DESC, t.id LIMIT 500""",
                    (as_of + "T23:59:59Z",),
                )
            ]
        page_cache = {}
        return match_reasons(
            rows,
            item,
            as_of,
            lambda row: original_excerpt(
                row, DATA_DIR / "uploads" / "reports", page_cache
            ),
        )
    except (sqlite3.Error, OSError):
        return dict(
            status="unavailable", as_of=as_of, persistence="unresolved", evidence=[]
        )
