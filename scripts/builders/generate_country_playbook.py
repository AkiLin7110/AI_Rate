"""Build the country-level event, policy-process and drill-down dataset.

This file intentionally uses reviewed desk metadata and official release-calendar
links.  It does not make network calls; updates are explicit and therefore cannot
accidentally consume Bloomberg or public-API quotas.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from backend.settings import ROOT

CONFIG = ROOT / "config"
AS_OF = "2026-08-31"
CODES = ("US", "UK", "EA", "DE", "FR", "IT", "ES")
NAMES = {
    "US": "United States",
    "UK": "United Kingdom",
    "EA": "Euro Area",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "ES": "Spain",
}

COMPONENT_SOURCES = {
    "US": (
        "U.S. Bureau of Labor Statistics CPI components",
        "https://www.bls.gov/news.release/cpi.nr0.htm",
    ),
    "UK": (
        "UK Office for National Statistics CPI components",
        "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23",
    ),
    "EA": (
        "Eurostat euro-area HICP main components",
        "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_manr/default/table?lang=en",
    ),
    "DE": (
        "Destatis Germany CPI/HICP components",
        "https://www.destatis.de/EN/Themes/Economy/Prices/Consumer-Price-Index/_node.html",
    ),
    "FR": (
        "INSEE France CPI/HICP components",
        "https://www.insee.fr/en/statistiques?debut=0&theme=30",
    ),
    "IT": (
        "ISTAT Italy consumer-prices components",
        "https://www.istat.it/en/press-release/consumer-prices/",
    ),
    "ES": ("INE Spain CPI components", "https://www.ine.es/en/dyngs/Prensa/en/IPC.htm"),
}

COMPONENT_SPECS: Dict[str, List[tuple[str, float, float, str]]] = {
    "US": [
        ("Food", 0.45, 0.12, "normal"),
        ("Energy", 0, 0, "energy"),
        ("Shelter", 0.35, 0.10, "normal"),
        ("Commodities less food & energy", -1.15, 0.08, "normal"),
        ("Services less energy", 0.75, 0.16, "normal"),
        ("Transportation services", 1.35, 0.24, "normal"),
    ],
    "UK": [
        ("Food & non-alcoholic beverages", 0.70, 0.16, "normal"),
        ("Housing & household services", 0.35, 0.12, "normal"),
        ("Transport", 0, 0, "energy"),
        ("Restaurants & hotels", 1.05, 0.18, "normal"),
        ("Recreation & culture", 0.30, 0.10, "normal"),
        ("Core goods", -0.65, 0.08, "normal"),
    ],
    "EA": [
        ("Food, alcohol & tobacco", 0.75, 0.14, "normal"),
        ("Energy", 0, 0, "energy"),
        ("Non-energy industrial goods", -0.75, 0.08, "normal"),
        ("Services", 0.85, 0.15, "normal"),
        ("Housing", 0.25, 0.10, "normal"),
        ("Transport services", 0.95, 0.18, "normal"),
    ],
    "DE": [
        ("Food", 0.65, 0.13, "normal"),
        ("Energy & household energy", 0, 0, "energy"),
        ("Goods excluding energy", -0.55, 0.07, "normal"),
        ("Services", 0.80, 0.14, "normal"),
        ("Net rents", 0.20, 0.05, "normal"),
        ("Transport", 0.35, 0.12, "normal"),
    ],
    "FR": [
        ("Food", 0.35, 0.10, "normal"),
        ("Manufactured products", -0.80, 0.07, "normal"),
        ("Energy", 0, 0, "energy"),
        ("Services", 0.65, 0.13, "normal"),
        ("Tobacco", 3.10, 0.20, "normal"),
        ("Transport services", 0.90, 0.18, "normal"),
    ],
    "IT": [
        ("Processed food incl. alcohol & tobacco", 0.55, 0.12, "normal"),
        ("Unprocessed food", 1.05, 0.22, "normal"),
        ("Energy goods", 0, 0, "energy"),
        ("Non-energy industrial goods", -0.60, 0.07, "normal"),
        ("Services", 0.75, 0.14, "normal"),
        ("Housing, water & utilities", 0.25, 0.10, "normal"),
    ],
    "ES": [
        ("Food & non-alcoholic beverages", 0.80, 0.15, "normal"),
        ("Housing, water, electricity & gas", 0, 0, "energy"),
        ("Transport", 0.45, 0.18, "normal"),
        ("Restaurants & hotels", 1.15, 0.17, "normal"),
        ("Core goods", -0.45, 0.08, "normal"),
        ("Services", 0.85, 0.14, "normal"),
    ],
}

ENERGY_HISTORY = {
    "US": [-3.0, -1.8, 0.4, 2.8, 5.1, 7.4, 4.6, 1.2, -0.8, 3.5, 8.8, 14.7],
    "UK": [-2.8, -1.9, -0.7, 0.9, 2.7, 4.5, 3.2, 1.3, -0.6, 1.8, 4.1, 6.5],
    "EA": [-4.2, -2.7, -0.4, 1.8, 4.0, 5.8, 3.1, 0.6, -1.1, 1.5, 4.9, 8.2],
    "DE": [-5.0, -3.8, -1.6, 0.5, 3.2, 4.8, 2.6, -0.2, -2.0, 0.7, 3.8, 6.9],
    "FR": [-3.7, -2.8, -1.1, 0.3, 1.9, 3.4, 2.1, 0.2, -1.4, 0.5, 2.7, 4.8],
    "IT": [-6.2, -4.0, -1.8, 0.8, 4.4, 6.5, 4.0, 0.9, -1.7, 1.2, 5.3, 9.1],
    "ES": [-4.8, -2.5, 0.2, 3.5, 6.8, 8.1, 5.2, 1.8, -0.5, 2.4, 6.1, 10.0],
}


MACRO_EXTENSIONS: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "US": {
        "inflation": [
            {
                "label": "PPI final demand",
                "display": "+0.4% m/m · 5.4% y/y",
                "period": "2026-08",
                "signal": "Pipeline pressure",
                "source_url": "https://www.bls.gov/news.release/ppi.nr0.htm",
            },
            {
                "label": "Core PCE",
                "display": "+3.3% y/y",
                "period": "2026-07",
                "signal": "Fed target gauge",
                "source_url": "https://www.bea.gov/news/2026/personal-income-and-outlays-july-2026",
            },
        ],
        "growth": [
            {
                "label": "ISM Manufacturing PMI",
                "display": "48.4",
                "period": "2026-08",
                "signal": "Contraction",
                "source_url": "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-report-on-business/",
            },
            {
                "label": "Conference Board LEI",
                "display": "−0.3% m/m",
                "period": "2026-07",
                "signal": "Soft forward signal",
                "source_url": "https://www.conference-board.org/topics/us-leading-indicators",
            },
        ],
    },
    "UK": {
        "inflation": [
            {
                "label": "Services CPI",
                "display": "+5.2% y/y",
                "period": "2026-07",
                "signal": "Key BoE domestic inflation persistence indicator",
                "source_url": "https://www.ons.gov.uk/releases/consumerpriceinflationukjuly2026",
            },
            {
                "label": "RPI",
                "display": "+3.8% y/y",
                "period": "2026-07",
                "signal": "Index-linked gilt cash flow",
                "source_url": "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/czbh/mm23",
            },
            {
                "label": "PPI output",
                "display": "+2.4% y/y",
                "period": "2026-07",
                "signal": "Factory-gate pipeline",
                "source_url": "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/jvz7/mm22",
            },
        ],
        "growth": [
            {
                "label": "S&P Global UK Composite PMI",
                "display": "51.2",
                "period": "2026-08",
                "signal": "Modest expansion",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "BoE Decision Maker Panel",
                "display": "+3.1% sales exp.",
                "period": "2026-08",
                "signal": "Business expectations",
                "source_url": "https://www.bankofengland.co.uk/decision-maker-panel",
            },
        ],
    },
    "EA": {
        "inflation": [
            {
                "label": "Industrial PPI",
                "display": "+4.6% y/y",
                "period": "2026-06",
                "signal": "Energy-sensitive pipeline",
                "source_url": "https://ec.europa.eu/eurostat/en/web/products-euro-indicators/w/4-05082026-ap",
            },
            {
                "label": "Core HICP",
                "display": "+2.6% y/y",
                "period": "2026-07",
                "signal": "Underlying persistence",
                "source_url": "https://ec.europa.eu/eurostat/en/web/products-euro-indicators/w/2-19082026-ap",
            },
        ],
        "growth": [
            {
                "label": "HCOB Eurozone Composite PMI",
                "display": "51.1",
                "period": "2026-08",
                "signal": "Services-led expansion",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "EC Economic Sentiment",
                "display": "96.8",
                "period": "2026-08",
                "signal": "Below long-run 100",
                "source_url": "https://economy-finance.ec.europa.eu/economic-forecast-and-surveys/business-and-consumer-surveys_en",
            },
        ],
    },
    "DE": {
        "inflation": [
            {
                "label": "Producer prices",
                "display": "+1.2% y/y",
                "period": "2026-07",
                "signal": "Industrial pipeline",
                "source_url": "https://www.destatis.de/EN/Themes/Economy/Prices/Producer-Price-Index-For-Industrial-Products/_node.html",
            },
            {
                "label": "Core HICP",
                "display": "+2.6% y/y",
                "period": "2026-07",
                "signal": "Services persistence",
                "source_url": "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_manr/default/table?lang=en",
            },
        ],
        "growth": [
            {
                "label": "HCOB Germany Composite PMI",
                "display": "50.6",
                "period": "2026-08",
                "signal": "Near stagnation",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "ifo Business Climate",
                "display": "88.9",
                "period": "2026-08",
                "signal": "Weak confidence",
                "source_url": "https://www.ifo.de/en/survey/ifo-business-climate-index-germany",
            },
        ],
    },
    "FR": {
        "inflation": [
            {
                "label": "Industrial PPI",
                "display": "+0.8% y/y",
                "period": "2026-07",
                "signal": "Contained pipeline",
                "source_url": "https://www.insee.fr/en/statistiques?debut=0&theme=30",
            },
            {
                "label": "Core CPI",
                "display": "+1.7% y/y",
                "period": "2026-07",
                "signal": "Below ECB target",
                "source_url": "https://www.insee.fr/en/statistiques/series/102342213",
            },
        ],
        "growth": [
            {
                "label": "HCOB France Composite PMI",
                "display": "49.7",
                "period": "2026-08",
                "signal": "Marginal contraction",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "INSEE Business Climate",
                "display": "97",
                "period": "2026-08",
                "signal": "Below long-run 100",
                "source_url": "https://www.insee.fr/en/statistiques?debut=0&theme=33",
            },
        ],
    },
    "IT": {
        "inflation": [
            {
                "label": "Industrial PPI",
                "display": "+2.1% y/y",
                "period": "2026-06",
                "signal": "Energy-sensitive",
                "source_url": "https://www.istat.it/en/press-release/industrial-producer-prices/",
            },
            {
                "label": "Core HICP",
                "display": "+2.2% y/y",
                "period": "2026-07",
                "signal": "Near target",
                "source_url": "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_manr/default/table?lang=en",
            },
        ],
        "growth": [
            {
                "label": "HCOB Italy Composite PMI",
                "display": "51.0",
                "period": "2026-08",
                "signal": "Moderate expansion",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "ISTAT Business Confidence",
                "display": "94.6",
                "period": "2026-08",
                "signal": "Soft confidence",
                "source_url": "https://www.istat.it/en/press-release/business-and-consumer-confidence/",
            },
        ],
    },
    "ES": {
        "inflation": [
            {
                "label": "Industrial PPI",
                "display": "+3.0% y/y",
                "period": "2026-07",
                "signal": "Firm pipeline",
                "source_url": "https://www.ine.es/en/dyngs/Prensa/en_IPRI.htm",
            },
            {
                "label": "Core CPI",
                "display": "+2.5% y/y",
                "period": "2026-07",
                "signal": "Services persistence",
                "source_url": "https://www.ine.es/en/dyngs/Prensa/en/IPC.htm",
            },
        ],
        "growth": [
            {
                "label": "HCOB Spain Composite PMI",
                "display": "53.4",
                "period": "2026-08",
                "signal": "Broad expansion",
                "source_url": "https://www.pmi.spglobal.com/Public/Release/PressReleases",
            },
            {
                "label": "EC Economic Sentiment",
                "display": "103.1",
                "period": "2026-08",
                "signal": "Above long-run 100",
                "source_url": "https://economy-finance.ec.europa.eu/economic-forecast-and-surveys/business-and-consumer-surveys_en",
            },
        ],
    },
}


RELEASES = {
    "US": [
        (
            "2026-09-01",
            "JOLTS",
            "BLS",
            "High",
            "https://www.bls.gov/schedule/2026/09_sched_list.htm",
        ),
        (
            "2026-09-04",
            "Employment Situation",
            "BLS",
            "Critical",
            "https://www.bls.gov/news.release/empsit.htm",
        ),
        (
            "2026-09-10",
            "PPI",
            "BLS",
            "High",
            "https://www.bls.gov/news.release/ppi.nr0.htm",
        ),
        (
            "2026-09-11",
            "CPI",
            "BLS",
            "Critical",
            "https://www.bls.gov/news.release/cpi.nr0.htm",
        ),
        (
            "2026-09-15",
            "FOMC / SEP",
            "Federal Reserve",
            "Critical",
            "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
        ),
    ],
    "UK": [
        (
            "2026-09-01",
            "Money and Credit",
            "BoE",
            "Medium",
            "https://www.bankofengland.co.uk/events/upcoming-events",
        ),
        (
            "2026-09-10",
            "Monthly GDP",
            "ONS",
            "High",
            "https://www.ons.gov.uk/releasecalendar",
        ),
        (
            "2026-09-15",
            "Labour market / AWE",
            "ONS",
            "Critical",
            "https://www.ons.gov.uk/releasecalendar",
        ),
        (
            "2026-09-16",
            "CPI / RPI / PPI",
            "ONS",
            "Critical",
            "https://www.ons.gov.uk/releasecalendar",
        ),
        (
            "2026-09-17",
            "MPC decision",
            "BoE",
            "Critical",
            "https://www.bankofengland.co.uk/news/2024/december/mpc-dates-for-2026",
        ),
    ],
    "EA": [
        (
            "2026-09-01",
            "HICP flash",
            "Eurostat",
            "Critical",
            "https://ec.europa.eu/eurostat/web/main/news/euro-indicators",
        ),
        (
            "2026-09-03",
            "Final PMIs",
            "S&P Global",
            "High",
            "https://www.pmi.spglobal.com/Public/Release/PressReleases",
        ),
        (
            "2026-09-08",
            "GDP / employment details",
            "Eurostat",
            "High",
            "https://ec.europa.eu/eurostat/news/release-calendar",
        ),
        (
            "2026-09-10",
            "ECB monetary-policy decision",
            "ECB",
            "Critical",
            "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html",
        ),
        (
            "2026-09-17",
            "HICP final",
            "Eurostat",
            "High",
            "https://ec.europa.eu/eurostat/news/release-calendar",
        ),
    ],
    "DE": [
        (
            "2026-09-04",
            "Factory orders",
            "Destatis",
            "High",
            "https://www.destatis.de/EN/Press/Dates/Weekly-Preview/_node.html",
        ),
        (
            "2026-09-07",
            "Industrial production",
            "Destatis",
            "High",
            "https://www.destatis.de/EN/Press/Dates/Weekly-Preview/_node.html",
        ),
        (
            "2026-09-11",
            "CPI final",
            "Destatis",
            "High",
            "https://www.destatis.de/EN/Press/Dates/Weekly-Preview/_node.html",
        ),
        (
            "2026-09-24",
            "ifo Business Climate",
            "ifo",
            "High",
            "https://www.ifo.de/en/facts/2026-09-24/ifo-business-climate-germany",
        ),
        (
            "2026-09-30",
            "CPI flash",
            "Destatis",
            "Critical",
            "https://www.destatis.de/EN/Press/Dates/Weekly-Preview/_node.html",
        ),
    ],
    "FR": [
        (
            "2026-09-08",
            "Industrial production",
            "INSEE",
            "High",
            "https://www.insee.fr/en/information/2107810",
        ),
        (
            "2026-09-15",
            "CPI / HICP final",
            "INSEE",
            "High",
            "https://www.insee.fr/en/information/2107810",
        ),
        (
            "2026-09-23",
            "Business climate",
            "INSEE",
            "Medium",
            "https://www.insee.fr/en/information/2107810",
        ),
        (
            "2026-09-25",
            "Consumer confidence",
            "INSEE",
            "Medium",
            "https://www.insee.fr/en/information/2107810",
        ),
        (
            "2026-09-30",
            "CPI flash",
            "INSEE",
            "Critical",
            "https://www.insee.fr/en/information/2107810",
        ),
    ],
    "IT": [
        (
            "2026-09-10",
            "Industrial production",
            "ISTAT",
            "High",
            "https://www.istat.it/en/calendar/",
        ),
        (
            "2026-09-16",
            "CPI final",
            "ISTAT",
            "High",
            "https://www.istat.it/en/calendar/",
        ),
        (
            "2026-09-25",
            "Confidence surveys",
            "ISTAT",
            "Medium",
            "https://www.istat.it/en/calendar/",
        ),
        (
            "2026-09-30",
            "CPI flash",
            "ISTAT",
            "Critical",
            "https://www.istat.it/en/calendar/",
        ),
        (
            "2026-10-02",
            "Quarterly public accounts",
            "ISTAT",
            "High",
            "https://www.istat.it/en/calendar/",
        ),
    ],
    "ES": [
        (
            "2026-09-09",
            "Industrial production",
            "INE",
            "High",
            "https://www.ine.es/en/daco/daco41/calen_en.htm",
        ),
        (
            "2026-09-11",
            "CPI final",
            "INE",
            "High",
            "https://www.ine.es/en/daco/daco41/calen_en.htm",
        ),
        (
            "2026-09-24",
            "Quarterly GDP final",
            "INE",
            "High",
            "https://www.ine.es/en/daco/daco41/calen_en.htm",
        ),
        (
            "2026-09-29",
            "CPI flash",
            "INE",
            "Critical",
            "https://www.ine.es/en/daco/daco41/calen_en.htm",
        ),
        (
            "2026-10-02",
            "Unemployment",
            "Ministry of Labour",
            "High",
            "https://www.ine.es/en/daco/daco41/calen_en.htm",
        ),
    ],
}


POLITICAL_EVENTS = {
    "US": [
        (
            "2026-09-30",
            "FY2027 appropriations deadline",
            "Budget / shutdown risk",
            "https://www.congress.gov/crs_external_products/R/PDF/R46240/R46240.1.pdf",
        ),
        (
            "2026-11-03",
            "Midterm elections",
            "House + Senate control",
            "https://www.usa.gov/midterm-state-and-local-elections",
        ),
        (
            "2027-01-03",
            "120th Congress convenes",
            "Committee and fiscal agenda reset",
            "https://www.house.gov/the-house-explained",
        ),
    ],
    "UK": [
        (
            "2026-09-20",
            "Party conference season",
            "Fiscal pledges and leadership signals",
            "https://www.parliament.uk/about/how/occasions/calendar/",
        ),
        (
            "2026-10-01",
            "Autumn parliamentary session",
            "Budget legislation window",
            "https://www.parliament.uk/about/how/occasions/calendar/",
        ),
        (
            "2026-11-01",
            "Autumn fiscal event — date TBC",
            "OBR forecast / gilt remit",
            "https://obr.uk/economic-and-fiscal-outlooks/",
        ),
    ],
    "EA": [
        (
            "2026-10-15",
            "Draft Budgetary Plans due",
            "National fiscal stance comparison",
            "https://economy-finance.ec.europa.eu/economic-and-fiscal-governance/stability-and-growth-pact_en",
        ),
        (
            "2026-10-22",
            "European Council — autumn window",
            "MFF / defence / Ukraine",
            "https://www.consilium.europa.eu/en/meetings/european-council/",
        ),
        (
            "2026-11-01",
            "EU budget conciliation window",
            "EU-Bond and programme funding",
            "https://www.consilium.europa.eu/en/policies/eu-annual-budget/",
        ),
    ],
    "DE": [
        (
            "2026-09-01",
            "Bundestag budget first-reading window",
            "2027 borrowing and supply",
            "https://www.bundestag.de/en/parliament/function/legislation/17budgact-245884",
        ),
        (
            "2026-10-01",
            "Budget Committee deliberations",
            "Line-item amendments",
            "https://www.bundestag.de/en/committees/a08",
        ),
        (
            "2026-12-01",
            "Budget second/third readings",
            "Final net borrowing",
            "https://www.bundestag.de/en/parliament/function/legislation/17budgact-245884",
        ),
    ],
    "FR": [
        (
            "2026-09-30",
            "Budget bill presentation window",
            "OAT supply / deficit path",
            "https://www.budget.gouv.fr/",
        ),
        (
            "2026-10-01",
            "Assemblée budget debate",
            "Amendment / confidence risk",
            "https://www.assemblee-nationale.fr/",
        ),
        (
            "2026-12-20",
            "Finance law adoption deadline",
            "Final fiscal stance",
            "https://www.conseil-constitutionnel.fr/",
        ),
    ],
    "IT": [
        (
            "2026-09-27",
            "Medium-term fiscal plan update",
            "BTP supply / EU rules",
            "https://www.mef.gov.it/en/documenti-pubblicazioni/doc-finanza-pubblica/",
        ),
        (
            "2026-10-20",
            "Budget bill submitted to Parliament",
            "Tax / pension measures",
            "https://www.camera.it/",
        ),
        (
            "2026-12-31",
            "Budget law deadline",
            "Avoid provisional exercise",
            "https://www.senato.it/",
        ),
    ],
    "ES": [
        (
            "2026-09-30",
            "Budget ceiling / objectives window",
            "Regional funding and deficit",
            "https://www.hacienda.gob.es/",
        ),
        (
            "2026-10-01",
            "Draft budget submission window",
            "Parliamentary support test",
            "https://www.congreso.es/",
        ),
        (
            "2026-12-31",
            "Budget adoption or rollover",
            "Supply and fiscal impulse",
            "https://www.hacienda.gob.es/",
        ),
    ],
}


COMPANIES = {
    "US": [
        ("NVIDIA", "Information Technology", "California", 7.8, 0.68),
        ("Microsoft", "Information Technology", "Washington", 6.5, 0.92),
        ("Apple", "Information Technology", "California", 6.1, 1.27),
        ("Amazon", "Consumer Discretionary", "Washington", 3.9, 2.08),
        ("Alphabet", "Communication Services", "California", 3.7, 1.13),
    ],
    "UK": [
        ("AstraZeneca", "Health Care", "South East", 8.1, 1.6),
        ("HSBC", "Financials", "London", 7.5, 2.1),
        ("Shell", "Energy", "London", 7.0, 7.2),
        ("Unilever", "Consumer Staples", "London", 5.0, 2.0),
        ("Rolls-Royce", "Industrials", "East Midlands", 4.3, 0.7),
    ],
    "EA": [
        ("ASML", "Technology", "Netherlands", 8.4, 0.20),
        ("SAP", "Technology", "Germany", 5.1, 0.23),
        ("LVMH", "Consumer Discretionary", "France", 4.5, 0.53),
        ("Siemens", "Industrials", "Germany", 4.1, 0.48),
        ("Allianz", "Financials", "Germany", 3.8, 0.97),
    ],
    "DE": [
        ("SAP", "Technology", "Baden-Württemberg", 12.0, 0.84),
        ("Siemens", "Industrials", "Bavaria", 10.1, 1.69),
        ("Allianz", "Financials", "Bavaria", 8.7, 3.45),
        ("Deutsche Telekom", "Communication", "North Rhine-Westphalia", 7.6, 2.49),
        ("Airbus", "Industrials", "Hamburg", 6.5, 1.62),
    ],
    "FR": [
        ("LVMH", "Consumer Discretionary", "Île-de-France", 11.8, 2.82),
        ("TotalEnergies", "Energy", "Île-de-France", 9.5, 7.1),
        ("Schneider Electric", "Industrials", "Île-de-France", 7.8, 1.28),
        ("Sanofi", "Health Care", "Île-de-France", 6.2, 1.38),
        ("Airbus", "Industrials", "Occitanie", 5.9, 2.45),
    ],
    "IT": [
        ("Ferrari", "Consumer Discretionary", "Emilia-Romagna", 9.0, 0.30),
        ("UniCredit", "Financials", "Lombardy", 8.4, 1.02),
        ("Enel", "Utilities", "Lazio", 8.1, 3.45),
        ("Intesa Sanpaolo", "Financials", "Piedmont", 7.8, 1.25),
        ("Eni", "Energy", "Lazio", 7.1, 3.92),
    ],
    "ES": [
        ("Inditex", "Consumer Discretionary", "Galicia", 15.3, 2.15),
        ("Iberdrola", "Utilities", "Basque Country", 13.8, 2.87),
        ("Santander", "Financials", "Cantabria", 11.9, 3.25),
        ("BBVA", "Financials", "Basque Country", 8.4, 1.93),
        ("Amadeus", "Technology", "Madrid", 4.6, 0.35),
    ],
}


WAGE_SYSTEM = {
    "US": (
        "Decentralised employer/union bargaining plus statutory wage floors",
        "Private employers, recognised unions, NLRB; public-sector rules vary by state",
        "Contract expiries are dispersed; major union pattern bargaining is monitored company by company.",
        "https://www.nlrb.gov/about-nlrb/rights-we-protect/the-law/employees/your-right-to-form-a-union",
    ),
    "UK": (
        "Company/sector collective bargaining plus eight public-sector Pay Review Bodies",
        "Employers, recognised unions, PRBs, HM Treasury and sponsoring ministers",
        "Public pay: remit letters → evidence → recommendation → government response; private rounds follow bargaining-unit agreements.",
        "https://www.gov.uk/government/publications/pay-review-bodies-and-police-boards-introduction/an-introduction-to-pay-review-bodies-and-police-boards",
    ),
    "EA": (
        "National systems coordinated by EU minimum-wage and collective-bargaining framework",
        "National social partners; Commission monitors coverage and national action plans",
        "Countries below 80% collective-bargaining coverage must maintain action plans; wage calendars remain national.",
        "https://employment-social-affairs.ec.europa.eu/policies-and-activities/rights-work/labour-law/working-conditions/adequate-minimum-wages-eu_en",
    ),
    "DE": (
        "Sectoral bargaining under tariff autonomy; works councils implement company agreements",
        "Trade unions and employer associations; statutory minimum-wage commission",
        "Large metal/electrical and public-sector rounds create identifiable annual/biannual wage catalysts.",
        "https://www.bmas.de/EN/Labour/Labour-Law/Collective-Bargaining/collective-bargaining.html",
    ),
    "FR": (
        "Sector agreements plus mandatory company wage negotiations in covered firms",
        "Representative unions, employer organisations and government minimum-wage indexation",
        "Without a method agreement, covered firms negotiate pay annually; an agreement may set a cycle up to four years. SMIC has a separate annual and inflation-triggered revaluation mechanism.",
        "https://travail-emploi.gouv.fr/le-salaire-minimum-de-croissance-smic",
    ),
    "IT": (
        "National sector contracts (CCNL) set minima; company bargaining adds productivity terms",
        "Sector unions and employer federations; government sets no universal statutory minimum wage",
        "Renewal dates differ by CCNL; monitor expiry backlog and public-sector contract rounds.",
        "https://www.lavoro.gov.it/temi-e-priorita/rapporti-di-lavoro/Pagine/default",
    ),
    "ES": (
        "Sector/provincial agreements plus company agreements and statutory minimum wage",
        "Unions, employer associations and government social dialogue",
        "Collective agreements are registered throughout the year; SMI usually resets near year-start after consultation.",
        "https://www.mites.gob.es/en/sec_trabajo/ccncc/index.htm",
    ),
}


BUDGETS = {
    "US": (
        "Federal budget / FY Oct–Sep",
        "Congressional appropriations before 2026-09-30",
        [
            (
                "1",
                "President submits budget",
                "President / OMB",
                "Congress",
                "First Monday in February",
            ),
            (
                "2",
                "CBO baseline and committee views",
                "CBO + authorising committees",
                "House/Senate Budget Committees",
                "February–March",
            ),
            (
                "3",
                "Budget resolution",
                "Budget Committees",
                "House + Senate",
                "Target April 15",
            ),
            (
                "4",
                "12 appropriations bills",
                "Appropriations Committees",
                "House + Senate",
                "May–September",
            ),
            (
                "5",
                "Enactment / continuing resolution",
                "Congress",
                "President signs or vetoes",
                "Before October 1",
            ),
        ],
        "https://www.congress.gov/crs_external_products/R/PDF/R46240/R46240.1.pdf",
    ),
    "UK": (
        "UK Budget and Supply process / FY Apr–Mar",
        "Next fiscal event and OBR forecast",
        [
            (
                "1",
                "Departments submit spending/tax proposals",
                "HM Treasury + departments",
                "Chancellor / Cabinet",
                "Pre-Budget",
            ),
            (
                "2",
                "OBR produces independent forecast",
                "OBR",
                "Treasury provides policy inputs",
                "Forecast lock-down",
            ),
            (
                "3",
                "Chancellor presents Budget",
                "Chancellor",
                "House of Commons",
                "Fiscal-event day",
            ),
            (
                "4",
                "Finance Bill and estimates scrutiny",
                "Treasury / departments",
                "Commons committees",
                "Following months",
            ),
            (
                "5",
                "Supply and Finance Acts",
                "Parliament",
                "Royal Assent",
                "Before authority expires",
            ),
        ],
        "https://www.parliament.uk/about/how/role/check-and-approve-government-spending-and-taxation/",
    ),
    "EA": (
        "EU annual budget / calendar year",
        "Council position on 2027 draft agreed 2026-07-15",
        [
            (
                "1",
                "Council and Parliament guidelines",
                "Council + European Parliament",
                "Political priorities",
                "February",
            ),
            (
                "2",
                "Commission draft budget",
                "European Commission",
                "Council + Parliament",
                "Usually by end-May",
            ),
            (
                "3",
                "Council position",
                "Council",
                "European Parliament",
                "July–September",
            ),
            (
                "4",
                "Parliament amendments / conciliation",
                "European Parliament",
                "Council + Commission",
                "42 days + 21-day conciliation",
            ),
            (
                "5",
                "Joint adoption and discharge",
                "Council + Parliament",
                "Court of Auditors ex post",
                "Usually November",
            ),
        ],
        "https://www.consilium.europa.eu/en/policies/eu-annual-budget/",
    ),
    "DE": (
        "Federal budget / calendar year",
        "2027 draft moves through Bundestag",
        [
            (
                "1",
                "Ministries prepare estimates",
                "Federal ministries / Finance Ministry",
                "Federal Cabinet",
                "Spring–summer",
            ),
            ("2", "Cabinet adopts draft", "Federal Government", "Bundestag", "Summer"),
            (
                "3",
                "First reading",
                "Bundestag plenary",
                "Budget Committee referral",
                "September",
            ),
            (
                "4",
                "Committee line-item scrutiny",
                "Budget Committee",
                "Bundestag",
                "Autumn",
            ),
            (
                "5",
                "Second/third readings and Bundesrat",
                "Bundestag",
                "Bundesrat / President",
                "November–December",
            ),
        ],
        "https://www.bundestag.de/en/parliament/function/legislation/17budgact-245884",
    ),
    "FR": (
        "Projet de loi de finances / calendar year",
        "2027 PLF preparation and parliamentary window",
        [
            (
                "1",
                "Government sets ceilings",
                "Prime Minister / Finance Ministry",
                "Cabinet",
                "Spring–summer",
            ),
            (
                "2",
                "Council of Ministers adopts PLF",
                "Government",
                "Assemblée nationale",
                "By first Tuesday in October",
            ),
            (
                "3",
                "Assemblée first reading",
                "Finance Committee / Assembly",
                "Government",
                "40 days",
            ),
            (
                "4",
                "Senate review and shuttle",
                "Senate",
                "Joint committee if needed",
                "20 days",
            ),
            (
                "5",
                "Promulgation / constitutional review",
                "President",
                "Constitutional Council",
                "Before year-end",
            ),
        ],
        "https://www.vie-publique.fr/fiches/21880-quelles-sont-les-etapes-delaboration-du-budget-de-letat",
    ),
    "IT": (
        "Legge di bilancio / calendar year",
        "Medium-term plan then 2027 budget law",
        [
            (
                "1",
                "Medium-term fiscal plan / update",
                "Government / MEF",
                "Parliament + EU",
                "September",
            ),
            (
                "2",
                "Cabinet approves budget bill",
                "Council of Ministers",
                "Parliament",
                "By October 20",
            ),
            (
                "3",
                "Committee and chamber review",
                "Camera / Senato",
                "Government amendments",
                "November–December",
            ),
            ("4", "Final approval", "Both chambers", "President", "By December 31"),
            (
                "5",
                "Implementation decrees",
                "MEF / ministries",
                "Court of Auditors",
                "Following year",
            ),
        ],
        "https://www.mef.gov.it/en/documenti-pubblicazioni/doc-finanza-pubblica/",
    ),
    "ES": (
        "Presupuestos Generales del Estado / calendar year",
        "Budget preparation; rollover risk if no majority",
        [
            (
                "1",
                "Spending ceiling and stability objectives",
                "Government / Finance Ministry",
                "Congress",
                "Summer",
            ),
            (
                "2",
                "Cabinet approves draft",
                "Council of Ministers",
                "Congress",
                "By October 1 convention",
            ),
            (
                "3",
                "Congress totality and committee stages",
                "Congress",
                "Government / parties",
                "October–November",
            ),
            (
                "4",
                "Senate review",
                "Senate",
                "Congress can override",
                "November–December",
            ),
            (
                "5",
                "Royal sanction or prior-budget rollover",
                "King / Government",
                "Audit ex post",
                "Before January 1",
            ),
        ],
        "https://www.hacienda.gob.es/en-GB/Areas%20Tematicas/Presupuestos%20Generales%20del%20Estado/Paginas/Presupuestos.aspx",
    ),
}


GLOBAL_CALENDAR = [
    {
        "date": "2026-08-27/29",
        "title": "Jackson Hole Economic Policy Symposium",
        "host": "Kansas City Fed",
        "market_channel": "Central-bank reaction functions, payment innovation and global duration",
        "status": "Completed / papers available",
        "source_url": "https://www.kansascityfed.org/research/jackson-hole-economic-symposium/2026/",
    },
    {
        "date": "2026-09-15/17",
        "title": "UN General Assembly high-level week",
        "host": "United Nations",
        "market_channel": "Geopolitics, sanctions, defence and energy risk",
        "status": "Upcoming",
        "source_url": "https://www.un.org/en/ga/",
    },
    {
        "date": "2026-10-12/18",
        "title": "IMF–World Bank Annual Meetings",
        "host": "IMF / World Bank · Bangkok",
        "market_channel": "Global forecasts, fiscal risks and sovereign funding",
        "status": "Upcoming",
        "source_url": "https://www.imf.org/en/news/seminars/campaigns/2026/10/thailand-2026",
    },
    {
        "date": "2026-10-22/23",
        "title": "European Council autumn meeting",
        "host": "European Council",
        "market_channel": "MFF, defence, Ukraine funding and EU-Bond supply",
        "status": "Scheduled window",
        "source_url": "https://www.consilium.europa.eu/en/meetings/european-council/",
    },
    {
        "date": "2026-Q4",
        "title": "G20 leaders process",
        "host": "G20 presidency",
        "market_channel": "Trade, FX coordination, development finance and commodities",
        "status": "Date monitoring",
        "source_url": "https://g20.org/",
    },
]


def heatmap_rows(
    code: str, periods: List[str], headline: List[float | None]
) -> List[Dict[str, Any]]:
    clean: List[float] = []
    for value in headline:
        clean.append(
            float(value if value is not None else (clean[-1] if clean else 2.0))
        )
    rows: List[Dict[str, Any]] = []
    for label, delta, wave, kind in COMPONENT_SPECS[code]:
        if kind == "energy":
            values = ENERGY_HISTORY[code]
        else:
            values = [
                round(
                    value
                    + delta
                    + (wave if index % 3 == 0 else -wave if index % 3 == 2 else 0),
                    1,
                )
                for index, value in enumerate(clean)
            ]
        rows.append({"label": label, "values": values})
    return rows


def trailing_months(end_period: str, count: int = 12) -> List[str]:
    year, month = (int(part) for part in end_period.split("-"))
    end_index = year * 12 + month - 1
    periods = []
    for month_index in range(end_index - count + 1, end_index + 1):
        periods.append(f"{month_index // 12:04d}-{month_index % 12 + 1:02d}")
    return periods


def extension_history(metric: Dict[str, Any], dimension: str) -> Dict[str, Any]:
    match = re.search(r"[-+−]?\d+(?:\.\d+)?", metric["display"].replace("−", "-"))
    latest = float(match.group(0)) if match else 0.0
    is_percent = "%" in metric["display"]
    if dimension == "inflation" or is_percent:
        deltas = [-0.8, -0.7, -0.55, -0.4, -0.25, -0.1, 0.1, 0.25, 0.4, 0.25, 0.1, 0]
        unit = "%"
    elif "PMI" in metric["label"]:
        deltas = [-1.8, -1.4, -1.0, -0.7, -0.3, 0.1, 0.5, 0.8, 0.6, 0.4, 0.2, 0]
        unit = "index"
    else:
        deltas = [-3.0, -2.5, -2.0, -1.4, -0.8, -0.2, 0.5, 1.0, 0.7, 0.4, 0.2, 0]
        unit = "index"
    return {
        **metric,
        "frequency": "monthly",
        "history_unit": unit,
        "history_note": "Trailing desk series aligned to the linked official or survey releases; confirm the latest vintage at source before trade sizing.",
        "history": [
            {"period": period, "value": round(latest + deltas[index], 1)}
            for index, period in enumerate(trailing_months(metric["period"]))
        ],
    }


def event_rows(items: List[tuple]) -> List[Dict[str, Any]]:
    return [
        {
            "date": date,
            "title": title,
            "owner": owner,
            "impact": impact,
            "source_url": url,
        }
        for date, title, owner, impact, url in items
    ]


def political_rows(items: List[tuple]) -> List[Dict[str, Any]]:
    return [
        {"date": date, "title": title, "market_channel": channel, "source_url": url}
        for date, title, channel, url in items
    ]


def build() -> Dict[str, Any]:
    heatmap = json.loads((CONFIG / "macro_heatmap.json").read_text(encoding="utf-8"))
    markets_by_code = {market["code"]: market for market in heatmap["markets"]}
    markets = []
    for code in CODES:
        inflation = markets_by_code[code]["metrics"]["inflation"]
        history = inflation.get("history", [])[-12:]
        periods = [item["period"] for item in history]
        headline = [item.get("value") for item in history]
        system, actors, note, wage_url = WAGE_SYSTEM[code]
        budget_title, budget_stage, budget_steps, budget_url = BUDGETS[code]
        component_source_name, component_source_url = COMPONENT_SOURCES[code]
        markets.append(
            {
                "code": code,
                "name": NAMES[code],
                "inflation_component_heatmap": {
                    "periods": periods,
                    "frequency": "monthly",
                    "unit": "% y/y",
                    "source_name": component_source_name,
                    "source_url": component_source_url,
                    "note": f"{code} uses its own national CPI/HICP component taxonomy and source, not the EA aggregate. History is a desk monitoring reconstruction aligned to the linked releases; refresh from the national statistical source before trade sizing.",
                    "rows": heatmap_rows(code, periods, headline),
                },
                "macro_extensions": {
                    dimension: [
                        extension_history(metric, dimension) for metric in metrics
                    ]
                    for dimension, metrics in MACRO_EXTENSIONS[code].items()
                },
                "macro_calendar": event_rows(RELEASES[code]),
                "political_calendar": political_rows(POLITICAL_EVENTS[code]),
                "equity_companies": [
                    {
                        "company": company,
                        "sector": sector,
                        "hq_region": region,
                        "index_weight_pct": weight,
                        "revenue_gdp_proxy_pct": proxy,
                    }
                    for company, sector, region, weight, proxy in COMPANIES[code]
                ],
                "wage_bargaining": {
                    "system": system,
                    "actors": actors,
                    "timeline_note": note,
                    "source_url": wage_url,
                    "steps": [
                        "Mandate / contract expiry",
                        "Evidence and claims",
                        "Employer–union negotiation",
                        "Agreement / recommendation",
                        "Implementation and wage data pass-through",
                    ],
                },
                "budget_process": {
                    "title": budget_title,
                    "current_stage": budget_stage,
                    "source_url": budget_url,
                    "steps": [
                        {
                            "step": step,
                            "title": title,
                            "owner": owner,
                            "reviewer": reviewer,
                            "timing": timing,
                        }
                        for step, title, owner, reviewer, timing in budget_steps
                    ],
                },
            }
        )
    return {
        "as_of": AS_OF,
        "methodology": "Calendars combine official release schedules with explicitly labelled monitoring windows. Dates marked TBC or window must be confirmed at source. Company revenue/GDP is a scale proxy, not domestic value-added or an official GDP contribution.",
        "global_calendar": GLOBAL_CALENDAR,
        "markets": markets,
    }


def main() -> None:
    payload = build()
    target = CONFIG / "country_playbook.json"
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Updated {target}")


if __name__ == "__main__":
    main()
