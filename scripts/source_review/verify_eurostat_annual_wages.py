"""Replace undefined annual wage headlines with explicit official hourly wage cost growth."""

import hashlib
from concurrent.futures import ThreadPoolExecutor

import requests

from backend.storage.sqlite_store import ROOT
from scripts.source_review.verify_eurostat_annual import apply_annual


def fetch(country):
    params = dict(
        lang="EN",
        freq="A",
        unit="PCH_PRE",
        nace_r2="B-S",
        lcstruct="D11",
        geo="EA20" if country == "EA" else country,
        sinceTimePeriod="2022",
    )
    r = requests.get(
        "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/lc_lci_r2_a",
        params=params,
        timeout=30,
    )
    r.raise_for_status()
    d = r.json()
    for key, value in params.items():
        if key in {"lang", "sinceTimePeriod"}:
            continue
        if set(d["dimension"][key]["category"]["index"]) != {value}:
            raise ValueError("Unexpected dimension " + key)
    if d["size"][:-1] != [1] * (len(d["size"]) - 1):
        raise ValueError("Ambiguous wage series")
    path = (
        ROOT
        / f"data/official_sources/eurostat_annual_{country.lower()}_wages_20260927.json"
    )
    path.write_bytes(r.content)
    rows = []
    for year, index in d["dimension"]["time"]["category"]["index"].items():
        if year not in {"2022", "2023", "2024", "2025"}:
            continue
        if str(index) not in d["value"]:
            raise ValueError("Official wage observation missing")
        rows.append(
            dict(
                country=country,
                series_id=f"MACRO_{country}_WAGES_HEADLINE",
                period=year,
                release_vintage="2026-09-27",
                value=d["value"][str(index)],
                unit="% hourly wage cost annual change",
                source="Eurostat lc_lci_r2_a D11",
                source_url=r.url,
                definition="Nominal hourly wage and salary costs; official annual percentage change, NACE Rev.2 B-S, component D11 (includes bonuses); not total labour costs or negotiated wages"
                + (
                    "; euro area 20 countries, fixed composition"
                    if country == "EA"
                    else "; " + country
                ),
                response_sha256=hashlib.sha256(r.content).hexdigest(),
                verified_at="2026-09-27",
                version_label="API 版本取得日",
                flags=d.get("status", {}).get(str(index), ""),
                official_updated_at=d.get("updated", ""),
            )
        )
    if len(rows) != 4:
        raise ValueError("Incomplete annual wages")
    return country, "wages", rows


def run():
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(fetch, ["EA", "DE", "FR", "IT", "ES"]))
    return apply_annual(results)


if __name__ == "__main__":
    print(run())
