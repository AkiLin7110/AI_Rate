from __future__ import annotations

from backend.storage.document_library import persist_documents_after

"""Persistent daily refresh receipts shared by the Today and country views."""

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.research.pdf_validation import report_pdf_matches
from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, SHARED_DB, connect, utc_now
from backend.validation.data_audit import verified_checks_snapshot

LOCK = threading.Lock()
TAIPEI = ZoneInfo("Asia/Taipei")


def local_day(timestamp=None):
    instant = (
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if timestamp
        else datetime.now(timezone.utc)
    )
    return instant.astimezone(TAIPEI).date().isoformat()


def ensure_schema():
    with connect(SHARED_DB) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS daily_refresh_runs (
            job_id TEXT PRIMARY KEY, state TEXT NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT, message TEXT NOT NULL DEFAULT '')""")
        conn.execute("""CREATE TABLE IF NOT EXISTS daily_refresh_items (
            job_id TEXT NOT NULL, refresh_day TEXT NOT NULL, refreshed_at TEXT NOT NULL,
            country TEXT NOT NULL, entity_key TEXT NOT NULL, change_type TEXT NOT NULL,
            payload_json TEXT NOT NULL, PRIMARY KEY(job_id,country,entity_key))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS daily_quality_checks (
            fingerprint TEXT PRIMARY KEY, entity_key TEXT NOT NULL,
            country TEXT NOT NULL, label TEXT NOT NULL, period TEXT NOT NULL,
            status TEXT NOT NULL, checked_at TEXT NOT NULL)""")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_refresh_day ON daily_refresh_items(refresh_day,country)"
        )


def recover_interrupted_runs():
    """A newly started API has no workers for runs left by its predecessor."""
    ensure_schema()
    with connect(SHARED_DB) as conn:
        interrupted = [
            row[0]
            for row in conn.execute(
                "SELECT job_id FROM daily_refresh_runs WHERE state='running'"
            )
        ]
        interrupted.extend(
            row[0]
            for row in conn.execute(
                "SELECT id FROM refresh_jobs WHERE status IN ('queued','running')"
            )
            if row[0] not in interrupted
        )
        for job_id in interrupted:
            message = "本機 API 重啟中斷刷新；此批次未完成，請重新刷新。"
            conn.execute(
                "UPDATE daily_refresh_runs SET state='failed',finished_at=?,message=? WHERE job_id=?",
                (utc_now(), message, job_id),
            )
            conn.execute(
                "UPDATE refresh_jobs SET status='failed',message=?,updated_at=? WHERE id=?",
                (message, utc_now(), job_id),
            )
    return len(interrupted)


def update_run_message(job_id, message):
    """Persist the currently executing refresh stage for polling clients."""
    with connect(SHARED_DB) as conn:
        conn.execute(
            "UPDATE daily_refresh_runs SET message=? WHERE job_id=? AND state='running'",
            (message, job_id),
        )


def begin_run(job_id):
    ensure_schema()
    with connect(SHARED_DB) as conn:
        conn.execute(
            "INSERT INTO daily_refresh_runs(job_id,state,started_at,message) VALUES(?,?,?,?)",
            (job_id, "running", utc_now(), "正在盤點刷新前的官方資料與券報"),
        )


def snapshot(checks=None):
    checks = checks if checks is not None else verified_checks_snapshot()
    result = {}

    def add(country, key, kind, label, period, display, source_url, fingerprint):
        result[(country, key)] = dict(
            country=country,
            entity_key=key,
            kind=kind,
            label=label,
            period=period or "",
            display=display or "",
            source_url=source_url or "",
            fingerprint=hashlib.sha256(
                json.dumps(
                    {
                        field: value
                        for field, value in fingerprint.items()
                        if field
                        not in (
                            "created_at",
                            "updated_at",
                            "last_checked_at",
                            "release_vintage",
                        )
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode()
            ).hexdigest(),
        )

    # A daily badge is allowed only for an exact, dated primary-source check.
    # Generic market rows and config-seeded macro points never qualify.
    latest = {}
    for key, proof in checks.items():
        if key[:3] not in latest or key[3] > latest[key[:3]][0][3]:
            latest[key[:3]] = (key, proof)
    for (country, series_id, period, vintage), (
        expected_value,
        expected_unit,
        official_url,
    ) in latest.values():
        with connect(COUNTRY_DIR / ("market_" + country.lower() + ".sqlite3")) as conn:
            row = conn.execute(
                """SELECT series_id,reference_period,release_vintage,value,unit,source_url
                FROM macro_release_vintages WHERE series_id=? AND reference_period=?
                AND release_vintage=?""",
                (series_id, period, vintage),
            ).fetchone()
        if (
            row
            and row["value"] is not None
            and row["value"] == expected_value
            and row["unit"] == expected_unit
            and row["source_url"] == official_url
        ):
            observation = dict(row)
            add(
                country,
                "macro:" + series_id + ":" + period,
                "macro",
                series_id,
                period,
                f"{row['value']:g} {row['unit']}",
                official_url,
                observation,
            )
    with connect(SHARED_DB) as conn:
        # Broker-derived country themes were inferred and cannot classify an
        # original report for a trader monitor. Keep the report global.
        rows = conn.execute(
            """SELECT r.id,r.title,COALESCE(NULLIF(r.published_date,''),r.report_date) AS published_date,r.source_name,r.source_url,r.body,r.pdf_filename,
            'GLOBAL' AS country FROM reports r"""
        ).fetchall()
        for row in rows:
            r = dict(row)
            filename = r.get("pdf_filename")
            pdf_path = (
                ROOT / "data" / "uploads" / "reports" / Path(str(filename)).name
                if filename
                else None
            )
            if (
                not r.get("source_url")
                or not pdf_path
                or not report_pdf_matches(pdf_path, str(filename))
            ):
                continue
            add(
                r["country"],
                "report:" + r["id"],
                "report",
                r["title"],
                r["published_date"],
                r["source_name"],
                r["source_url"],
                {field: value for field, value in r.items() if field != "country"},
            )
    return result


def check_quality_delta(job_id, before, after):
    """Verify only new or content-changed refresh entities.

    The content fingerprint excludes storage timestamps and release-vintage
    bookkeeping. A previously verified fingerprint is reused even if it is
    encountered again in a later refresh.
    """
    ensure_schema()
    changed = [
        item
        for key, item in after.items()
        if key not in before
        or before[key].get("fingerprint") != item.get("fingerprint")
    ]
    with connect(SHARED_DB) as conn:
        known = {
            row[0]
            for row in conn.execute(
                "SELECT fingerprint FROM daily_quality_checks WHERE status=?",
                ("verified",),
            )
        }
    pending = [item for item in changed if item.get("fingerprint") not in known]
    reused = len(after) - len(pending)
    if not pending:
        update_run_message(
            job_id, f"沒有新的資料需要核對；沿用 {reused} 筆既有核對結果"
        )
        return {"checked": 0, "reused": reused, "failed": 0}
    failed = []
    checks = None
    for index, item in enumerate(pending, start=1):
        detail = " · ".join(
            filter(
                None,
                (
                    str(item.get("country") or ""),
                    str(item.get("label") or item.get("entity_key") or ""),
                    str(item.get("period") or ""),
                ),
            )
        )
        update_run_message(
            job_id, f"正在核對新資料（{index}/{len(pending)}）：{detail}"
        )
        if item.get("kind") == "macro" and checks is None:
            checks = verified_checks_snapshot()
        if not _displayable_receipt(item, checks):
            failed.append(item)
            continue
        with connect(SHARED_DB) as conn:
            conn.execute(
                """INSERT OR IGNORE INTO daily_quality_checks
                   (fingerprint,entity_key,country,label,period,status,checked_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (
                    item["fingerprint"],
                    item["entity_key"],
                    item.get("country", ""),
                    item.get("label", ""),
                    item.get("period", ""),
                    "verified",
                    utc_now(),
                ),
            )
    if failed:
        names = "、".join(
            str(item.get("label") or item.get("entity_key")) for item in failed[:3]
        )
        raise ValueError(f"新資料核對失敗：{names}")
    return {"checked": len(pending), "reused": reused, "failed": 0}


def record_snapshot(job_id, before, after, timestamp=None):
    stamp = timestamp or utc_now()
    day = local_day(stamp)
    entries = []
    prior_reports = {
        item["entity_key"]: item for item in before.values() if item["kind"] == "report"
    }
    for key, item in after.items():
        old = before.get(key) or (
            prior_reports.get(item["entity_key"]) if item["kind"] == "report" else None
        )
        change = (
            "new"
            if old is None
            else "changed" if old["fingerprint"] != item["fingerprint"] else "synced"
        )
        if change == "synced":
            continue
        row = {k: v for k, v in item.items() if k != "fingerprint"}
        row.update(
            change_type=change,
            previous_display=old.get("display") if old else None,
            refreshed_at=stamp,
        )
        entries.append(
            (
                job_id,
                day,
                stamp,
                item["country"],
                item["entity_key"],
                change,
                json.dumps(row, ensure_ascii=False),
            )
        )
    with connect(SHARED_DB) as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO daily_refresh_items VALUES(?,?,?,?,?,?,?)", entries
        )
    return len(entries)


def report_change_counts(job_id):
    with connect(SHARED_DB) as conn:
        rows = conn.execute(
            "SELECT entity_key,change_type FROM daily_refresh_items WHERE job_id=? AND entity_key LIKE ?",
            (job_id, "report:%"),
        ).fetchall()
    changes = {}
    for row in rows:
        key = row["entity_key"]
        if row["change_type"] == "new" or key not in changes:
            changes[key] = row["change_type"]
    return dict(
        added=sum(change == "new" for change in changes.values()),
        updated=sum(change == "changed" for change in changes.values()),
    )


def _displayable_receipt(item, checks=None):
    kind = item.get("kind")
    if kind == "report":
        report_id = str(item.get("entity_key") or "").removeprefix("report:")
        with connect(SHARED_DB) as conn:
            report = conn.execute(
                "SELECT source_url,pdf_filename FROM reports WHERE id=?", (report_id,)
            ).fetchone()
        filename = report["pdf_filename"] if report else None
        path = (
            ROOT / "data" / "uploads" / "reports" / Path(str(filename)).name
            if filename
            else None
        )
        return bool(
            report
            and report["source_url"]
            and path
            and report_pdf_matches(path, str(filename))
        )
    if kind == "macro":
        if checks is None:
            checks = verified_checks_snapshot()
        country = str(item.get("country") or "").upper()
        entity_key = str(item.get("entity_key") or "").removeprefix("macro:")
        series_id, separator, period = entity_key.rpartition(":")
        matching = (
            [
                (key, value)
                for key, value in checks.items()
                if key[:3] == (country, series_id, period)
            ]
            if separator
            else []
        )
        check = max(matching, key=lambda pair: pair[0][3]) if matching else None
        if not check:
            return False
        vintage, (expected_value, expected_unit, official_url) = check[0][3], check[1]
        with connect(COUNTRY_DIR / ("market_" + country.lower() + ".sqlite3")) as conn:
            row = conn.execute(
                """SELECT value,unit,source_url FROM macro_release_vintages
                WHERE series_id=? AND reference_period=? AND release_vintage=?""",
                (series_id, period, vintage),
            ).fetchone()
        return bool(
            row
            and row["value"] is not None
            and row["value"] == expected_value
            and row["unit"] == expected_unit
            and row["source_url"] == official_url
            and item.get("period") == period
            and item.get("source_url") == official_url
            and f"{row['value']:g} {row['unit']}" == item.get("display")
        )
    if kind == "market":
        return False
    return False


def today_updates(day=None):
    ensure_schema()
    day = day or local_day()
    with connect(SHARED_DB) as conn:
        rows = conn.execute(
            "SELECT * FROM daily_refresh_items WHERE refresh_day=? AND change_type IN ('new','changed') ORDER BY refreshed_at,job_id",
            (day,),
        ).fetchall()
        latest = conn.execute(
            """SELECT d.*,j.status AS job_status,j.result_json FROM daily_refresh_runs d
            JOIN refresh_jobs j ON j.id=d.job_id
            WHERE date(d.started_at,'+8 hours')=? ORDER BY d.started_at DESC,d.rowid DESC LIMIT 1""",
            (day,),
        ).fetchone()
    unique = {}
    checks = None
    for row in rows:
        key = (row["country"], row["entity_key"])
        item = json.loads(row["payload_json"])
        if item.get("kind") not in ("report", "macro"):
            continue
        # One request validates every macro receipt against one current proof
        # snapshot. Rechecking its file stamp for each row dominated page load.
        if item.get("kind") == "macro" and checks is None:
            checks = verified_checks_snapshot()
        if not _displayable_receipt(item, checks):
            continue
        unique[key] = item
    items = sorted(
        unique.values(),
        key=lambda x: (
            {"new": 0, "changed": 1}[x["change_type"]],
            x["country"],
            x["label"],
        ),
    )
    run = dict(latest) if latest else None
    if run:
        run["result"] = json.loads(run.pop("result_json") or "{}")
    return dict(
        day=day,
        items=items,
        last_run=run,
        counts={
            k: sum(r["change_type"] == k for r in items)
            for k in ("new", "changed", "synced")
        },
    )


@persist_documents_after
def execute_refresh(job_id, payload, refresh, quality, brokers=None):
    try:
        include_data = payload.get("include_data", True)
        include_brokers = payload.get("include_brokers", False)
        scope_label = (
            "數據與券報"
            if include_data and include_brokers
            else "數據" if include_data else "券報"
        )
        update_run_message(job_id, f"正在盤點更新前的{scope_label}")
        audit = quality() if include_data else {"summary": {}}
        from backend.validation.data_audit import current_official_checks_snapshot

        before = snapshot(current_official_checks_snapshot())
        official_results = []
        if include_data and payload.get("include_macro", True):
            from backend.official_data import (
                bls_employment,
                bls_inflation,
                ecfin_sentiment,
                eurostat_core_macro,
                eurostat_hicp,
                ons_inflation,
                ons_rpi,
            )
            from backend.validation.data_audit import reload_dynamic_official_checks

            importers = (
                ("BLS", bls_employment),
                ("Eurostat", eurostat_core_macro),
                ("DG ECFIN", ecfin_sentiment),
                ("Eurostat HICP", eurostat_hicp),
                ("ONS RPI", ons_rpi),
                ("BLS inflation", bls_inflation),
                ("ONS inflation", ons_inflation),
            )
            for index, (name, importer) in enumerate(importers, start=1):
                stage = f"正在更新官方總經資料：{name}（{index}/{len(importers)}）"
                update_run_message(job_id, stage)
                try:
                    if name in {"Eurostat", "Eurostat HICP"}:
                        result = importer.capture(
                            progress=lambda detail, stage=stage: update_run_message(
                                job_id, f"{stage} · {detail}"
                            )
                        )
                    else:
                        result = importer.capture()
                    reload_dynamic_official_checks()
                    official_results.append(
                        dict(source=name, status="success", **result)
                    )
                except Exception as exc:
                    official_results.append(
                        dict(
                            source=name,
                            status="error",
                            reason=f"{type(exc).__name__}: {exc}",
                        )
                    )
        market_status = "skipped"
        market_message = ""
        if include_data:
            update_run_message(job_id, "正在更新 Bloomberg 市場資料")
            refresh(job_id, payload)
            with connect(SHARED_DB) as conn:
                market_row = conn.execute(
                    "SELECT status,message,result_json FROM refresh_jobs WHERE id=?",
                    (job_id,),
                ).fetchone()
            market_status = market_row["status"] if market_row else "failed"
            market_message = (
                market_row["message"] if market_row else "找不到市場更新工作"
            )
        broker_summary = None
        if include_brokers and brokers:
            update_run_message(job_id, "正在更新券商日報與週報")
            try:
                result = brokers()
                broker_summary = dict(
                    status=result.get("status", "error"),
                    message=result.get("message", ""),
                    added=result.get("added", 0),
                    updated=result.get("updated", 0),
                    results=[
                        {
                            key: item.get(key)
                            for key in (
                                "broker_id",
                                "status",
                                "added",
                                "updated",
                                "message",
                            )
                        }
                        for item in result.get("results", [])
                    ],
                )
            except Exception as exc:
                broker_summary = dict(
                    status="error",
                    added=0,
                    updated=0,
                    results=[],
                    message=f"{type(exc).__name__}: {exc}",
                )
        update_run_message(job_id, "正在比對刷新前後的資料差異")
        after = snapshot(current_official_checks_snapshot())
        quality_delta = check_quality_delta(job_id, before, after)
        update_run_message(job_id, "正在建立本日刷新紀錄")
        count = record_snapshot(job_id, before, after)
        if broker_summary is not None:
            broker_summary.update(report_change_counts(job_id))
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT result_json FROM refresh_jobs WHERE id=?", (job_id,)
            ).fetchone()
            result = json.loads(row["result_json"] or "{}") if row else {}
            result.update(
                daily_updates_count=count,
                data_quality=audit["summary"],
                incremental_quality=quality_delta,
                market_status=market_status,
            )
            result["official_sources"] = official_results
            if broker_summary is not None:
                result["brokers"] = broker_summary
            if include_data:
                final_status = (
                    "partial"
                    if (
                        (broker_summary and broker_summary["status"] != "success")
                        or any(item["status"] == "error" for item in official_results)
                    )
                    and market_status in ("success", "offline", "partial")
                    else market_status
                )
            else:
                broker_status = (
                    broker_summary.get("status") if broker_summary else "error"
                )
                final_status = (
                    "success"
                    if broker_status in ("success", "no_results")
                    else "partial" if broker_status == "partial" else "failed"
                )
            if include_data and include_brokers:
                message = f"本次新增或變更 {count} 筆"
            elif include_data:
                message = f"數據更新完成；新增或變更 {count} 筆"
            else:
                message = f"券報更新完成；新增 {broker_summary['added'] if broker_summary else 0} 篇、更新 {broker_summary['updated'] if broker_summary else 0} 篇"
            problems = []
            if include_data:
                problems.extend(
                    f"{item['source']}：{item['reason']}"
                    for item in official_results
                    if item["status"] == "error"
                )
                problems.extend(
                    f"{','.join(item.get('tickers', [])) or item.get('country', 'Bloomberg')}：{item.get('message') or item['status']}"
                    for item in result.get("batches", [])
                    if item["status"] in {"failed", "blocked_after_failure"}
                )
                if market_status in {"failed", "blocked"}:
                    problems.append("Bloomberg：" + (market_message or market_status))
                if market_status == "offline":
                    connection = result.get("connection", {})
                    problems.append(
                        "Bloomberg："
                        + (
                            "；".join(connection.get("errors", []))
                            or connection.get("message")
                            or "尚未連線，請重新連線後重試"
                        )
                    )
            if broker_summary and broker_summary["status"] not in {
                "success",
                "no_results",
            }:
                broker_problems = [
                    f"{item.get('broker_id', '券商')}：{item.get('message') or item['status']}"
                    for item in broker_summary["results"]
                    if item["status"] not in {"success", "no_results"}
                ]
                problems.extend(
                    broker_problems
                    or [broker_summary.get("message") or "券商更新未完成"]
                )
            if final_status != "success":
                message = (
                    f"更新未全部完成（{final_status}）；已保留新增或變更 {count} 筆。"
                    + "；".join(problems)
                )
            result["issues"] = problems
            if include_data and broker_summary:
                message += f"；券商新增 {broker_summary['added']} 篇、更新 {broker_summary['updated']} 篇"
            conn.execute(
                "UPDATE refresh_jobs SET status=?,message=?,result_json=?,updated_at=? WHERE id=?",
                (
                    final_status,
                    message,
                    json.dumps(result, ensure_ascii=False),
                    utc_now(),
                    job_id,
                ),
            )
            conn.execute(
                "UPDATE daily_refresh_runs SET state='completed',finished_at=?,message=? WHERE job_id=?",
                (utc_now(), message, job_id),
            )
    except Exception as exc:
        import traceback

        traceback.print_exc()
        with connect(SHARED_DB) as conn:
            conn.execute(
                "UPDATE daily_refresh_runs SET state='failed',finished_at=?,message=? WHERE job_id=?",
                (utc_now(), str(exc), job_id),
            )
            conn.execute(
                "UPDATE refresh_jobs SET status='failed',message=?,updated_at=? WHERE id=?",
                ("刷新紀錄建立失敗：" + str(exc), utc_now(), job_id),
            )
    finally:
        LOCK.release()
