"""Build detailed US, UK and euro-area regional and sovereign context.

The builder is deliberately cache-first. BEA, BLS and ONS source files are read
from ``data/reference-source``; Eurostat responses are written once and reused
on subsequent runs so the dashboard does not repeatedly consume API capacity.
"""

from __future__ import annotations

import io
import itertools
import json
import re
import urllib.parse
import urllib.request
import zipfile
from typing import Any, Dict, Iterable, List, Tuple

import pandas as pd

from backend.settings import ROOT

CONFIG_DIR = ROOT / "config"
REFERENCE_DIR = ROOT / "data" / "reference-source"
EUROSTAT_CACHE = REFERENCE_DIR / "eurostat"
EUROSTAT_API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
AS_OF = "2026-08-30"

PARTY_COLORS = {
    "centre_right": "#2563eb",
    "centre_left": "#e11d48",
    "green": "#16a34a",
    "regionalist": "#d97706",
    "mixed": "#7c3aed",
}
LEGEND = [
    {
        "key": "centre_right",
        "label": "Centre-right",
        "color": PARTY_COLORS["centre_right"],
    },
    {
        "key": "centre_left",
        "label": "Centre-left",
        "color": PARTY_COLORS["centre_left"],
    },
    {"key": "green", "label": "Green-led", "color": PARTY_COLORS["green"]},
    {
        "key": "regionalist",
        "label": "Regionalist",
        "color": PARTY_COLORS["regionalist"],
    },
    {"key": "mixed", "label": "Cross-bloc / mixed", "color": PARTY_COLORS["mixed"]},
]

INDUSTRY_LABELS = {
    "A": "Agriculture",
    "B-E": "Industry",
    "F": "Construction",
    "G-J": "Trade, transport & digital",
    "K-N": "Finance, real estate & professional",
    "O-U": "Public & personal services",
}

US_GROUPS = {
    "Agriculture": [3],
    "Industry": [6, 10, 12],
    "Construction": [11],
    "Trade, transport & digital": [34, 35, 36, 45],
    "Finance, real estate & professional": [50, 59],
    "Public & personal services": [68, 75, 82, 83],
}

US_GOVERNORS = {
    "AL": ("Kay Ivey", "R"),
    "AK": ("Mike Dunleavy", "R"),
    "AZ": ("Katie Hobbs", "D"),
    "AR": ("Sarah Huckabee Sanders", "R"),
    "CA": ("Gavin Newsom", "D"),
    "CO": ("Jared Polis", "D"),
    "CT": ("Ned Lamont", "D"),
    "DE": ("Matt Meyer", "D"),
    "FL": ("Ron DeSantis", "R"),
    "GA": ("Brian Kemp", "R"),
    "HI": ("Josh Green", "D"),
    "ID": ("Brad Little", "R"),
    "IL": ("JB Pritzker", "D"),
    "IN": ("Mike Braun", "R"),
    "IA": ("Kim Reynolds", "R"),
    "KS": ("Laura Kelly", "D"),
    "KY": ("Andy Beshear", "D"),
    "LA": ("Jeff Landry", "R"),
    "ME": ("Janet Mills", "D"),
    "MD": ("Wes Moore", "D"),
    "MA": ("Maura Healey", "D"),
    "MI": ("Gretchen Whitmer", "D"),
    "MN": ("Tim Walz", "D"),
    "MS": ("Tate Reeves", "R"),
    "MO": ("Mike Kehoe", "R"),
    "MT": ("Greg Gianforte", "R"),
    "NE": ("Jim Pillen", "R"),
    "NV": ("Joe Lombardo", "R"),
    "NH": ("Kelly Ayotte", "R"),
    "NJ": ("Mikie Sherrill", "D"),
    "NM": ("Michelle Lujan Grisham", "D"),
    "NY": ("Kathy Hochul", "D"),
    "NC": ("Josh Stein", "D"),
    "ND": ("Kelly Armstrong", "R"),
    "OH": ("Mike DeWine", "R"),
    "OK": ("Kevin Stitt", "R"),
    "OR": ("Tina Kotek", "D"),
    "PA": ("Josh Shapiro", "D"),
    "RI": ("Dan McKee", "D"),
    "SC": ("Henry McMaster", "R"),
    "SD": ("Larry Rhoden", "R"),
    "TN": ("Bill Lee", "R"),
    "TX": ("Greg Abbott", "R"),
    "UT": ("Spencer Cox", "R"),
    "VT": ("Phil Scott", "R"),
    "VA": ("Abigail Spanberger", "D"),
    "WA": ("Bob Ferguson", "D"),
    "WV": ("Patrick Morrisey", "R"),
    "WI": ("Tony Evers", "D"),
    "WY": ("Mark Gordon", "R"),
    "DC": ("Muriel Bowser (Mayor)", "D"),
}

UK_POLITICS = {
    "UKC": ("Labour-led metro authorities", "Conservative / Reform", "centre_left"),
    "UKD": ("Labour-led metro mayors", "Conservative / Reform", "centre_left"),
    "UKE": ("Predominantly Labour-led mayors", "Conservative / Reform", "centre_left"),
    "UKF": ("Labour East Midlands mayor", "Conservative / Reform", "centre_left"),
    "UKG": ("Labour West Midlands mayor", "Conservative / Reform", "centre_left"),
    "UKH": ("UK Labour government / mixed local", "Conservative / Reform", "mixed"),
    "UKI": ("Labour London mayor", "Conservative", "centre_left"),
    "UKJ": ("UK Labour government / mixed local", "Conservative / Reform", "mixed"),
    "UKK": (
        "Labour-led West of England / mixed local",
        "Conservative / Reform",
        "mixed",
    ),
    "UKL": ("Plaid Cymru government", "Labour / Conservative", "regionalist"),
    "UKM": ("SNP government", "Scottish Labour / Conservative", "regionalist"),
    "UKN": ("Sinn Féin–DUP mandatory coalition", "SDLP official opposition", "mixed"),
}

EA_POLITICS = {
    "AT": ("ÖVP–SPÖ–NEOS · Christian Stocker", "FPÖ", "mixed"),
    "BE": ("N-VA–MR–LE–CD&V–Vooruit · Bart De Wever", "Vlaams Belang / PS", "mixed"),
    "BG": ("Progressive Bulgaria · Rumen Radev", "GERB–SDS / PP–DB", "mixed"),
    "HR": ("HDZ-led · Andrej Plenković", "SDP-led opposition", "centre_right"),
    "CY": ("Christodoulides centrist coalition", "AKEL / DISY", "mixed"),
    "EE": (
        "Reform–Eesti 200 · Kristen Michal",
        "Centre / EKRE / Isamaa",
        "centre_right",
    ),
    "FI": ("NCP–Finns–SFP–CD · Petteri Orpo", "SDP / Centre / Greens", "centre_right"),
    "FR": ("Macron-aligned government", "RN / Left alliance", "mixed"),
    "DE": ("CDU/CSU–SPD · Friedrich Merz", "AfD / Greens", "mixed"),
    "EL": ("New Democracy · Kyriakos Mitsotakis", "PASOK / Syriza", "centre_right"),
    "IE": ("Fianna Fáil–Fine Gael–independents", "Sinn Féin", "mixed"),
    "IT": ("FdI–Lega–Forza Italia · Giorgia Meloni", "PD / M5S", "centre_right"),
    "LV": (
        "United List-led · Andris Kulbergs",
        "Progressives / opposition blocs",
        "centre_right",
    ),
    "LT": ("Social Democrat-led coalition", "Homeland Union / liberals", "centre_left"),
    "LU": ("CSV–DP · Luc Frieden", "LSAP / Greens", "centre_right"),
    "MT": ("Labour · Robert Abela", "Nationalist Party", "centre_left"),
    "NL": ("D66–CDA–VVD minority · Rob Jetten", "GL-PvdA / PVV", "mixed"),
    "PT": ("PSD–CDS (AD) · Luís Montenegro", "PS / Chega", "centre_right"),
    "SK": ("Smer–Hlas–SNS · Robert Fico", "Progressive Slovakia / SaS", "mixed"),
    "SI": (
        "SDS-led · Janez Janša",
        "Freedom Movement / SD / Left-Greens",
        "centre_right",
    ),
    "ES": ("PSOE–Sumar · Pedro Sánchez", "PP / Vox", "centre_left"),
}


def cached_json(dataset: str, params: Dict[str, Any], filename: str) -> Dict[str, Any]:
    EUROSTAT_CACHE.mkdir(parents=True, exist_ok=True)
    target = EUROSTAT_CACHE / filename
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    url = f"{EUROSTAT_API}/{dataset}?" + urllib.parse.urlencode(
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
    dimensions: List[List[str]] = []
    for dimension in ids:
        index = payload["dimension"][dimension]["category"]["index"]
        dimensions.append(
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
                    ids[i]: dimensions[i][coordinate]
                    for i, coordinate in enumerate(coordinates)
                },
                float(value),
            )


def mix(
    values: Dict[str, float],
    groups: Dict[str, List[str] | List[int]],
    total_key: str | int,
) -> List[Dict[str, Any]]:
    total = values.get(str(total_key), 0)
    rows = []
    for label, members in groups.items():
        amount = sum(values.get(str(member), 0) for member in members)
        rows.append(
            {"label": label, "value": round(100 * amount / total, 1) if total else 0}
        )
    return rows


def numeric(value: Any) -> float:
    parsed = pd.to_numeric(value, errors="coerce")
    return 0.0 if pd.isna(parsed) else float(parsed)


def build_us_regions() -> List[Dict[str, Any]]:
    boundary = json.loads(
        (REFERENCE_DIR / "admin-boundaries" / "us-states-2024.geojson").read_text(
            encoding="utf-8"
        )
    )
    features = [
        f
        for f in boundary["features"]
        if str(f["properties"].get("GEOID")) not in {"60", "66", "69", "72", "78"}
    ]
    with zipfile.ZipFile(REFERENCE_DIR / "bea" / "SAGDP.zip") as archive:
        name = next(item for item in archive.namelist() if "SAGDP2__ALL_AREAS" in item)
        bea = pd.read_csv(archive.open(name), dtype=str)
    gdp: Dict[str, Dict[str, float]] = {}
    for row in bea.to_dict("records"):
        digits = "".join(re.findall(r"\d", str(row.get("GeoFIPS", ""))))
        if len(digits) != 5 or digits == "00000":
            continue
        gdp.setdefault(digits[:2], {})[str(row["LineCode"])] = numeric(row.get("2025"))
    qcew = pd.read_csv(
        REFERENCE_DIR / "bls" / "qcew-2024q4-all-industry.csv", dtype=str
    )
    wages = {
        str(row.area_fips)[:2]: float(row.avg_wkly_wage)
        for row in qcew.itertuples()
        if str(row.own_code) == "0"
        and str(row.industry_code) == "10"
        and re.fullmatch(r"\d{2}000", str(row.area_fips))
    }
    rows = []
    groups = {
        label: [str(code) for code in codes] for label, codes in US_GROUPS.items()
    }
    for feature in sorted(features, key=lambda item: item["properties"]["GEOID"]):
        props = feature["properties"]
        code, abbreviation = str(props["GEOID"]), str(props["STUSAB"])
        governor, party = US_GOVERNORS[abbreviation]
        party_name = "Democratic" if party == "D" else "Republican"
        family = "centre_left" if party == "D" else "centre_right"
        industry_mix = mix(gdp.get(code, {}), groups, "1")
        rows.append(
            {
                "code": code,
                "name": f"{props['NAME']} ({abbreviation})",
                "governing_party": f"{party_name} · {governor}",
                "opposition": (
                    "Republican Party" if party == "D" else "Democratic Party"
                ),
                "party_family": family,
                "party_color": PARTY_COLORS[family],
                "dominant_industry": max(industry_mix, key=lambda item: item["value"])[
                    "label"
                ],
                "industry_mix": industry_mix,
                "wage_level": round(wages.get(code, 0), 0),
                "wage_unit": "USD/week average wage",
                "economic_period": "2025 GSP / 2024-Q4 wage",
            }
        )
    return rows


def build_uk_regions() -> List[Dict[str, Any]]:
    gva = pd.read_excel(
        REFERENCE_DIR / "ons" / "regional-gva.xlsx", sheet_name="Table 1c", header=1
    )
    gva = gva[gva["ITL code"].astype(str).str.fullmatch(r"TL[A-N]")]
    values: Dict[str, Dict[str, float]] = {}
    names: Dict[str, str] = {}
    for row in gva.to_dict("records"):
        code = "UK" + str(row["ITL code"])[2:]
        names[code] = str(row["Region name"])
        values.setdefault(code, {})[str(row["SIC07 code"])] = numeric(row.get("2023"))
    with zipfile.ZipFile(REFERENCE_DIR / "ons" / "ashe-table32-2025.zip") as archive:
        name = next(item for item in archive.namelist() if "32.5a" in item)
        ashe = pd.read_excel(io.BytesIO(archive.read(name)), sheet_name="All", header=4)
    wages = {
        "UK" + str(row.Code)[2:]: float(row.Median)
        for row in ashe.itertuples()
        if re.fullmatch(r"TL[A-N]", str(row.Code)) and pd.notna(row.Median)
    }
    groups = {
        "Agriculture": ["A (1-3)"],
        "Industry": ["B (5-9)", "C (10-33)", "D (35)", "E (36-39)"],
        "Construction": ["F (41-43)"],
        "Trade, transport & digital": [
            "G (45-47)",
            "H (49-53)",
            "I (55-56)",
            "J (58-63)",
        ],
        "Finance, real estate & professional": [
            "K (64-66)",
            "L (68)",
            "M (69-75)",
            "N (77-82)",
        ],
        "Public & personal services": [
            "O (84)",
            "P (85)",
            "Q (86-88)",
            "R (90-93)",
            "S (94-96)",
            "T (97-98)",
        ],
    }
    rows = []
    for code in sorted(UK_POLITICS):
        governing, opposition, family = UK_POLITICS[code]
        industry_mix = mix(values.get(code, {}), groups, "Total")
        rows.append(
            {
                "code": code,
                "name": names.get(code, code),
                "governing_party": governing,
                "opposition": opposition,
                "party_family": family,
                "party_color": PARTY_COLORS[family],
                "dominant_industry": max(industry_mix, key=lambda item: item["value"])[
                    "label"
                ],
                "industry_mix": industry_mix,
                "wage_level": round(wages.get(code, 0), 2),
                "wage_unit": "GBP/hour median",
                "economic_period": "2023 GVA / 2025 wage",
            }
        )
    return rows


def build_ea_regions() -> List[Dict[str, Any]]:
    codes = list(EA_POLITICS)
    gva_payload = cached_json(
        "nama_10r_3gva",
        {
            "time": "2023",
            "geo": codes,
            "unit": "CP_MEUR",
            "nace_r2": ["TOTAL", *INDUSTRY_LABELS],
        },
        "ea21-country-gva-2023.json",
    )
    wage_payload = cached_json(
        "nama_10r_2lp10",
        {
            "time": "2023",
            "geo": codes,
            "unit": "EUR",
            "nace_r2": "TOTAL",
            "na_item": "D1_SAL_HW",
        },
        "ea21-hourly-compensation-2023.json",
    )
    names = gva_payload["dimension"]["geo"]["category"].get("label", {})
    gva: Dict[str, Dict[str, float]] = {code: {} for code in codes}
    for dims, value in unpack(gva_payload):
        gva.setdefault(dims["geo"], {})[dims["nace_r2"]] = value
    wages = {dims["geo"]: value for dims, value in unpack(wage_payload)}
    groups = {label: [code] for code, label in INDUSTRY_LABELS.items()}
    rows = []
    for code in codes:
        governing, opposition, family = EA_POLITICS[code]
        industry_mix = mix(gva.get(code, {}), groups, "TOTAL")
        rows.append(
            {
                "code": code,
                "name": str(names.get(code, code)).strip(),
                "governing_party": governing,
                "opposition": opposition,
                "party_family": family,
                "party_color": PARTY_COLORS[family],
                "dominant_industry": max(industry_mix, key=lambda item: item["value"])[
                    "label"
                ],
                "industry_mix": industry_mix,
                "wage_level": round(wages.get(code, 0), 1),
                "wage_unit": "EUR/hour compensation",
                "economic_period": "2023",
            }
        )
    return rows


def administration(code: str, regions: List[Dict[str, Any]]) -> Dict[str, Any]:
    definitions = {
        "US": (
            "State political and economic map",
            "50 states + District of Columbia",
            "U.S. Census Bureau TIGERweb + BEA + BLS + NGA",
            "https://www.nga.org/governors/",
            "State governor is used as the executive governing-party proxy; opposition is the other major national party.",
        ),
        "UK": (
            "ITL1 regional political and economic map",
            "12 ITL1-equivalent regions",
            "ONS + official devolved and local-government portals",
            "https://www.gov.uk/government/publications/election-timetable-in-england/election-timetable-in-england",
            "ITL1 is statistical rather than a uniform layer of government; English party control uses the most relevant strategic authority or UK-government proxy.",
        ),
        "EA": (
            "EA21 member-government and economic map",
            "21 euro-area member states",
            "Eurostat GISCO + Eurostat regional accounts + European Council",
            "https://www.consilium.europa.eu/en/european-council/members/",
            "Government labels summarise the national cabinet or presidency and principal parliamentary opposition; Bulgaria is included from 2026.",
        ),
    }
    title, level, source_name, politics_url, caveat = definitions[code]
    source_urls = {
        "US": "https://tigerweb.geo.census.gov/arcgis/rest/services/Generalized_ACS2024/State_County/MapServer",
        "UK": "https://www.ons.gov.uk/economy/grossvalueaddedgva/datasets/nominalandrealregionalgrossvalueaddedbalancedbyindustry",
        "EA": "https://ec.europa.eu/eurostat/web/gisco/geodata/administrative-units/countries",
    }
    return {
        "title": title,
        "level": level,
        "unit_count": len(regions),
        "map_asset": f"/maps/{code.lower()}-admin.svg",
        "source_name": source_name,
        "source_url": source_urls[code],
        "politics_source_url": politics_url,
        "politics_as_of": AS_OF,
        "note": f"{caveat} Political control is a soft monitoring snapshot and should be refreshed after elections or coalition changes.",
        "party_legend": LEGEND,
        "regions": regions,
    }


def update_regional() -> None:
    path = CONFIG_DIR / "regional_structure.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    markets = {item["code"]: item for item in payload["markets"]}
    region_sets = {
        "US": build_us_regions(),
        "UK": build_uk_regions(),
        "EA": build_ea_regions(),
    }
    for code, regions in region_sets.items():
        markets[code]["administration"] = administration(code, regions)
    payload["markets"] = [
        markets[code] for code in ("US", "UK", "EA", "DE", "FR", "IT", "ES")
    ]
    addition = " US採BEA 2025州GDP與BLS 2024-Q4週薪；UK採ONS 2023區域GVA與2025 ASHE；EA21採Eurostat 2023 GVA與每小時employee compensation。三者政治圖層皆為2026-08-30官方入口核對的交易監控快照。"
    if addition.strip() not in payload["methodology"]:
        payload["methodology"] += addition
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def update_sovereign() -> None:
    path = CONFIG_DIR / "sovereign_context.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    countries = {item["code"]: item for item in payload["countries"]}
    countries["US"]["fiscal"] = {
        "period": "FY2025 actual",
        "interest_amount": 970.0,
        "interest_unit": "USD bn",
        "interest_pct_gdp": 3.2,
        "balance_pct_gdp": -5.8,
        "expenditure_pct_gdp": 22.8,
        "revenue_pct_gdp": 17.0,
        "source_name": "Congressional Budget Office — Federal Budget FY2025",
        "source_url": "https://www.cbo.gov/publication/62286",
        "note": "Net interest is the federal-budget measure. Revenue, outlay and deficit ratios use FY2025 CBO totals and therefore differ from general-government national accounts.",
    }
    countries["US"]["gdp_analysis"] = {
        "period": "2025",
        "nominal_amount": 30762.099,
        "nominal_unit": "USD bn",
        "real_growth_pct": 2.1,
        "components": [
            {"label": "Personal consumption", "value": 67.9},
            {"label": "Private investment", "value": 17.6},
            {"label": "Government consumption & investment", "value": 17.1},
            {"label": "Exports", "value": 10.9},
            {"label": "Imports (-)", "value": -13.5},
            {"label": "Net exports", "value": -2.6},
        ],
        "interpretation": "Consumption remains the dominant growth engine; negative net exports and the high federal interest bill make term premium sensitive to fiscal supply and foreign demand.",
        "source_name": "U.S. Bureau of Economic Analysis — GDP and SAGDP",
        "source_url": "https://www.bea.gov/news/2026/gdp-second-estimate-4th-quarter-and-year-2025",
        "note": "Current-dollar shares are desk approximations from BEA annual tables; inventories and statistical discrepancy mean displayed components need not sum exactly to 100%.",
    }
    countries["UK"]["fiscal"] = {
        "period": "FY2025-26 estimate",
        "interest_amount": 110.0,
        "interest_unit": "GBP bn",
        "interest_pct_gdp": 3.6,
        "balance_pct_gdp": -4.3,
        "expenditure_pct_gdp": 44.4,
        "revenue_pct_gdp": 40.1,
        "source_name": "Office for Budget Responsibility / ONS public-sector finances",
        "source_url": "https://obr.uk/economic-and-fiscal-outlooks/",
        "note": "Debt interest follows the OBR fiscal-year measure and is especially sensitive to RPI-linked gilts and short-rate refinancing; ratios are fiscal-year estimates.",
    }
    countries["UK"]["gdp_analysis"] = {
        "period": "2025",
        "nominal_amount": 3033.866,
        "nominal_unit": "GBP bn",
        "real_growth_pct": 1.3,
        "components": [
            {"label": "Household & NPISH consumption", "value": 60.1},
            {"label": "Government consumption", "value": 21.2},
            {"label": "Gross fixed capital formation", "value": 18.9},
            {"label": "Exports", "value": 30.6},
            {"label": "Imports (-)", "value": -31.9},
            {"label": "Net exports", "value": -1.3},
        ],
        "interpretation": "Services and household demand dominate; weak net exports and a large public-sector footprint make gilts sensitive to the Budget/OBR growth–borrowing loop.",
        "source_name": "Office for National Statistics — Quarterly national accounts",
        "source_url": "https://www.ons.gov.uk/economy/grossdomesticproductgdp",
        "note": "Components use ONS 2025 current-price annual totals; changes in inventories and statistical discrepancy are not shown separately.",
    }
    countries["EA"]["fiscal"] = {
        "period": "2025 actual",
        "interest_amount": 337.0,
        "interest_unit": "EUR bn",
        "interest_pct_gdp": 2.1,
        "balance_pct_gdp": -2.9,
        "expenditure_pct_gdp": 49.8,
        "revenue_pct_gdp": 46.9,
        "source_name": "Eurostat government finance statistics / EDP notification",
        "source_url": "https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-22042026-ap",
        "note": "EA20 general-government aggregate for 2025; Bulgaria joined the euro area in 2026, so the historical fiscal aggregate remains EA20. Interest amount is a rounded desk estimate from D41/GDP.",
    }
    countries["EA"]["gdp_analysis"] = {
        "period": "2025",
        "nominal_amount": 15940.0,
        "nominal_unit": "EUR bn",
        "real_growth_pct": 1.5,
        "components": [
            {"label": "Household & NPISH consumption", "value": 52.5},
            {"label": "Government consumption", "value": 21.7},
            {"label": "Gross fixed capital formation", "value": 21.3},
            {"label": "Exports", "value": 48.0},
            {"label": "Imports (-)", "value": -44.2},
            {"label": "Net exports", "value": 3.8},
        ],
        "interpretation": "Domestic consumption is the anchor while investment and external trade drive cross-country dispersion; the map exposes which national coalitions can alter fiscal impulse and sovereign supply.",
        "source_name": "Eurostat GDP and main components (nama_10_gdp / namq_10_gdp)",
        "source_url": "https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-06032026-ap",
        "note": "2025 euro-area aggregate uses EA20 history; Bulgaria appears in the 2026 political/administrative map. Shares are rounded and inventories/statistical discrepancy are omitted.",
    }
    payload["countries"] = [
        countries[code] for code in ("US", "UK", "EA", "DE", "FR", "IT", "ES")
    ]
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    update_regional()
    update_sovereign()
    print("Updated US, UK and EA regional and sovereign context")


if __name__ == "__main__":
    main()
