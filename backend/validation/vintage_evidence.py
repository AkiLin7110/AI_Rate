"""Replay primary responses for older releases independently of the latest feed."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlencode

from backend.official_data import (
    bls_employment,
    bls_inflation,
    ecfin_sentiment,
    eurostat_core_macro,
    ons_rpi,
)
from backend.settings import ROOT

SOURCES = ROOT / "data/official_sources"
REVIEW_DATE = "2026-12-13"


def key(row):
    return tuple(row[k] for k in ("country", "series_id", "period", "release_vintage"))


def eurostat_rows(data):
    """Match dataset, geography, frequency and all query dimensions, including adjustment."""
    dataset = data.get("extension", {}).get("id", "").lower()
    for suffix, (code, params, unit) in eurostat_core_macro.SERIES.items():
        if code != dataset:
            continue
        dimensions = data["dimension"]
        geos = list(dimensions["geo"]["category"]["index"])
        for country, geo in eurostat_core_macro.GEOGRAPHIES.items():
            if geos != [geo]:
                continue
            query = {"geo": geo, **params}
            filters = {"freq": "Q" if suffix == "GDP" else "M", **query}
            if set(data["id"]) != (set(filters) - {"sinceTimePeriod"}) | {"time"}:
                return
            try:
                points = eurostat_core_macro.decode(data, filters)
            except ValueError:
                return
            if points[0][0] < params["sinceTimePeriod"]:
                return
            url = eurostat_core_macro.BASE + code + "?" + urlencode(query)
            for period, value in points:
                yield dict(
                    country=country,
                    series_id=f"{country}_{suffix}",
                    period=period,
                    release_vintage=data["updated"][:10],
                    value=value,
                    unit=unit,
                    source_url=url,
                    version_label="官方序列更新日",
                    definition=f"Eurostat {code} · {geo} · {data['updated']}",
                )


def employment_rows(data, sid, vintage):
    series = data.get("Results", {}).get("series", [])
    code, unit = bls_employment.SERIES[sid]
    if (
        data.get("status") != "REQUEST_SUCCEEDED"
        or len(series) != 1
        or series[0]["seriesID"] != code
    ):
        raise ValueError("BLS series identity mismatch")
    seen = set()
    for item in series[0]["data"]:
        month = item["period"]
        if month not in {f"M{i:02}" for i in range(1, 13)} or item["value"] == "-":
            continue
        period = item["year"] + "-" + month[1:]
        if period in seen:
            raise ValueError("Duplicate BLS month")
        seen.add(period)
        preliminary = any(n.get("code") == "P" for n in item.get("footnotes", []))
        yield dict(
            country="US",
            series_id=sid,
            period=period,
            release_vintage=vintage,
            value=float(item["value"].replace(",", "")),
            unit=unit,
            source_url=bls_employment.BASE + code,
            version_label="API 版本取得日",
            definition=f"BLS {code} · 季調" + (" · 初值" if preliminary else ""),
        )


@lru_cache(maxsize=8)
def sentiment_rows(raw):
    rows = ecfin_sentiment.parse(raw, "")
    vintage = rows[-1]["release_vintage"]
    edition = vintage[2:].replace("-", "")
    url = f"https://ec.europa.eu/economy_finance/db_indicators/surveys/documents/series/nace2_ecfin_{edition}/main_indicators_sa_nace2.zip"
    return [
        {
            **r,
            "source_url": url,
            "version_label": "調查版本",
            "definition": f"DG ECFIN · MONTHLY!{r['workbook_column']}{r['workbook_row']} · {r['country']}.ESI",
        }
        for r in rows
    ]


def inflation_rows(folder, paths):
    """Recompute each archived index pair. A database value is never an input."""
    parsed = {}
    for archive in sorted(folder.glob("bls_inflation_archive_*.json")):
        raw = archive.read_bytes()
        if hashlib.sha256(raw).hexdigest() != archive.stem.removeprefix(
            "bls_inflation_archive_"
        ):
            continue
        batch = json.loads(raw)
        for saved in batch["observations"]:
            sid, vintage = saved["series_id"], saved["release_vintage"]
            if saved.get("captured_at", batch["captured_at"])[:10] != vintage:
                continue
            code = bls_inflation.SERIES[sid]
            path = paths.get(saved["response_sha256"])
            inputs = [path] if path else []
            # The first archive retained the exact pair and footnotes, but not
            # response bytes. Independently check both flanking official files.
            if not inputs and vintage == "2026-10-03":
                after = {
                    "CUUR0000SA0": "2989be5eeaaf471b5fd50e694ee61459db8f406822e44bef16fcf02f5b0718cb",
                    "CUUR0000SA0L1E": "4d4f9d51d46e3c06b9b12ac76bd8547065fa2fec7bf4b92d535751c98259b91e",
                    "WPUFD4": "261b19781af80bd3668f870d0da18c299d7ff5731a5abc6c80c6141be023f536",
                }[code]
                prior = {
                    "CUUR0000SA0": "0dbbb28681c1d7fef654f52d7bc13844fd00ac1342f83fb0f7daca3585456486",
                    "CUUR0000SA0L1E": "e0180c537e29c05cfd60c9daf897177bc02787ec7c4e55cdfdae3a734cfce471",
                    "WPUFD4": "e3309fe48f0006aa285245a6c96627d6ba49e543c0923201a74b33566860fc16",
                }[code]
                later = paths.get(after)
                before = folder / f"bls_{code}_20260927.json"
                if (
                    later
                    and before.is_file()
                    and hashlib.sha256(before.read_bytes()).hexdigest() == prior
                ):
                    inputs = [before, later]
            if not inputs:
                continue
            fields = (
                "current_index",
                "prior_year_index",
                "footnotes",
                "unit",
                "source_url",
                "bls_series_id",
                "value",
            )
            for source in inputs:
                if (source, sid) not in parsed:
                    content = source.read_bytes()
                    parsed[source, sid] = {
                        r["period"]: r
                        for r in bls_inflation.parse(
                            json.loads(content), sid, code, "", content
                        )
                    }
                computed = parsed[source, sid].get(saved["period"])
                if not computed or any(computed[k] != saved[k] for k in fields):
                    break
            else:
                detail = f"BLS {code} · ({saved['current_index']} ÷ {saved['prior_year_index']} − 1) × 100，四捨五入至小數一位"
                if not path:
                    detail += "。10 月 3 日留有兩期指數與註腳，未留完整回應。已與前後兩份 BLS 原檔逐欄核對，僅驗算本期年增率。"
                yield {
                    **saved,
                    "definition": detail,
                    "version_label": "API 版本取得日" if path else "指數對存檔日",
                    "source_artifact": str(inputs[0].relative_to(ROOT)),
                    "supporting_artifacts": [
                        str(p.relative_to(ROOT)) for p in [archive, *inputs[1:]]
                    ],
                }


def historical_checks(folder=SOURCES):
    """Keep historical checks separate so a refresh cannot discard earlier editions."""
    paths = {}
    checks = {}
    receipts = defaultdict(set)
    for file in folder.glob("employment_receipt_*.json"):
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != file.stem.removeprefix(
            "employment_receipt_"
        ):
            continue
        for item in json.loads(raw):
            vintage = item["release_vintage"]
            received = datetime.fromisoformat(item["received_at"]).astimezone(
                timezone.utc
            )
            if received.date().isoformat() == vintage:
                receipts[item["response_sha256"]].add((item["series_id"], vintage))

    def add(rows, path):
        for row in rows:
            k = key(row)
            if k in checks and any(
                checks[k][f] != row[f] for f in ("value", "unit", "source_url")
            ):
                raise ValueError(f"Conflicting primary records for {k}")
            checks[k] = {**row, "source_artifact": str(path.relative_to(ROOT))}

    for path in sorted(folder.glob("raw_*.*")):
        if path.suffix not in {".json", ".bin", ".csv"}:
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if path.stem != "raw_" + digest:
            continue
        paths[digest] = path
        if path.suffix == ".json":
            data = json.loads(raw)
            if data.get("source") == "ESTAT":
                add(eurostat_rows(data), path)
            for sid, vintage in receipts.get(digest, ()):
                add(employment_rows(data, sid, vintage), path)
        elif raw.startswith(b"PK") and b"main_indicators_nace" in raw[:150]:
            add(sentiment_rows(raw), path)
        elif b'"CDID","CZBH"' in raw[:250]:
            add(ons_rpi.parse(raw), path)
    first = folder / "ecfin_main_indicators_sa_202608.zip"
    if first.is_file():
        raw = first.read_bytes()
        if (
            hashlib.sha256(raw).hexdigest()
            == "f875bfb15bec95d725ebac96d300764b57734d098e1875511f10d52ca8f2cb53"
        ):
            add(sentiment_rows(raw), first)
    for row in inflation_rows(folder, paths):
        checks[key(row)] = row
    return checks


# A single config import used macro_detail.as_of for every series, including
# publications after that date. Resolve only this batch, never an arbitrary
# value that happens to agree with a different vintage.
CONFIG_UNITS = {
    **{
        s: "% y/y"
        for s in (
            *bls_inflation.SERIES,
            "PCE_US_ALL",
            "PCE_US_CORE",
            "ECI_US",
            "IFO_GERMANY_BUSINESS",
        )
    },
    **{s: "% 通膨預期" for s in ("NYFED_SCE_1Y", "UMICH_1Y_INFL", "UMICH_5Y_INFL")},
    **{
        s: "% 預期數值"
        for s in (
            "BOE_DMP_1Y_CPI",
            "BOE_DMP_WAGE_EXP",
            "BOE_DMP_OUTPUT_PRICES",
            "CBI_UK_INDUSTRIAL_ORDERS",
            "CBI_UK_DISTRIBUTIVE_TRADES",
            "CBI_UK_OUTPUT_EXPECTATIONS",
            "CBI_UK_BUSINESS_OPTIMISM",
        )
    },
    "PPI_EA": "% HICP y/y",
    "ECB_SPF_LONG_TERM": "%",
}


def resolve_imports(country, rows, checks):
    """Preserve the original row for export. Never create a new release."""
    by_period = defaultdict(list)
    for r in rows:
        sid = r["series_id"]
        if sid not in CONFIG_UNITS:
            continue
        vintage = r["release_vintage"]
        if vintage == "2026-09-16" or vintage > "2026-10-09":
            continue
        k = (country, sid, r["reference_period"], vintage)
        if checks.get(k) == (r["value"], r["unit"], r["source_url"]):
            by_period[k[:3]].append(r)
    for r in rows:
        sid = r["series_id"]
        if (
            r["received_at"] == "2026-10-09T06:21:03Z"
            and r["release_vintage"] == "2026-09-16"
            and r["unit"] == CONFIG_UNITS.get(sid)
            and r["value"] is not None
        ):
            candidates = by_period[country, sid, r["reference_period"]]
            # The config was populated from the current BLS edition at import.
            if sid in bls_inflation.SERIES:
                version = "2026-10-03" if sid == "PPI_US_FINAL" else "2026-10-09"
                candidates = [x for x in candidates if x["release_vintage"] == version]
            if len(candidates) == 1:
                canonical = candidates[0]
                if (r["value"], r["source_url"]) == (
                    canonical["value"],
                    canonical["source_url"],
                ):
                    yield (
                        canonical,
                        dict(
                            original_vintage=r["release_vintage"],
                            original_unit=r["unit"],
                            original_source=r["source"],
                            original_received_at=r["received_at"],
                        ),
                    )
                    continue
        yield r, {}
