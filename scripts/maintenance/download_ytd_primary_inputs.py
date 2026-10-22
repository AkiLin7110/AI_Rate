"""Capture primary index/level inputs; never replace them with growth-rate averages."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import certifi
import requests

from backend.storage.sqlite_store import ROOT

CA = Path(certifi.where())


def capture(task):
    name, url, params, post = task
    kwargs = dict(timeout=40, verify=str(CA) if CA.exists() else True)
    try:
        r = (
            requests.post(url, data=post, **kwargs)
            if post
            else requests.get(url, params=params, **kwargs)
        )
        r.raise_for_status()
        p = ROOT / "data/official_sources" / name
        p.write_bytes(r.content)
        metadata = dict(
            source_url=r.url,
            status_code=r.status_code,
            content_type=r.headers.get("Content-Type", ""),
            request_parameters=params or post,
        )
        (ROOT / "data/official_sources" / ("request_" + name + ".json")).write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n"
        )
        print(name, r.status_code, len(r.content), flush=True)
    except Exception as e:
        print(name, type(e).__name__, str(e)[:130], flush=True)


def run():
    base = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
    tasks = []
    for country in ["EA", "DE", "FR", "IT", "ES"]:
        geo = "EA20" if country == "EA" else country
        for dimension, dataset, params in [
            (
                "inflation",
                "prc_hicp_minr",
                dict(
                    freq="M",
                    unit="I25",
                    coicop18="TOTAL",
                    geo=geo,
                    sinceTimePeriod="2025-01",
                ),
            ),
            (
                "growth",
                "namq_10_gdp",
                dict(
                    freq="Q",
                    unit="CLV20_MEUR",
                    na_item="B1GQ",
                    s_adj="SCA",
                    geo=geo,
                    sinceTimePeriod="2025-Q1",
                ),
            ),
            (
                "employment",
                "une_rt_m",
                dict(
                    freq="M",
                    unit="PC_ACT",
                    age="Y15-74",
                    sex="T",
                    s_adj="SA",
                    geo=geo,
                    sinceTimePeriod="2026-01",
                ),
            ),
            (
                "wages",
                "lc_lci_r2_q",
                dict(
                    freq="Q",
                    unit="I20",
                    nace_r2="B-S",
                    lcstruct="D11",
                    s_adj="NSA",
                    geo=geo,
                    sinceTimePeriod="2025-Q1",
                ),
            ),
        ]:
            tasks.append(
                (
                    f"ytd_eurostat_{country.lower()}_{dimension}_20260927.json",
                    base + dataset,
                    dict(lang="EN", **params),
                    None,
                )
            )
    tasks += [
        (
            "ytd_ons_cpi_d7bt_20260927.json",
            "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7bt/mm23/data",
            None,
            None,
        ),
        (
            "ytd_ons_gdp_abmi_20260927.json",
            "https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/abmi/pn2/data",
            None,
            None,
        ),
        (
            "ytd_bls_unemployment_20260927.json",
            "https://api.bls.gov/publicAPI/v2/timeseries/data/LNU04000000",
            dict(startyear="2025", endyear="2026"),
            None,
        ),
        (
            "ytd_bls_wages_20260927.json",
            "https://api.bls.gov/publicAPI/v2/timeseries/data/CEU0500000003",
            dict(startyear="2025", endyear="2026"),
            None,
        ),
        (
            "ytd_umich_annual32_20260927.html",
            "https://data.sca.isr.umich.edu/data-archive/mine.php",
            None,
            dict(table="32", year="2026", qorm="Y", order="asc", format="View Below"),
        ),
    ]
    with ThreadPoolExecutor(max_workers=3) as p:
        list(p.map(capture, tasks))


if __name__ == "__main__":
    run()
