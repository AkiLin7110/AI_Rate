"""Keep a durable Bloomberg receipt for every completed announcement window."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from backend.market.bloomberg_economic import SERIES, TAIPEI
from backend.storage.sqlite_store import SHARED_DB, atomic_connection, connect, utc_now

WINDOWS = (5, 30, 120)
Event = tuple[str, str]


def through(stamp: str, now: datetime) -> int:
    if len(stamp) != 16:
        return 0
    at = datetime.fromisoformat(stamp).replace(tzinfo=TAIPEI)
    return max((m for m in WINDOWS if at + timedelta(minutes=m) <= now), default=0)


def receipts(conn) -> dict[Event, dict]:
    result = {}
    for market, stamp, raw, seen in conn.execute(
        "SELECT market,release_at,payload,fetched_at FROM bloomberg_surprise_moves"
    ):
        item = json.loads(raw)
        # Existing click-to-load rows have no explicit window marker.
        if "through" not in item:
            item["through"] = through(stamp, datetime.fromisoformat(seen))
        result[market, stamp] = dict(item, fetchedAt=seen)
    return result


def pending(now: datetime) -> dict[Event, int]:
    with connect(SHARED_DB) as conn:
        done = receipts(conn)
        events = {}
        for ticker, stage, at, payload in conn.execute(
            """SELECT ticker,stage,release_at,payload FROM bloomberg_surprise
               WHERE length(release_at)=16 ORDER BY release_at DESC"""
        ):
            info = SERIES.get((ticker, stage))
            if not info or json.loads(payload)["actual"] is None:
                continue
            key = (info[0], at)
            horizon = through(at, now)
            if horizon > done.get(key, {}).get("through", 0):
                events[key] = horizon
        return events


def save_windows(requests: dict[Event, int], quotes: dict[Event, dict]):
    """Persist completed empty responses too. Missing responses remain retryable."""
    if set(requests) != set(quotes):
        raise RuntimeError("Bloomberg 未完整回覆本批事件")
    stamp = utc_now()
    with atomic_connection(SHARED_DB) as conn:
        done = receipts(conn)
        updates = []
        for key, horizon in requests.items():
            current = quotes[key]
            previous = done.get(key, {})
            if previous.get("through", 0) >= horizon:
                continue
            moves = dict(previous.get("moves", {}))
            for instrument in ("two", "ten", "policy"):
                for minutes in WINDOWS:
                    field = f"{instrument}{minutes}"
                    if minutes <= horizon and current.get(field) is not None:
                        moves[field] = current[field]
            if current.get("policyLabel"):
                moves["policyLabel"] = current["policyLabel"]
            sources = list(
                dict.fromkeys(
                    [*previous.get("sources", []), *current.get("sources", [])]
                )
            )
            payload = dict(moves=moves, sources=sources, through=horizon)
            updates.append(
                (*key, json.dumps(payload, ensure_ascii=False, allow_nan=False), stamp)
            )
        conn.executemany(
            """INSERT INTO bloomberg_surprise_moves(market,release_at,payload,fetched_at)
               VALUES(?,?,?,?) ON CONFLICT(market,release_at) DO UPDATE SET
               payload=excluded.payload,fetched_at=excluded.fetched_at""",
            updates,
        )
    return len(updates)


def fill_batch(jobs: dict[Event, int]):
    from backend.market.surprise_moves import BATCH_SIZE, fetch_batch

    batch = dict(list(jobs.items())[:BATCH_SIZE])
    return save_windows(batch, fetch_batch(list(batch))) if batch else 0


def describe(market: str, at: str, actual, saved: dict, now: datetime):
    entry = saved.get((market, at), {}) if actual is not None else {}
    moves = entry.get("moves", {})
    horizon = through(at, now)
    if actual is None:
        state = "upcoming"
    elif len(at) != 16:
        state = "no_time"
    elif not horizon or entry.get("through", 0) < horizon:
        state = "pending"
    elif not any(
        moves.get(k + str(n)) is not None
        for k in ("two", "ten", "policy")
        for n in WINDOWS
    ):
        state = "empty"
    elif any(
        moves.get(k + str(n)) is None
        for k in ("two", "ten")
        for n in WINDOWS
        if n <= horizon
    ):
        state = "partial"
    else:
        state = "ready"
    return {
        **moves,
        "moveStatus": state,
        "moveSources": entry.get("sources", []),
        "movesAt": entry.get("fetchedAt"),
    }


def statistics(rows, now, message):
    events = {
        (row["market"], row["releaseAt"]): row
        for row in rows
        if row["actual"] is not None and through(row["releaseAt"], now)
    }
    return dict(
        total=len(events),
        complete=sum(row["moveStatus"] != "pending" for row in events.values()),
        available=sum(
            any(
                row.get(k + str(n)) is not None
                for k in ("two", "ten", "policy")
                for n in WINDOWS
            )
            for row in events.values()
        ),
        updatedAt=max(
            (row["movesAt"] for row in events.values() if row["movesAt"]), default=None
        ),
        message=message,
    )
