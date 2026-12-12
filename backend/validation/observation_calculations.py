"""Recompute derived statistics from immutable, identified primary inputs."""

import csv
import hashlib
import html
import io
import json
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlparse

from backend.official_data.workbook_reader import cells
from backend.storage.sqlite_store import ROOT


def read_input(spec):
    path = ROOT / spec["artifact"]
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("Primary input changed: " + spec["artifact"])
    kind = spec["format"]
    if kind == "eurostat":
        d = json.loads(raw)
        for key, value in spec["dimensions"].items():
            if set(d["dimension"][key]["category"]["index"]) != {value}:
                raise ValueError("Wrong Eurostat dimension " + key)
        if d["size"][:-1] != [1] * (len(d["size"]) - 1):
            raise ValueError("Ambiguous Eurostat series")
        out = {
            p: Decimal(str(d["value"][str(i)]))
            for p, i in d["dimension"]["time"]["category"]["index"].items()
            if str(i) in d.get("value", {})
        }
    elif kind == "ons":
        d = json.loads(raw)
        if (
            d["description"]["cdid"] != spec["cdid"]
            or d["description"]["title"] != spec["title"]
        ):
            raise ValueError("Wrong ONS series")
        out = {
            r["date"]: Decimal(r["value"])
            for r in d[spec["frequency"]]
            if r.get("value") not in ("", None)
        }
    elif kind == "bls":
        d = json.loads(raw)
        if (
            d["status"] != "REQUEST_SUCCEEDED"
            or len(d["Results"]["series"]) != 1
            or d["Results"]["series"][0]["seriesID"] != spec["series_id"]
        ):
            raise ValueError("Wrong BLS series")
        out = {
            r["year"] + "-" + r["period"]: Decimal(r["value"])
            for r in d["Results"]["series"][0]["data"]
            if r["value"] != "-"
        }
    elif kind == "xlsx_column":
        d = cells(raw, spec["sheet"])
        for cell, expected in spec["identity_cells"].items():
            col = "".join(c for c in cell if c.isalpha())
            row = int("".join(c for c in cell if c.isdigit()))
            if d[row][col] != expected:
                raise ValueError("Wrong survey workbook column " + cell)
        out = {
            datetime.strptime(r["A"], "%b-%y").strftime("%Y-%m"): Decimal(
                r[spec["value_column"]]
            )
            for r in d.values()
            if re.fullmatch(r"[A-Za-z]{3}-\d{2}", r.get("A", ""))
            and r.get(spec["value_column"]) not in (None, "n/a", "")
        }
    elif kind == "ecb_spf_1y":
        check = ROOT / spec["crosscheck_artifact"]
        cross = check.read_bytes()
        if hashlib.sha256(cross).hexdigest() != spec["crosscheck_sha256"]:
            raise ValueError("SPF table changed")
        published = {}
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", cross.decode(), re.S):
            cols = [
                html.unescape(re.sub("<[^>]+>", "", c)).strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)
            ]
            if len(cols) == 7 and re.fullmatch(r"202[2-6] Q[1-4]", cols[0]):
                published[cols[0]] = Decimal(cols[4])
        out = {}
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            expected = {
                "KEY": "SPF.M.U2.HICP.POINT.P12M.Q.AVG",
                "FREQ": "M",
                "REF_AREA": "U2",
                "FCT_HORIZON": "P12M",
                "FCT_SOURCE": "AVG",
                "SURVEY_FREQ": "Q",
                "UNIT": "PCPA",
                "UNIT_MULT": "0",
            }
            if any(r[k] != v for k, v in expected.items()):
                raise ValueError("Wrong SPF dimensions")
            year, month = map(int, r["TIME_PERIOD"].split("-"))
            if month == 12:
                period = f"{year} Q1"
            elif month in (3, 6, 9):
                period = f"{year-1} Q{month//3+1}"
            else:
                raise ValueError("Unhandled SPF survey/target mapping")
            if period not in published:
                continue
            value = Decimal(r["OBS_VALUE"])
            if (
                value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                != published[period]
            ):
                raise ValueError(
                    "SPF target month differs from official survey-round table"
                )
            if period in out:
                raise ValueError("Duplicate survey round")
            out[period] = value
    elif kind == "xlsx":
        d = cells(raw, spec["sheet"])
        for cell, expected in spec["identity_cells"].items():
            col = "".join(c for c in cell if c.isalpha())
            row = int("".join(c for c in cell if c.isdigit()))
            if d[row][col] != expected:
                raise ValueError("Wrong workbook series " + cell)
        out = {
            p: Decimal(d[spec["value_row"]][col])
            for col, p in d[spec["period_row"]].items()
            if col in d[spec["value_row"]] and col not in ["A", "B", "C"]
        }
    else:
        raise ValueError("Unsupported source format")
    values = [out[p] for p in spec["periods"]]
    if values != [Decimal(str(v)) for v in spec["values"]]:
        raise ValueError("Saved inputs do not match official cells")
    return values


def recompute(row):
    parts = [read_input(s) for s in row["inputs"]]
    if row["formula"] == "mean":
        if len(parts) != 1:
            raise ValueError("Mean input mismatch")
        result = sum(parts[0]) / len(parts[0])
    elif row["formula"] == "same_period_ratio":
        if (
            len(parts) != 2
            or len(parts[0]) != len(parts[1])
            or not parts[0]
            or sum(parts[1]) == 0
        ):
            raise ValueError("Ratio coverage mismatch")
        result = (sum(parts[0]) / sum(parts[1]) - 1) * 100
    else:
        raise ValueError("Undefined calculation")
    return float(result.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def load_checks():
    p = ROOT / "data/official_sources/calculated_headlines_20260927.json"
    if not p.exists():
        return []
    rows = json.loads(p.read_text())["observations"]
    if (ROOT / "data/official_sources/bea_section1_20261009.xlsx").is_file():
        rows.append(revised_us_growth())
    for r in rows:
        if urlparse(r["source_url"]).hostname not in {
            "ec.europa.eu",
            "www.ons.gov.uk",
            "api.bls.gov",
            "apps.bea.gov",
            "www.bankofengland.co.uk",
            "data-api.ecb.europa.eu",
        }:
            raise ValueError("Derived source is not an official provider")
        if r["cutoff_period"] != r["inputs"][0]["periods"][-1]:
            raise ValueError("Displayed cutoff differs from actual inputs")
        if recompute(r) != r["value"]:
            raise ValueError("Derived value differs from primary-input calculation")
    return rows


def revised_us_growth():
    """Recompute the September NIPA revision separately from the August vintage."""
    artifact = "data/official_sources/bea_section1_20261009.xlsx"
    spec = dict(
        artifact=artifact,
        sha256="28689cdede2e4936b16de46a802e9308fba75c39e14b3ddc4752aa3102f8ebc8",
        format="xlsx",
        sheet="T10106-Q",
        identity_cells={"C9": "A191RX", "A5": "Data published September 30, 2026"},
        period_row=8,
        value_row=9,
    )
    row = dict(
        country="US",
        series_id="MACRO_US_GROWTH_HEADLINE",
        period="2026 YTD",
        release_vintage="2026-09-30",
        source_url="https://apps.bea.gov/national/Release/XLS/Survey/Section1All_xls.xlsx",
        definition="BEA NIPA 1.1.6 實質 GDP 季調年率，2026 年前兩季合計相對去年同期的變動率。以官方修訂值驗算至小數一位。",
        inputs=[
            dict(spec, periods=["2026Q1", "2026Q2"], values=["24274383", "24408011"]),
            dict(spec, periods=["2025Q1", "2025Q2"], values=["23650213", "23884563"]),
        ],
        formula="same_period_ratio",
        unit="% YTD same-period change",
        cutoff_period="2026Q2",
        verified_at="2026-12-13",
        version_label="BEA 官方輸入發布日",
        verification_kind="calculated",
    )
    row["value"] = recompute(row)
    return row
