"""Use the official current euro-area membership consistently for all periods."""

import hashlib
import json

from backend.storage.sqlite_store import ROOT
from backend.validation.observation_calculations import read_input, recompute
from scripts.maintenance.reconcile_ytd_observations import DIR, apply, select, spec
from scripts.source_review.verify_eurostat_annual import apply_annual


def build():
    f = "eurostat_annual_ea21_employment_20260927.json"
    raw = (DIR / f).read_bytes()
    d = json.loads(raw)
    meta = json.loads((DIR / ("request_" + f + ".json")).read_text())
    rows = []
    expected = {
        "geo": "EA21",
        "freq": "A",
        "age": "Y15-74",
        "sex": "T",
        "unit": "PC_ACT",
    }
    for k, v in expected.items():
        if set(d["dimension"][k]["category"]["index"]) != {v}:
            raise ValueError("Wrong EA21 dimension " + k)
    for year in ["2022", "2023", "2024", "2025"]:
        i = d["dimension"]["time"]["category"]["index"][year]
        if str(i) not in d["value"]:
            raise ValueError("Missing backcast annual observation")
        rows.append(
            dict(
                country="EA",
                series_id="MACRO_EA_EMPLOYMENT_HEADLINE",
                period=year,
                release_vintage="2026-09-27",
                value=d["value"][str(i)],
                unit="% annual unemployment, age 15-74, EA21",
                source="Eurostat une_rt_a EA21",
                source_url=meta["source_url"],
                definition="Euro area 21 countries fixed composition, including Bulgaria；official backcast annual average, both sexes age 15–74, percentage of active population；2022–2025 全部採 EA21，与当前官方EA_UNEMPLOYMENT序列一致，未把EA20历史与EA21 YTD混接",
                response_sha256=hashlib.sha256(raw).hexdigest(),
                verified_at="2026-09-27",
                version_label="API 版本取得日",
            )
        )
    f = "ytd_eurostat_ea21_employment_20260927.json"
    d = json.loads((DIR / f).read_text())
    meta = json.loads((DIR / ("request_" + f + ".json")).read_text())
    dims = {
        "geo": "EA21",
        "freq": "M",
        "age": "TOTAL",
        "sex": "T",
        "s_adj": "SA",
        "unit": "PC_ACT",
    }
    p = [f"2026-{i:02d}" for i in range(1, 8)]
    inp = select(spec(f, "eurostat", dimensions=dims), p)
    read_input(inp)
    r = dict(
        country="EA",
        series_id="MACRO_EA_EMPLOYMENT_HEADLINE",
        period="2026 YTD",
        release_vintage="2026-09-27",
        source="Eurostat EA21 官方輸入／系統計算",
        source_url=meta["source_url"],
        definition="Euro area 21 countries fixed composition including Bulgaria；2026 Jan–Jul officially published seasonally adjusted harmonised unemployment rates, TOTAL, both sexes；等權月份算術平均，非勞動力加權年率；歷史2022–2025同步改用官方EA21回溯值；系統計算，非官方公布YTD",
        inputs=[inp],
        formula="mean",
        unit="% YTD unemployment mean, SA, EA21",
        cutoff_period=p[-1],
        verified_at="2026-09-27",
        verification_kind="calculated",
        version_label="官方輸入版本取得日",
    )
    r["value"] = recompute(r)
    return rows, r


if __name__ == "__main__":
    annual, ytd = build()
    original = DIR / "reviewed_numeric_annual_ea_employment_20260927.json"
    archive = ROOT / "data/audits/ea20_employment_evidence_superseded_20260927.json"
    if not archive.exists():
        archive.write_bytes(original.read_bytes())
    apply_annual([("EA", "employment", annual)])
    existing = json.loads((DIR / "calculated_headlines_20260927.json").read_text())[
        "observations"
    ]
    apply(
        [
            r
            for r in existing
            if (r["country"], r["series_id"], r["period"])
            != (ytd["country"], ytd["series_id"], ytd["period"])
        ]
        + [ytd]
    )
    print(
        {
            "annual_backcast": [(r["period"], r["value"]) for r in annual],
            "ytd": ytd["value"],
            "cutoff": ytd["cutoff_period"],
        }
    )
