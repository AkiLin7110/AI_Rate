"""Save the complete per-record verification checklist for review."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from backend.storage.sqlite_store import ROOT
from backend.validation.data_audit import build_data_quality_report


def export(destination: Path | None = None) -> Path:
    destination = destination or ROOT / "data" / "audits" / f"data_quality_{datetime.now():%Y%m%d}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = build_data_quality_report()
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for key, filename in (("observation_inventory", "observation_verification_20260927.csv"), ("speech_inventory", "speech_signal_verification_20260927.csv")):
        rows = report[key]
        columns = list(dict.fromkeys(k for row in rows for k in row))
        with (destination.parent / filename).open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader(); writer.writerows(rows)
    return destination


if __name__ == "__main__":
    print(export())
