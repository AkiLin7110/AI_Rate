"""Recover valid prior imports from saved runs and correct dates from PDF covers.

Run explicitly after an audit; not part of normal refresh. Keeps a DB backup and
an audit of each restored/corrected/rejected document. Never deletes originals.
"""

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.crawlers import crawler_jobs as s
from backend.crawlers.portal_worker import (
    EXCLUDED_REPORT_TERMS,
    pdf_publication_date,
    report_cadence,
)


def main():
    audit_dir = s.DATA_DIR / "crawlers/diagnostics"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with (
        sqlite3.connect(s.SHARED_DB) as conn,
        sqlite3.connect(audit_dir / f"before-record-repair-{stamp}.db") as backup,
    ):
        conn.backup(backup)
        conn.row_factory = sqlite3.Row
        existing = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM reports")}
    candidates = {}
    for path in sorted(s.RUN_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            data = json.loads(path.read_text())
        except (ValueError, OSError):
            continue
        for row in data.get("items", []):
            if row.get("id", "").startswith("download-") and row["id"] not in existing:
                candidates[row["id"]] = row
    audit = []
    for report_id, row in candidates.items():
        title = row.get("title", "")
        if any(
            term in title.lower() for term in EXCLUDED_REPORT_TERMS + ("expert access",)
        ):
            continue
        broker = report_id.split("-")[1]
        original = s.REPORTS_DIR / row.get("pdf_filename", "")
        if not original.is_file():
            continue
        try:
            cover_date = pdf_publication_date(original.read_bytes())
            published = cover_date or row.get("published_date", "")
            dest = s.DATA_DIR / "crawlers" / broker / "downloads" / original.name
            if not dest.exists():
                dest.write_bytes(original.read_bytes())
            item = dict(
                path=str(dest),
                title=title,
                published_date=published,
                source_url=row.get("source_url", ""),
                cadence=report_cadence(broker, title),
            )
            accepted, rejected, added, updated = s.import_artifacts(broker, [item])
            audit.append(
                dict(id=report_id, title=title, restored=added, rejected=rejected)
            )
        except Exception as exc:
            audit.append(dict(id=report_id, title=title, error=type(exc).__name__))
    # Repair only dates demonstrably contradicted by their own original PDF.
    for report_id, row in existing.items():
        if not report_id.startswith("download-"):
            continue
        original = s.REPORTS_DIR / row.get("pdf_filename", "")
        if not original.is_file():
            continue
        correct = pdf_publication_date(original.read_bytes())
        if correct and correct != row.get("published_date"):
            with sqlite3.connect(s.SHARED_DB) as conn:
                conn.execute(
                    "UPDATE reports SET published_date=? WHERE id=?",
                    (correct, report_id),
                )
            audit.append(
                dict(
                    id=report_id,
                    old_date=row.get("published_date"),
                    corrected_date=correct,
                )
            )
    # Inventory dates must agree with their PDF too; filenames remain untouched.
    for inventory in (s.DATA_DIR / "crawlers").glob("*/inventory.json"):
        data = json.loads(inventory.read_text())
        for row in data.get("items", []):
            path = Path(row.get("path", ""))
            if path.is_file():
                correct = pdf_publication_date(path.read_bytes())
                if correct:
                    row["published_date"] = correct
        s._atomic_json(inventory, data)
    (audit_dir / f"record-repair-{stamp}.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2)
    )
    print(
        json.dumps(
            {
                "restored": sum(r.get("restored", 0) for r in audit),
                "date_corrections": sum("corrected_date" in r for r in audit),
                "rejected": sum(
                    bool(r.get("rejected") or r.get("error")) for r in audit
                ),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
