"""Verify US annual headline histories with explicit PCE and BLS definitions."""

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

from backend.official_data.workbook_reader import cells
from backend.storage.sqlite_store import ROOT
from scripts.source_review.verify_bea_pce import URL as BEA_URL
from scripts.source_review.verify_eurostat_annual import apply_annual

BLS_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"


def round1(x):
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def parse():
    results = []
    content = (ROOT / "data/official_sources/bea_section2_20260927.xlsx").read_bytes()
    sheet = cells(content, "T20304-A")
    if (
        sheet[9]["C"] != "DPCERG"
        or sheet[3]["A"] != "Annual data from 1929 to 2025"
        or sheet[5]["A"] != "Data published August 26, 2026"
    ):
        raise ValueError("Wrong BEA annual PCE table/vintage")
    indices = {
        p: Decimal(sheet[9][col])
        for col, p in sheet[8].items()
        if len(p) == 4 and p.isdigit()
    }
    rows = []
    for year in ["2022", "2023", "2024", "2025"]:
        value = round1((indices[year] / indices[str(int(year) - 1)] - 1) * 100)
        rows.append(
            dict(
                country="US",
                series_id="MACRO_US_INFLATION_HEADLINE",
                period=year,
                release_vintage="2026-08-26",
                value=value,
                unit="% PCE annual average price change",
                source="BEA NIPA Table 2.3.4",
                source_url=BEA_URL,
                definition="Annual PCE chain-type price index percent change; annual index divided by prior annual index, rounded to one decimal; not CPI",
                current_index=str(indices[year]),
                prior_index=str(indices[str(int(year) - 1)]),
                response_sha256=hashlib.sha256(content).hexdigest(),
                verified_at="2026-09-27",
            )
        )
    results.append(("US", "inflation", rows))
    raw = (ROOT / "data/official_sources/bls_annual_20260927.json").read_bytes()
    d = json.loads(raw)
    if d["status"] != "REQUEST_SUCCEEDED":
        raise ValueError("BLS unsuccessful")
    for dimension, code, unit, definition in [
        (
            "employment",
            "LNU04000000",
            "% annual unemployment, age 16+",
            "Civilian unemployment, both sexes, age 16+, not seasonally adjusted; official M13 annual average",
        ),
        (
            "wages",
            "CEU0500000003",
            "% average hourly earnings annual change",
            "Total private, all employees, average hourly earnings, not seasonally adjusted; official M13 annual averages; yearly percentage change rounded to one decimal",
        ),
    ]:
        series = next(s for s in d["Results"]["series"] if s["seriesID"] == code)
        values = {
            r["year"]: Decimal(r["value"])
            for r in series["data"]
            if r["period"] == "M13"
        }
        rows = []
        for year in ["2022", "2023", "2024", "2025"]:
            value = (
                float(values[year])
                if dimension == "employment"
                else round1((values[year] / values[str(int(year) - 1)] - 1) * 100)
            )
            rows.append(
                dict(
                    country="US",
                    series_id=f"MACRO_US_{dimension.upper()}_HEADLINE",
                    period=year,
                    release_vintage="2026-09-27",
                    value=value,
                    unit=unit,
                    source="BLS " + code + " annual average",
                    source_url=BLS_URL,
                    definition=definition
                    + (
                        "; "
                        + "; ".join(
                            n.get("text", "")
                            for r in series["data"]
                            if r["period"] == "M13" and r["year"] == year
                            for n in r.get("footnotes", [])
                            if n.get("text")
                        )
                        if any(
                            n.get("text")
                            for r in series["data"]
                            if r["period"] == "M13" and r["year"] == year
                            for n in r.get("footnotes", [])
                        )
                        else ""
                    ),
                    official_series_id=code,
                    official_period="M13",
                    response_sha256=hashlib.sha256(raw).hexdigest(),
                    verified_at="2026-09-27",
                    version_label="API 版本取得日",
                )
            )
        results.append(("US", dimension, rows))
    return results


if __name__ == "__main__":
    print(apply_annual(parse()))
