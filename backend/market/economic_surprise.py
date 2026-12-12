"""Release-driven Bloomberg cache for Economic Surprise."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import date, datetime, timedelta

from backend.market import surprise_cache
from backend.market.bloomberg_economic import SERIES, TAIPEI, fetch_releases
from backend.storage.sqlite_store import SHARED_DB, atomic_connection, connect, utc_now

_lock = threading.Lock()
_refreshing = False
_attempt = None
_message = ""
_missing = None
_working = False
_progress = ""


def _day(value):
    text = str(value).removesuffix(".0")
    if len(text) not in (8, 10):
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) and abs(result) < 1e12 else None


def _normalize(raw, clocks, now):
    records = {}
    for item in raw:
        ticker, stage = item.get("ticker"), item.get("stage")
        period, day = _day(item.get("date")), _day(item.get("ECO_RELEASE_DT"))
        if (ticker, stage) not in SERIES or not period or not day:
            continue
        if (
            not now.date() - timedelta(days=950)
            <= date.fromisoformat(day)
            <= now.date() + timedelta(days=35)
        ):
            continue
        stamp = clocks.get((ticker, day), day)
        actual = _number(item.get("ACTUAL_RELEASE"))
        if stamp > now.strftime("%Y-%m-%dT%H:%M"):
            actual = None
        median = _number(item.get("BN_SURVEY_MEDIAN"))
        if actual is None and median is None and day < now.date().isoformat():
            continue
        low = _number(item.get("BN_SURVEY_LOW"))
        high = _number(item.get("BN_SURVEY_HIGH"))
        bounds = [x for x in (low, median, high) if x is not None]
        if sorted(bounds) != bounds:
            low = high = None
        count = _number(item.get("BN_SURVEY_NUMBER_OBSERVATIONS"))
        sd = _number(item.get("FORECAST_STANDARD_DEVIATION"))
        row = {
            "releaseAt": stamp,
            "consensus": median,
            "actual": actual,
            "low": low,
            "high": high,
            "sd": sd if sd is not None and sd >= 0 else None,
            "surveyCount": (
                int(count)
                if count is not None and count.is_integer() and count >= 0
                else None
            ),
            "firstRevision": _number(item.get("FIRST_REVISION")),
            "revisionDay": _day(item.get("FIRST_REVISION_DATE")),
        }
        key = ticker, stage, period
        if records.setdefault(key, row) != row:
            raise ValueError("Bloomberg 同期回傳不同數值")
    return records


def _save(raw, clocks, now):
    # Keep the embargo even when today's BDS call is temporarily unavailable.
    # A date-only calendar entry is a wake-up marker, never an exact time.
    with connect(SHARED_DB) as conn:
        confirmed = {
            (ticker, at[:10]): at
            for ticker, at in conn.execute(
                """SELECT ticker,release_at FROM bloomberg_surprise WHERE length(release_at)=16
                   UNION ALL SELECT ticker,release_at FROM bloomberg_surprise_calendar
                   WHERE length(release_at)=16"""
            )
        }
    records = _normalize(raw, {**confirmed, **clocks}, now)
    paired = {
        (s, stage)
        for (s, stage, _), r in records.items()
        if r["actual"] is not None and r["consensus"] is not None
    }
    if not paired:
        raise ValueError("Bloomberg 未回傳可配對的公布值與調查")
    stamp = utc_now()
    with atomic_connection(SHARED_DB) as conn:
        old = {
            (s, v, p): json.loads(data)
            for s, v, p, data in conn.execute(
                "SELECT ticker, stage, period, payload FROM bloomberg_surprise"
            )
        }
        inserts = []
        for key, row in records.items():
            previous = old.get(key)
            # Never replace a published observation with an empty or
            # forecast-only response after entitlement or connection loss.
            if previous:
                if previous["actual"] is not None and row["actual"] is None:
                    continue
                if (
                    previous["releaseAt"][:10] == row["releaseAt"]
                    and len(previous["releaseAt"]) > 10
                ):
                    row["releaseAt"] = previous["releaseAt"]
                if (
                    previous["actual"] is not None
                    and previous["consensus"] is not None
                    and row["consensus"] is None
                ):
                    continue
                if previous == row:
                    continue
            inserts.append(
                (*key, row["releaseAt"], json.dumps(row, allow_nan=False), stamp)
            )
        conn.executemany(
            """INSERT INTO bloomberg_surprise(ticker,stage,period,release_at,payload,fetched_at)
               VALUES(?,?,?,?,?,?) ON CONFLICT(ticker,stage,period) DO UPDATE SET
               release_at=excluded.release_at,payload=excluded.payload,fetched_at=excluded.fetched_at""",
            inserts,
        )
        conn.execute(
            "DELETE FROM bloomberg_surprise WHERE release_at < ?",
            ((now.date() - timedelta(days=950)).isoformat(),),
        )
        _schedule_next(conn, clocks, now)
    return set(SERIES) - paired


def _schedule_next(conn, clocks, now):
    # BDS often announces a release before BDH has a survey row for it.
    # Keep these times out of the observation series. Retry late publications
    # only during their event window. Never infer a bar timestamp from a date.
    start = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    known = {ticker for ticker, _ in SERIES}
    scheduled = {(s, at) for (s, _), at in clocks.items() if s in known and at >= start}
    if not clocks:
        scheduled.update(
            (s, at)
            for s, at in conn.execute(
                "SELECT ticker,release_at FROM bloomberg_surprise_calendar WHERE release_at>=?",
                (start,),
            )
        )
    published = set()
    for ticker, at, payload in conn.execute(
        "SELECT ticker,release_at,payload FROM bloomberg_surprise WHERE release_at>=?",
        (start[:10],),
    ):
        if json.loads(payload)["actual"] is not None:
            published.add((ticker, at))
        elif len(at) == 16 and at >= start:
            scheduled.add((ticker, at))
        elif len(at) == 10 and at >= now.date().isoformat():
            scheduled.add(
                (ticker, (date.fromisoformat(at) + timedelta(days=1)).isoformat())
            )
    conn.execute("DELETE FROM bloomberg_surprise_calendar")
    conn.executemany(
        "INSERT INTO bloomberg_surprise_calendar(ticker,release_at) VALUES(?,?)",
        sorted(scheduled - published),
    )


def _consecutive(ticker, previous, current):
    a, b = date.fromisoformat(previous), date.fromisoformat(current)
    if ticker == "INJCJC Index":
        return (b - a).days == 7
    return 12 * (b.year - a.year) + b.month - a.month == 1


def _read(now):
    rows = []
    last = {}
    with connect(SHARED_DB) as conn:
        saved = conn.execute(
            "SELECT ticker,stage,period,payload,fetched_at FROM bloomberg_surprise ORDER BY period"
        ).fetchall()
        moves = surprise_cache.receipts(conn)
    for ticker, stage, period, data, fetched in saved:
        key = ticker, stage
        if key not in SERIES:
            continue
        market, indicator, unit, direction = SERIES[key]
        current = json.loads(data)
        at = current["releaseAt"]
        previous = revised = None
        if key in last:
            prev_period, prior = last[key]
            if (
                _consecutive(ticker, prev_period, period)
                and prior["releaseAt"][:10] < at[:10]
            ):
                previous = prior["actual"]
                if current["actual"] is not None and prior["revisionDay"] == at[:10]:
                    revised = prior["firstRevision"]
        last[key] = period, current
        row = dict(
            ticker=ticker,
            market=market,
            indicator=indicator,
            unit=unit,
            direction=direction,
            period=period if ticker == "INJCJC Index" else period[:7],
            fetchedAt=fetched,
            source="Bloomberg BDH" + (" · " + stage if stage else ""),
            previous=previous,
            revised=revised,
            consensusAt=None,
            policyLabel=None,
            **{
                k: v
                for k, v in current.items()
                if k not in ("firstRevision", "revisionDay")
            },
        )
        row.update(
            {
                key + str(m): None
                for key in ("two", "ten", "policy")
                for m in (5, 30, 120, "Close")
            }
        )
        row.update(surprise_cache.describe(market, at, current["actual"], moves, now))
        rows.append(row)
    return rows


def snapshot():
    with _lock:
        now = datetime.now(TAIPEI)
        rows = _read(now)
        updated = max((row["fetchedAt"] for row in rows), default=None)
        if _missing is None:
            have = {
                (r["ticker"], r["indicator"])
                for r in rows
                if r["actual"] is not None and r["consensus"] is not None
            }
            absent = {k for k, v in SERIES.items() if (k[0], v[1]) not in have}
        else:
            absent = _missing
        missing = [
            f"{SERIES[k][0]} {SERIES[k][1]} ({k[0]})" for k in SERIES if k in absent
        ]
        return dict(
            rows=rows,
            refreshing=_refreshing or _working,
            intraday=surprise_cache.statistics(rows, now, _progress),
            attemptedAt=_attempt,
            updatedAt=updated,
            message=_message,
            total=len(SERIES),
            covered=len(SERIES) - len(missing),
            missing=missing,
        )


def _last_fetch():
    with connect(SHARED_DB) as conn:
        last = conn.execute(
            "SELECT max(fetched_at) FROM bloomberg_surprise"
        ).fetchone()[0]
    return datetime.fromisoformat(last).astimezone(TAIPEI) if last else None


def _update(now):
    global _refreshing, _message, _missing, _attempt
    with _lock:
        _refreshing = True
        _attempt = utc_now()
    missing = None
    try:
        last = _last_fetch()
        # BDH indexes by observation date. Allow for publication lag and
        # revisions, including any time the service was offline.
        since = last.date() - timedelta(days=120) if last else None
        raw, clocks = fetch_releases(now.date(), since=since)
        missing = _save(raw, clocks, now)
        message = "已更新 Bloomberg 公布與調查資料。"
        if missing:
            message = "部分指標未取得配對資料，已保留原有快取。"
        if not clocks:
            message += "無法核對公布時刻，僅使用可確認的日期與既有時刻。"
    except ConnectionError:
        message = (
            "Bloomberg 未連線。請確認 Terminal 已登入，畫面只顯示先前成功同步的資料。"
        )
    except Exception:
        message = (
            "Bloomberg 更新未完成，請確認連線及資料權限。已保留先前成功同步的資料。"
        )
    with _lock:
        _missing, _message, _refreshing = missing, message, False


def _due(now):
    """Only ask for BDH when the local calendar reaches a new release.

    A late publication is allowed to settle, but missing older vintages
    are not triggers. A missed release on a sleeping host is caught up.
    """
    minute = now.strftime("%Y-%m-%dT%H:%M")
    with connect(SHARED_DB) as conn:
        next_at = conn.execute(
            "SELECT min(release_at) FROM bloomberg_surprise_calendar"
        ).fetchone()[0]
        if next_at:
            return next_at <= minute
        # Bootstrap and upgrades from databases without a separate calendar.
        last = _last_fetch()
        if last is None:
            return True
        since = min(last, now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        rows = conn.execute(
            """SELECT release_at,payload FROM bloomberg_surprise
               WHERE release_at BETWEEN ? AND ?""",
            (since, minute),
        )
        return any(json.loads(raw)["actual"] is None for at, raw in rows)


def cycle(now, check_calendar=True):
    """Run at most one batch so a new publication takes priority over history."""
    global _working, _progress
    if check_calendar and _due(now):
        _update(now)
    jobs = surprise_cache.pending(now)
    if not jobs:
        with _lock:
            _progress = ""
        return 0
    with _lock:
        _working = True
        _progress = f"正在查詢 Bloomberg 分鐘行情，尚有 {len(jobs)} 組事件。"
    try:
        count = surprise_cache.fill_batch(jobs)
    finally:
        with _lock:
            _working = False
    with _lock:
        _progress = "" if count == len(jobs) else f"待查詢 {len(jobs)-count} 組事件。"
    return len(jobs) - count


def _monitor():
    global _progress
    next_check = 0
    while True:
        try:
            check = time.monotonic() >= next_check
            remaining = cycle(datetime.now(TAIPEI), check_calendar=check)
            if check:
                # Only retry due but unpublished surveys, never on a page visit.
                next_check = time.monotonic() + (
                    120 if _due(datetime.now(TAIPEI)) else 15
                )
            time.sleep(1 if remaining else 15)
        except Exception:
            with _lock:
                _progress = "Bloomberg 尚未完成回覆，已保留已查資料，稍後自動續查。"
            time.sleep(90)


def start_monitor():
    if os.environ.get("RATES_TESTING") != "1":
        threading.Thread(target=_monitor, name="economic-releases", daemon=True).start()
