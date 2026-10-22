"""Taipei-day report activity; storage timestamps are not content-change proof."""

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
LABELS = {
    "new": "今日入庫",
    "changed": "今日刷新確認內容更新",
    "record_updated": "今日紀錄更新（內容變更待核實）",
    "published_only": "今日發布",
}


def local_timestamp(value):
    if not isinstance(value, str) or len(value) <= 10:
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # Legacy Python writers used naive UTC timestamps.
        return (
            instant.replace(tzinfo=timezone.utc).astimezone(TAIPEI)
            if instant.tzinfo is None
            else instant.astimezone(TAIPEI)
        )
    except ValueError:
        return None


def load_report_receipts(conn, reports, uploads, day):
    """Read existing content-diff receipts without creating schema or modifying data."""
    from backend.research.pdf_validation import report_pdf_matches

    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_refresh_items'"
    ).fetchone():
        return []
    by_id = {report["id"]: report for report in reports}
    receipts = []
    for record in conn.execute(
        "SELECT entity_key,change_type,refreshed_at,payload_json FROM daily_refresh_items WHERE refresh_day=? AND change_type IN ('new','changed')",
        (day,),
    ):
        identity = str(record["entity_key"]).removeprefix("report:")
        report = by_id.get(identity)
        stamp = local_timestamp(record["refreshed_at"])
        if (
            not report
            or not str(record["entity_key"]).startswith("report:")
            or not stamp
            or stamp.date().isoformat() != day
        ):
            continue
        try:
            payload = json.loads(record["payload_json"])
            filename = report.get("pdf_filename") or ""
            if (
                not isinstance(payload, dict)
                or payload.get("kind") != "report"
                or not report.get("source_url")
                or payload.get("source_url") != report["source_url"]
            ):
                continue
            if not filename or not report_pdf_matches(
                Path(uploads) / Path(filename).name, filename
            ):
                continue
        except (ValueError, OSError, TypeError):
            continue
        receipts.append(
            {
                "report_id": identity,
                "change_type": record["change_type"],
                "refreshed_at": record["refreshed_at"],
            }
        )
    return receipts


def report_activity(reports, day, receipts=(), selected_ids=(), evidence_ids=()):
    verified = {}
    for receipt in receipts:
        stamp = local_timestamp(receipt.get("refreshed_at"))
        if (
            not stamp
            or stamp.date().isoformat() != day
            or receipt.get("change_type") not in ("new", "changed")
        ):
            continue
        identity = receipt["report_id"]
        previous = verified.get(identity)
        kind = (
            "new"
            if receipt["change_type"] == "new"
            or previous
            and previous["change_type"] == "new"
            else "changed"
        )
        latest = max(stamp, previous["stamp"]) if previous else stamp
        verified[identity] = {"change_type": kind, "stamp": latest}
    selected, evidence = set(selected_ids), set(evidence_ids)
    items = []
    for report in reports:
        created = local_timestamp(report.get("created_at"))
        updated = local_timestamp(report.get("updated_at"))
        is_new = bool(created and created.date().isoformat() == day)
        touched = bool(updated and updated.date().isoformat() == day)
        published = (report.get("published_date") or "")[:10]
        published_today = published == day
        receipt = verified.get(report["id"])
        if not (is_new or touched or receipt or published_today):
            continue
        kind = (
            "new"
            if is_new
            else (
                receipt["change_type"]
                if receipt
                else "record_updated" if touched else "published_only"
            )
        )
        stamp = (
            receipt["stamp"]
            if receipt
            else created if is_new else updated if touched else None
        )
        items.append(
            {
                "report_id": report["id"],
                "title": report.get("title") or "未命名研報",
                "source_name": report.get("source_name") or "未標示來源",
                "source_url": report.get("source_url") or "",
                "published_date": published,
                "published_today": published_today,
                "change_type": kind,
                "activity_label": (
                    "今日刷新新增可用研報"
                    if kind == "new" and not is_new
                    else LABELS[kind]
                ),
                "activity_at": stamp.isoformat() if stamp else None,
                "included_in_consensus": report["id"] in selected,
                "used_in_evidence": report["id"] in evidence,
            }
        )
    items.sort(
        key=lambda item: (item["activity_at"] or "", item["report_id"]), reverse=True
    )
    return {
        "day": day,
        "timezone": "Asia/Taipei",
        "items": items,
        "new_count": sum(item["change_type"] == "new" for item in items),
        "changed_count": sum(item["change_type"] == "changed" for item in items),
        "record_updated_count": sum(
            item["change_type"] == "record_updated" for item in items
        ),
        "published_count": sum(item["published_today"] for item in items),
    }


def annotate_activity(result, reports, day, receipts=()):
    evidence_ids = {
        identity for row in result["rows"] for identity in row["report_ids"]
    }
    evidence_ids.update(
        item["report_id"]
        for row in result["rows"]
        for strategy in row["strategies"]
        for item in strategy["evidence"]
    )
    activity = report_activity(
        reports, day, receipts, result["selected_report_ids"], evidence_ids
    )
    fresh = {
        item["report_id"]
        for item in activity["items"]
        if item["change_type"] in ("new", "changed")
    }
    # Return fresh objects so activity refreshes cannot contaminate cached consensus.
    return {
        **result,
        "today_reports": activity,
        "rows": [
            {**row, "today_update_count": len(set(row["report_ids"]) & fresh)}
            for row in result["rows"]
        ],
    }
