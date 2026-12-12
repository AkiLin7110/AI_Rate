"""Release-level Bloomberg cache and single-flight refresh for Economic Surprise."""

from __future__ import annotations

import json
import math
import threading
from datetime import date, datetime, timedelta

from backend.market.bloomberg_economic import SERIES, TAIPEI, fetch_releases
from backend.storage.sqlite_store import SHARED_DB, atomic_connection, connect, utc_now

_lock = threading.Lock()
_refreshing = False
_attempt = None
_message = ""
_missing = None
_moves_lock = threading.Lock()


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
    records = _normalize(raw, clocks, now)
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
    return set(SERIES) - paired


def _consecutive(ticker, previous, current):
    a, b = date.fromisoformat(previous), date.fromisoformat(current)
    if ticker == "INJCJC Index":
        return (b - a).days == 7
    return 12 * (b.year - a.year) + b.month - a.month == 1


def _read():
    rows = []
    last = {}
    with connect(SHARED_DB) as conn:
        saved = conn.execute(
            "SELECT ticker,stage,period,payload,fetched_at FROM bloomberg_surprise ORDER BY period"
        ).fetchall()
        moves = {
            (market, at): json.loads(payload)["moves"]
            for market, at, payload in conn.execute(
                "SELECT market,release_at,payload FROM bloomberg_surprise_moves"
            )
        }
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
        row.update(moves.get((market, at), {}))
        rows.append(row)
    return rows


def snapshot():
    with _lock:
        rows = _read()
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
            refreshing=_refreshing,
            attemptedAt=_attempt,
            updatedAt=updated,
            message=_message,
            total=len(SERIES),
            covered=len(SERIES) - len(missing),
            missing=missing,
        )


def _update():
    global _refreshing, _message, _missing
    missing = None
    try:
        raw, clocks = fetch_releases(datetime.now(TAIPEI).date())
        missing = _save(raw, clocks, datetime.now(TAIPEI))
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
    if _attempt and (now - datetime.fromisoformat(_attempt)).total_seconds() < 290:
        return False
    with connect(SHARED_DB) as conn:
        stamp = conn.execute(
            "SELECT max(fetched_at) FROM bloomberg_surprise"
        ).fetchone()[0]
        if not stamp or (now - datetime.fromisoformat(stamp)).total_seconds() >= 1800:
            return True
        # Check more often around releases. Reopening the view must not
        # repeatedly download the entire Bloomberg history.
        return bool(
            conn.execute(
                "SELECT 1 FROM bloomberg_surprise WHERE release_at BETWEEN ? AND ? LIMIT 1",
                (
                    (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
                    (now + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                ),
            ).fetchone()
        )


def refresh(payload):
    global _refreshing, _attempt, _message
    if set(payload) - {"force"} or type(payload.get("force", False)) is not bool:
        raise ValueError("僅接受 Bloomberg 同步請求")
    with _lock:
        if not _refreshing and (payload.get("force") or _due(datetime.now(TAIPEI))):
            _attempt = utc_now()
            _refreshing = True
            _message = "正在讀取 Bloomberg，完成前保留上次同步結果。"
            threading.Thread(target=_update, daemon=True).start()
    return snapshot()


def event_moves(payload):
    from backend.market.surprise_moves import fetch_moves

    ticker, at = payload.get("ticker"), payload.get("releaseAt")
    if (
        set(payload) != {"ticker", "releaseAt"}
        or not isinstance(ticker, str)
        or not isinstance(at, str)
        or len(at) != 16
    ):
        raise ValueError("請選擇有公布時刻的 Bloomberg 紀錄")
    release = datetime.strptime(at, "%Y-%m-%dT%H:%M").replace(tzinfo=TAIPEI)
    age = datetime.now(TAIPEI) - release
    if not timedelta(minutes=5) <= age <= timedelta(days=120):
        raise ValueError("事件窗限公布滿 5 分鐘至 120 天")
    with connect(SHARED_DB) as conn:
        match = conn.execute(
            "SELECT stage,payload FROM bloomberg_surprise WHERE ticker=? AND release_at=?",
            (ticker, at),
        ).fetchone()
    if (
        not match
        or (ticker, match["stage"]) not in SERIES
        or json.loads(match["payload"])["actual"] is None
    ):
        raise ValueError("查無對應的 Bloomberg 公布值")
    market = SERIES[ticker, match["stage"]][0]
    with _moves_lock:
        with connect(SHARED_DB) as conn:
            saved = conn.execute(
                "SELECT payload,fetched_at FROM bloomberg_surprise_moves WHERE market=? AND release_at=?",
                (market, at),
            ).fetchone()
        if saved:
            reached = datetime.fromisoformat(saved["fetched_at"]) - release
            if all(
                (age >= timedelta(minutes=m)) == (reached >= timedelta(minutes=m))
                for m in (30, 120)
            ):
                return json.loads(saved["payload"])
        try:
            values = fetch_moves(market, at)
        except (RuntimeError, OSError, ValueError):
            result = (
                json.loads(saved["payload"]) if saved else dict(moves={}, sources=[])
            )
            result["message"] = "Bloomberg 分鐘行情不足或未連線，缺值保留空白。"
            return result
        sources = values.pop("sources")
        result = dict(moves=values, sources=sources, message="Bloomberg 分鐘行情")
        with atomic_connection(SHARED_DB) as conn:
            conn.execute(
                """INSERT INTO bloomberg_surprise_moves(market,release_at,payload,fetched_at)
                   VALUES(?,?,?,?) ON CONFLICT(market,release_at) DO UPDATE SET
                   payload=excluded.payload,fetched_at=excluded.fetched_at""",
                (
                    market,
                    at,
                    json.dumps(result, allow_nan=False, ensure_ascii=False),
                    utc_now(),
                ),
            )
            conn.execute(
                "DELETE FROM bloomberg_surprise_moves WHERE release_at < ?",
                ((datetime.now(TAIPEI).date() - timedelta(days=120)).isoformat(),),
            )
        return result
