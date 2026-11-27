"""Isolated, resumable research capture. Never changes operational databases.

Quotes have explicit fields and capture receipts; no previous-value filling.
Current reference data is never written as historical observations. Historical
near/far dates can be imported separately; calendar dates remain labelled models.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from backend.market.fx_liquidity_monitor import LOCAL_OIS, PAIRS, USD_OIS
from backend.settings import DATABASE_DIR

DEFAULT_DATABASE = DATABASE_DIR / "fx_swap_research.sqlite3"
TENORS = ("1W", "1M", "3M")
FIELDS = ("PX_LAST", "PX_BID", "PX_ASK")


def live_history(tickers, field, start, end, *, trading_days_only=True):
    """Retry transport payloads without changing financial request parameters."""
    from backend.market.bloomberg_client import _historical_rows

    if sys.platform != "darwin":
        return _historical_rows(
            tickers, field, start, end, trading_days_only=trading_days_only
        )
    from backend.market import bloomberg_parallels as bridge

    last = None
    for attempt in range(3):
        try:
            response = bridge._execute(
                "history",
                bridge.configuration(),
                compact_worker=True,
                tickers=tickers,
                field=field,
                start=start,
                end=end,
                trading_days_only=trading_days_only,
                request_nonce=f"fx-study-{attempt}",
            )
            rows = response.get("rows", [])
            if not rows:
                raise ValueError("Bloomberg returned no observations")
            return rows
        except RuntimeError as exc:
            last = exc
            if not any(word in str(exc) for word in ("Parallels", "逾時", "取得回應")):
                raise
    raise RuntimeError(str(last))


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS quotes (
            ticker TEXT NOT NULL, field TEXT NOT NULL, day TEXT NOT NULL,
            value REAL NOT NULL, capture_id TEXT NOT NULL,
            PRIMARY KEY(ticker,field,day));
        CREATE TABLE IF NOT EXISTS captures (
            capture_id TEXT PRIMARY KEY, requested_at TEXT NOT NULL,
            tickers TEXT NOT NULL, field TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, status TEXT NOT NULL,
            rows INTEGER NOT NULL, sha256 TEXT, error TEXT,
            fill_policy TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reference_data (
            ticker TEXT PRIMARY KEY, received_at TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS value_dates (
            pair TEXT NOT NULL, day TEXT NOT NULL, tenor TEXT NOT NULL,
            near_date TEXT NOT NULL, far_date TEXT NOT NULL, source_url TEXT NOT NULL,
            PRIMARY KEY(pair,day,tenor));
        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, pair TEXT NOT NULL,
            event_date TEXT NOT NULL, available_date TEXT NOT NULL,
            value REAL NOT NULL, source_url TEXT NOT NULL);
    """)
    return conn


def quote_groups() -> list[tuple[list[str], str]]:
    fx = [
        ticker
        for local, spot, _, _ in PAIRS.values()
        for ticker in (spot, *[f"{local}{t} Curncy" for t in TENORS])
    ]
    groups = [(fx, "PX_LAST")]
    # Tenors are separate: one invalid short node must not lose the whole curve.
    for index in range(3):
        groups.append(
            (
                [USD_OIS[index], *[v[index] for v in LOCAL_OIS.values() if v[index]]],
                "PX_LAST",
            )
        )
    groups.append((["SOFRRATE Index", "TGCRRATE Index", "FEDL01 Index"], "PX_LAST"))
    groups.append((["VIX Index", "DXY Curncy"], "PX_LAST"))
    for field in ("PX_BID", "PX_ASK"):
        groups.append((fx, field))
    return groups


def capture(
    path: Path,
    start: str,
    end: str,
    *,
    fetch: Callable | None = None,
    chunk_days: int = 366,
    progress: Callable[[dict], None] | None = None,
) -> dict:
    """Resume successful exact requests; failed batches split by security.

    We retry the identical dates, never shift a start date and lose observations.
    """
    if fetch is None:
        fetch = live_history
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or not 1 <= chunk_days <= 366:
        raise ValueError("Invalid capture range or chunk size")
    summary = {"ok": 0, "failed": 0, "cached": 0, "rows": 0}

    def request(tickers: list[str], field: str, a: str, b: str) -> None:
        with closing(connect(path)) as conn:
            covered = set()
            for row in conn.execute(
                "SELECT tickers FROM captures WHERE field=? AND start=? AND end=? AND status='ok' AND fill_policy='none'",
                (field, a, b),
            ):
                covered.update(t.upper() for t in json.loads(row[0]))
        missing = [ticker for ticker in tickers if ticker.upper() not in covered]
        if not missing:
            summary["cached"] += 1
            return
        tickers = missing
        payload = dict(tickers=tickers, field=field, start=a, end=b, fill="none")
        key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with closing(connect(path)) as conn:
            prior = conn.execute(
                "SELECT status FROM captures WHERE capture_id=?", (key,)
            ).fetchone()
        if prior and prior[0] == "ok":
            summary["cached"] += 1
            return
        stamp = datetime.now(timezone.utc).isoformat()
        clean, error = [], None
        try:
            rows = fetch(tickers, field, a, b, trading_days_only=True)
            expected = {ticker.upper() for ticker in tickers}
            for row in rows:
                ticker, day, value = (
                    row["ticker"].upper(),
                    str(row["date"])[:10],
                    row["value"],
                )
                date.fromisoformat(day)
                if ticker not in expected or not a <= day <= b:
                    raise ValueError(
                        "Observation outside requested security/date range"
                    )
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (float, int))
                    or not math.isfinite(value)
                ):
                    raise ValueError("Invalid historical numeric observation")
                clean.append((ticker, field, day, float(value), key))
            if {r[0] for r in clean} != expected:
                raise ValueError("Incomplete security coverage")
        except Exception as exc:  # noqa: BLE001 - persisted, never converted to prices
            error = str(exc)[:500]
            clean = []
        digest = (
            hashlib.sha256(json.dumps(clean, sort_keys=True).encode()).hexdigest()
            if clean
            else None
        )
        with closing(connect(path)) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO captures VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    stamp,
                    json.dumps(tickers),
                    field,
                    a,
                    b,
                    "error" if error else "ok",
                    len(clean),
                    digest,
                    error,
                    "none",
                ),
            )
            if not error:
                for ticker in tickers:
                    # A successful no-fill response supersedes missing days too.
                    conn.execute(
                        "DELETE FROM quotes WHERE ticker=? AND field=? AND day BETWEEN ? AND ?",
                        (ticker.upper(), field, a, b),
                    )
            conn.executemany("INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?)", clean)
        status = dict(
            tickers=tickers, field=field, start=a, end=b, rows=len(clean), error=error
        )
        if progress:
            progress(status)
        if error and len(tickers) > 1:
            for ticker in tickers:
                request([ticker], field, a, b)
        else:
            summary["failed" if error else "ok"] += 1
            summary["rows"] += len(clean)

    # Finish every field/security for the latest chunk first: useful even if
    # the Terminal becomes unavailable during the older backfill.
    chunks = []
    day = first
    while day <= last:
        end_day = min(last, day + timedelta(days=chunk_days - 1))
        chunks.append((day.isoformat(), end_day.isoformat()))
        day = end_day + timedelta(days=1)
    for a, b in reversed(chunks):
        for tickers, field in quote_groups():
            request(tickers, field, a, b)
    return summary


def load_quotes(path: Path) -> dict[tuple[str, str], dict[str, float]]:
    result: dict[tuple[str, str], dict[str, float]] = {}
    if not path.exists():
        return result
    with closing(connect(path)) as conn:
        for row in conn.execute("SELECT ticker,field,day,value FROM quotes"):
            result.setdefault((row["ticker"], row["field"]), {})[row["day"]] = row[
                "value"
            ]
    return result


def audit(path: Path) -> dict:
    with closing(connect(path)) as conn:
        coverage = [
            dict(r)
            for r in conn.execute(
                "SELECT ticker,field,min(day) AS first,max(day) AS last,count(*) AS rows "
                "FROM quotes GROUP BY ticker,field ORDER BY ticker,field"
            )
        ]
        failures = [
            dict(r)
            for r in conn.execute(
                "SELECT tickers,field,start,end,error FROM captures WHERE status='error'"
            )
        ]
        successful = {}
        for row in conn.execute(
            "SELECT tickers,field,start,end FROM captures WHERE status='ok' AND fill_policy='none'"
        ):
            successful.setdefault(
                (row["field"], row["start"], row["end"]), set()
            ).update(t.upper() for t in json.loads(row["tickers"]))
        for failure in failures:
            covered = successful.get(
                (failure["field"], failure["start"], failure["end"]), set()
            )
            failure["resolved_by_successful_capture"] = all(
                t.upper() in covered for t in json.loads(failure["tickers"])
            )
        dates = conn.execute("SELECT count(*) FROM value_dates").fetchone()[0]
        events = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        provenance = [
            dict(r)
            for r in conn.execute(
                "SELECT c.fill_policy,count(*) AS rows FROM quotes q JOIN captures c "
                "ON q.capture_id=c.capture_id GROUP BY c.fill_policy"
            )
        ]
    return dict(
        coverage=coverage,
        failed_requests=failures,
        vendor_value_date_rows=dates,
        imported_events=events,
        provenance=provenance,
        unresolved_requests=sum(
            not r["resolved_by_successful_capture"] for r in failures
        ),
    )


def seed_saved(path: Path, sources: list[Path]) -> dict:
    """Use saved raw observations as explicitly qualified fallback diagnostics.

    A saved observation's original request payload is unavailable. Its fill
    policy is marked unknown, even if the current collector does not fill.
    Fresh captured quotes always take precedence over these fallback rows.
    """
    summary = {}
    for source in sources:
        if not source.exists() or source.resolve() == path.resolve():
            continue
        with closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as original:
            rows = original.execute(
                "SELECT series,period,value FROM observations WHERE source='bloomberg'"
            ).fetchall()
        key = "saved:" + hashlib.sha256(str(source.resolve()).encode()).hexdigest()
        clean = [
            (ticker.upper(), "PX_LAST", day, value, key)
            for ticker, day, value in rows
            if len(day) == 10
            and isinstance(value, (int, float))
            and math.isfinite(value)
        ]
        with closing(connect(path)) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO captures VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    datetime.now(timezone.utc).isoformat(),
                    str(source),
                    "PX_LAST",
                    "",
                    "",
                    "saved_diagnostic",
                    len(clean),
                    None,
                    None,
                    "legacy_request_not_archived",
                ),
            )
            before = conn.total_changes
            conn.executemany("INSERT OR IGNORE INTO quotes VALUES(?,?,?,?,?)", clean)
            summary[str(source)] = conn.total_changes - before
    return summary


def import_csv(path: Path, filename: Path, kind: str) -> int:
    """Import actual value dates or historically available dated events."""
    import csv

    if kind not in ("dates", "events"):
        raise ValueError("Unknown import kind")
    clean = []
    with filename.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("pair") not in PAIRS or not row.get("source_url"):
                raise ValueError("Every row requires pair and provenance")
            if kind == "dates":
                for key in ("day", "near_date", "far_date"):
                    date.fromisoformat(row[key])
                if (
                    row["tenor"] not in TENORS
                    or not row["day"] <= row["near_date"] < row["far_date"]
                ):
                    raise ValueError("Invalid near/far dates")
                clean.append(
                    tuple(
                        row[k]
                        for k in (
                            "pair",
                            "day",
                            "tenor",
                            "near_date",
                            "far_date",
                            "source_url",
                        )
                    )
                )
            else:
                for key in ("event_date", "available_date"):
                    date.fromisoformat(row[key])
                value = float(row["value"])
                if (
                    not row.get("event_id")
                    or not row.get("event_type")
                    or not math.isfinite(value)
                ):
                    raise ValueError("Invalid event metadata/value")
                clean.append(
                    tuple(
                        row[k]
                        for k in (
                            "event_id",
                            "event_type",
                            "pair",
                            "event_date",
                            "available_date",
                        )
                    )
                    + (value, row["source_url"])
                )
    with closing(connect(path)) as conn, conn:
        conn.executemany(
            "INSERT OR REPLACE INTO "
            + (
                "value_dates VALUES(?,?,?,?,?,?)"
                if kind == "dates"
                else "events VALUES(?,?,?,?,?,?,?)"
            ),
            clean,
        )
    return len(clean)
