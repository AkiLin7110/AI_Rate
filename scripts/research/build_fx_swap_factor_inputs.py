"""Normalize archived official downloads; no market data or operational DB writes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from backend.market.fx_swap_backtest import advance
from backend.market.fx_swap_factors import rows
from backend.market.fx_swap_nzd import source_date
from backend.official_data.workbook_reader import cells
from backend.settings import SOURCE_ROOT


def normalize(evidence, end="2026-11-26"):
    import QuantLib as ql

    output, inputs = [], []
    euro = ql.TARGET()
    us = ql.UnitedStates(ql.UnitedStates.Settlement)
    uk = ql.UnitedKingdom(ql.UnitedKingdom.Settlement)

    def add(series, day, value, unit, url, cal, lag):
        if not "2019-12-01" <= day <= end:
            return
        output.append(
            dict(
                series=series,
                observation_date=day,
                available_date=advance(cal, day, lag),
                value=float(value),
                unit=unit,
                source_url=url,
                timing=f"current_vintage_conservative_{lag}_local_bank_day_release_proxy_not_archived_timestamp",
            )
        )

    weekly = {}
    for name, series in (
        ("ecb-current-accounts.csv", "eur_current_accounts"),
        ("ecb-deposit-facility.csv", "eur_deposit_facility"),
    ):
        path = evidence / name
        inputs.append(path)
        values = {}
        for row in rows(path):
            if row["UNIT"] != "EUR" or row["UNIT_MULT"] != "6" or row["FREQ"] != "W":
                raise ValueError("Unexpected ECB unit or frequency")
            year, week = map(int, row["TIME_PERIOD"].split("-W"))
            day = date.fromisocalendar(year, week, 5).isoformat()
            values[day] = float(row["OBS_VALUE"])
            add(
                series,
                day,
                row["OBS_VALUE"],
                "EUR_million_weekly_end",
                "https://data-api.ecb.europa.eu/service/data/"
                + row["KEY"].replace(".", "/", 1),
                euro,
                3,
            )
        weekly[series] = values
    for day in sorted(
        set(weekly["eur_current_accounts"]) & set(weekly["eur_deposit_facility"])
    ):
        add(
            "eur_reserves",
            day,
            weekly["eur_current_accounts"][day] + weekly["eur_deposit_facility"][day],
            "EUR_million_weekly_sum_includes_minimum_reserves_not_excess",
            "https://data.ecb.europa.eu/data/datasets/ILM",
            euro,
            3,
        )
    path = evidence / "ecb-excess-liquidity.csv"
    inputs.append(path)
    for row in rows(path):
        if row["UNIT"] != "EUR" or row["UNIT_MULT"] != "6" or row["FREQ"] != "D":
            raise ValueError("Unexpected ECB excess liquidity unit or frequency")
        add(
            "eur_excess_liquidity",
            row["TIME_PERIOD"],
            row["OBS_VALUE"],
            "EUR_million_daily",
            "https://data-api.ecb.europa.eu/service/data/ILM/D.U2.C.EXLIQ.U2.EUR",
            euro,
            2,
        )
    archive = evidence / "FRB_h41_xml.zip"
    inputs.append(archive)
    fed = {}
    with zipfile.ZipFile(archive) as package, package.open("H41_data.xml") as stream:
        for _, element in ET.iterparse(stream, events=["end"]):
            if not element.tag.endswith("Series"):
                continue
            if element.get("SERIES_NAME") == "RESH4R_XAW_N.WW":
                if element.get("UNIT_MULT") != "1000000":
                    raise ValueError("Unexpected Fed reserves unit")
                for obs in element:
                    if obs.tag.endswith("Obs") and obs.get("OBS_STATUS") == "A":
                        day, value = obs.get("TIME_PERIOD"), float(obs.get("OBS_VALUE"))
                        fed[day] = value
                        add(
                            "us_reserves",
                            day,
                            value,
                            "USD_million_weekly_average",
                            "https://www.federalreserve.gov/releases/h41/data/FRB_h41_xml.zip",
                            us,
                            3,
                        )
            element.clear()
    if not fed:
        raise ValueError("No verified H41 reserves series")
    mirror = evidence / "fed-wresbal-retry.csv"
    if mirror.is_file():
        inputs.append(mirror)
        for row in rows(mirror):
            if (
                row["observation_date"] in fed
                and float(row["WRESBAL"]) != fed[row["observation_date"]]
            ):
                raise ValueError("Fed/FRED reserves cross-check failed")
    rrp = {}
    for path in sorted(evidence.glob("nyfed-rrp-20*.json")):
        inputs.append(path)
        for row in json.loads(path.read_text())["repo"]["operations"]:
            if row["operationType"] == "Reverse Repo" and row["term"] == "Overnight":
                key = row["operationId"]
                value = (row["settlementDate"], float(row["totalAmtAccepted"]) / 1e6)
                if key in rrp and rrp[key] != value:
                    raise ValueError("Conflicting ON RRP vintage")
                rrp[key] = value
    sums = defaultdict(float)
    for day, value in rrp.values():
        sums[day] += value
    for day, value in sorted(sums.items()):
        add(
            "us_on_rrp",
            day,
            value,
            "USD_million_overnight_reverse_repo",
            "https://markets.newyorkfed.org/api/rp/results/search.json",
            us,
            1,
        )
    for path in sorted(evidence.glob("official-*/boe-str.xlsx")):
        inputs.append(path)
        table = cells(path.read_bytes(), " ST OMO Summary")
        if table[2].get("A") != "Operation date" or "Allocated" not in table[2].get(
            "D", ""
        ):
            raise ValueError("Unexpected BoE STR schema")
        for index, row in table.items():
            if index > 2 and row.get("A"):
                day = source_date(row["A"]).isoformat()
                add(
                    "gbp_str_allocation",
                    day,
                    row["D"],
                    "GBP_million_BoE_STR_not_market_GC_repo",
                    "https://www.bankofengland.co.uk/-/media/boe/files/markets/other-market-operations/short-term-repo-omos-by-operation.xlsx",
                    uk,
                    1,
                )
    keys = [(r["series"], r["observation_date"]) for r in output]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate normalized series date")
    return output, inputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence",
        type=Path,
        default=SOURCE_ROOT / ".runtime/logs/fx-factor-opportunities/evidence",
    )
    args = parser.parse_args(argv)
    if not args.evidence.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error("Keep licensed/evidence outputs in .runtime")
    output, inputs = normalize(args.evidence)
    with (args.evidence / "official-factors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)
    old = (
        SOURCE_ROOT
        / ".runtime/logs/fx-trigger-analysis/evidence/boe-sonia-bankrate.json"
    )
    shutil.copyfile(old, args.evidence / old.name)
    inputs.append(old)
    summary = {
        series: dict(
            rows=len(values),
            first=min(r["observation_date"] for r in values),
            last=max(r["observation_date"] for r in values),
        )
        for series in sorted({r["series"] for r in output})
        for values in [[r for r in output if r["series"] == series]]
    }
    receipt = dict(
        series=summary,
        source_hashes={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs
        },
        normalized_sha256=hashlib.sha256(
            (args.evidence / "official-factors.csv").read_bytes()
        ).hexdigest(),
        constraints=[
            "ECB weekly reserves proxy includes minimum reserves; not daily EXLIQ",
            "Fed weekly average vs ECB weekly snapshot are not same accounting concept",
            "Current-vintage release-date rules only; no point-in-time revision archive",
            "ON RRP is a separate operation, not bank reserve balance",
            "BoE STR allocation is not a market GC repo rate",
        ],
    )
    (args.evidence / "normalized-inputs.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2)
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
