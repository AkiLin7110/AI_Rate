"""Explicit replacement of undefined YTD with reproducible period calculations."""

import hashlib
import json

from backend.official_data.workbook_reader import cells
from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)
from backend.validation.observation_calculations import read_input, recompute

DIR = ROOT / "data/official_sources"


def spec(filename, fmt, **kw):
    p = DIR / filename
    return dict(
        artifact=str(p.relative_to(ROOT)),
        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        format=fmt,
        **kw,
    )


def select(s, periods):
    # Collect values through the same source parser used by the independent checker.
    raw = (
        json.loads((ROOT / s["artifact"]).read_text())
        if s["format"] != "xlsx"
        else None
    )
    if s["format"] == "eurostat":
        out = {
            p: str(raw["value"][str(i)])
            for p, i in raw["dimension"]["time"]["category"]["index"].items()
            if str(i) in raw.get("value", {})
        }
    elif s["format"] == "ons":
        out = {r["date"]: r["value"] for r in raw[s["frequency"]]}
    elif s["format"] == "bls":
        out = {
            r["year"] + "-" + r["period"]: r["value"]
            for r in raw["Results"]["series"][0]["data"]
        }
    else:
        d = cells((ROOT / s["artifact"]).read_bytes(), s["sheet"])
        out = {
            p: d[s["value_row"]][col]
            for col, p in d[s["period_row"]].items()
            if col in d[s["value_row"]]
        }
    s = dict(s, periods=periods, values=[out[p] for p in periods])
    read_input(s)
    return s


def build():
    rows = []

    def add(country, dim, source, url, definition, inputs, formula, unit, cutoff):
        r = dict(
            country=country,
            series_id=f"MACRO_{country}_{dim.upper()}_HEADLINE",
            period="2026 YTD",
            release_vintage="2026-09-27",
            source=source,
            source_url=url,
            definition=definition
            + "；截止 "
            + cutoff
            + "；系統計算，非官方公布 YTD；四捨五入至小數一位",
            inputs=inputs,
            formula=formula,
            unit=unit,
            cutoff_period=cutoff,
            verified_at="2026-09-27",
            verification_kind="calculated",
            version_label="官方輸入版本取得日",
        )
        r["value"] = recompute(r)
        rows.append(r)

    for c in ["EA", "DE", "FR", "IT", "ES"]:
        geo = "EA20" if c == "EA" else c
        for dim in ["inflation", "growth", "employment", "wages"]:
            if c == "EA" and dim == "employment":
                continue  # EA20 monthly series has ceased; cannot silently substitute EA21.
            suffix = (
                "employment_total"
                if dim == "employment"
                else "wages_ca" if dim == "wages" else dim
            )
            f = f"ytd_eurostat_{c.lower()}_{suffix}_20260927.json"
            d = json.loads((DIR / f).read_text())
            metadata = json.loads((DIR / ("request_" + f + ".json")).read_text())
            dimensions = {
                k: next(iter(v["category"]["index"]))
                for k, v in d["dimension"].items()
                if k != "time" and len(v["category"]["index"]) == 1
            }
            s = spec(f, "eurostat", dimensions=dimensions)
            available = [
                p
                for p, i in d["dimension"]["time"]["category"]["index"].items()
                if p.startswith("2026") and str(i) in d.get("value", {})
            ]
            expected = (
                [f"2026-{i:02d}" for i in range(1, len(available) + 1)]
                if dim in ["inflation", "employment"]
                else [f"2026-Q{i}" for i in range(1, len(available) + 1)]
            )
            if available != expected or dimensions.get("geo") != geo or not available:
                raise ValueError("Incomplete or wrong annual-to-date input " + f)
            inp = [select(s, available)]
            formula = "mean" if dim == "employment" else "same_period_ratio"
            if formula == "same_period_ratio":
                inp.append(select(s, [p.replace("2026", "2025", 1) for p in available]))
            definition = (
                {
                    "inflation": "All-items HICP index I25, ECOICOP v2 TOTAL；年內平均指數相對去年同期平均指數變動",
                    "growth": "Real GDP CLV20_MEUR, B1GQ, SCA；已發布季度總量相對去年相同季度总量變動",
                    "employment": "Harmonised unemployment, TOTAL, both sexes, PC_ACT, SA；已發布月份失業率算術平均（非勞動力加權年率）",
                    "wages": "Hourly wage and salary cost D11, NACE B-S, I20, CA；已發布季度平均指數相對去年同期平均指數變動，含獎金，非協商薪資",
                }[dim]
                + "；"
                + geo
            )
            add(
                c,
                dim,
                "Eurostat 官方輸入／系統計算",
                metadata["source_url"],
                definition,
                inp,
                formula,
                (
                    "% YTD unemployment mean, SA"
                    if dim == "employment"
                    else "% YTD same-period change"
                ),
                available[-1],
            )
    for dim, f, cdid, freq, n, definition, url in [
        (
            "inflation",
            "ytd_ons_cpi_d7bt_20260927.json",
            "D7BT",
            "months",
            8,
            "CPI all-items index 2015=100；Jan–Aug 平均指數相對去年同期",
            "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7bt/mm23/data",
        ),
        (
            "growth",
            "ytd_ons_gdp_abmi_20260927.json",
            "ABMI",
            "quarters",
            2,
            "Real GDP CVM SA £m；Q1–Q2 总量相對去年同期",
            "https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/abmi/pn2/data",
        ),
        (
            "employment",
            "ons_uk_unemployment_annual_20260927.json",
            "MGSX",
            "quarters",
            2,
            "失業率 age 16+ SA；不重疊 Q1、Q2 算術平均，非勞動力加權年率；不平均重疊三個月序列",
            "https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms/data",
        ),
        (
            "wages",
            "ons_kai7_20260927.json",
            "KAI7",
            "months",
            7,
            "Whole economy regular weekly pay excluding arrears, SA, £；Jan–Jul 平均水準相對去年同期，排除獎金",
            "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai7/lms/data",
        ),
    ]:
        d = json.loads((DIR / f).read_text())
        s = spec(f, "ons", cdid=cdid, title=d["description"]["title"], frequency=freq)
        labels = (
            ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG"]
            if freq == "months"
            else ["Q1", "Q2"]
        )
        p = ["2026 " + v for v in labels[:n]]
        inp = [select(s, p)]
        if dim != "employment":
            inp.append(select(s, [v.replace("2026", "2025") for v in p]))
        add(
            "UK",
            dim,
            "ONS 官方輸入／系統計算",
            url,
            definition,
            inp,
            "mean" if dim == "employment" else "same_period_ratio",
            (
                "% YTD unemployment mean, SA"
                if dim == "employment"
                else "% YTD same-period change"
            ),
            p[-1],
        )
    for dim, code in [("employment", "LNU04000000"), ("wages", "CEU0500000003")]:
        s = spec(
            f'ytd_bls_{"unemployment" if dim=="employment" else "wages"}_20260927.json',
            "bls",
            series_id=code,
        )
        p = [f"2026-M{i:02d}" for i in range(1, 9)]
        inp = [select(s, p)]
        if dim == "wages":
            inp.append(select(s, [v.replace("2026", "2025") for v in p]))
        add(
            "US",
            dim,
            "BLS 官方輸入／系統計算",
            "https://api.bls.gov/publicAPI/v2/timeseries/data/" + code,
            (
                "Age 16+ unemployment, NSA；Jan–Aug 算術平均，非勞動力加權年率"
                if dim == "employment"
                else "Total private all employees average hourly earnings, NSA；Jan–Aug 平均水準相對去年同期，含尚未定稿月份"
            ),
            inp,
            "mean" if dim == "employment" else "same_period_ratio",
            (
                "% YTD unemployment mean, NSA"
                if dim == "employment"
                else "% YTD same-period change"
            ),
            p[-1],
        )
    for dim, f, sheet, code, n in [
        ("inflation", "bea_section2_20260927.xlsx", "T20804-M", "DPCERG", 7),
        ("growth", "bea_section1_20260927.xlsx", "T10106-Q", "A191RX", 2),
    ]:
        p = (
            [f"2026M{i:02d}" for i in range(1, n + 1)]
            if dim == "inflation"
            else ["2026Q1", "2026Q2"]
        )
        s = spec(
            f,
            "xlsx",
            sheet=sheet,
            identity_cells={"C9": code, "A5": "Data published August 26, 2026"},
            period_row=8,
            value_row=9,
        )
        add(
            "US",
            dim,
            "BEA 官方輸入／系統計算",
            "https://apps.bea.gov/national/Release/XLS/Survey/"
            + (
                "Section2All_xls.xlsx" if dim == "inflation" else "Section1All_xls.xlsx"
            ),
            (
                "PCE chain-type price index, 2017=100, SA；Jan–Jul 平均指數相對去年同期；非 CPI"
                if dim == "inflation"
                else "Real GDP chained 2017 dollars, SAAR；Q1–Q2 总量相對去年同期，不平均年化季度成長率"
            ),
            [select(s, p), select(s, [v.replace("2026", "2025") for v in p])],
            "same_period_ratio",
            "% YTD same-period change",
            p[-1],
        )
    return rows


def apply(rows):
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    archive = ROOT / "data/audits/undefined_ytd_replacements_20260927.json"
    old = json.loads(archive.read_text()) if archive.exists() else []
    for r in rows:
        c = r["country"]
        dim = r["series_id"].split("_")[2].lower()
        detail = next(m for m in config["markets"] if m["code"] == c)["dimensions"][dim]
        with connect(COUNTRY_DIR / f"market_{c.lower()}.sqlite3") as db:
            previous = [
                dict(x)
                for x in db.execute(
                    "SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period=?",
                    (r["series_id"], r["period"]),
                )
            ]
            if not any(
                x["country"] == c
                and x["series_id"] == r["series_id"]
                and x.get("period", "2026 YTD") == r["period"]
                for x in old
            ):
                old.append(
                    dict(
                        country=c,
                        series_id=r["series_id"],
                        period=r["period"],
                        old_rows=previous,
                        old_history=detail.get("history_5y", []),
                    )
                )
            db.execute(
                "DELETE FROM macro_release_vintages WHERE series_id=? AND reference_period=?",
                (r["series_id"], r["period"]),
            )
            db.execute(
                "INSERT INTO macro_release_vintages(series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    r["series_id"],
                    r["period"],
                    r["release_vintage"],
                    r["value"],
                    r["unit"],
                    r["source"],
                    r["source_url"],
                    utc_now(),
                ),
            )
        detail["history_5y"] = [
            x for x in detail["history_5y"] if x["period"] != r["period"]
        ] + [
            {
                k: r[k]
                for k in [
                    "period",
                    "value",
                    "unit",
                    "source",
                    "source_url",
                    "release_vintage",
                    "definition",
                    "cutoff_period",
                    "verification_kind",
                ]
            }
        ]
    archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
    MACRO_DETAIL_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    )
    (DIR / "calculated_headlines_20260927.json").write_text(
        json.dumps(dict(observations=rows), ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    rows = build()
    print(
        [(r["country"], r["series_id"], r["value"], r["cutoff_period"]) for r in rows]
    )
    apply(rows)
