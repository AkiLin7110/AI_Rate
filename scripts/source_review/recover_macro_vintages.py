"""Bind pre-receipt BLS files to the original UTC database loads, once per batch."""

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone

from backend.official_data import bls_employment, ons_rpi
from backend.settings import COUNTRY_DIR
from backend.storage.sqlite_store import connect
from backend.validation.evidence_store import retain_employment_receipt
from backend.validation.vintage_evidence import SOURCES, employment_rows


def recover_employment():
    candidates = defaultdict(list)
    for path in SOURCES.glob("raw_*.json"):
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if path.stem != "raw_" + digest:
            continue
        data = json.loads(content)
        series = data.get("Results", {}).get("series", [])
        if len(series) != 1:
            continue
        # Older runs wrote identical bodies to one content-addressed file.
        stat = path.stat()
        times = {stat.st_mtime, getattr(stat, "st_birthtime", stat.st_mtime)}
        for timestamp in times:
            at = datetime.fromtimestamp(timestamp, timezone.utc)
            candidates[series[0]["seriesID"], at.date().isoformat()].append(
                (at, digest, data)
            )
    receipts = []
    with connect(COUNTRY_DIR / "market_us.sqlite3") as db:
        for sid, (code, unit) in bls_employment.SERIES.items():
            batches = defaultdict(dict)
            for row in db.execute(
                "SELECT * FROM macro_release_vintages WHERE series_id=? AND release_vintage <= '2026-12-11'",
                (sid,),
            ):
                if (
                    row["unit"] != unit
                    or row["source_url"] != bls_employment.BASE + code
                ):
                    raise ValueError("Unexpected employment series")
                batches[row["release_vintage"], row["received_at"]][
                    row["reference_period"]
                ] = row["value"]
            for (vintage, received), stored in sorted(batches.items()):
                matches = []
                for at, digest, data in candidates[code, vintage]:
                    seconds = (datetime.fromisoformat(received) - at).total_seconds()
                    if not -1 <= seconds <= 60:
                        continue
                    points = {
                        r["period"]: r["value"]
                        for r in employment_rows(data, sid, vintage)
                    }
                    if points == stored:
                        matches.append((abs(seconds), digest, at))
                if not matches:
                    raise ValueError(f"No exact archived BLS batch for {sid} {vintage}")
                _, digest, at = min(matches)
                receipts.append(
                    dict(
                        series_id=sid,
                        release_vintage=vintage,
                        received_at=received,
                        file_time=at.isoformat(),
                        response_sha256=digest,
                        period_count=len(stored),
                    )
                )
    retain_employment_receipt(receipts)
    return len(receipts)


def recover_rpi():
    import requests

    evidence = json.loads(ons_rpi.DESTINATION.read_text())
    response = requests.get(ons_rpi.URL, timeout=30)
    response.raise_for_status()
    if (
        response.url != ons_rpi.URL
        or ons_rpi.parse(response.content) != evidence["observations"]
    ):
        raise ValueError("CZBH release or response hash differs from saved ONS edition")
    return ons_rpi.retain_response(response)


if __name__ == "__main__":
    print("BLS batches", recover_employment())
    print("ONS", recover_rpi())
