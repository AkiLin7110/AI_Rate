"""Build the country-ledger history from first-party official data endpoints.

The generated snapshot is intentionally committed as reviewed application data so the
dashboard never depends on a live network request. Re-running this script replaces the
snapshot only after all seven markets and five ledger accounts pass validation.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from io import StringIO
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.settings import ROOT

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "config" / "country_ledger_history.json"
START_YEAR = 2015
OFFICIAL_HOSTS = {
    "ec.europa.eu",
    "fred.stlouisfed.org",
    "www.ons.gov.uk",
}

ACCOUNT_LABELS = {
    "real": "實體經濟帳",
    "government": "政府財政帳",
    "financing": "債務融資帳",
    "private": "私人部門帳",
    "external": "對外帳",
}


def fetch_text(url: str, attempts: int = 3) -> str:
    error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = Request(
                url,
                headers={"User-Agent": "curl/8.7.1", "Connection": "close"},
            )
            with urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8-sig")
        except Exception as exc:  # pragma: no cover - depends on the remote endpoint
            error = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Official source unavailable: {url}") from error


def observation(period: str, value: float) -> dict[str, object]:
    return {"period": period, "value": round(float(value), 4)}


def series(
    series_id: str,
    account: str,
    label: str,
    unit: str,
    frequency: str,
    source_name: str,
    source_url: str,
    history: list[dict[str, object]],
    definition: str,
    note: str = "",
) -> dict[str, object]:
    clean = [row for row in history if int(str(row["period"])[:4]) >= START_YEAR]
    clean.sort(key=lambda row: str(row["period"]))
    return {
        "id": series_id,
        "account": account,
        "account_label": ACCOUNT_LABELS[account],
        "label": label,
        "unit": unit,
        "frequency": frequency,
        "definition": definition,
        "note": note,
        "source_name": source_name,
        "source_url": source_url,
        "history": clean,
    }


def jsonstat_rows(dataset: dict[str, object]) -> list[dict[str, object]]:
    ids = dataset["id"]
    sizes = dataset["size"]
    dimensions = dataset["dimension"]
    assert (
        isinstance(ids, list)
        and isinstance(sizes, list)
        and isinstance(dimensions, dict)
    )
    positions: list[dict[int, str]] = []
    for dimension_id in ids:
        dimension = dimensions[dimension_id]
        index = dimension["category"]["index"]
        positions.append({int(position): code for code, position in index.items()})
    rows = []
    for flat_key, raw_value in dataset.get("value", {}).items():
        flat_index = int(flat_key)
        coordinates: dict[str, object] = {}
        for axis, dimension_id in enumerate(ids):
            stride = 1
            for size in sizes[axis + 1 :]:
                stride *= int(size)
            coordinate = (flat_index // stride) % int(sizes[axis])
            coordinates[dimension_id] = positions[axis][coordinate]
        coordinates["value"] = float(raw_value)
        rows.append(coordinates)
    return rows


EUROSTAT_API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
EUROSTAT_BROWSER = (
    "https://ec.europa.eu/eurostat/databrowser/view/{dataset}/default/table?lang=en"
)


def eurostat_history(
    dataset: str, geo: str, filters: dict[str, str], quarterly_q4: bool = False
) -> list[dict[str, object]]:
    query = urlencode({"lang": "en", "geo": geo, **filters})
    payload = json.loads(fetch_text(f"{EUROSTAT_API}/{dataset}?{query}"))
    result = []
    for row in jsonstat_rows(payload):
        period = str(row["time"])
        if quarterly_q4:
            if not period.endswith("-Q4"):
                continue
            period = period[:4]
        if re.fullmatch(r"\d{4}", period) and int(period) >= START_YEAR:
            result.append(observation(period, float(row["value"])))
    return result


def build_european_country(country: str, geo: str) -> dict[str, object]:
    source = "Eurostat"
    household_geo = "EU27_2020" if geo == "EA20" else geo
    household_label = "EU27 家庭毛儲蓄率（代理值）" if geo == "EA20" else "家庭毛儲蓄率"
    household_note = (
        "Eurostat does not publish this table for EA20; EU27_2020 is shown as a clearly labelled regional proxy."
        if geo == "EA20"
        else ""
    )
    external_partner = "EXT_EA20" if geo == "EA20" else "WRL_REST"
    specs = [
        series(
            "real_gdp_growth",
            "real",
            "實質 GDP 年增率",
            "% y/y",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="tec00115"),
            eurostat_history(
                "tec00115", geo, {"freq": "A", "unit": "CLV_PCH_PRE", "na_item": "B1GQ"}
            ),
            "Chain-linked volume GDP, percentage change from the previous year.",
        ),
        series(
            "government_balance_gdp",
            "government",
            "一般政府淨貸出（+）／淨借入（-）",
            "% GDP",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="gov_10dd_edpt1"),
            eurostat_history(
                "gov_10dd_edpt1",
                geo,
                {"freq": "A", "unit": "PC_GDP", "sector": "S13", "na_item": "B9"},
            ),
            "ESA 2010 general-government net lending (+) or net borrowing (-).",
        ),
        series(
            "government_interest_gdp",
            "government",
            "一般政府利息支出",
            "% GDP",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="gov_10dd_edpt1"),
            eurostat_history(
                "gov_10dd_edpt1",
                geo,
                {"freq": "A", "unit": "PC_GDP", "sector": "S13", "na_item": "D41PAY"},
            ),
            "ESA 2010 general-government interest expenditure.",
        ),
        series(
            "government_debt_gdp",
            "financing",
            "一般政府合併總債務",
            "% GDP",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="gov_10dd_edpt1"),
            eurostat_history(
                "gov_10dd_edpt1",
                geo,
                {"freq": "A", "unit": "PC_GDP", "sector": "S13", "na_item": "GD"},
            ),
            "Maastricht/EDP consolidated general-government gross debt at face value.",
        ),
        series(
            "short_term_debt_gdp",
            "financing",
            "短期政府債務證券",
            "% GDP",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="gov_10dd_edpt1"),
            eurostat_history(
                "gov_10dd_edpt1",
                geo,
                {"freq": "A", "unit": "PC_GDP", "sector": "S13", "na_item": "GD_F31"},
            ),
            "Short-term debt securities included in consolidated government gross debt.",
            "Used as a refinancing-risk proxy; it is not the average maturity of total debt.",
        ),
        series(
            "household_saving_rate",
            "private",
            household_label,
            "% disposable income",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="tec00131"),
            eurostat_history(
                "tec00131",
                household_geo,
                {
                    "freq": "A",
                    "unit": "PC",
                    "na_item": "SRG_S14_S15",
                    "sector": "S14_S15",
                },
            ),
            "Gross household saving divided by adjusted gross disposable income.",
            household_note,
        ),
        series(
            "current_account_gdp",
            "external",
            "經常帳餘額",
            "% GDP",
            "annual",
            source,
            EUROSTAT_BROWSER.format(dataset="tipsbp20"),
            eurostat_history(
                "tipsbp20",
                geo,
                {
                    "freq": "A",
                    "unit": "PC_GDP",
                    "bop_item": "CA",
                    "sector10": "S1",
                    "sectpart": "S1",
                    "stk_flow": "BAL",
                    "partner": external_partner,
                    "s_adj": "NSA",
                },
            ),
            "BPM6 current-account balance with the rest of the world.",
        ),
        series(
            "net_iip_gdp",
            "external",
            "淨國際投資部位（年底）",
            "% GDP",
            "Q4",
            source,
            EUROSTAT_BROWSER.format(dataset="tipsii40"),
            eurostat_history(
                "tipsii40",
                geo,
                {
                    "freq": "Q",
                    "unit": "PC_GDP",
                    "s_adj": "NSA",
                    "bop_item": "FA",
                    "stk_flow": "N_LE",
                    "partner": external_partner,
                },
                quarterly_q4=True,
            ),
            "BPM6 net international investment position at the end of Q4.",
        ),
    ]
    return {
        "country": country,
        "source_group": "Eurostat harmonised official statistics",
        "series": specs,
    }


FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def fred_history(
    series_id: str, transform: str = "identity"
) -> list[dict[str, object]]:
    text = fetch_text(
        f"{FRED_CSV}?{urlencode({'id': series_id, 'cosd': f'{START_YEAR}-01-01'})}"
    )
    rows = list(csv.DictReader(StringIO(text)))
    if transform == "annual_average":
        grouped: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            raw = row.get(series_id, ".")
            if raw not in {None, "", "."}:
                grouped[row["observation_date"][:4]].append(float(raw))
        return [
            observation(year, sum(values) / len(values))
            for year, values in grouped.items()
            if len(values) == 12
        ]
    scale = 0.001 if transform == "million_to_billion" else 1.0
    return [
        observation(row["observation_date"][:4], float(row[series_id]) * scale)
        for row in rows
        if row.get(series_id) not in {None, "", "."}
    ]


def build_us() -> dict[str, object]:
    source = (
        "Federal Reserve Bank of St. Louis (FRED); underlying agencies shown per series"
    )
    specs = [
        (
            "A191RL1A225NBEA",
            "real",
            "實質 GDP 年增率",
            "% y/y",
            "U.S. Bureau of Economic Analysis",
            "Real GDP, percent change from the preceding year.",
            "identity",
        ),
        (
            "FYFSGDA188S",
            "government",
            "聯邦政府盈餘／赤字（-）",
            "% GDP",
            "U.S. Office of Management and Budget / FRED",
            "Federal surplus or deficit (-) as a share of GDP.",
            "identity",
        ),
        (
            "FYOIGDA188S",
            "government",
            "聯邦利息支出",
            "% GDP",
            "U.S. Office of Management and Budget / FRED",
            "Federal outlays for interest as a share of GDP.",
            "identity",
        ),
        (
            "FYPUGDA188S",
            "financing",
            "公眾持有聯邦債務",
            "% GDP",
            "U.S. Office of Management and Budget / FRED",
            "Gross federal debt held by the public as a share of GDP.",
            "identity",
        ),
        (
            "PSAVERT",
            "private",
            "個人儲蓄率（月度年平均）",
            "% disposable income",
            "U.S. Bureau of Economic Analysis",
            "Personal saving as a percentage of disposable personal income; annual average of official monthly observations.",
            "annual_average",
        ),
        (
            "IEABCA",
            "external",
            "經常帳餘額",
            "USD bn",
            "U.S. Bureau of Economic Analysis",
            "Annual current-account balance under the U.S. International Transactions Accounts.",
            "million_to_billion",
        ),
        (
            "IIPUSNETIA",
            "external",
            "淨國際投資部位（年底）",
            "USD bn",
            "U.S. Bureau of Economic Analysis",
            "U.S. net international investment position at year end.",
            "million_to_billion",
        ),
    ]
    built = []
    for series_id, account, label, unit, agency, definition, transform in specs:
        built.append(
            series(
                series_id,
                account,
                label,
                unit,
                "annual",
                f"{agency} via FRED" if agency not in source else source,
                f"https://fred.stlouisfed.org/series/{series_id}",
                fred_history(series_id, transform),
                definition,
                "FRED is an official Federal Reserve Bank data service; the underlying statistical agency is named above.",
            )
        )
    return {"country": "US", "source_group": source, "series": built}


ONS_BASE = "https://www.ons.gov.uk"


def ons_history(uri: str, mode: str = "annual") -> list[dict[str, object]]:
    text = fetch_text(
        f"{ONS_BASE}/generator?{urlencode({'format': 'csv', 'uri': uri})}"
    )
    result = []
    for row in csv.reader(StringIO(text)):
        if len(row) < 2 or row[1] in {"", ".."}:
            continue
        period = row[0].strip()
        if mode == "q4":
            match = re.fullmatch(r"(\d{4}) Q4", period)
            if not match:
                continue
            period = match.group(1)
        elif not re.fullmatch(r"\d{4}", period):
            continue
        if int(period) >= START_YEAR:
            try:
                result.append(observation(period, float(row[1].replace(",", ""))))
            except ValueError:
                continue
    return result


def build_uk() -> dict[str, object]:
    source = "UK Office for National Statistics"
    specs = [
        (
            "IHYP",
            "real",
            "實質 GDP 年增率",
            "% y/y",
            "annual",
            "/economy/grossdomesticproductgdp/timeseries/ihyp/pn2",
            "Chained-volume GDP, year-on-year growth.",
        ),
        (
            "A3PT",
            "government",
            "一般政府淨借入",
            "% GDP",
            "annual",
            "/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/a3pt/pusf",
            "General-government net borrowing; positive values denote a deficit.",
        ),
        (
            "A3PW",
            "financing",
            "一般政府總債務",
            "% GDP",
            "annual",
            "/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/a3pw/pusf",
            "General-government gross debt as a share of GDP.",
        ),
        (
            "DGD8",
            "private",
            "家庭儲蓄率（Q4）",
            "% disposable income",
            "q4",
            "/economy/grossdomesticproductgdp/timeseries/dgd8/ukea",
            "Seasonally adjusted household saving ratio in Q4 of each year.",
        ),
        (
            "AA6H",
            "external",
            "經常帳餘額",
            "% GDP",
            "annual",
            "/economy/nationalaccounts/balanceofpayments/timeseries/aa6h/pnbp",
            "UK balance of payments current-account balance as a share of GDP.",
        ),
    ]
    built = []
    for series_id, account, label, unit, mode, uri, definition in specs:
        built.append(
            series(
                series_id,
                account,
                label,
                unit,
                "Q4" if mode == "q4" else "annual",
                source,
                ONS_BASE + uri,
                ons_history(uri, mode),
                definition,
            )
        )
    return {"country": "UK", "source_group": source, "series": built}


def validate(payload: dict[str, object]) -> None:
    countries = payload["countries"]
    assert isinstance(countries, dict)
    assert set(countries) == {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
    for country, country_data in countries.items():
        series_items = country_data["series"]
        accounts = {item["account"] for item in series_items}
        assert accounts == set(ACCOUNT_LABELS), (country, accounts)
        for item in series_items:
            assert item["history"], (country, item["id"])
            years = [int(row["period"][:4]) for row in item["history"]]
            assert years == sorted(years) and min(years) >= START_YEAR
            assert urlparse_host(item["source_url"]) in OFFICIAL_HOSTS


def urlparse_host(url: str) -> str:
    return url.split("/", 3)[2].lower()


def main() -> None:
    builders = {
        "US": build_us,
        "UK": build_uk,
        "EA": lambda: build_european_country("EA", "EA20"),
        "DE": lambda: build_european_country("DE", "DE"),
        "FR": lambda: build_european_country("FR", "FR"),
        "IT": lambda: build_european_country("IT", "IT"),
        "ES": lambda: build_european_country("ES", "ES"),
    }
    countries: dict[str, object] = {}
    with ThreadPoolExecutor(max_workers=7) as pool:
        pending = {pool.submit(builder): code for code, builder in builders.items()}
        for future in as_completed(pending):
            code = pending[future]
            countries[code] = future.result()
            print(f"loaded {code}")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "start_year": START_YEAR,
        "methodology": "First-party official series; no cross-country interpolation. Q4 and annual-average transformations are explicitly labelled.",
        "countries": {code: countries[code] for code in builders},
    }
    validate(payload)
    # Keep monetary companions on every rebuild, not just this one-time snapshot.
    from scripts.builders.generate_country_ledger_supplements import attach_payload

    payload = attach_payload(payload)
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
