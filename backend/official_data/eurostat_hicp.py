"""Replace obsolete euro-area HICP cache with the 2026 ECOICOP v2 series."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import requests

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)
from backend.validation.evidence_store import retain_response

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr"
DESTINATION = ROOT / "data" / "official_sources" / "eurostat_hicp_20260925.json"
ARCHIVE = ROOT / "data" / "audits" / "replaced_ea_hicp_20260925.json"
SERIES = {
    "HICP_EA_ALL": ("TOTAL", "Total"),
    "HICP_EA_CORE": ("TOT_X_NRG_FOOD", "Overall index excluding energy, food, alcohol and tobacco"),
    "HICP_EA_SERVICES": ("SERV", "Services (overall index excluding goods)"),
}
SERIES_LABELS = {
    "HICP_EA_ALL": "HICP 總指數",
    "HICP_EA_CORE": "核心 HICP",
    "HICP_EA_SERVICES": "服務業 HICP",
}


def capture(progress=None) -> dict:
    rows = []
    for index, (local_id, (category, expected_label)) in enumerate(SERIES.items(), start=1):
        if progress:
            progress(f'EA · {SERIES_LABELS[local_id]} · prc_hicp_minr（{index}/{len(SERIES)}）')
        response = requests.get(BASE, params={"geo": "EA", "unit": "RCH_A",
                                              "coicop18": category, "sinceTimePeriod": "2025-08"}, timeout=25)
        response.raise_for_status()
        retain_response(response)
        dataset = response.json()
        if dataset.get("source") != "ESTAT" or not dataset.get("updated"):
            raise ValueError(f"Eurostat source metadata missing for {local_id}")
        for dimension, expected in (("freq", "M"), ("unit", "RCH_A"),
                                    ("coicop18", category), ("geo", "EA")):
            index = dataset["dimension"][dimension]["category"]["index"]
            if list(index) != [expected] or dataset["size"][dataset["id"].index(dimension)] != 1:
                raise ValueError(f"Wrong Eurostat {dimension} for {local_id}")
        if dataset["dimension"]["coicop18"]["category"]["label"][category] != expected_label:
            raise ValueError(f"HICP definition changed for {local_id}")
        times = dataset["dimension"]["time"]["category"]["index"]
        values = dataset["value"]
        if len(times) < 13 or "2026-08" not in times or any(str(index) not in values for index in times.values()):
            raise ValueError(f"Incomplete HICP history for {local_id}")
        for period, index in sorted(times.items()):
            rows.append({"country": "EA", "series_id": local_id, "period": period,
                         "release_vintage": dataset["updated"][:10], "value": float(values[str(index)]),
                         "unit": "% HICP y/y", "source": "Eurostat ECOICOP v2",
                         "source_url": response.url, "dataset": "prc_hicp_minr", "coicop18": category,
                         "definition": expected_label, "source_updated": dataset["updated"],
                         "response_sha256": hashlib.sha256(response.content).hexdigest()})
    config = json.loads(MACRO_DETAIL_PATH.read_text(encoding="utf-8"))
    by_series = {series_id: sorted((row for row in rows if row["series_id"] == series_id),
                                   key=lambda item: item["period"]) for series_id in SERIES}
    changed = 0
    for market in config.get("markets", []):
        for dimension in market.get("dimensions", {}).values():
            for indicator in dimension.get("indicators", []):
                series_id = indicator.get("series_id")
                if series_id not in by_series:
                    continue
                selected = by_series[series_id][-12:]
                latest = selected[-1]
                indicator.update(display=f"{latest['value']:g}% y/y", period=latest["period"],
                                 source="Eurostat ECOICOP v2", source_url=latest["source_url"],
                                 history_12m=[{"period": row["period"], "value": row["value"],
                                               "source_url": row["source_url"]} for row in selected])
                changed += 1
    if changed != 3:
        raise ValueError(f"Expected 3 configured HICP indicators, found {changed}")
    evidence = {"source_name": "Eurostat", "captured_at": datetime.now(timezone.utc).isoformat(),
                "method": "Exact ECOICOP v2 annual-rate series; EA geography; 2026 classification",
                "observations": rows}
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        prior = [dict(row) for row in conn.execute(
            "SELECT * FROM macro_release_vintages WHERE series_id IN (?,?,?)",
            tuple(SERIES))]
        if len(prior) != 72 and (len(prior) < 36 or
                                 any(row["source"] != "Eurostat ECOICOP v2" for row in prior)):
            raise ValueError(f"Unexpected HICP cache state ({len(prior)} rows); review replacement")
        if not ARCHIVE.exists():
            ARCHIVE.write_text(json.dumps({"reason": "Superseded by Eurostat 2026 ECOICOP v2 primary series",
                                           "archived_at": utc_now(), "old_rows": prior},
                                          ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        conn.execute("DELETE FROM macro_release_vintages WHERE series_id IN (?,?,?)", tuple(SERIES))
        for row in rows:
            conn.execute("""INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], utc_now()))
    MACRO_DETAIL_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"replaced": len(prior), "verified": len(rows), "configured": changed}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
