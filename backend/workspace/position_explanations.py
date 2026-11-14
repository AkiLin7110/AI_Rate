"""Read-only P&L arithmetic and dated source leads, never inferred market causes."""

import json
import math
import re
from urllib.parse import urlsplit

from backend.market.deviation_reasons import ASSET_TERMS, FACTORS
from backend.research.consensus_analysis import market_for
from backend.storage.sqlite_store import SHARED_DB, connect, get_position
from backend.workspace import position_bbg
from backend.workspace.position_pnl import (
    COMPONENTS,
    net,
    parse_day,
    period_starts,
    today_taipei,
)

SOURCE_LABELS = {
    "commentary": "Commentary",
    "bloomberg_news": "BBG News",
    "research": "Research Daily",
}
RATE_TERMS = r"\byields?\b|\brates?\b|\bduration\b|treasur|gilt|bund|\bois\b|\birs\b|\bswaps?\b|sonia|sofr|利率|公債|殖利率"


def source_market(text):
    for local, english in {
        "美國": " US ",
        "英國": " UK ",
        "歐元區": " euro area ",
        "日本": " Japan ",
        "澳洲": " Australia ",
        "紐西蘭": " New Zealand ",
    }.items():
        text = text.replace(local, english)
    return market_for(text)


def source_kind(row):
    kind = str(row.get("report_type") or "").casefold()
    if "commentary" in kind or "市場評論" in kind:
        return "commentary"
    if kind in {"bbg news", "bloomberg news"}:
        return "bloomberg_news"
    if "research" in kind or "研究" in kind or kind == "daily":
        return "research"
    return None


def safe_url(value):
    try:
        url = urlsplit(str(value or ""))
        if url.scheme in {"https", "http"} and url.hostname and not url.username:
            return url.geturl()
    except ValueError:
        pass
    return None


def source_leads(position, reports, dates, model):
    """Saved body excerpts are leads for review, not authenticated causal evidence."""
    counts = {key: 0 for key in SOURCE_LABELS}
    leads = []
    country = position.get("country")
    market = {"GB": "UK", "EU": "EA", "DE": "EA", "FR": "EA"}.get(country, country)
    asset = (
        "yield"
        if model == "yield_dv01"
        else {"fx": "fx", "equity": "equity", "bond": "yield", "irs": "yield"}.get(
            position.get("asset_class")
        )
    )
    tenor = re.fullmatch(r"(\d+)([YMW])", str(position.get("tenor_bucket") or ""), re.I)
    for row in reports:
        kind = source_kind(row)
        published_at = str(row.get("published_date") or row.get("report_date") or "")
        stamp = published_at[:10]
        if not kind or stamp not in dates:
            continue
        counts[kind] += 1
        if not asset:
            continue
        # Only saved body text; model-written summaries and inference are excluded.
        for paragraph in re.split(
            r"[\n\r]+|(?<=[.!?。！？])\s+", str(row.get("body") or "")[:100000]
        ):
            # Match only the displayed excerpt; never claim relevance from hidden text.
            truncated = len(paragraph.strip()) > 350
            paragraph = paragraph.strip()[:350]
            if (
                len(paragraph) < 25
                or source_market(paragraph) != market
                or not re.search(
                    RATE_TERMS if asset == "yield" else ASSET_TERMS[asset],
                    paragraph,
                    re.I,
                )
            ):
                continue
            factors = [
                name
                for name, pattern in FACTORS.items()
                if re.search(pattern, paragraph, re.I)
            ]
            if not factors:
                continue
            scope = "market"
            if tenor:
                number, unit = tenor.groups()
                units = {"Y": "years?", "M": "months?", "W": "weeks?"}
                if re.search(
                    r"(?<!\d)"
                    + number
                    + r"\s*[- ]?\s*(?:"
                    + unit
                    + r"\b|"
                    + units[unit.upper()]
                    + r"\b|"
                    + {"Y": "年", "M": "月", "W": "週"}[unit.upper()]
                    + r")",
                    paragraph,
                    re.I,
                ):
                    scope = "tenor"
            leads.append(
                dict(
                    report_id=row["id"],
                    title=row["title"],
                    published_date=stamp,
                    published_at=published_at,
                    kind=kind,
                    source_name=row.get("source_name") or SOURCE_LABELS[kind],
                    source_url=safe_url(row.get("source_url")),
                    has_pdf=bool(row.get("pdf_filename")),
                    excerpt=paragraph + ("…" if truncated else ""),
                    factors=factors,
                    scope=scope,
                    verification="saved_text_unverified",
                    retrospective=bool(str(row.get("updated_at") or "")[:10] > stamp),
                )
            )
            break
    # Deduplicate report IDs; prioritize tenor matches, never call these proven causes.
    leads = list({lead["report_id"]: lead for lead in leads}.values())
    leads.sort(key=lambda r: (r["published_date"], r["report_id"]), reverse=True)
    leads.sort(key=lambda r: r["scope"] != "tenor")
    return leads[:12], [
        dict(
            kind=key,
            label=label,
            dated_reports=counts[key],
            matched_reports=sum(r["kind"] == key for r in leads),
            status=(
                "leads"
                if any(r["kind"] == key for r in leads)
                else "no_matching_source"
            ),
        )
        for key, label in SOURCE_LABELS.items()
    ]


def explain(position_id, as_of=None, period="week", source="bloomberg", currency=None):
    as_of = parse_day(as_of or today_taipei().isoformat()).isoformat()
    starts = period_starts(parse_day(as_of))
    if period not in starts or source not in {"bloomberg", "manual"}:
        raise ValueError("請選擇有效的損益期間及來源")
    begin = starts[period]
    with connect(SHARED_DB) as conn:
        conn.execute("BEGIN")
        position = get_position(position_id, conn)
        if not position:
            raise LookupError("找不到部位或已刪除，請先復原")
        currency = currency or position["currency"]
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("請選擇有效的三碼幣別")
        rows, spec, message = [], None, ""
        if source == "manual":
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM position_pnl_entries WHERE position_id=? AND currency=? AND pnl_date BETWEEN ? AND ? ORDER BY pnl_date",
                    (position_id, currency, begin, as_of),
                )
            ]
            for row in rows:
                row["price_pnl"] = net(row)
            message = "人工帳本組成；未提供相應行情，不能反推利率變動或市場原因。"
        else:
            if currency != position["currency"]:
                raise ValueError("BBG 估算幣別須與部位一致")
            try:
                from backend.workspace.position_executions import period_flow, records

                position["_executions"] = records(conn, position_id, include_void=True)
                spec = position_bbg.spec_for(position)
                quotes = {}
                for cache in conn.execute(
                    "SELECT * FROM position_bbg_valuations WHERE position_id=? AND config_hash=? ORDER BY rowid",
                    (position_id, position_bbg.fingerprint(spec)),
                ):
                    if not cache["error"]:
                        for quote in json.loads(cache["quotes_json"]):
                            if quote["date"] <= as_of:
                                quotes[quote["date"]] = {
                                    **quote,
                                    "source_time": cache["source_time"],
                                }
                rows = [
                    r
                    for r in position_bbg.flows(spec, list(quotes.values()), as_of)
                    if begin <= r["pnl_date"] <= as_of
                ]
                for row in rows:
                    row["source_time"] = quotes.get(row["pnl_date"], {}).get(
                        "source_time"
                    )
                    if spec["model"] == "yield_dv01" and not spec.get("executions"):
                        row["delta_bp"] = (row["value"] - row["baseline"]) * 100
                if spec.get("executions"):
                    value = period_flow(
                        spec["executions"], list(quotes.values()), begin, as_of
                    )
                    total = value["price_pnl"] if value else None
                    components = {
                        key: value[key] if value else None for key in COMPONENTS
                    }
                    message = "逐批成交回放，依各批 DV01、已實現價差與成本計算；不能以目前 DV01 反推整段 bp。未含票息、應計與融資。"
                else:
                    total = math.fsum(r["price_pnl"] for r in rows) if rows else None
                    components = {"price_pnl": total}
                    message = "固定規模行情變動估算；交易日起日用成交值，其後用前一筆有效報價。未含成本、票息、應計與融資。"
            except (ValueError, TypeError, KeyError) as exc:
                rows, total, components = [], None, {}
                message = str(exc)
        if source == "manual":
            total = math.fsum(r["price_pnl"] for r in rows) if rows else None
            components = {
                key: math.fsum(r[key] for r in rows) if rows else None
                for key in COMPONENTS
            }
        dates = sorted({r["pnl_date"] for r in rows if r["price_pnl"] != 0})
        reports = (
            [
                dict(r)
                for r in conn.execute(
                    """SELECT id,title,report_date,published_date,report_type,source_name,source_url,
            substr(body,1,100000) AS body,pdf_filename,updated_at FROM reports
            WHERE substr(COALESCE(NULLIF(published_date,''),report_date),1,10) BETWEEN ? AND ?
            ORDER BY COALESCE(NULLIF(published_date,''),report_date) DESC,id LIMIT 500""",
                    (min(dates) if dates else as_of, max(dates) if dates else as_of),
                )
            ]
            if dates
            else []
        )
    leads, coverage = source_leads(
        position, reports, set(dates), spec["model"] if spec else None
    )
    return dict(
        position_id=position_id,
        ticker=position["ticker"],
        direction=position["direction"],
        currency=currency,
        as_of=as_of,
        period=period,
        start=begin,
        source=source,
        pnl=total,
        components=components,
        message=message,
        model=spec["model"] if spec else None,
        dv01=spec.get("dv01") if spec and not spec.get("executions") else None,
        observations=rows[-60:],
        observation_count=len(rows),
        source_dates=dates,
        leads=leads,
        coverage=coverage,
        evidence_status="leads_only" if leads else "no_evidence",
        news_access="quote_bridge_only",
        search_terms=f"{position.get('country', '')} {position.get('tenor_bucket', '')} rates swaps "
        + ", ".join(dates[-5:]),
    )
