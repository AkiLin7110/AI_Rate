"""Define survey aggregations explicitly; never invent an official annual statistic."""

import csv
import hashlib
import io
import json
from datetime import datetime

from backend.official_data.workbook_reader import cells
from backend.storage.sqlite_store import ROOT
from backend.validation.observation_calculations import read_input, recompute
from scripts.maintenance.reconcile_ytd_observations import DIR, apply, spec


def build():
    rows = []
    ukfile = "boe_dmp_august2026.xlsx"
    table = cells((DIR / ukfile).read_bytes(), "CPI expectations")
    uk = {
        datetime.strptime(r["A"], "%b-%y").strftime("%Y-%m"): r["D"]
        for r in table.values()
        if len(r.get("A", "")) == 6
        and r["A"][3] == "-"
        and r.get("D") not in (None, "n/a", "")
    }
    ukbase = spec(
        ukfile,
        "xlsx_column",
        sheet="CPI expectations",
        identity_cells={"D3": "1-year ahead expectations", "D4": "Single month"},
        value_column="D",
    )
    csvfile = "ecb_spf_1y_20260927.csv"
    cross = DIR / "ecb_spf_hicp_history_20260927.html"
    eabase = spec(
        csvfile,
        "ecb_spf_1y",
        crosscheck_artifact=str(cross.relative_to(ROOT)),
        crosscheck_sha256=hashlib.sha256(cross.read_bytes()).hexdigest(),
    )
    ea = {}
    for r in csv.DictReader(io.StringIO((DIR / csvfile).read_text())):
        y, m = map(int, r["TIME_PERIOD"].split("-"))
        p = f"{y} Q1" if m == 12 else f"{y-1} Q{m//3+1}"
        if 2022 <= int(p[:4]) <= 2026:
            ea[p] = r["OBS_VALUE"]
    for c, base, values in [("UK", ukbase, uk), ("EA", eabase, ea)]:
        for y in range(2022, 2027):
            periods = sorted(p for p in values if p.startswith(str(y)))
            expected = (
                8
                if c == "UK" and y in [2022, 2026]
                else 12 if c == "UK" else 3 if y == 2026 else 4
            )
            if len(periods) != expected:
                raise ValueError("Incomplete survey coverage")
            inp = dict(base, periods=periods, values=[values[p] for p in periods])
            read_input(inp)
            cutoff = periods[-1]
            definition = (
                (
                    "BoE DMP企業未來一年CPI通膨預期；單月調查平均的等權算術平均，非官方年度公布值，非自家產品價格預期；"
                    + (
                        "2022僅May–Dec 8個月，非全年，未補Jan–Apr；"
                        if y == 2022
                        else ""
                    )
                    if c == "UK"
                    else "ECB SPF專業預測者未來一年HICP通膨預期；季度未四捨五入平均值的等權算術平均，非下一曆年預期，非長期預期；API目標月份逐項對照官方調查季度表；"
                )
                + "涵蓋 "
                + periods[0]
                + " 至 "
                + cutoff
                + "；系統計算，非官方公布年度／YTD值；四捨五入至小數一位"
            )
            row = dict(
                country=c,
                series_id=f"MACRO_{c}_SURVEYS_HEADLINE",
                period="2026 YTD" if y == 2026 else str(y),
                release_vintage="2026-09-27",
                source=(
                    "BoE DMP 官方輸入／系統計算"
                    if c == "UK"
                    else "ECB SPF 官方輸入／系統計算"
                ),
                source_url=(
                    "https://www.bankofengland.co.uk/-/media/boe/files/decision-maker-panel-survey/2026/monthly-dmp-data-august-2026.xlsx"
                    if c == "UK"
                    else "https://data-api.ecb.europa.eu/service/data/SPF/M.U2.HICP.POINT.P12M.Q.AVG?startPeriod=2022-01&format=csvdata"
                ),
                definition=definition,
                inputs=[inp],
                formula="mean",
                unit=(
                    "% CPI 1y expectation, available-month mean"
                    if c == "UK"
                    else "% HICP 1y expectation, survey-round mean"
                ),
                cutoff_period=cutoff,
                verified_at="2026-09-27",
                verification_kind="calculated",
                version_label="官方輸入版本取得日",
            )
            row["value"] = recompute(row)
            rows.append(row)
    return rows


if __name__ == "__main__":
    new = build()
    existing = json.loads((DIR / "calculated_headlines_20260927.json").read_text())[
        "observations"
    ]
    print([(r["country"], r["period"], r["value"]) for r in new])
    apply(existing + new)
