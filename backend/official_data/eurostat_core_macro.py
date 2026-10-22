"""Import exact Eurostat core macro observations with API evidence.

Every request fixes geography, measure, adjustment and unit.  Unexpected
dimensions or missing metadata abort the import rather than guessing a value.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.evidence_store import retain_response

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
DESTINATION = ROOT / "data" / "official_sources" / "eurostat_core_20260925.json"
GEOGRAPHIES = {"EA": "EA21", "DE": "DE", "FR": "FR", "IT": "IT", "ES": "ES"}
SERIES = {
    "GDP": ("namq_10_gdp", {"na_item": "B1GQ", "unit": "CLV_PCH_PRE", "s_adj": "SCA", "sinceTimePeriod": "2025-Q3"}, "% q/q, SCA"),
    "UNEMPLOYMENT": ("une_rt_m", {"age": "TOTAL", "sex": "T", "unit": "PC_ACT", "s_adj": "SA", "sinceTimePeriod": "2026-01"}, "% labour force, SA"),
    "RETAIL_TRADE": ("sts_trtu_m", {"indic_bt": "VOL_SLS", "nace_r2": "G47", "s_adj": "SCA", "unit": "PCH_PRE", "sinceTimePeriod": "2026-01"}, "% m/m, SCA"),
    "INDUSTRIAL_PRODUCTION": ("sts_inpr_m", {"indic_bt": "PRD", "nace_r2": "B-D", "s_adj": "SCA", "unit": "PCH_PRE", "sinceTimePeriod": "2026-01"}, "% m/m, SCA"),
}
SERIES_LABELS = {
    "GDP": "GDP 季增率",
    "UNEMPLOYMENT": "失業率",
    "RETAIL_TRADE": "零售貿易月增率",
    "INDUSTRIAL_PRODUCTION": "工業生產月增率",
}


def decode(dataset: dict, filters: dict) -> list[tuple[str, float]]:
    if dataset.get("source") != "ESTAT" or not dataset.get("updated"):
        raise ValueError("Eurostat response lacks source or update time")
    ids = dataset["id"]
    for dimension in ids:
        index = dataset["dimension"][dimension]["category"]["index"]
        if dimension != "time" and (len(index) != 1 or dataset["size"][ids.index(dimension)] != 1):
            raise ValueError(f"Eurostat response has ambiguous {dimension} dimension")
        if dimension in filters and dimension != "sinceTimePeriod" and list(index) != [filters[dimension]]:
            raise ValueError(f"Eurostat response returned wrong {dimension}")
    if ids[-1] != "time":
        raise ValueError("Eurostat time dimension changed")
    times = dataset["dimension"]["time"]["category"]["index"]
    values = dataset["value"]
    result = [(period, float(values[str(position)])) for period, position in times.items()
              if str(position) in values]
    if not result:
        raise ValueError("Eurostat response contains no observations")
    return sorted(result)


def capture(progress=None) -> dict:
    rows = []
    work = [
        (country, geo, suffix, dataset_code, parameters, unit)
        for country, geo in GEOGRAPHIES.items()
        for suffix, (dataset_code, parameters, unit) in SERIES.items()
    ]
    for index, (country, geo, suffix, dataset_code, parameters, unit) in enumerate(work, start=1):
        if progress:
            progress(f'{country} · {SERIES_LABELS[suffix]} · {dataset_code}（{index}/{len(work)}）')
        params = {"geo": geo, **parameters}
        response = requests.get(BASE + dataset_code, params=params, timeout=30)
        response.raise_for_status()
        retain_response(response)
        dataset = response.json()
        points = decode(dataset, params)
        url = response.url
        vintage = dataset["updated"][:10]
        for period, value in points:
            rows.append({"country": country, "series_id": f"{country}_{suffix}",
                         "period": period, "release_vintage": vintage,
                         "value": value, "unit": unit, "source": "Eurostat",
                         "source_url": url, "dataset": dataset_code, "geo": geo,
                         "source_updated": dataset["updated"],
                         "response_sha256": hashlib.sha256(response.content).hexdigest()})
    evidence = {"source_name": "Eurostat", "captured_at": datetime.now(timezone.utc).isoformat(),
                "method": "Eurostat JSON-stat API; exact geography, measure, adjustment and unit filters",
                "observations": rows}
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    now = utc_now()
    for row in rows:
        with connect(COUNTRY_DIR / f"market_{row['country'].lower()}.sqlite3") as conn:
            conn.execute(
                """INSERT INTO macro_release_vintages
                   (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                   VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                   DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                   source_url=excluded.source_url,received_at=excluded.received_at""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], now),
            )
    return {"observations": len(rows), "series": len(set((r["country"], r["series_id"]) for r in rows))}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
