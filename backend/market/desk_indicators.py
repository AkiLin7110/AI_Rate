"""Independent, durable snapshots of official market datasets."""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import date, datetime, timedelta, timezone
from importlib import import_module

import requests

from backend.storage.sqlite_store import SHARED_DB, atomic_connection, connect, utc_now

# A view loads immediately from SQLite. Check each remote at its own cadence.
SOURCES = {
    "positioning": ("positioning", timedelta(hours=8)),
    "term-premium": ("term_premium", timedelta(hours=6)),
    "bond-supply": ("bond_supply", timedelta(hours=1)),
    "treasury-flows": ("treasury_flows", timedelta(hours=24)),
    "foreign-flows": ("foreign_flows", timedelta(hours=24)),
    "euro-flows": ("euro_flows", timedelta(hours=24)),
    **{
        f"bond-supply-{market}": (f"auctions_{market}", timedelta(hours=1))
        for market in ("uk", "ea", "de", "fr", "it", "es")
    },
}
_lock = threading.Lock()
_running: set[str] = set()
_errors: dict[str, tuple[datetime, str]] = {}


def _prepare(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS desk_indicators (
            source TEXT PRIMARY KEY,
            as_of TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            payload TEXT NOT NULL
        )""")


def _save(source, payload):
    as_of = date.fromisoformat(payload["asOf"])
    if (
        as_of.isoformat() != payload["asOf"]
        or as_of > datetime.now(timezone.utc).date()
    ):
        raise ValueError("Invalid indicator date")
    raw = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    with atomic_connection(SHARED_DB) as conn:
        _prepare(conn)
        changed = conn.execute(
            """INSERT INTO desk_indicators(source,as_of,fetched_at,payload) VALUES(?,?,?,?)
               ON CONFLICT(source) DO UPDATE SET as_of=excluded.as_of,
               fetched_at=excluded.fetched_at,payload=excluded.payload
               WHERE excluded.as_of >= desk_indicators.as_of""",
            (source, payload["asOf"], utc_now(), raw),
        )
        if not changed.rowcount:
            raise ValueError("Provider returned an older vintage")


def _stored(source):
    with connect(SHARED_DB) as conn:
        _prepare(conn)
        return conn.execute(
            "SELECT payload,fetched_at FROM desk_indicators WHERE source=?",
            (source,),
        ).fetchone()


def _download(source):
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("External requests are disabled during tests")
    module, _ = SOURCES[source]
    provider = import_module(f"backend.market.{module}")
    if source == "bond-supply-ea":
        stored = _stored(source)
        return provider.fetch(json.loads(stored["payload"]) if stored else None)
    return provider.fetch()


def _refresh(source):
    error = ""
    try:
        _save(source, _download(source))
    except requests.RequestException:
        error = "無法連線至官方資料來源，請稍後重試。"
    except Exception:
        logging.getLogger(__name__).exception("Cannot update %s", source)
        error = {
            "bond-supply-uk": "未能核對英國 DMO 的 D2.1A 報表，官網可能要求驗證。",
            "bond-supply-fr": "未能核對法國最新標售，請查閱 AFT 公告。",
        }.get(source, "未能核對或儲存最新資料，請稍後重試。")
    finally:
        with _lock:
            _running.discard(source)
            if error:
                _errors[source] = datetime.now(timezone.utc), error
            else:
                _errors.pop(source, None)


def snapshot(source: str, *, force=False) -> dict:
    _, interval = SOURCES[source]
    with _lock:
        row = _stored(source)
        now = datetime.now(timezone.utc)
        last = row["fetched_at"] if row else None
        due = not last or now - datetime.fromisoformat(last) >= interval
        failure = _errors.get(source)
        retry = not failure or now - failure[0] >= timedelta(minutes=5)
        if (
            source not in _running
            and (force or (due and retry))
            and os.environ.get("RATES_TESTING") != "1"
        ):
            _running.add(source)
            try:
                threading.Thread(
                    target=_refresh, args=(source,), name=f"desk-{source}", daemon=True
                ).start()
            except Exception:
                _running.remove(source)
                raise
        pending = source in _running
    return {
        "source": source,
        "data": json.loads(row["payload"]) if row else None,
        "fetchedAt": last,
        "refreshing": pending,
        "message": failure[1] if failure and not pending else "",
    }
