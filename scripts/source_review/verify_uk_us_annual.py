"""Review annual ONS headline values and BEA real GDP annual growth."""

import csv
import hashlib
import io
import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from backend.official_data.workbook_reader import cells
from backend.storage.sqlite_store import ROOT
from scripts.source_review.verify_eurostat_annual import apply_annual


def parse():
    results = []
    for dimension, name, code, title, url, unit in [
        (
            "growth",
            "uk_gdp_annual",
            "IHYP",
            "Gross Domestic Product: Year on Year growth: CVM SA %",
            "https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ihyp/pn2",
            "% real GDP annual change",
        ),
        (
            "employment",
            "uk_unemployment_annual",
            "MGSX",
            "Unemployment rate (aged 16 and over, seasonally adjusted): %",
            "https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
            "% annual unemployment, age 16+, SA",
        ),
        (
            "wages",
            "kai7",
            "KAI7",
            "AWE: Whole Economy Level (£): Seasonally Adjusted Regular Pay Excluding Arrears",
            "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai7/lms",
            "% average weekly regular pay annual change",
        ),
    ]:
        raw = (ROOT / f"data/official_sources/ons_{name}_20260927.json").read_bytes()
        d = json.loads(raw)
        meta = d["description"]
        if meta["cdid"] != code or meta["title"] != title:
            raise ValueError("Unexpected ONS measure")
        vintage = (
            datetime.fromisoformat(meta["releaseDate"].replace("Z", "+00:00"))
            .astimezone(ZoneInfo("Europe/London"))
            .date()
            .isoformat()
        )
        values = {r["date"]: Decimal(r["value"]) for r in d["years"] if r["value"]}
        rows = []
        for year in ["2022", "2023", "2024", "2025"]:
            value = (
                float(values[year])
                if dimension != "wages"
                else float(
                    ((values[year] / values[str(int(year) - 1)] - 1) * 100).quantize(
                        Decimal("0.1"), rounding=ROUND_HALF_UP
                    )
                )
            )
            definition = title + "; annual official series"
            if dimension == "wages":
                definition += "; percent change calculated from rounded annual pound levels, rounded to one decimal; excludes bonuses and arrears; not published three-month earnings growth"
            rows.append(
                dict(
                    country="UK",
                    series_id=f"MACRO_UK_{dimension.upper()}_HEADLINE",
                    period=year,
                    release_vintage=vintage,
                    value=value,
                    unit=unit,
                    source="ONS " + code,
                    source_url=url,
                    definition=definition,
                    response_sha256=hashlib.sha256(raw).hexdigest(),
                    verified_at="2026-09-27",
                )
            )
        results.append(("UK", dimension, rows))
    raw = (ROOT / "data/official_sources/ons_d7g7_20260927.csv").read_bytes()
    records = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    meta = dict(records[:8])
    if (
        meta["CDID"] != "D7G7"
        or meta["Title"] != "CPI ANNUAL RATE 00: ALL ITEMS 2015=100"
    ):
        raise ValueError("Wrong ONS CPI")
    rows = [
        dict(
            country="UK",
            series_id="MACRO_UK_INFLATION_HEADLINE",
            period=r[0],
            release_vintage=datetime.strptime(meta["Release date"], "%d-%m-%Y")
            .date()
            .isoformat(),
            value=float(r[1]),
            unit="% CPI annual average change",
            source="ONS D7G7 annual",
            source_url="https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23",
            definition="All-items CPI annual average change; official year row; not CPIH or December annual rate",
            response_sha256=hashlib.sha256(raw).hexdigest(),
            verified_at="2026-09-27",
        )
        for r in records[8:]
        if len(r) == 2 and r[0] in ["2022", "2023", "2024", "2025"]
    ]
    if len(rows) != 4:
        raise ValueError("Missing annual CPI")
    results.append(("UK", "inflation", rows))
    raw = (ROOT / "data/official_sources/bea_section1_20261009.xlsx").read_bytes()
    sheet = cells(raw, "T10101-A")
    if (
        sheet[9]["C"] != "A191RL"
        or sheet[3]["A"] != "Annual data from 1930 to 2025"
        or sheet[5]["A"] != "Data published September 30, 2026"
    ):
        raise ValueError("Wrong BEA annual GDP/vintage")
    rows = [
        dict(
            country="US",
            series_id="MACRO_US_GROWTH_HEADLINE",
            period=p,
            release_vintage="2026-09-30",
            value=float(sheet[9][col]),
            unit="% real GDP annual change",
            source="BEA NIPA Table 1.1.1",
            source_url="https://apps.bea.gov/national/Release/XLS/Survey/Section1All_xls.xlsx",
            definition="Annual percent change in real gross domestic product; A191RL, not quarterly annualized growth",
            response_sha256=hashlib.sha256(raw).hexdigest(),
            verified_at="2026-10-09",
        )
        for col, p in sheet[8].items()
        if p in ["2022", "2023", "2024", "2025"]
    ]
    if len(rows) != 4:
        raise ValueError("Missing annual GDP")
    results.append(("US", "growth", rows))
    return results


if __name__ == "__main__":
    print(apply_annual(parse()))
