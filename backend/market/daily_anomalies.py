"""Daily absolute-move anomalies and same-day saved source leads, read only."""

import math
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from backend.market import backtesting
from backend.market.backtest_metrics import is_points, is_return, move_unit, signal_move
from backend.market.deviation_reasons import ASSET_TERMS, FACTORS
from backend.market.relative_value import basket_history
from backend.storage.sqlite_store import COUNTRIES, SHARED_DB, connect

SOURCE_LABELS = {
    "commentary": "Commentary",
    "bloomberg_news": "BBG News",
    "research": "Research Daily",
}
MARKET_TERMS = {
    "US": r"\bUS\b|\bU\.S\.|United States|treasur|\bfed\b|\bfomc\b|sofr|美國|美国",
    "UK": r"\bUK\b|United Kingdom|\bboe\b|gilt|sonia|sterling|英國|英国|英鎊",
    "EA": r"euro area|eurozone|\becb\b|\beuro\b|歐元|欧元",
    "DE": r"german|germany|\bbunds?\b|德國|德国",
    "FR": r"france|french|\boats?\b|法國|法国",
    "IT": r"italy|italian|\bbtps?\b|義大利|意大利",
    "ES": r"spain|spanish|\bbonos\b|西班牙",
    "JP": r"japan|japanese|\bboj\b|\bjgb\b|日本|日圓",
    "AU": r"australia|australian|\brba\b|澳洲|澳大利亞",
    "NZ": r"new zealand|\brbnz\b|紐西蘭|新西兰",
    "SG": r"singapore|monetary authority of singapore|\bsora\b|新加坡",
}


def previous_session():
    day = datetime.now(ZoneInfo("Asia/Taipei")).date() - timedelta(days=1)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return day.isoformat()


def parameters(payload):
    if not isinstance(payload, dict):
        raise ValueError("掃描參數必須是物件")
    try:
        day = date.fromisoformat(payload.get("as_of", previous_session()))
    except (ValueError, TypeError):
        raise ValueError("請提供有效的掃描日期") from None
    if day > datetime.now(ZoneInfo("Asia/Taipei")).date():
        raise ValueError("掃描日期不可晚於今天")
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return dict(
        as_of=day.isoformat(),
        lookback=backtesting._number(payload, "lookback", 20, 2, 120, True),
        multiple=backtesting._number(payload, "multiple", 2, 1, 100),
        min_move_bp=backtesting._number(payload, "min_move_bp", 2, 0.01, 100000),
        min_move_points=backtesting._number(
            payload, "min_move_points", 2, 0.01, 100000
        ),
    )


def single_session(a, b):
    start, end = date.fromisoformat(a), date.fromisoformat(b)
    return (
        0 < (end - start).days <= 3
        and sum(
            (start + timedelta(days=i)).weekday() < 5
            for i in range(1, (end - start).days + 1)
        )
        == 1
    )


def move_profile(points, item, p):
    rows = [
        row
        for row in backtesting._valid_points(points)
        if row["observation_date"] <= p["as_of"]
        and date.fromisoformat(row["observation_date"]).weekday() < 5
        and (not is_return(item) or row["value"] > 0)
    ][-(p["lookback"] + 2) :]
    result = dict(
        instrument=item,
        status="insufficient_data",
        is_anomaly=False,
        as_of=rows[-1]["observation_date"] if rows else None,
        previous_date=None,
        previous_value=None,
        current_value=None,
        unit=move_unit(item),
        move_bp=None,
        mean_abs_bp=None,
        mean_bp=None,
        std_bp=None,
        ratio=None,
        threshold_bp=None,
        sample_count=0,
        required_count=p["lookback"],
        history=[],
        contributions=[],
    )
    if len(rows) < 2:
        return result
    a, b = rows[-2:]
    result.update(
        previous_date=a["observation_date"],
        previous_value=a["value"],
        current_value=b["value"],
    )
    if b["observation_date"] != p["as_of"]:
        return {**result, "status": "stale_data"}
    if not single_session(a["observation_date"], b["observation_date"]):
        return {**result, "status": "gap_data"}
    move = signal_move(a["value"], b["value"], item)
    history = [
        dict(
            date=y["observation_date"],
            move_bp=signal_move(x["value"], y["value"], item),
        )
        for x, y in zip(rows[:-1], rows[1:-1])
        if single_session(x["observation_date"], y["observation_date"])
    ]
    result.update(
        move_bp=move,
        history=[*history, dict(date=p["as_of"], move_bp=move)],
        sample_count=len(history),
    )
    if not math.isfinite(move) or any(not math.isfinite(x["move_bp"]) for x in history):
        return {**result, "status": "invalid_data", "move_bp": None, "history": []}
    if len(history) != p["lookback"]:
        return result
    moves = [x["move_bp"] for x in history]
    mean_abs = statistics.fmean(abs(x) for x in moves)
    threshold = max(
        p.get("min_move_points", 2) if is_points(item) else p["min_move_bp"],
        p["multiple"] * mean_abs,
    )
    ratio = abs(move) / mean_abs if mean_abs > 1e-10 else None
    result.update(
        status="ok",
        mean_abs_bp=mean_abs,
        mean_bp=statistics.fmean(moves),
        std_bp=statistics.stdev(moves),
        threshold_bp=threshold,
        ratio=ratio,
        is_anomaly=abs(move) >= threshold
        or math.isclose(abs(move), threshold, rel_tol=1e-10, abs_tol=1e-10),
    )
    for index, leg in enumerate(item.get("legs", [])):
        if len(a.get("leg_values", [])) != 2 or len(b.get("leg_values", [])) != 2:
            break
        weight = 1 if index == 0 else -1
        leg_move = (b["leg_values"][index] - a["leg_values"][index]) * 100
        result["contributions"].append(
            dict(
                name=leg["name"],
                move_bp=leg_move,
                weight=weight,
                contribution_bp=weight * leg_move,
            )
        )
    return result


def source_kind(row):
    kind = str(row.get("report_type") or "").casefold()
    if "commentary" in kind or "市場評論" in kind:
        return "commentary"
    if kind in {"bbg news", "bloomberg news"}:
        return "bloomberg_news"
    if "research" in kind or "研究" in kind or kind == "daily":
        return "research"
    return None


def dated_reports(day):
    try:
        with connect(SHARED_DB) as conn:
            rows = conn.execute(
                "SELECT id,title,report_type,source_name,source_url,published_date,report_date,"
                "created_at,updated_at,pdf_filename,substr(body,1,10000) AS body,length(body) AS body_length FROM reports "
                "WHERE substr(COALESCE(NULLIF(published_date,''),report_date),1,10)=? "
                "ORDER BY published_date DESC,id LIMIT 301",
                (day,),
            ).fetchall()
        return (
            [dict(r) for r in rows[:300]],
            "ok",
            len(rows) > 300 or any((r["body_length"] or 0) > 10000 for r in rows[:300]),
        )
    except (sqlite3.Error, OSError):
        return [], "unavailable", False


def indexed_excerpts(row):
    excerpts = []
    for paragraph in re.split(
        r"[\n\r]+|(?<=[.!?。！？])\s+", str(row.get("body") or "")[:10000]
    ):
        text = paragraph.strip()[:350]
        if len(text) < 25:
            continue
        factors = [
            label
            for label, pattern in FACTORS.items()
            if re.search(pattern, text, re.I)
        ]
        if not factors:
            continue
        assets = {
            kind
            for kind, pattern in ASSET_TERMS.items()
            if re.search(pattern, text, re.I)
        }
        if assets:
            excerpts.append(
                dict(
                    text=text,
                    factors=factors,
                    assets=assets,
                    markets={
                        market
                        for market, pattern in MARKET_TERMS.items()
                        if re.search(pattern, text, re.I)
                    },
                )
            )
    return excerpts


def source_context(item, rows, day, status="ok", limited=False, excerpt_cache=None):
    counts = {key: 0 for key in SOURCE_LABELS}
    leads = []
    excerpt_cache = {} if excerpt_cache is None else excerpt_cache
    countries = set(
        item.get("evidence_countries") or item.get("countries") or [item["country"]]
    )
    if countries & {"DE", "FR", "IT", "ES"}:
        countries.add("EA")
    for row in rows:
        kind = source_kind(row)
        published = str(row.get("published_date") or row.get("report_date") or "")
        if kind is None or published[:10] != day:
            continue
        counts[kind] += 1
        try:
            url = urlsplit(str(row.get("source_url") or ""))
            valid_url = (
                url.scheme in {"http", "https"} and url.hostname and not url.username
            )
        except ValueError:
            valid_url = False
        if not valid_url:
            continue
        if row["id"] not in excerpt_cache:
            excerpt_cache[row["id"]] = indexed_excerpts(row)
        asset = item.get("kind", "yield")
        for excerpt in excerpt_cache[row["id"]]:
            if asset not in excerpt["assets"]:
                continue
            text = excerpt["text"]
            if not excerpt["markets"] or not excerpt["markets"] <= countries:
                continue
            leads.append(
                dict(
                    report_id=row["id"],
                    title=row["title"],
                    kind=kind,
                    source_name=row.get("source_name") or SOURCE_LABELS[kind],
                    source_url=url.geturl(),
                    published_at=published,
                    excerpt=text,
                    factors=excerpt["factors"],
                    scope="market",
                    verification="saved_text_unverified",
                    retrospective=any(
                        str(row.get(k) or "")[:10] > day
                        for k in ("created_at", "updated_at")
                    ),
                )
            )
            break
    leads = list({lead["report_id"]: lead for lead in leads}.values())
    return dict(
        status="unavailable" if status != "ok" else "leads" if leads else "no_match",
        limited=limited,
        leads=leads[:3],
        coverage=[
            dict(
                kind=key,
                label=label,
                dated_reports=counts[key],
                matched_reports=sum(lead["kind"] == key for lead in leads),
            )
            for key, label in SOURCE_LABELS.items()
        ],
    )


def scan(payload):
    p = parameters(payload)
    cache = {}

    def history(country, series_id):
        key = (country, series_id)
        if key not in cache:
            # Build baskets only from the daily window, not years of history.
            # Missing common dates still leave an explicitly insufficient sample.
            cache[key] = [
                row
                for row in backtesting._history(country, series_id)
                if row["observation_date"] <= p["as_of"]
                and date.fromisoformat(row["observation_date"]).weekday() < 5
            ][-(p["lookback"] + 2) :]
        return cache[key]

    items = backtesting.catalog(history_loader=history)
    rows, source_status, limited = dated_reports(p["as_of"])
    contexts, excerpts, results = {}, {}, []
    for item in items:
        if item["country"] not in COUNTRIES:
            continue
        result = move_profile(basket_history(item, history), item, p)
        if result["status"] == "ok":
            key = (
                item["country"],
                item.get("kind", "yield"),
                tuple(item.get("countries", [])),
                tuple(item.get("evidence_countries", [])),
            )
            if key not in contexts:
                contexts[key] = source_context(
                    item, rows, p["as_of"], source_status, limited, excerpts
                )
            result["explanation"] = contexts[key]
        results.append(result)
    results.sort(
        key=lambda r: (
            r["is_anomaly"],
            r["status"] == "ok",
            r["ratio"] or 0,
            abs(r["move_bp"] or 0),
        ),
        reverse=True,
    )
    return dict(
        parameters=p,
        results=results,
        summary=dict(
            total=len(results),
            eligible=sum(r["status"] == "ok" for r in results),
            anomalies=sum(r["is_anomaly"] for r in results),
            unavailable=sum(r["status"] != "ok" for r in results),
        ),
    )
