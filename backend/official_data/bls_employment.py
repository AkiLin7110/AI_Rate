"""Capture exact BLS employment series and their source responses."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.evidence_store import retain_employment_receipt, retain_response

BASE = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
DESTINATION = ROOT / "data" / "official_sources" / "bls_employment_20260925.json"
SERIES = {
    "US_PAYROLLS": ("CES0000000001", "thousand persons, SA"),
    "US_UNEMPLOYMENT": ("LNS14000000", "%, SA"),
    "US_JOLTS": ("JTS000000000000000JOL", "thousand openings, SA"),
}


def capture() -> dict:
    captured_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for local_id, (bls_id, unit) in SERIES.items():
        response = requests.get(BASE + bls_id, timeout=30)
        response.raise_for_status()
        retain_response(response)
        payload = response.json()
        series = payload.get("Results", {}).get("series", [])
        if payload.get("status") != "REQUEST_SUCCEEDED" or len(series) != 1 or series[0].get("seriesID") != bls_id:
            raise ValueError(f"Unexpected BLS response for {bls_id}")
        for observation in series[0]["data"]:
            month = observation.get("period", "")
            if not month.startswith("M") or not month[1:].isdigit() or not 1 <= int(month[1:]) <= 12:
                continue
            raw_value = observation.get("value", "").replace(",", "")
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
            rows.append({"country": "US", "series_id": local_id,
                         "period": f"{observation['year']}-{month[1:]}",
                         "release_vintage": captured_at[:10],
                         "value": value,
                         "unit": unit, "source": "BLS", "source_url": response.url,
                         "bls_series_id": bls_id, "footnotes": observation.get("footnotes", []),
                         "response_sha256": hashlib.sha256(response.content).hexdigest()})
    if len(set(row["series_id"] for row in rows)) != len(SERIES):
        raise ValueError("One or more BLS series have no monthly observations")
    evidence = {"source_name": "U.S. Bureau of Labor Statistics", "captured_at": captured_at,
                "method": "BLS public API v2; raw level, seasonally adjusted series",
                "observations": rows}
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    now = utc_now()
    retain_employment_receipt([
        dict(series_id=sid, release_vintage=captured_at[:10], received_at=captured_at,
             response_sha256=next(r["response_sha256"] for r in rows if r["series_id"] == sid))
        for sid in SERIES
    ])
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        for row in rows:
            conn.execute(
                """INSERT INTO macro_release_vintages
                   (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                   VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                   DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                   source_url=excluded.source_url,received_at=excluded.received_at""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], now),
            )
    return {"observations": len(rows), "series": len(SERIES)}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
