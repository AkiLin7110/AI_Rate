"""Apply dated primary-source corrections without reseeding unchecked config.

The source documents and exact checked fields live in central_banks.json and
backend.validation.data_audit.  Existing databases are backed up before mutation.
"""

from __future__ import annotations

import json
import sqlite3

from backend.storage.sqlite_store import (
    CENTRAL_BANKS_PATH,
    COUNTRY_DIR,
    ROOT,
    allow_unclassified_communications,
    connect,
    utc_now,
)

CORRECTIONS = (("FED", "US", "2026-09-16"), ("BOE", "UK", "2026-09-17"))
DEMO_RUN = "seed_rates_1y"


def apply() -> dict:
    payload = json.loads(CENTRAL_BANKS_PATH.read_text(encoding="utf-8"))
    backup_dir = ROOT / "data" / "backups" / "official_corrections_20260925"
    backup_dir.mkdir(parents=True, exist_ok=True)
    results = {
        "decisions_corrected": 0,
        "communications_corrected": 0,
        "demonstration_quotes_removed": 0,
    }
    for code in ("US", "UK", "EA", "DE", "FR", "IT", "ES"):
        path = COUNTRY_DIR / f"market_{code.lower()}.sqlite3"
        backup = backup_dir / path.name
        if not backup.exists():
            with (
                sqlite3.connect(path) as source,
                sqlite3.connect(backup) as destination,
            ):
                source.backup(destination)
        with connect(path) as conn:
            if code in ("US", "UK"):
                allow_unclassified_communications(conn)
            count = conn.execute(
                "DELETE FROM observations WHERE source_run_id=?", (DEMO_RUN,)
            ).rowcount
            results["demonstration_quotes_removed"] += count
            for bank_id, bank_country, decision_date in CORRECTIONS:
                if bank_country != code:
                    continue
                bank = next(b for b in payload["banks"] if b["bank"] == bank_id)
                vote = next(
                    v
                    for v in bank["vote_history"]
                    if v.get("decision_date") == decision_date
                )
                changed = conn.execute(
                    """UPDATE central_bank_votes SET outcome=?,target_range=?,votes_for=?,votes_against=?,
                       voters_for_json=?,dissents_json=?,trigger_reason=?,source_url=?,updated_at=?
                       WHERE bank=? AND decision_date=?""",
                    (
                        vote["outcome"],
                        vote["target_range"],
                        vote["votes_for"],
                        vote["votes_against"],
                        json.dumps(vote["voters_for"], ensure_ascii=False),
                        json.dumps(vote["dissents"], ensure_ascii=False),
                        vote["trigger_reason"],
                        vote["source_url"],
                        utc_now(),
                        bank_id,
                        decision_date,
                    ),
                ).rowcount
                if changed != 1:
                    raise RuntimeError(
                        f"Missing decision row: {bank_id} {decision_date}"
                    )
                results["decisions_corrected"] += changed
                communication = next(
                    c
                    for c in bank["communications"]
                    if c["date"] == decision_date and c["signal"] == "unclassified"
                )
                conn.execute(
                    "DELETE FROM central_bank_communications WHERE bank=? AND published_date=?",
                    (bank_id, decision_date),
                )
                conn.execute(
                    """INSERT INTO central_bank_communications
                       (id,bank,published_date,official_name,title,signal,summary,source_url,event_type,
                        focus,stance_score,trigger_reason,macro_context_json,reaction_weights_json,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        f"{bank_id.lower()}:{decision_date}:official",
                        bank_id,
                        decision_date,
                        communication["official"],
                        communication["title"],
                        communication["signal"],
                        communication["summary"],
                        communication["source_url"],
                        communication["event_type"],
                        communication["focus"],
                        0,
                        communication["trigger_reason"],
                        "[]",
                        "{}",
                        utc_now(),
                    ),
                )
                results["communications_corrected"] += 1
    results["backup_dir"] = str(backup_dir)
    return results


if __name__ == "__main__":
    print(json.dumps(apply(), ensure_ascii=False))
