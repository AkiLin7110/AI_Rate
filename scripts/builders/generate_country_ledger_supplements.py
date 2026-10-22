"""Attach directly published money series to the existing ledger snapshot.

Never infer amounts from rounded ratios. Original observations remain unchanged;
each companion has its own retrieval vintage and an exact-period join at display.
Raw official responses are cached for reproducibility and idempotent retries.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import StringIO
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from backend.settings import ROOT
from scripts.builders.generate_country_ledger_history import (
    START_YEAR,
    jsonstat_rows,
    observation,
)

CACHE = ROOT / (
    "data/reference-source/ledger-absolute-"
    + datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d")
)
OUTPUT = ROOT / "config/country_ledger_history.json"
HOSTS = {"ec.europa.eu", "fred.stlouisfed.org", "www.ons.gov.uk"}


def fetch(url):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in HOSTS:
        raise ValueError("only official ledger endpoints may be fetched")
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha256(url.encode()).hexdigest() + ".txt")
    receipt = path.with_suffix(".json")
    if path.exists() and receipt.exists():
        proof = json.loads(receipt.read_text())
        raw = path.read_bytes()
        if proof["url"] == url and proof["sha256"] == hashlib.sha256(raw).hexdigest():
            return raw.decode("utf-8-sig"), proof
    with urlopen(
        Request(url, headers={"User-Agent": "RatesDesk official data review/1.0"}),
        timeout=45,
    ) as response:
        raw = response.read()
    proof = {
        "url": url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "artifact": str(path.relative_to(ROOT)),
    }
    path.write_bytes(raw)
    receipt.write_text(json.dumps(proof, indent=2) + "\n")
    return raw.decode("utf-8-sig"), proof


def eurostat(dataset, geo, filters, mode="annual"):
    url = (
        "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
        + dataset
        + "?"
        + urlencode(
            {"lang": "en", "geo": geo, **filters, "sinceTimePeriod": str(START_YEAR)}
        )
    )
    raw, proof = fetch(url)
    payload = json.loads(raw)
    result = []
    for row in jsonstat_rows(payload):
        period = row["time"]
        if mode == "q4":
            if not period.endswith("-Q4"):
                continue
            period = period[:4]
        if re.fullmatch(r"\d{4}", period):
            result.append(observation(period, row["value"] / 1000))
    proof["source_updated_at"] = payload.get("updated", "")
    return result, proof


def fred(code, mode="annual", scale=1):
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urlencode(
        {"id": code, "cosd": f"{START_YEAR}-01-01"}
    )
    raw, proof = fetch(url)
    rows = list(csv.DictReader(StringIO(raw)))
    grouped = {}
    for row in rows:
        value = row.get(code)
        if value in {None, "", "."}:
            continue
        grouped.setdefault(row["observation_date"][:4], []).append(float(value) * scale)
    if mode == "monthly_average":
        result = [
            observation(year, sum(values) / 12)
            for year, values in grouped.items()
            if len(values) == 12
        ]
    else:
        if any(len(values) != 1 for values in grouped.values()):
            raise ValueError(f"{code} is not an annual series")
        result = [observation(year, values[0]) for year, values in grouped.items()]
    return result, proof


def ons(uri, mode="annual", sign=1):
    raw, proof = fetch("https://www.ons.gov.uk" + uri + "/data")
    payload = json.loads(raw)
    description = payload["description"]
    proof["source_updated_at"] = description.get("releaseDate", "")
    proof["official_title"] = description.get("title", "")
    rows = payload["quarters" if mode == "q4" else "years"]
    result = []
    for row in rows:
        period = row["date"]
        if mode == "q4":
            if not period.endswith(" Q4"):
                continue
            period = period[:4]
        if (
            re.fullmatch(r"\d{4}", period)
            and int(period) >= START_YEAR
            and row["value"] not in {"", ".."}
        ):
            result.append(observation(period, float(row["value"]) * sign / 1000))
    return result, proof


def companion(
    code,
    label,
    unit,
    definition,
    note,
    source_name,
    source_url,
    history,
    proof,
    relation="numerator",
):
    return {
        "id": code,
        "label": label,
        "unit": unit,
        "definition": definition,
        "note": note,
        "source_name": source_name,
        "source_url": source_url,
        "history": sorted(history, key=lambda r: r["period"]),
        "relation": relation,
        "provenance": proof,
    }


def european_companion(country, item):
    geo = "EA20" if country == "EA" else country
    identifier = item["id"]
    fiscal = {
        "government_balance_gdp": "B9",
        "government_interest_gdp": "D41PAY",
        "government_debt_gdp": "GD",
        "short_term_debt_gdp": "GD_F31",
    }
    note = "官方 EUR million 除以 1,000；非以百分比反推。"
    relation = "numerator"
    if identifier in fiscal:
        dataset = "gov_10dd_edpt1"
        filters = {
            "freq": "A",
            "unit": "MIO_EUR",
            "sector": "S13",
            "na_item": fiscal[identifier],
        }
        definition = (
            item["definition"]
            + " Published monetary amount, at the same institutional scope."
        )
        label = item["label"] + "金額"
        history, proof = eurostat(dataset, geo, filters)
    elif identifier == "real_gdp_growth":
        dataset = "nama_10_gdp"
        history, proof = eurostat(
            dataset, geo, {"freq": "A", "unit": "CP_MEUR", "na_item": "B1GQ"}
        )
        definition, label, relation = (
            "Nominal GDP at current prices; contextual scale, not the numerator of real GDP growth.",
            "名目 GDP（規模參考）",
            "context",
        )
        note += " 名目規模不是實質成長率的換算值。"
    elif identifier == "household_saving_rate":
        dataset = "nasa_10_nf_tr"
        geo = "EU27_2020" if country == "EA" else geo
        history, proof = eurostat(
            dataset,
            geo,
            {
                "freq": "A",
                "unit": "CP_MEUR",
                "sector": "S14_S15",
                "na_item": "B8G",
                "direct": "RECV",
            },
        )
        definition, label = (
            "Gross saving B8G of households and NPISH (S14_S15), current prices.",
            "家庭與 NPISH 毛儲蓄金額",
        )
        if country == "EA":
            label = "EU27 家庭與 NPISH 毛儲蓄（代理值）"
            note += " 比例及金額均為 EU27，非 EA20。"
    else:
        dataset = (
            "bop_eu6_q"
            if identifier == "current_account_gdp" and country == "EA"
            else "tipsbp20" if identifier == "current_account_gdp" else "bop_iip6_q"
        )
        monetary_dimension = (
            {"currency": "MIO_EUR"}
            if dataset in {"bop_eu6_q", "bop_iip6_q"}
            else {"unit": "MIO_NAC"}
        )
        filters = {
            "freq": "A" if identifier == "current_account_gdp" else "Q",
            **monetary_dimension,
            "bop_item": "CA" if identifier == "current_account_gdp" else "FA",
            "stk_flow": "BAL" if identifier == "current_account_gdp" else "N_LE",
            "partner": "EXT_EA20" if country == "EA" else "WRL_REST",
        }
        if identifier == "current_account_gdp":
            filters.update(sector10="S1", sectpart="S1", s_adj="NSA")
        else:
            filters.update(sector10="S1", sectpart="S1")
        history, proof = eurostat(
            dataset,
            geo,
            filters,
            "annual" if identifier == "current_account_gdp" else "q4",
        )
        label = (
            "經常帳餘額金額"
            if identifier == "current_account_gdp"
            else "淨國際投資部位金額（Q4）"
        )
        definition = item["definition"] + " Published BPM6 monetary amount."
    return companion(
        dataset + ":" + geo + ":" + identifier,
        label,
        "EUR bn",
        definition,
        note,
        "Eurostat",
        f"https://ec.europa.eu/eurostat/databrowser/view/{dataset}/default/table?lang=en",
        history,
        proof,
        relation,
    )


def us_companion(item):
    specs = {
        "A191RL1A225NBEA": ("GDPA", "名目 GDP（規模參考）", 1, "annual", "context"),
        "FYFSGDA188S": (
            "FYFSD",
            "聯邦盈餘／赤字金額（FY）",
            0.001,
            "annual",
            "numerator",
        ),
        "FYOIGDA188S": (
            "FYOINT",
            "聯邦利息支出金額（FY）",
            0.001,
            "annual",
            "numerator",
        ),
        "FYPUGDA188S": (
            "FYGFDPUB",
            "公眾持有聯邦債務金額（FY 年底）",
            1,
            "annual",
            "numerator",
        ),
        "PSAVERT": (
            "PMSAVE",
            "個人儲蓄金額（月度年平均，SAAR）",
            1,
            "monthly_average",
            "numerator",
        ),
    }
    if item["id"] not in specs:
        return None  # Current account and NIIP are already expressed as USD bn.
    code, label, scale, mode, relation = specs[item["id"]]
    history, proof = fred(code, mode, scale)
    note = "官方金額系列，非百分比反推。"
    if mode == "monthly_average":
        note += " 12 個月年率金額的平均，不是逐月年率相加；平均金額與平均儲蓄率不可相除推定所得。"
    if relation == "context":
        note += " 名目 GDP 僅供規模參考，不是實質成長率的換算值。"
    return companion(
        code,
        label,
        "USD bn",
        item["definition"] + " Monetary companion: " + code + ".",
        note,
        "OMB / BEA via Federal Reserve Bank of St. Louis (FRED)",
        f"https://fred.stlouisfed.org/series/{code}",
        history,
        proof,
        relation,
    )


UK_SPECS = {
    "IHYP": (
        "/economy/grossdomesticproductgdp/timeseries/ybha/ukea",
        "名目 GDP（規模參考）",
        "annual",
        1,
        "context",
    ),
    "A3PT": (
        "/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/nnbk/pusf",
        "一般政府淨借入金額（赤字為正）",
        "annual",
        -1,
        "numerator",
    ),
    "A3PW": (
        "/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/bkpx/pusf",
        "一般政府總債務金額",
        "annual",
        1,
        "numerator",
    ),
    "DGD8": (
        "/economy/grossdomesticproductgdp/timeseries/rpqg/ukea",
        "家庭毛儲蓄金額（Q4）",
        "q4",
        1,
        "numerator",
    ),
    "AA6H": (
        "/economy/nationalaccounts/balanceofpayments/timeseries/hbop/pnbp",
        "經常帳餘額金額",
        "annual",
        1,
        "numerator",
    ),
}


def uk_companion(item):
    uri, label, mode, sign, relation = UK_SPECS[item["id"]]
    history, proof = ons(uri, mode, sign)
    note = "官方 GBP million 除以 1,000；非百分比反推。"
    if sign == -1:
        note += " NNBK 的淨貸出（+）／淨借入（-）乘 -1，以符合 A3PT 赤字為正的定義。"
    if relation == "context":
        note += " 名目 GDP 僅供規模參考，不是實質成長率的換算值。"
    return companion(
        uri.split("/")[-2].upper(),
        label,
        "GBP bn",
        proof["official_title"],
        note,
        "UK Office for National Statistics",
        "https://www.ons.gov.uk" + uri,
        history,
        proof,
        relation,
    )


def validate_companion(item, absolute):
    if not absolute or not absolute["history"]:
        raise ValueError(f"{item['id']}: monetary series is missing")
    periods = [row["period"] for row in absolute["history"]]
    if len(periods) != len(set(periods)):
        raise ValueError("duplicate monetary periods")
    if not set(periods) & {row["period"] for row in item["history"]}:
        raise ValueError("no exactly matching periods")


def attach_payload(payload):
    work = [
        (country, item)
        for country, market in payload["countries"].items()
        for item in market["series"]
    ]

    def build(pair):
        country, item = pair
        absolute = (
            us_companion(item)
            if country == "US"
            else (
                uk_companion(item)
                if country == "UK"
                else european_companion(country, item)
            )
        )
        if absolute is not None:
            validate_companion(item, absolute)
        print(
            country,
            item["id"],
            (
                "already monetary"
                if absolute is None
                else f"{len(absolute['history'])} monetary observations"
            ),
            flush=True,
        )
        return pair, absolute

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(build, work))
    for (_, item), absolute in results:
        if absolute:
            item["absolute"] = absolute
    payload["absolute_generated_at"] = datetime.now(timezone.utc).isoformat()
    payload["absolute_methodology"] = (
        "直接讀取官方金額；僅同期間並列，缺值不插值、不借用其他年度。原比例快照日期與金額取回日期各自標示。"
    )
    from backend.market.country_accounts import validate_country_ledger

    validate_country_ledger(payload)
    return payload


def main():
    payload = attach_payload(json.loads(OUTPUT.read_text()))
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(OUTPUT)
    print(
        "Attached monetary histories without overwriting original ratios.", flush=True
    )


if __name__ == "__main__":
    main()
