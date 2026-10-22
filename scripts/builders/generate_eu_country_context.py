"""Build DE/FR/IT/ES regional, macro and fiscal dashboard snapshots.

Eurostat responses are cached locally. Re-running the script reads the cache and
does not call the API again unless the relevant cache file is removed manually.
Political labels are an as-of trading-desk snapshot sourced from official
national/regional election and government portals.
"""

from __future__ import annotations

import itertools
import json
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Tuple

from backend.settings import ROOT

CONFIG_DIR = ROOT / "config"
CACHE_DIR = ROOT / "data" / "reference-source" / "eurostat"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
COUNTRIES = ("DE", "FR", "IT", "ES")

REGION_CODES = {
    "DE": [
        "DE1",
        "DE2",
        "DE3",
        "DE4",
        "DE5",
        "DE6",
        "DE7",
        "DE8",
        "DE9",
        "DEA",
        "DEB",
        "DEC",
        "DED",
        "DEE",
        "DEF",
        "DEG",
    ],
    "FR": [
        "FR1",
        "FRB",
        "FRC",
        "FRD",
        "FRE",
        "FRF",
        "FRG",
        "FRH",
        "FRI",
        "FRJ",
        "FRK",
        "FRL",
        "FRM",
        "FRY1",
        "FRY2",
        "FRY3",
        "FRY4",
        "FRY5",
    ],
    "IT": [
        "ITC1",
        "ITC2",
        "ITC3",
        "ITC4",
        "ITF1",
        "ITF2",
        "ITF3",
        "ITF4",
        "ITF5",
        "ITF6",
        "ITG1",
        "ITG2",
        "ITH1",
        "ITH2",
        "ITH3",
        "ITH4",
        "ITH5",
        "ITI1",
        "ITI2",
        "ITI3",
        "ITI4",
    ],
    "ES": [
        "ES11",
        "ES12",
        "ES13",
        "ES21",
        "ES22",
        "ES23",
        "ES24",
        "ES30",
        "ES41",
        "ES42",
        "ES43",
        "ES51",
        "ES52",
        "ES53",
        "ES61",
        "ES62",
        "ES63",
        "ES64",
        "ES70",
    ],
}

POLITICS_SOURCE = {
    "DE": "https://www.bundestag.de/services/links/parlamente/parl_pde-244688",
    "FR": "https://www.resultats-elections.interieur.gouv.fr/regionales-2021/",
    "IT": "https://elezioni.interno.gov.it/",
    "ES": "https://infoelectoral.interior.gob.es/en/elecciones-celebradas/",
}

# governing party/coalition, principal opposition, political family used on map
P: Dict[str, Tuple[str, str, str]] = {
    "DE1": ("Greens + CDU", "AfD", "green"),
    "DE2": ("CSU + Free Voters", "Greens / AfD", "centre_right"),
    "DE3": ("CDU + SPD", "Greens", "centre_right"),
    "DE4": ("SPD + BSW", "AfD", "centre_left"),
    "DE5": ("SPD + Greens + Left", "CDU", "centre_left"),
    "DE6": ("SPD + Greens", "CDU", "centre_left"),
    "DE7": ("CDU + SPD", "AfD", "centre_right"),
    "DE8": ("SPD + Left", "AfD", "centre_left"),
    "DE9": ("SPD + Greens", "CDU", "centre_left"),
    "DEA": ("CDU + Greens", "SPD", "centre_right"),
    "DEB": ("CDU + SPD", "AfD", "centre_right"),
    "DEC": ("SPD", "CDU", "centre_left"),
    "DED": ("CDU + SPD minority", "AfD", "centre_right"),
    "DEE": ("CDU + SPD + FDP", "AfD", "centre_right"),
    "DEF": ("CDU + Greens", "SPD", "centre_right"),
    "DEG": ("CDU + BSW + SPD", "AfD", "mixed"),
    "FR1": ("LR-led right", "RN / Left bloc", "centre_right"),
    "FRB": ("PS-led left", "LR / RN", "centre_left"),
    "FRC": ("PS-led left", "RN", "centre_left"),
    "FRD": ("Horizons + right", "RN / Left bloc", "centre_right"),
    "FRE": ("LR-led right", "RN", "centre_right"),
    "FRF": ("LR-led right", "RN", "centre_right"),
    "FRG": ("Horizons-led centre-right", "Left bloc / RN", "centre_right"),
    "FRH": ("PS-led left", "LR / RN", "centre_left"),
    "FRI": ("PS-led left", "RN", "centre_left"),
    "FRJ": ("PS-led left", "RN", "centre_left"),
    "FRK": ("LR-led right", "RN / Greens", "centre_right"),
    "FRL": ("Renaissance + right", "RN", "mixed"),
    "FRM": ("Femu a Corsica", "Right / other nationalists", "regionalist"),
    "FRY1": ("PPDG-led left", "GUSR / right", "centre_left"),
    "FRY2": ("MIM-led coalition", "PPM / right", "regionalist"),
    "FRY3": ("Péyi Guyane-led coalition", "PSG / right", "regionalist"),
    "FRY4": ("LR-led right", "Left bloc", "centre_right"),
    "FRY5": ("LR/UDI-led right", "MD / left", "centre_right"),
    "ITC1": ("FdI/Lega/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITC2": ("Autonomist coalition", "Lega / PD", "regionalist"),
    "ITC3": ("FdI/Lega/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITC4": ("Lega/FdI/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITF1": ("FdI/Lega/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITF2": ("FI/FdI/Lega centre-right", "PD/M5S", "centre_right"),
    "ITF3": ("M5S + PD broad left", "Centre-right", "centre_left"),
    "ITF4": ("PD-led centre-left", "Centre-right", "centre_left"),
    "ITF5": ("FI/FdI/Lega centre-right", "PD/M5S", "centre_right"),
    "ITF6": ("FI/FdI/Lega centre-right", "PD-led centre-left", "centre_right"),
    "ITG1": ("FdI/FI/Lega centre-right", "PD/M5S", "centre_right"),
    "ITG2": ("PD + M5S broad left", "Centre-right", "centre_left"),
    "ITH1": (
        "SVP-led autonomist coalition",
        "Team K / opposition right",
        "regionalist",
    ),
    "ITH2": ("Autonomist centre-left", "FdI/Lega", "regionalist"),
    "ITH3": ("Lega/FdI/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITH4": ("FdI/Lega/FI centre-right", "PD-led centre-left", "centre_right"),
    "ITH5": ("PD-led centre-left", "Centre-right", "centre_left"),
    "ITI1": ("PD-led centre-left", "Centre-right", "centre_left"),
    "ITI2": ("FdI/Lega/FI centre-right", "PD/M5S", "centre_right"),
    "ITI3": ("FdI-led centre-right", "PD-led centre-left", "centre_right"),
    "ITI4": ("FdI-led centre-right", "PD-led centre-left", "centre_right"),
    "ES11": ("PP", "BNG", "centre_right"),
    "ES12": ("PSOE + IU", "PP", "centre_left"),
    "ES13": ("PP minority", "PRC / PSOE", "centre_right"),
    "ES21": ("PNV + PSE", "EH Bildu", "regionalist"),
    "ES22": ("PSN + Geroa Bai + Contigo", "UPN", "centre_left"),
    "ES23": ("PP", "PSOE", "centre_right"),
    "ES24": ("PP minority", "PSOE", "centre_right"),
    "ES30": ("PP", "Más Madrid", "centre_right"),
    "ES41": ("PP minority", "PSOE", "centre_right"),
    "ES42": ("PSOE", "PP", "centre_left"),
    "ES43": ("PP minority", "PSOE", "centre_right"),
    "ES51": ("PSC", "Junts", "centre_left"),
    "ES52": ("PP minority", "PSPV-PSOE", "centre_right"),
    "ES53": ("PP minority", "PSIB-PSOE", "centre_right"),
    "ES61": ("PP", "PSOE", "centre_right"),
    "ES62": ("PP minority", "PSOE", "centre_right"),
    "ES63": ("PP", "MDyC / PSOE", "centre_right"),
    "ES64": ("PP", "Coalición por Melilla", "centre_right"),
    "ES70": ("Coalición Canaria + PP", "PSOE", "regionalist"),
}

EQUITY = {
    "DE": {
        "benchmark": "DAX 40",
        "as_of": "2026-08-27",
        "source_name": "iShares Core DAX UCITS ETF / STOXX",
        "source_url": "https://www.ishares.com/uk/individual/en/products/318332/ishares-core-dax-ucits-etf-de",
        "sectors": [
            ("Industrials", 34.92),
            ("Financials", 21.52),
            ("Information Technology", 14.82),
            ("Health Care", 6.38),
            ("Consumer Discretionary", 6.06),
            ("Communication", 5.76),
            ("Materials", 4.41),
            ("Other", 6.13),
        ],
    },
    "FR": {
        "benchmark": "CAC 40",
        "as_of": "2026-05-31",
        "source_name": "Amundi CAC 40 UCITS ETF / Euronext",
        "source_url": "https://www.amundietf.com/pdfDocuments/monthly-factsheet/FR0007052782/ENG/GBR/INSTITUTIONNEL/ETF/20260531",
        "sectors": [
            ("Industrials", 29.80),
            ("Financials", 13.50),
            ("Consumer Discretionary", 13.18),
            ("Consumer Staples", 8.59),
            ("Energy", 8.47),
            ("Health Care", 8.37),
            ("Materials", 7.14),
            ("Other", 10.95),
        ],
    },
    "IT": {
        "benchmark": "FTSE MIB",
        "as_of": "2026-08-27",
        "source_name": "iShares FTSE MIB UCITS ETF / FTSE Russell",
        "source_url": "https://www.ishares.com/uk/individual/en/products/251805/ishares-ftse-mib-ucits-etf",
        "sectors": [
            ("Financials", 51.94),
            ("Utilities", 14.41),
            ("Consumer Discretionary", 9.50),
            ("Industrials", 8.41),
            ("Energy", 7.37),
            ("Information Technology", 3.73),
            ("Other", 4.64),
        ],
    },
    "ES": {
        "benchmark": "IBEX 35",
        "as_of": "2026-08-28",
        "source_name": "Amundi IBEX 35 UCITS ETF / BME",
        "source_url": "https://www.amundietf.com/pdfDocuments/monthly-factsheet/FR0010655746/ENG/CHE/INSTITUTIONNEL/ETF",
        "sectors": [
            ("Financials", 42.49),
            ("Utilities", 19.72),
            ("Industrials", 13.64),
            ("Consumer Discretionary", 12.98),
            ("Communication", 3.84),
            ("Energy", 2.89),
            ("Other", 4.44),
        ],
    },
}

WAGE_COMPONENTS = {
    "DE": [
        ("Industry", 3.4),
        ("Construction", 4.1),
        ("Business services", 3.1),
        ("Public & personal services", 3.9),
    ],
    "FR": [
        ("Industry", 2.2),
        ("Construction", 2.2),
        ("Business services", 2.1),
        ("Public & personal services", 1.0),
    ],
    "IT": [
        ("Industry", 2.6),
        ("Construction", 3.9),
        ("Business services", 3.0),
        ("Public & personal services", 2.3),
    ],
    "ES": [
        ("Industry", 2.9),
        ("Construction", 7.9),
        ("Business services", 3.9),
        ("Public & personal services", 7.7),
    ],
}

HICP = {
    "DE": [2.1, 2.4, 2.3, 2.6, 2.0, 2.1, 2.0, 2.8, 2.9, 2.7, 2.4, 2.8],
    "FR": [0.8, 1.1, 0.8, 0.8, 0.7, 0.4, 1.1, 2.0, 2.5, 2.8, 2.0, 2.4],
    "IT": [1.6, 1.8, 1.3, 1.1, 1.2, 1.0, 1.5, 1.6, 2.8, 3.2, 3.0, 2.9],
    "ES": [2.7, 3.0, 3.2, 3.2, 3.0, 2.4, 2.5, 3.4, 3.5, 3.6, 3.6, 3.9],
}
GDP_QOQ = {
    "DE": [0.0, 0.0, 0.3, 0.4, 0.3],
    "FR": [0.2, 0.4, 0.3, -0.2, 0.0],
    "IT": [0.0, 0.2, 0.3, 0.3, 0.2],
    "ES": [0.7, 0.6, 0.8, 0.6, 0.7],
}
UNEMPLOYMENT = {
    "DE": [3.8, 3.8, 3.8, 3.9, 3.9, 3.9, 3.9, 3.8, 3.8, 3.8, 3.8, 3.9],
    "FR": [7.7, 7.8, 7.9, 8.0, 8.0, 8.0, 8.1, 8.2, 8.1, 8.2, 8.2, 8.2],
    "IT": [6.0, 6.0, 6.0, 5.8, 5.7, 5.6, 5.4, 5.5, 5.4, 5.4, 5.3, 5.7],
    "ES": [10.6, 10.5, 10.4, 10.2, 10.1, 10.2, 10.3, 10.3, 10.3, 10.2, 10.2, 10.1],
}
WAGES = {
    "DE": [2.9, 4.5, 4.1, 2.7, 3.4],
    "FR": [2.2, 1.7, 1.7, 1.4, 1.8],
    "IT": [3.8, 3.4, 2.0, 2.2, 2.8],
    "ES": [3.8, 3.4, 1.9, 3.8, 5.1],
}

FISCAL = {
    "DE": {
        "interest_eur_bn": 49.544,
        "interest_pct_gdp": 1.1,
        "balance_pct_gdp": -2.7,
        "expenditure_pct_gdp": 50.5,
        "revenue_pct_gdp": 47.9,
    },
    "FR": {
        "interest_eur_bn": 66.636,
        "interest_pct_gdp": 2.2,
        "balance_pct_gdp": -5.1,
        "expenditure_pct_gdp": 57.2,
        "revenue_pct_gdp": 52.1,
    },
    "IT": {
        "interest_eur_bn": 87.146,
        "interest_pct_gdp": 3.9,
        "balance_pct_gdp": -3.1,
        "expenditure_pct_gdp": 51.2,
        "revenue_pct_gdp": 48.1,
    },
    "ES": {
        "interest_eur_bn": 40.314,
        "interest_pct_gdp": 2.4,
        "balance_pct_gdp": -2.4,
        "expenditure_pct_gdp": 45.3,
        "revenue_pct_gdp": 42.9,
    },
}
GDP = {
    "DE": {
        "nominal_eur_bn": 4529.710,
        "real_growth_pct": 0.2,
        "hh": 54.07,
        "gov": 22.36,
        "investment": 21.36,
        "exports": 40.09,
        "imports": 37.88,
        "note": "出口與製造業權重高；2025僅小幅擴張，內需與外需再平衡是Bund供給與term premium核心。",
    },
    "FR": {
        "nominal_eur_bn": 2991.056,
        "real_growth_pct": 0.8,
        "hh": 54.01,
        "gov": 24.06,
        "investment": 22.41,
        "exports": 33.75,
        "imports": 34.23,
        "note": "政府消費占比四國最高、淨出口略負；財政整頓對成長與OAT spread的乘數較重要。",
    },
    "IT": {
        "nominal_eur_bn": 2258.049,
        "real_growth_pct": 0.5,
        "hh": 57.57,
        "gov": 18.25,
        "investment": 22.25,
        "exports": 32.23,
        "imports": 30.30,
        "note": "家庭消費占比較高、淨出口為正；高利息支出使名目成長與primary balance更關鍵。",
    },
    "ES": {
        "nominal_eur_bn": 1687.152,
        "real_growth_pct": 2.8,
        "hh": 55.57,
        "gov": 19.20,
        "investment": 21.41,
        "exports": 36.64,
        "imports": 32.81,
        "note": "四國成長最強且淨出口為正；服務出口、就業與投資是主要動能。",
    },
}

INDUSTRY_LABELS = {
    "A": "Agriculture",
    "B-E": "Industry",
    "F": "Construction",
    "G-J": "Trade, transport & digital",
    "K-N": "Finance, real estate & professional",
    "O-U": "Public & personal services",
}
PARTY_COLORS = {
    "centre_right": "#2563eb",
    "centre_left": "#e11d48",
    "green": "#16a34a",
    "regionalist": "#d97706",
    "mixed": "#7c3aed",
}


def cached_json(dataset: str, params: Dict[str, Any], filename: str) -> Dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = CACHE_DIR / filename
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    url = f"{API}/{dataset}?" + urllib.parse.urlencode(
        {"lang": "en", **params}, doseq=True
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "RatesWorkbench/0.1 local research tool"}
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = json.load(response)
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def unpack(payload: Dict[str, Any]) -> Iterable[Tuple[Dict[str, str], float]]:
    ids = payload["id"]
    sizes = payload["size"]
    codes: List[List[str]] = []
    for dimension in ids:
        index = payload["dimension"][dimension]["category"]["index"]
        codes.append(
            [key for key, _ in sorted(index.items(), key=lambda item: item[1])]
        )
    for coordinates in itertools.product(*[range(size) for size in sizes]):
        flat_index = 0
        for coordinate, size in zip(coordinates, sizes):
            flat_index = flat_index * size + coordinate
        value = payload.get("value", {}).get(str(flat_index))
        if value is not None:
            yield (
                {
                    ids[index]: codes[index][coordinate]
                    for index, coordinate in enumerate(coordinates)
                },
                float(value),
            )


def score_inflation(value: float) -> int:
    return -1 if value < 1.5 else 0 if value <= 2.1 else 1 if value <= 3 else 2


def score_growth(value: float) -> int:
    return (
        -2
        if value < 0
        else -1 if value < 0.2 else 0 if value < 0.5 else 1 if value < 0.7 else 2
    )


def score_unemployment(value: float) -> int:
    return 1 if value < 4.5 else 0 if value < 7 else -1 if value < 9 else -2


def score_wages(value: float) -> int:
    return -1 if value < 2 else 0 if value < 3 else 1 if value <= 4.5 else 2


def build_regions() -> Dict[str, List[Dict[str, Any]]]:
    all_codes = [code for country in COUNTRIES for code in REGION_CODES[country]]
    gva_payload = cached_json(
        "nama_10r_3gva",
        {
            "time": "2023",
            "geo": all_codes,
            "unit": "CP_MEUR",
            "nace_r2": ["TOTAL", *INDUSTRY_LABELS],
        },
        "regional-gva-2023.json",
    )
    wage_payload = cached_json(
        "nama_10r_2lp10",
        {
            "time": "2023",
            "geo": all_codes,
            "unit": "EUR",
            "nace_r2": "TOTAL",
            "na_item": "D1_SAL_HW",
        },
        "regional-hourly-compensation-2023.json",
    )
    names = gva_payload["dimension"]["geo"]["category"].get("label", {})
    gva = {(dims["geo"], dims["nace_r2"]): value for dims, value in unpack(gva_payload)}
    wages = {dims["geo"]: value for dims, value in unpack(wage_payload)}
    result: Dict[str, List[Dict[str, Any]]] = {}
    for country in COUNTRIES:
        rows = []
        for code in REGION_CODES[country]:
            total = gva.get((code, "TOTAL"), 0)
            mix = []
            for industry_code, label in INDUSTRY_LABELS.items():
                share = 100 * gva.get((code, industry_code), 0) / total if total else 0
                mix.append({"label": label, "value": round(share, 1)})
            dominant = max(mix, key=lambda item: item["value"])["label"] if mix else "—"
            governing, opposition, family = P[code]
            rows.append(
                {
                    "code": code,
                    "name": names.get(code, code).strip(),
                    "governing_party": governing,
                    "opposition": opposition,
                    "party_family": family,
                    "party_color": PARTY_COLORS[family],
                    "dominant_industry": dominant,
                    "industry_mix": mix,
                    "wage_level": round(wages.get(code, 0), 1),
                    "wage_unit": "EUR/hour compensation",
                    "economic_period": "2023",
                }
            )
        result[country] = rows
    return result


def update_regional_structure(regions: Dict[str, List[Dict[str, Any]]]) -> None:
    path = CONFIG_DIR / "regional_structure.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    existing = {market["code"]: market for market in payload["markets"]}
    names = {"DE": "Germany", "FR": "France", "IT": "Italy", "ES": "Spain"}
    levels = {
        "DE": "16 Länder (NUTS 1 aligned)",
        "FR": "13 metropolitan regions + 5 overseas regions",
        "IT": "20 regions represented by 21 NUTS 2/autonomous-province units",
        "ES": "17 autonomous communities + Ceuta and Melilla",
    }
    for code in COUNTRIES:
        equity = EQUITY[code]
        existing[code] = {
            "code": code,
            "name": names[code],
            "equity": {
                **{
                    key: equity[key]
                    for key in ("benchmark", "as_of", "source_name", "source_url")
                },
                "unit": "% of benchmark exposure",
                "note": "Tracking-fund sector exposure; weights change with market prices and index reviews.",
                "sectors": [
                    {"label": label, "value": value}
                    for label, value in equity["sectors"]
                ],
            },
            "wages": {
                "title": "Hourly wage-cost growth by industry",
                "period": "2026-Q1",
                "unit": "% y/y",
                "measure": "Eurostat LCI D11 wages and salaries, calendar adjusted",
                "source_name": "Eurostat Labour Cost Index",
                "source_url": "https://ec.europa.eu/eurostat/databrowser/view/lc_lci_r2_q/default/table?lang=en",
                "components": [
                    {"label": label, "value": value}
                    for label, value in WAGE_COMPONENTS[code]
                ],
            },
            "administration": {
                "title": "Administrative / regional political map",
                "level": levels[code],
                "unit_count": len(regions[code]),
                "map_asset": f"/maps/{code.lower()}-admin.svg",
                "source_name": "Eurostat GISCO NUTS 2024 + official election/government portals",
                "source_url": "https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics",
                "politics_source_url": POLITICS_SOURCE[code],
                "politics_as_of": "2026-08-30",
                "note": "Boundaries follow NUTS administrative/statistical equivalents. Party labels are a soft monitoring snapshot and should be refreshed after regional elections or coalition changes.",
                "party_legend": [
                    {"key": key, "label": label, "color": PARTY_COLORS[key]}
                    for key, label in (
                        ("centre_right", "Centre-right"),
                        ("centre_left", "Centre-left"),
                        ("green", "Green-led"),
                        ("regionalist", "Regionalist"),
                        ("mixed", "Cross-bloc / mixed"),
                    )
                ],
                "regions": regions[code],
            },
        }
    order = ["US", "UK", "EA", "DE", "FR", "IT", "ES"]
    payload["markets"] = [existing[code] for code in order]
    payload[
        "methodology"
    ] += " DE/FR/IT/ES區域經濟採Eurostat 2023 GVA與每小時employee compensation；政治為2026-08-30官方選舉／政府入口核對的交易監控快照。"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def update_heatmap() -> None:
    path = CONFIG_DIR / "macro_heatmap.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    markets = {market["code"]: market for market in payload["markets"]}
    monthly_hicp = [f"2025-{month:02d}" for month in range(8, 13)] + [
        f"2026-{month:02d}" for month in range(1, 8)
    ]
    monthly_unemployment = [f"2025-{month:02d}" for month in range(7, 13)] + [
        f"2026-{month:02d}" for month in range(1, 7)
    ]
    quarters = ["2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]
    wage_quarters = ["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1"]
    for code in COUNTRIES:
        metrics = markets[code]["metrics"]
        metrics["inflation"].update(
            {
                "frequency": "monthly",
                "history_note": "Eurostat all-items HICP y/y；2026起採COICOP 2018／2025=100新版資料集。",
                "history": [
                    {"period": period, "value": value, "score": score_inflation(value)}
                    for period, value in zip(monthly_hicp, HICP[code])
                ],
            }
        )
        metrics["growth"].update(
            {
                "value": GDP_QOQ[code][-1],
                "display": f"{GDP_QOQ[code][-1]:.1f}% q/q",
                "period": "2026-Q2",
                "frequency": "quarterly",
                "history_note": "Eurostat chain-linked volume q/q；保留五個實際季度，不做月度插值。",
                "history": [
                    {"period": period, "value": value, "score": score_growth(value)}
                    for period, value in zip(quarters, GDP_QOQ[code])
                ],
            }
        )
        metrics["employment"].update(
            {
                "frequency": "monthly",
                "history_note": "Eurostat seasonally adjusted unemployment rate, total labour force。",
                "history": [
                    {
                        "period": period,
                        "value": value,
                        "score": score_unemployment(value),
                    }
                    for period, value in zip(monthly_unemployment, UNEMPLOYMENT[code])
                ],
            }
        )
        metrics["wages"].update(
            {
                "frequency": "quarterly",
                "history_note": "Eurostat LCI D11 wages and salaries y/y；季資料不做月度插值。",
                "history": [
                    {"period": period, "value": value, "score": score_wages(value)}
                    for period, value in zip(wage_quarters, WAGES[code])
                ],
            }
        )
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def update_sovereign() -> None:
    path = CONFIG_DIR / "sovereign_context.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    countries = {country["code"]: country for country in payload["countries"]}
    for code in COUNTRIES:
        fiscal = FISCAL[code]
        gdp = GDP[code]
        countries[code]["fiscal"] = {
            "period": "2025",
            **fiscal,
            "source_name": "Eurostat government revenue, expenditure and main aggregates (gov_10a_main)",
            "source_url": "https://ec.europa.eu/eurostat/databrowser/view/gov_10a_main/default/table?lang=en",
            "note": "Interest is general-government D41 expenditure; amount is EUR bn and ratio uses annual nominal GDP.",
        }
        components = [
            {"label": "Household consumption", "value": gdp["hh"]},
            {"label": "Government consumption", "value": gdp["gov"]},
            {"label": "Gross capital formation", "value": gdp["investment"]},
            {"label": "Exports", "value": gdp["exports"]},
            {"label": "Imports (-)", "value": -gdp["imports"]},
            {
                "label": "Net exports",
                "value": round(gdp["exports"] - gdp["imports"], 2),
            },
        ]
        countries[code]["gdp_analysis"] = {
            "period": "2025",
            "nominal_eur_bn": gdp["nominal_eur_bn"],
            "real_growth_pct": gdp["real_growth_pct"],
            "components": components,
            "interpretation": gdp["note"],
            "source_name": "Eurostat GDP and main components (nama_10_gdp)",
            "source_url": "https://ec.europa.eu/eurostat/databrowser/view/nama_10_gdp/default/table?lang=en",
            "note": "Expenditure components are shown as percent of GDP; imports are negative. Statistical discrepancy and inventories mean displayed components need not sum exactly to 100%.",
        }
    payload["countries"] = [
        countries[code] for code in ("US", "UK", "EA", "DE", "FR", "IT", "ES")
    ]
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    regions = build_regions()
    update_regional_structure(regions)
    update_heatmap()
    update_sovereign()
    print(
        "Updated:",
        ", ".join(
            str(path)
            for path in (
                CONFIG_DIR / "regional_structure.json",
                CONFIG_DIR / "macro_heatmap.json",
                CONFIG_DIR / "sovereign_context.json",
            )
        ),
    )


if __name__ == "__main__":
    main()
