"""Portable crawler progress and safe, machine-readable failure details."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.settings import SHARED_DB


def safe_url(value):
    try:
        parsed = urlsplit(str(value))
        allowed = {"doc", "pubid", "docid", "page", "pagesize"}
        query = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() in allowed]
        host = parsed.hostname or ""
        if parsed.port:
            host += f":{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, urlencode(query), ""))
    except ValueError:
        return ""


def safe_text(value):
    value = re.sub(
        r"(?im)\b(authorization|proxy-authorization|cookie|set-cookie)\s*[:=][^\r\n]*",
        r"\1=[REDACTED]",
        str(value),
    )
    value = re.sub(r"https?://[^\s<>\"']+", lambda m: safe_url(m[0]), str(value))
    return re.sub(
        r"(?i)(password|cookie|authorization|token|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        value,
    )[:2000]


def ensure_schema(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS crawler_sync_state (
        broker_id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
        covered_until TEXT, latest_job_id TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL, result_json TEXT NOT NULL DEFAULT '{}')""")


def read_state(broker, database=None):
    with sqlite3.connect(str(database or SHARED_DB), timeout=30) as conn:
        ensure_schema(conn)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM crawler_sync_state WHERE broker_id=?", (broker,)
        ).fetchone()
        return dict(row) if row else {}


def window_for(
    broker, scope, started_at=None, target_date="", keyword="", database=None
):
    end = (
        datetime.fromisoformat(started_at) if started_at else datetime.now(timezone.utc)
    )
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    state = read_state(broker, database)
    covered = state.get("covered_until") if state.get("scope_key") == scope else None
    start = (
        datetime.fromisoformat(covered) - timedelta(days=2)
        if covered
        else end - timedelta(days=30)
    )
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "scope_key": scope,
        "scope_resolved": True,
        "start_date": start.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
        "end_date": end.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
        "target_date": target_date,
        "filtered": bool(target_date or keyword),
        "date_basis": "publication",
        "last_success": covered,
    }


def save_result(broker, result, job_id="", database=None):
    now = datetime.now(timezone.utc).isoformat()
    window = result.get("window", {})
    previous = read_state(broker, database)
    scope = window.get("scope_key", previous.get("scope_key", ""))
    covered = (
        previous.get("covered_until") if previous.get("scope_key") == scope else None
    )
    resolved = window.get("scope_resolved", True) and not window.get("filtered")
    if (
        result.get("coverage_complete")
        and result.get("status") in {"success", "no_results"}
        and resolved
    ):
        covered = window.get("end")
    # Authentication/navigation failures have not established a new source view.
    # Neither those nor filtered scans may erase the regular update cursor/cache.
    result = dict(result)
    if not resolved:
        scope = previous.get("scope_key", scope)
        covered = previous.get("covered_until")
        saved = json.loads(previous.get("result_json") or "{}")
        resume = saved.get("resume_state", saved)
        result["resume_state"] = {
            key: resume[key]
            for key in ("window", "coverage_complete", "source_records")
            if key in resume
        }
    with sqlite3.connect(str(database or SHARED_DB), timeout=30) as conn:
        ensure_schema(conn)
        conn.execute(
            """INSERT INTO crawler_sync_state VALUES(?,?,?,?,?,?)
            ON CONFLICT(broker_id) DO UPDATE SET scope_key=excluded.scope_key,
            covered_until=excluded.covered_until,latest_job_id=excluded.latest_job_id,
            updated_at=excluded.updated_at,result_json=excluded.result_json""",
            (
                broker,
                scope,
                covered,
                job_id,
                now,
                json.dumps(result, ensure_ascii=False),
            ),
        )
