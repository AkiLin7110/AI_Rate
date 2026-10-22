"""Capture exact annual GDP, HICP and unemployment series for historic headlines."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)

SPECS = {
    "growth": (
        "nama_10_gdp",
        {"freq": "A", "unit": "CLV_PCH_PRE", "na_item": "B1GQ"},
        "% real GDP annual change",
        "Annual real GDP growth, chain linked volumes, percentage change on previous year",
    ),
    "inflation": (
        "prc_hicp_aind",
        {"freq": "A", "unit": "RCH_A_AVG", "coicop": "CP00"},
        "% HICP annual average change",
        "All-items HICP, annual average index change; not December year-on-year",
    ),
    "employment": (
        "une_rt_a",
        {"freq": "A", "unit": "PC_ACT", "sex": "T", "age": "Y15-74"},
        "% annual unemployment, age 15-74",
        "Annual average unemployment rate, both sexes, age 15-74, percentage of active population",
    ),
}


def fetch(task):
    country, dimension = task
    dataset, params, unit, definition = SPECS[dimension]
    geo = "EA20" if country == "EA" else country
    r = requests.get(
        "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
        + dataset,
        params=dict(lang="EN", geo=geo, sinceTimePeriod="2022", **params),
        timeout=30,
    )
    r.raise_for_status()
    d = r.json()
    for key, val in dict(geo=geo, **params).items():
        if set(d["dimension"][key]["category"]["index"]) != {val}:
            raise ValueError("Wrong official dimension " + key)
    if d["size"][:-1] != [1] * (len(d["size"]) - 1):
        raise ValueError("Ambiguous official series")
    filename = (
        ROOT
        / f"data/official_sources/eurostat_annual_{country.lower()}_{dimension}_20260927.json"
    )
    filename.write_bytes(r.content)
    rows = []
    for period, index in d["dimension"]["time"]["category"]["index"].items():
        if period not in {"2022", "2023", "2024", "2025"}:
            continue
        if str(index) not in d.get("value", {}):
            raise ValueError("Missing official annual observation")
        rows.append(
            dict(
                country=country,
                series_id=f"MACRO_{country}_{dimension.upper()}_HEADLINE",
                period=period,
                release_vintage="2026-09-27",
                value=d["value"][str(index)],
                unit=unit,
                source="Eurostat " + dataset,
                source_url=r.url,
                definition=definition
                + (
                    "; euro area 20 countries, fixed composition"
                    if country == "EA"
                    else "; " + country
                ),
                response_sha256=hashlib.sha256(r.content).hexdigest(),
                verified_at="2026-09-27",
                version_label="API 版本取得日",
                flags=d.get("status", {}).get(str(index), ""),
            )
        )
    if len(rows) != 4:
        raise ValueError("Incomplete annual history")
    return country, dimension, rows


def run():
    tasks = [(c, k) for c in ["EA", "DE", "FR", "IT", "ES"] for k in SPECS]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch, tasks))
    return apply_annual(results)


def apply_annual(results):
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    archives = []
    total = 0
    for country, dimension, rows in results:
        evidence = (
            ROOT
            / f"data/official_sources/reviewed_numeric_annual_{country.lower()}_{dimension}_20260927.json"
        )
        evidence.write_text(
            json.dumps(dict(source_name=rows[0]["source"], observations=rows), indent=2)
            + "\n"
        )
        market = next(m for m in config["markets"] if m["code"] == country)
        detail = market["dimensions"][dimension]
        old = detail["history_5y"]
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            sid = rows[0]["series_id"]
            periods = tuple(r["period"] for r in rows)
            placeholders = ",".join("?" for _ in periods)
            oldrows = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period IN ({placeholders})",
                    (sid, *periods),
                )
            ]
            archives.append(
                dict(
                    country=country,
                    dimension=dimension,
                    old_history=old,
                    old_rows=oldrows,
                )
            )
            archive = ROOT / "data/audits/annual_headline_originals_20260927.json"
            previous = json.loads(archive.read_text()) if archive.exists() else []
            keys = {(a["country"], a["dimension"]) for a in previous}
            if (country, dimension) not in keys:
                previous.append(archives[-1])
                archive.write_text(
                    json.dumps(previous, ensure_ascii=False, indent=2) + "\n"
                )
            conn.execute(
                f"DELETE FROM macro_release_vintages WHERE series_id=? AND reference_period IN ({placeholders})",
                (sid, *periods),
            )
            for row in rows:
                conn.execute(
                    "INSERT INTO macro_release_vintages(series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        sid,
                        row["period"],
                        row["release_vintage"],
                        row["value"],
                        row["unit"],
                        row["source"],
                        row["source_url"],
                        utc_now(),
                    ),
                )
        detail["history_5y"] = [
            dict(
                period=r["period"],
                value=r["value"],
                unit=r["unit"],
                source=r["source"],
                source_url=r["source_url"],
                release_vintage=r["release_vintage"],
            )
            for r in rows
        ] + [r for r in old if r["period"] not in periods]
        detail["history_definition"] = rows[0]["definition"]
        total += len(rows)
    MACRO_DETAIL_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(verified=total)


if __name__ == "__main__":
    print(run())
