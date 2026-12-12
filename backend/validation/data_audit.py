from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from threading import RLock
from time import monotonic
from typing import Any, Dict, Iterable, List
from urllib.parse import urlparse

from backend.market import umich_monthly
from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    ROOT,
    SHARED_DB,
    connect,
    get_macro_data,
    utc_now,
)
from backend.validation import bloomberg_macro
from backend.validation.pending_observations import pending_reviews
from backend.validation.report_audit import audit_report_sources
from backend.validation.vintage_evidence import (
    REVIEW_DATE,
    historical_checks,
    resolve_imports,
)

OFFICIAL_DOMAINS = {
    "api.beta.ons.gov.uk",
    "api.bls.gov",
    "apps.bea.gov",
    "api.census.gov",
    "api.fiscaldata.treasury.gov",
    "data-api.ecb.europa.eu",
    "ec.europa.eu",
    "www.bankofengland.co.uk",
    "www.newyorkfed.org",
    "data.sca.isr.umich.edu",
    "www.sca.isr.umich.edu",
    "www.ifo.de",
    "www.bea.gov",
    "www.bls.gov",
    "www.census.gov",
    "www2.census.gov",
    "www.cbi.org.uk",
    "www.destatis.de",
    "www.ecb.europa.eu",
    "www.federalreserve.gov",
    "www.ine.es",
    "www.insee.fr",
    "www.istat.it",
    "www.ons.gov.uk",
}

# Exact observations checked against the dated ONS release, including measure,
# reference period, and release vintage.  A generic ONS URL proves nothing.
ONS_AUGUST_2026 = "https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/august2026"
OFFICIAL_OBSERVATION_CHECKS = {
    ("UK", "CPIH_UK", "2026-08", "2026-09-16"): (3.3, "% y/y", ONS_AUGUST_2026),
    ("UK", "CPI_UK", "2026-08", "2026-09-16"): (3.1, "% y/y", ONS_AUGUST_2026),
    ("UK", "CPI_UK_CORE", "2026-08", "2026-09-16"): (2.6, "% y/y", ONS_AUGUST_2026),
    ("UK", "CPI_UK_SERVICES", "2026-08", "2026-09-16"): (3.4, "% y/y", ONS_AUGUST_2026),
}
_ons_evidence = json.loads((ROOT / "data" / "official_sources" / "ons_cpi_august_2026.json").read_text(encoding="utf-8"))
if (_ons_evidence["source_url"] != ONS_AUGUST_2026 or _ons_evidence["published_date"] != "2026-09-16"
        or len(_ons_evidence["observations"]) != 26 or not _ons_evidence["html_sha256"]):
    raise RuntimeError("ONS evidence snapshot is incomplete")
for _official_row in _ons_evidence["observations"]:
    # August 2025 is only stored under an earlier, unverified source vintage.
    if _official_row["period"] >= "2025-09":
        OFFICIAL_OBSERVATION_CHECKS[(
            _official_row["country"], _official_row["series_id"],
            _official_row["period"], "2026-09-16",
        )] = (_official_row["value"], _official_row["unit"], ONS_AUGUST_2026)
_eurostat_evidence = json.loads((ROOT / "data" / "official_sources" / "eurostat_core_20260925.json").read_text(encoding="utf-8"))
if (_eurostat_evidence["source_name"] != "Eurostat"
        or len(set((row["country"], row["series_id"]) for row in _eurostat_evidence["observations"])) != 20):
    raise RuntimeError("Eurostat evidence snapshot is incomplete")
for _official_row in _eurostat_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "ec.europa.eu"
            or not _official_row["response_sha256"] or not _official_row["source_updated"]):
        raise RuntimeError("Eurostat source evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_bls_evidence = json.loads((ROOT / "data" / "official_sources" / "bls_employment_20260925.json").read_text(encoding="utf-8"))
if (_bls_evidence["source_name"] != "U.S. Bureau of Labor Statistics"
        or len(set(row["series_id"] for row in _bls_evidence["observations"])) != 3):
    raise RuntimeError("BLS evidence snapshot is incomplete")
for _official_row in _bls_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "api.bls.gov"
            or not _official_row["response_sha256"] or not _official_row["bls_series_id"]):
        raise RuntimeError("BLS source evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_ons_core_evidence = json.loads((ROOT / "data" / "official_sources" / "ons_core_20260925.json").read_text(encoding="utf-8"))
if (_ons_core_evidence["source_name"] != "Office for National Statistics"
        or len(_ons_core_evidence["observations"]) != 5):
    raise RuntimeError("ONS core evidence snapshot is incomplete")
for _official_row in _ons_core_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "www.ons.gov.uk"
            or not _official_row["html_sha256"] or not _official_row["source_excerpt"]):
        raise RuntimeError("ONS core source evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_us_core_evidence = json.loads((ROOT / "data" / "official_sources" / "us_core_20260925.json").read_text(encoding="utf-8"))
if len(_us_core_evidence["observations"]) != 3:
    raise RuntimeError("U.S. core source evidence is incomplete")
for _official_row in _us_core_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc not in
            {"www.bea.gov", "www.census.gov", "www.federalreserve.gov"}
            or not _official_row["html_sha256"] or not _official_row["source_excerpt"]):
        raise RuntimeError("U.S. core source evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_ecfin_evidence = json.loads((ROOT / "data" / "official_sources" / "ecfin_esi_latest.json").read_text(encoding="utf-8"))
if (_ecfin_evidence["source_name"] != "European Commission DG ECFIN"
        or len(_ecfin_evidence["observations"]) != 60):
    raise RuntimeError("ECFIN ESI evidence snapshot is incomplete")
for _official_row in _ecfin_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "ec.europa.eu"
            or not _official_row["response_sha256"]
            or _official_row["workbook_sheet"] != "MONTHLY"):
        raise RuntimeError("ECFIN ESI workbook evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_cbi_evidence = json.loads((ROOT / "data" / "official_sources" / "cbi_reviewed_20260925.json").read_text(encoding="utf-8"))
if (_cbi_evidence["source_name"] != "Confederation of British Industry"
        or len(_cbi_evidence["observations"]) != 7):
    raise RuntimeError("CBI reviewed evidence snapshot is incomplete")
for _official_row in _cbi_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "www.cbi.org.uk"
            or not _official_row["reviewed_excerpt"] or not _official_row["review_method"]):
        raise RuntimeError("CBI reviewed release evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
_hicp_evidence = json.loads((ROOT / "data" / "official_sources" / "eurostat_hicp_20260925.json").read_text(encoding="utf-8"))
if (_hicp_evidence["source_name"] != "Eurostat" or len(_hicp_evidence["observations"]) < 39):
    raise RuntimeError("Eurostat HICP ECOICOP v2 evidence is incomplete")
for _official_row in _hicp_evidence["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "ec.europa.eu"
            or _official_row["dataset"] != "prc_hicp_minr"
            or not _official_row["response_sha256"] or not _official_row["definition"]):
        raise RuntimeError("Eurostat HICP row evidence is incomplete")
    OFFICIAL_OBSERVATION_CHECKS[(
        _official_row["country"], _official_row["series_id"],
        _official_row["period"], _official_row["release_vintage"],
    )] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])


_rpi_evidence = json.loads((ROOT / "data/official_sources/ons_rpi_latest.json").read_text())
if _rpi_evidence["source_name"] != "Office for National Statistics" or len(_rpi_evidence["observations"]) < 13:
    raise RuntimeError("ONS RPI evidence is incomplete")
for _official_row in _rpi_evidence["observations"]:
    if (_official_row["series_id"] != "RPI_UK" or _official_row["country"] != "UK"
            or urlparse(_official_row["source_url"]).netloc != "www.ons.gov.uk"
            or not _official_row["response_sha256"]):
        raise RuntimeError("Unexpected ONS RPI evidence")
    OFFICIAL_OBSERVATION_CHECKS[("UK", "RPI_UK", _official_row["period"], _official_row["release_vintage"])] = (
        _official_row["value"], _official_row["unit"], _official_row["source_url"])

_bls_inflation = json.loads((ROOT / "data/official_sources/bls_inflation_latest.json").read_text())
for _official_row in _bls_inflation["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "api.bls.gov"
            or not _official_row["current_index"] or not _official_row["prior_year_index"]
            or not _official_row["response_sha256"]):
        raise RuntimeError("Incomplete BLS inflation evidence")
    OFFICIAL_OBSERVATION_CHECKS[("US", _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])] = (
        _official_row["value"], _official_row["unit"], _official_row["source_url"])

_ons_ppi = json.loads((ROOT / "data/official_sources/ons_ppi_reviewed_20260927.json").read_text())
if _ons_ppi["source_name"] != "Office for National Statistics" or len(_ons_ppi["observations"]) != 13:
    raise RuntimeError("Incomplete ONS PPI evidence")
for _official_row in _ons_ppi["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "www.ons.gov.uk"
            or _official_row["series_id"] != "PPI_UK_OUTPUT"
            or not _official_row["response_sha256"]):
        raise RuntimeError("Invalid ONS PPI evidence")
    OFFICIAL_OBSERVATION_CHECKS[("UK", "PPI_UK_OUTPUT", _official_row["period"], _official_row["release_vintage"])] = (
        _official_row["value"], _official_row["unit"], _official_row["source_url"])

OBSERVATION_DETAILS = {}
OBSERVATION_FLAGS = {}
OBSERVATION_VERSION_LABELS = {}
OBSERVATION_VERIFIED_DATES = {}
for _official_row in _bls_inflation["observations"] + _ons_ppi["observations"]:
    _notes = []
    if _official_row.get("provisional") or any(note.get("code") == "P" for note in _official_row.get("footnotes", [])):
        _notes.append("初值，可能修訂")
    if _official_row.get("calculation"):
        _notes.append("依官方未季調指數計算年增率；四捨五入至一位小數")
    OBSERVATION_DETAILS[(_official_row["country"], _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])] = "；".join(_notes)

_ons_inflation = json.loads((ROOT / "data/official_sources/ons_inflation_latest.json").read_text())
if _ons_inflation["source_name"] != "Office for National Statistics" or len(_ons_inflation["observations"]) < 52:
    raise RuntimeError("Incomplete ONS inflation evidence")
for _official_row in _ons_inflation["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "www.ons.gov.uk"
            or not _official_row["definition"] or not _official_row["response_sha256"]):
        raise RuntimeError("Invalid ONS inflation evidence")
    OFFICIAL_OBSERVATION_CHECKS[("UK", _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])] = (
        _official_row["value"], _official_row["unit"], _official_row["source_url"])

_dmp = json.loads((ROOT / "data/official_sources/boe_dmp_reviewed_20260927.json").read_text())
if _dmp["source_name"] != "Bank of England" or len(_dmp["observations"]) != 39:
    raise RuntimeError("Incomplete BoE DMP evidence")
for _official_row in _dmp["observations"]:
    if (urlparse(_official_row["source_url"]).netloc != "www.bankofengland.co.uk"
            or not _official_row["workbook_cell"] or not _official_row["response_sha256"]):
        raise RuntimeError("Invalid DMP Excel evidence")
    OFFICIAL_OBSERVATION_CHECKS[("UK", _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])] = (
        _official_row["value"], _official_row["unit"], _official_row["source_url"])
    OBSERVATION_DETAILS[("UK", _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])] = (
        "企業調查預期，三個月平均；" + _official_row["workbook_sheet"] + "!" + _official_row["workbook_cell"])

RAW_SOURCE_HASH_PATHS = {hashlib.sha256(path.read_bytes()).hexdigest(): str(path.relative_to(ROOT))
                         for path in (ROOT / "data/official_sources").iterdir() if path.is_file()}
OBSERVATION_PROOF_PATHS = {}
for _numeric_evidence in (_ons_evidence, _eurostat_evidence, _bls_evidence, _ons_core_evidence,
                          _us_core_evidence, _ecfin_evidence, _hicp_evidence, _rpi_evidence,
                          _bls_inflation, _ons_ppi, _ons_inflation, _dmp):
    for _official_row in _numeric_evidence['observations']:
        if 'release_vintage' not in _official_row:continue
        _key=(_official_row['country'],_official_row['series_id'],_official_row['period'],_official_row['release_vintage'])
        _digest=_official_row.get('response_sha256',_official_row.get('html_sha256',''))
        if _digest in RAW_SOURCE_HASH_PATHS:
            OBSERVATION_PROOF_PATHS[_key]=RAW_SOURCE_HASH_PATHS[_digest]
            OBSERVATION_VERIFIED_DATES[_key]=_official_row.get('verified_at',_official_row.get('captured_at',_numeric_evidence.get('captured_at','2026-09-27')))[:10]
            if _official_row.get('source_updated'):OBSERVATION_VERSION_LABELS[_key]='官方序列更新日'
            OBSERVATION_DETAILS.setdefault(_key,_official_row.get('definition',_official_row.get('source_excerpt',_numeric_evidence.get('method',''))))
for _reviewed_file in sorted((ROOT / "data/official_sources").glob("reviewed_numeric_*.json")):
    _reviewed_evidence = json.loads(_reviewed_file.read_text())
    if _reviewed_file.name.startswith("reviewed_numeric_heatmap_"):
        from backend.official_data.heatmap_backfill import validate_reviewed_evidence

        validate_reviewed_evidence(_reviewed_evidence)
    for _official_row in _reviewed_evidence["observations"]:
        if (urlparse(_official_row["source_url"]).netloc not in OFFICIAL_DOMAINS
                or not _official_row["definition"] or _official_row["response_sha256"] not in RAW_SOURCE_HASH_PATHS):
            raise RuntimeError("Incomplete reviewed numeric primary-source evidence")
        _key = (_official_row["country"], _official_row["series_id"], _official_row["period"], _official_row["release_vintage"])
        OFFICIAL_OBSERVATION_CHECKS[_key] = (_official_row["value"], _official_row["unit"], _official_row["source_url"])
        OBSERVATION_PROOF_PATHS[_key] = RAW_SOURCE_HASH_PATHS[_official_row["response_sha256"]]
        OBSERVATION_VERIFIED_DATES[_key] = _official_row.get("verified_at", "2026-09-27")
        OBSERVATION_VERSION_LABELS[_key] = _official_row.get("version_label", "發布版本")
        OBSERVATION_DETAILS[_key] = _official_row["definition"] + ("；" + _official_row["source_attribution"] if _official_row.get("source_attribution") else "")
        OBSERVATION_FLAGS[_key] = _official_row.get("flags", "")

def _reload_dynamic_official_checks_unlocked() -> None:
    """Adopt freshly captured BLS/Eurostat evidence for the running API process."""
    raw_paths = {hashlib.sha256(path.read_bytes()).hexdigest(): str(path.relative_to(ROOT))
                 for path in (ROOT / 'data/official_sources').iterdir() if path.is_file()}
    for filename, source, country_prefixes in (
        ("ons_inflation_latest.json", "Office for National Statistics", {"CPI_UK", "CPIH_UK", "CPI_UK_CORE", "CPI_UK_SERVICES"}),
        ("bls_inflation_latest.json", "U.S. Bureau of Labor Statistics", {"CPI_US_ALL", "CPI_US_CORE", "PPI_US_FINAL"}),
        ("ons_rpi_latest.json", "Office for National Statistics", {"RPI_UK"}),
        ("bls_employment_20260925.json", "U.S. Bureau of Labor Statistics",
         {"US_PAYROLLS", "US_UNEMPLOYMENT", "US_JOLTS"}),
        ("eurostat_core_20260925.json", "Eurostat",
         {f"{country}_{suffix}" for country in ("EA", "DE", "FR", "IT", "ES")
          for suffix in ("GDP", "UNEMPLOYMENT", "RETAIL_TRADE", "INDUSTRIAL_PRODUCTION")}),
        ("ecfin_esi_latest.json", "European Commission DG ECFIN",
         {f"{country}_ECONOMIC_SENTIMENT" for country in ("EA", "DE", "FR", "IT", "ES")}),
        ("eurostat_hicp_20260925.json", "Eurostat",
         {"HICP_EA_ALL", "HICP_EA_CORE", "HICP_EA_SERVICES"}),
    ):
        evidence = json.loads((ROOT / "data" / "official_sources" / filename).read_text(encoding="utf-8"))
        rows = evidence.get("observations", [])
        if evidence.get("source_name") != source or not rows:
            raise ValueError(f"Incomplete official evidence: {filename}")
        new_checks = {}
        for row in rows:
            if row["series_id"] not in country_prefixes or not row.get("response_sha256"):
                raise ValueError(f"Unexpected official evidence: {filename}")
            key = (row['country'], row['series_id'], row['period'], row['release_vintage'])
            artifact = raw_paths.get(row['response_sha256'])
            if not artifact:
                # A digest without the retained response cannot be rechecked.
                continue
            OBSERVATION_PROOF_PATHS[key] = artifact
            OBSERVATION_VERIFIED_DATES[key] = row.get('captured_at', evidence.get('captured_at', row['release_vintage']))[:10]
            OBSERVATION_DETAILS[key] = row.get('definition', row.get('calculation', evidence.get('method', '')))
            new_checks[key] = (
                row["value"], row["unit"], row["source_url"])
        for key in list(OFFICIAL_OBSERVATION_CHECKS):
            if key[1] in country_prefixes:
                del OFFICIAL_OBSERVATION_CHECKS[key]
        OFFICIAL_OBSERVATION_CHECKS.update(new_checks)

OFFICIAL_COMMUNICATION_CHECKS = {
    ("FED", "2026-09-16", "Federal Reserve issues FOMC statement"): {
        "speaker": "Federal Open Market Committee",
        "summary": "FOMC 聲明：聯邦基金利率目標區間上調 25bp 至 3.75%–4.00%；聲明以 12–0 通過。",
        "source_url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm",
    },
    ("BOE", "2026-09-17", "Monetary Policy Summary and minutes, September 2026"): {
        "speaker": "Monetary Policy Committee",
        "summary": "MPC 以 6–3 維持 Bank Rate 於 3.75%；三名委員主張升息 25bp 至 4.00%。",
        "source_url": "https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/september-2026",
    },
    ("ECB", "2026-09-10", "Monetary policy decisions"): {
        "speaker": "Governing Council of the ECB",
        "summary": "ECB 管理委員會決議調升三項關鍵利率 25bp：存款機制利率（DFR）至 2.50%、主要再融資利率至 2.65%、邊際放款利率至 2.90%，2026-09-16 生效。",
        "source_url": "https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp260910~314e508016.en.html",
    },
}

_reviewed_speeches = json.loads((ROOT / "data/official_sources/boe_speeches_reviewed_20260927.json").read_text())
for _speech in _reviewed_speeches["communications"]:
    if (urlparse(_speech["source_url"]).netloc != "www.bankofengland.co.uk"
            or not _speech["original_excerpt"] or not _speech["source_section"]):
        raise RuntimeError("Incomplete reviewed speech evidence")
    OFFICIAL_COMMUNICATION_CHECKS[(_speech["bank"], _speech["date"], _speech["title"])] = {
        "speaker": _speech["speaker"], "summary": _speech["summary"], "source_url": _speech["source_url"],
        "verified_at": _reviewed_speeches["verified_at"], "original_excerpt": _speech["original_excerpt"],
        "source_section": _speech["source_section"],
    }

OFFICIAL_SOURCE_EXCERPT_CHECKS = {}
SPEECH_REVIEW_BLOCKERS = {}
for _review_path in (ROOT / "data/official_sources/fed_speech_reviews.json", ROOT / "data/official_sources/european_speech_reviews.json", ROOT / "data/official_sources/fomc_statement_reviews.json", ROOT / "data/official_sources/boe_news_reviews_20261213.json"):
    if not _review_path.exists():
        continue
    import hashlib
    for _review in json.loads(_review_path.read_text())["reviews"]:
        if _review["status"] != "verified_excerpt":
            SPEECH_REVIEW_BLOCKERS[_review["source_url"]] = _review["reason"]
            continue
        _check = _review["check"]
        _source_path = ROOT / _check["local_source_path"]
        _domain = {"FED": "www.federalreserve.gov", "BOE": "www.bankofengland.co.uk", "ECB": "www.ecb.europa.eu"}[_check["bank"]]
        if (urlparse(_check["source_url"]).netloc != _domain
                or hashlib.sha256(_source_path.read_bytes()).hexdigest() != _check["response_sha256"]
                or not (1 <= len(_check["original_excerpt"].split()) <= 20 if _check.get('verification_scope') == 'identity_and_cover_excerpt_only' else len(_check["original_excerpt"].split()) == 20)):
            raise RuntimeError("Invalid original speech excerpt evidence")
        if _check.get('parent_source_path'):
            parent_path = ROOT / _check['parent_source_path']
            if hashlib.sha256(parent_path.read_bytes()).hexdigest() != _check['parent_response_sha256']:
                raise RuntimeError('Invalid original parent-page evidence')
        OFFICIAL_SOURCE_EXCERPT_CHECKS[(_check["bank"], _check["date"], _check["speaker"], _check["source_url"])] = _check

# Core macro coverage expected on each country page.  Entries marked licensed are
# deliberately not fetched unless the user has a licensed feed (for example PMI).
CORE_COVERAGE: Dict[str, Dict[str, List[Dict[str, str]]]] = {
    "US": {
        "growth": [
            {"id": "US_GDP", "label": "BEA GDP"},
            {"id": "US_RETAIL_SALES", "label": "Census retail sales"},
            {"id": "US_INDUSTRIAL_PRODUCTION", "label": "Federal Reserve industrial production"},
        ],
        "employment": [
            {"id": "US_PAYROLLS", "label": "BLS nonfarm payrolls"},
            {"id": "US_UNEMPLOYMENT", "label": "BLS unemployment rate"},
            {"id": "US_JOLTS", "label": "BLS JOLTS"},
        ],
        "surveys": [
            {"id": "US_ISM_MANUFACTURING", "label": "ISM manufacturing survey"},
            {"id": "US_ISM_SERVICES", "label": "ISM services survey"},
        ],
    },
    "UK": {
        "growth": [
            {"id": "UK_GDP_MONTHLY", "label": "ONS monthly GDP"},
            {"id": "UK_RETAIL_SALES", "label": "ONS retail sales"},
            {"id": "UK_INDUSTRIAL_PRODUCTION", "label": "ONS industrial production"},
        ],
        "employment": [
            {"id": "UK_UNEMPLOYMENT", "label": "ONS unemployment rate"},
            {"id": "UK_PAYE", "label": "ONS PAYE employees"},
        ],
        "surveys": [
            {"id": "CBI_UK_INDUSTRIAL_ORDERS", "label": "CBI industrial orders"},
            {"id": "CBI_UK_OUTPUT_EXPECTATIONS", "label": "CBI output expectations"},
            {"id": "CBI_UK_DISTRIBUTIVE_TRADES", "label": "CBI distributive trades"},
            {"id": "CBI_UK_BUSINESS_OPTIMISM", "label": "CBI manufacturing optimism"},
        ],
    },
    "EA": {
        "growth": [
            {"id": "EA_GDP", "label": "Eurostat GDP"},
            {"id": "EA_RETAIL_TRADE", "label": "Eurostat retail trade"},
            {"id": "EA_INDUSTRIAL_PRODUCTION", "label": "Eurostat industrial production"},
        ],
        "employment": [{"id": "EA_UNEMPLOYMENT", "label": "Eurostat unemployment"}],
        "surveys": [{"id": "EA_ECONOMIC_SENTIMENT", "label": "European Commission economic sentiment"}],
    },
}

CORE_BLOCKERS = {
    "US_ISM_MANUFACTURING": {
        "reason": "ISM 原始公告可讀，但頁面要求重製或納入其他作品前取得書面授權；目前未有授權紀錄",
        "source_url": "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/pmi/august/",
        "next_action": "取得 ISM 書面授權並確認可展示的欄位及歷史範圍，再建立可重跑的官方序列匯入",
    },
    "US_ISM_SERVICES": {
        "reason": "ISM 原始公告可讀，但頁面要求重製或納入其他作品前取得書面授權；目前未有授權紀錄",
        "source_url": "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/august/",
        "next_action": "取得 ISM 書面授權並確認可展示的欄位及歷史範圍，再建立可重跑的官方序列匯入",
    },
}

for _code in ("DE", "FR", "IT", "ES"):
    CORE_COVERAGE[_code] = {
        "growth": [
            {"id": f"{_code}_GDP", "label": "Eurostat/national GDP"},
            {"id": f"{_code}_RETAIL_TRADE", "label": "Eurostat retail trade"},
            {"id": f"{_code}_INDUSTRIAL_PRODUCTION", "label": "Eurostat industrial production"},
        ],
        "employment": [{"id": f"{_code}_UNEMPLOYMENT", "label": "Eurostat unemployment"}],
        "surveys": [{"id": f"{_code}_ECONOMIC_SENTIMENT", "label": "European Commission economic sentiment"}],
    }


def _walk_urls(value: Any, location: str = "") -> Iterable[tuple[str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            child_location = f"{location}.{key}" if location else key
            if key.endswith("url") and isinstance(child, str) and child:
                yield child_location, child
            yield from _walk_urls(child, child_location)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_urls(child, f"{location}[{index}]")


def _series_ids(country: str) -> set[str]:
    path = COUNTRY_DIR / f"market_{country.lower()}.sqlite3"
    if not path.exists():
        return set()
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT series_id FROM macro_release_vintages WHERE value IS NOT NULL"
        ).fetchall()
    return {str(row["series_id"]) for row in rows}


CALCULATED_OBSERVATION_KEYS: set = set()
HISTORICAL_KEYS: set = set()


def _clear_history():
    for k in HISTORICAL_KEYS:
        for mapping in (OFFICIAL_OBSERVATION_CHECKS, OBSERVATION_DETAILS,
                        OBSERVATION_PROOF_PATHS, OBSERVATION_VERIFIED_DATES,
                        OBSERVATION_VERSION_LABELS):
            mapping.pop(k, None)
    HISTORICAL_KEYS.clear()


def _load_history():
    _clear_history()
    history = historical_checks()
    for k, proof in sorted(history.items()):
        if k in OFFICIAL_OBSERVATION_CHECKS and k in OBSERVATION_PROOF_PATHS:
            continue
        HISTORICAL_KEYS.add(k)
        OFFICIAL_OBSERVATION_CHECKS[k] = (proof["value"], proof["unit"], proof["source_url"])
        OBSERVATION_DETAILS[k] = proof.get("definition", "")
        OBSERVATION_PROOF_PATHS[k] = proof["source_artifact"]
        OBSERVATION_VERIFIED_DATES[k] = max(REVIEW_DATE, k[3])
        OBSERVATION_VERSION_LABELS[k] = proof.get("version_label", "發布版本")
    return history


def _build_data_quality_report_uncached() -> Dict[str, Any]:
    from backend.validation.observation_calculations import load_checks
    history = _load_history()
    reviewed_gaps = pending_reviews()
    for key in CALCULATED_OBSERVATION_KEYS:
        OFFICIAL_OBSERVATION_CHECKS.pop(key, None)
        OBSERVATION_DETAILS.pop(key, None)
        OBSERVATION_PROOF_PATHS.pop(key, None)
    CALCULATED_OBSERVATION_KEYS.clear()
    calculated_checks = {}
    for proof in load_checks():
        key = (proof["country"], proof["series_id"], proof["period"], proof["release_vintage"])
        calculated_checks[key] = proof
        CALCULATED_OBSERVATION_KEYS.add(key)
        OFFICIAL_OBSERVATION_CHECKS[key] = (proof["value"], proof["unit"], proof["source_url"])
        OBSERVATION_DETAILS[key] = proof["definition"]
        OBSERVATION_PROOF_PATHS[key] = proof["inputs"][0]["artifact"]
        OBSERVATION_VERIFIED_DATES[key] = proof["verified_at"]
        OBSERVATION_VERSION_LABELS[key] = proof["version_label"]
    missing_checks = {}
    missing_path = ROOT / 'data/official_sources/official_missing_observations_20260927.json'
    if missing_path.exists():
        for proof in json.loads(missing_path.read_text())['observations']:
            raw = (ROOT / proof['source_artifact']).read_bytes()
            data = json.loads(raw)
            series = data.get('Results', {}).get('series', [])
            points = [p for s in series if s['seriesID'] == proof['official_series_id']
                      for p in s['data'] if p['year'] == '2025' and p['period'] == 'M10']
            if (hashlib.sha256(raw).hexdigest() == proof['response_sha256']
                    and data.get('status') == 'REQUEST_SUCCEEDED' and len(series) == 1
                    and len(points) == 1 and points[0]['value'] == '-'
                    and any(f.get('code') == 'X' and f.get('text') == 'Data unavailable due to the 2025 lapse in appropriations'
                            for f in points[0]['footnotes'])):
                missing_checks[(proof['country'], proof['series_id'], proof['period'], proof['release_vintage'])] = proof
    findings: List[Dict[str, Any]] = []
    checked_urls = 0
    unique_urls: set[str] = set()
    domain_counts: Counter[str] = Counter()

    for config_path in sorted((ROOT / "config").glob("*.json")):
        try:
            payload = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            findings.append({
                "severity": "error",
                "code": "invalid_json",
                "country": "ALL",
                "series_id": "",
                "message": f"{config_path.name}: {exc}",
            })
            continue
        for location, url in _walk_urls(payload):
            checked_urls += 1
            unique_urls.add(url)
            parsed = urlparse(url)
            domain = parsed.netloc.lower()
            domain_counts[domain] += 1
            if not domain or parsed.scheme not in {"http", "https"}:
                findings.append({
                    "severity": "error",
                    "code": "invalid_source_url",
                    "country": "ALL",
                    "series_id": "",
                    "message": f"{config_path.name}:{location} 不是有效 HTTPS 來源",
                    "source_url": url,
                })
            elif parsed.scheme != "https":
                findings.append({
                    "severity": "warning",
                    "code": "insecure_source_url",
                    "country": "ALL",
                    "series_id": "",
                    "message": f"{config_path.name}:{location} 使用 HTTP，應升級為 HTTPS",
                    "source_url": url,
                })

    # Dated primary-source controls for policy decisions known to have been
    # misrepresented by the cached configuration.  These are historical
    # assertions, so later meetings do not make the check stale.
    policy_checks = {
        "FED": ("2026-09-16", "3.75–4.00%", "https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm"),
        "BOE": ("2026-09-17", "3.75%", "https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/september-2026"),
    }
    policy_config = json.loads((ROOT / "config" / "central_banks.json").read_text(encoding="utf-8"))
    for bank in policy_config.get("banks", []):
        check = policy_checks.get(bank.get("bank"))
        if not check:
            continue
        decision_date, expected_rate, source_url = check
        vote = next((v for v in bank.get("vote_history", [])
                     if v.get("decision_date") == decision_date), None)
        recorded_rate = str(vote.get("target_range", "")).replace("-", "–") if vote else ""
        if recorded_rate != expected_rate:
            findings.append({
                "severity": "error", "code": "policy_decision_conflicts_with_primary_source",
                "country": bank.get("country", "ALL"), "series_id": bank.get("bank", ""),
                "message": f"{decision_date} 設定檔利率 {recorded_rate or '缺值'}；官方公告為 {expected_rate}。已暫停國家頁展示。",
                "source_url": source_url,
            })

    checked_rows = 0
    observation_inventory: List[Dict[str, Any]] = []
    for country in CORE_COVERAGE:
        path = COUNTRY_DIR / f"market_{country.lower()}.sqlite3"
        if not path.exists():
            continue
        with connect(path) as conn:
            seeded_quotes = conn.execute(
                "SELECT COUNT(*) FROM observations WHERE source_run_id='seed_rates_1y'"
            ).fetchone()[0]
            if seeded_quotes:
                findings.append({
                    "severity": "error", "code": "unverified_seed_rates", "country": country,
                    "series_id": "", "message": f"{seeded_quotes} 筆殖利率觀測來自示範批次，已排除正式行情畫面；需以可追溯行情重建。",
                })
            rows = conn.execute(
                """SELECT series_id,reference_period,release_vintage,value,unit,source,source_url,received_at
                   FROM macro_release_vintages"""
            ).fetchall()
        checked_rows += len(rows)
        provider_reviews = {}
        if country == "US":
            provider_reviews = bloomberg_macro.resolve_reviews(rows, reviewed_gaps)
            provider_reviews.update(umich_monthly.reviews(rows))
        for row, correction in resolve_imports(country, rows, OFFICIAL_OBSERVATION_CHECKS):
            record_key = (country, row["series_id"], row["reference_period"], row["release_vintage"])
            value = row["value"]
            source_url = str(row["source_url"] or "")
            source_name = str(row["source"] or "")
            official_check = OFFICIAL_OBSERVATION_CHECKS.get((
                country, row["series_id"], row["reference_period"], row["release_vintage"]))
            proof_path = OBSERVATION_PROOF_PATHS.get((country, row['series_id'], row['reference_period'], row['release_vintage']), '')
            has_primary_artifact = bool(proof_path and (ROOT / proof_path).is_file())
            missing = missing_checks.get((country, row['series_id'], row['reference_period'], row['release_vintage']))
            missing_match = bool(missing and value is None and row['unit'] == missing['unit'] and source_url == missing['source_url'])
            exact_match = bool(official_check and has_primary_artifact and value is not None
                               and math.isclose(float(value), official_check[0], abs_tol=1e-9)
                               and row["unit"] == official_check[1]
                               and source_url == official_check[2])
            if missing_match:
                reason = missing['reason']
            elif missing:
                reason = "與官方確認缺值的紀錄不一致；不得替缺值補造數值或更換來源"
                findings.append({"severity": "error", "code": "official_missing_mismatch", "country": country, "series_id": row["series_id"], "message": reason, "source_url": missing["source_url"]})
            elif exact_match and correction:
                reason = f"原匯入誤用設定檔日期 {correction['original_vintage']}，單位為 {correction['original_unit']}。已逐筆對照原始來源，按下列正式版本及單位顯示，同一發布只展示一次。"
            elif exact_match and OBSERVATION_VERSION_LABELS.get(record_key) == "指數對存檔日":
                reason = "已用留存的兩期指數驗算年增率，並比對前後兩份 BLS 原檔。當日完整 API 回應未留存。"
            elif exact_match:
                reason = "官方輸入值已逐項核對，並依明示截止期與公式重新驗算；非官方公布的彙整值" if (country, row["series_id"], row["reference_period"], row["release_vintage"]) in calculated_checks else "已對照官方公告或 API 的相同期別、統計口徑與發布版本"
            elif official_check and not has_primary_artifact:
                reason = "原始官方回應未留存，無法重現此發布版本；保留待核實"
            elif official_check:
                reason = "與已保存的官方觀測不一致（數值、單位或來源）"
                findings.append({
                    "severity": "error", "code": "official_value_mismatch", "country": country,
                    "series_id": row["series_id"], "message": reason,
                    "source_url": official_check[2],
                })
            elif country == "US" and row["series_id"] in {"CPI_US_ALL", "CPI_US_CORE"} and row["reference_period"] == "2025-10":
                reason = "BLS 官方 2025 年 10 月指數缺值：政府撥款中斷；既有值沒有官方觀測可核對，禁止補值"
            elif row["series_id"] == "MACRO_EA_EMPLOYMENT_HEADLINE" and row["reference_period"] == "2026 YTD":
                reason = "已實際讀取 Eurostat une_rt_m：EA20、TOTAL、SA、PC_ACT 的 2026 年結果沒有數值；不能把 EA21 的新組成觀測無聲替換固定 EA20 歷史"
            elif not source_url:
                reason = "缺少來源網址，無法回查官方原始序列"
            elif source_name == "Official-source desk aggregation":
                if row["reference_period"].endswith("YTD"):
                    reason = "年內累計值未定義截止月份及算法（年增率平均、期間總量成長或最新一期）；不能對應官方觀測或完整年度"
                elif "_WAGES_" in row["series_id"]:
                    reason = "年度薪資值未指定官方序列、員工涵蓋範圍及薪資口徑（協商薪資、時薪、週薪或每小時薪資成本）；來源連結無法決定其定義"
                elif "_SURVEYS_" in row["series_id"]:
                    reason = "年度調查彙整值缺少具體問項、預期期間、平均或中位數及年度彙整方式；不能把不同調查結果當成同一官方序列"
                else:
                    reason = "桌面設定檔彙整值；來源連結未指向可逐筆比對的官方觀測"
            elif urlparse(source_url).netloc.lower() not in OFFICIAL_DOMAINS:
                reason = "目前來源不是已列入核對範圍的官方統計機構"
            else:
                reason = "僅有來源連結；尚未取得同一期別、口徑與發布版本的官方值逐筆比對"
            action = "取得該指標相同期別、國家、單位與發布版本的官方原始值；比對後修正或保留未核實"
            if row['series_id'] == 'MACRO_EA_EMPLOYMENT_HEADLINE' and row['reference_period'] == '2026 YTD':
                action = "取得官方 EA20 2026 月度率或同口徑未失真分子／分母以重建；若改用 EA21，必須整條歷史改為 EA21、明示成員變更並重新查核，不能只更换 YTD。已保存 ytd_eurostat_ea_employment_total_20260927.json 的空值回應。"
            observation_inventory.append({
                **correction,
                "supporting_artifacts": history.get(record_key, {}).get("supporting_artifacts", []),
                "country": country,
                "series_id": row["series_id"],
                "period": row["reference_period"],
                "release_vintage": row["release_vintage"],
                "source_artifact": missing['source_artifact'] if missing_match else OBSERVATION_PROOF_PATHS.get((country, row["series_id"], row["reference_period"], row["release_vintage"]), ""),
                "observation_notes": OBSERVATION_DETAILS.get((country, row["series_id"], row["reference_period"], row["release_vintage"]), ""),
                "source_flags": OBSERVATION_FLAGS.get((country, row["series_id"], row["reference_period"], row["release_vintage"]), ""),
                "version_label": OBSERVATION_VERSION_LABELS.get((country, row["series_id"], row["reference_period"], row["release_vintage"]), "API 版本取得日" if urlparse(source_url).netloc == "api.bls.gov" else "發布版本"),
                "verification_kind": "calculated" if (country, row["series_id"], row["reference_period"], row["release_vintage"]) in calculated_checks else "official_missing" if missing_match else "published",
                "calculation": calculated_checks.get((country, row["series_id"], row["reference_period"], row["release_vintage"])),
                "value": value,
                "unit": row["unit"],
                "status": "official_missing" if missing_match else "verified" if exact_match else "mismatch" if missing or (official_check and has_primary_artifact) else "unverified",
                "reason": reason,
                "next_action": ("官方確認缺值；保留缺值與原值修正紀錄，禁止插值或以前後月替代" if missing_match else "無" if exact_match else
                                action),
                "current_source": source_name,
                "source_url": source_url,
                "official_source_url": missing['source_url'] if missing_match else official_check[2] if official_check else "",
                "verified_at": missing['verified_at'] if missing_match else OBSERVATION_VERIFIED_DATES.get((country, row["series_id"], row["reference_period"], row["release_vintage"]), ("2026-09-27" if row["series_id"] in {"RPI_UK", "CPI_US_ALL", "CPI_US_CORE", "PPI_US_FINAL", "PPI_UK_OUTPUT", "CPI_UK", "CPIH_UK", "CPI_UK_CORE", "CPI_UK_SERVICES", "BOE_DMP_1Y_CPI", "BOE_DMP_WAGE_EXP", "BOE_DMP_OUTPUT_PRICES", "ECI_US", "PPI_EA", "NYFED_SCE_1Y", "UMICH_1Y_INFL", "UMICH_5Y_INFL", "PCE_US_ALL", "PCE_US_CORE", "ECB_SPF_LONG_TERM", "IFO_GERMANY_BUSINESS"} else "2026-09-25")) if exact_match else "",
            })
            if correction and exact_match:
                observation_inventory[-1]["verified_at"] = REVIEW_DATE
            if (country == "US" and row["release_vintage"] in ("2026-09-12", "2026-09-16")
                    and observation_inventory[-1]["status"] == "unverified"):
                observation_inventory[-1].update(reviewed_gaps.get(record_key[1:3], {}))
            review = provider_reviews.get(record_key[1:])
            if review and observation_inventory[-1]["status"] == "unverified":
                observation_inventory[-1].update(review)
                if review.get("status") == "mismatch":
                    findings.append({
                        "severity": "error", "code": "bloomberg_observation_mismatch",
                        "country": country, "series_id": row["series_id"],
                        "message": review["reason"], "source_url": review.get("bloomberg_url", bloomberg_macro.LINK),
                    })
            if value is not None and not math.isfinite(float(value)):
                findings.append({
                    "severity": "error", "code": "non_finite_value", "country": country,
                    "series_id": row["series_id"], "message": "資料值不是有限數字",
                })
            if not source_url:
                findings.append({
                    "severity": "error", "code": "missing_source_url", "country": country,
                    "series_id": row["series_id"], "message": f"{row['reference_period']} 缺少來源網址",
                })
            elif (urlparse(source_url).netloc.lower() not in OFFICIAL_DOMAINS
                  and observation_inventory[-1]["verification_kind"] != "bloomberg"):
                findings.append({
                    "severity": "warning", "code": "non_official_domain", "country": country,
                    "series_id": row["series_id"], "message": "來源網域不在官方白名單",
                    "source_url": source_url,
                })
            if str(row["source"]) == "Official-source desk aggregation":
                findings.append({
                    "severity": "warning", "code": "derived_aggregation", "country": country,
                    "series_id": row["series_id"], "message": "桌面彙整值需以原始官方序列替換",
                    "source_url": source_url,
                })

    coverage: List[Dict[str, Any]] = []
    verified_series = {(item["country"], item["series_id"])
                       for item in observation_inventory if item["status"] == "verified"}
    for country, dimensions in CORE_COVERAGE.items():
        stored_series = _series_ids(country)
        for dimension, requirements in dimensions.items():
            for requirement in requirements:
                series_id = requirement["id"]
                verified = (country, series_id) in verified_series
                stored = series_id in stored_series
                item = {"country": country, "dimension": dimension,
                        "series_id": series_id, "label": requirement["label"],
                        "status": "verified" if verified else "present_unverified" if stored else "missing"}
                if series_id in CORE_BLOCKERS and not verified:
                    item.update(CORE_BLOCKERS[series_id])
                coverage.append(item)
                if not verified:
                    findings.append({
                        "severity": "warning", "code": "unverified_core_series" if stored else "missing_core_series",
                        **item,
                        "message": (CORE_BLOCKERS[series_id]["reason"] if series_id in CORE_BLOCKERS else
                                    f"{country} {requirement['label']} 已入庫但尚未核實官方逐筆值" if stored else
                                    f"{country} 尚未納入 {requirement['label']}"),
                    })

    profile_reviews_path = ROOT / "data/official_sources/official_profile_source_reviews_20260927.json"
    profile_reviews = {(r["bank"], r["speaker"]): r for r in json.loads(profile_reviews_path.read_text())["reviews"]} if profile_reviews_path.exists() else {}
    original_speech_claims = {}
    for archive_name in ("fed_speech_original_claims.json", "boe_speech_original_claims.json", "ecb_speech_original_claims.json", "bank_claims_20261213.json"):
        archive = ROOT / "data/audits" / archive_name
        if archive.exists():
            for original in json.loads(archive.read_text())["rows"]:
                original_speech_claims[(original["bank"], original["id"])] = original
    profile_source_checks = {}
    for filename in ('reviewed_official_profile_votes_20260927.json', 'reviewed_official_profile_summaries_20260927.json', 'reviewed_official_profile_summaries_20261213.json'):
        proof_path = ROOT / 'data/official_sources' / filename
        if proof_path.exists():
            for proof in json.loads(proof_path.read_text())['reviews']:
                if all((ROOT / item['path']).is_file() and hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest() == item['sha256'] for item in proof['raw_sources']):
                    profile_source_checks[(proof['bank'], proof['speaker'])] = proof
    identity_path = ROOT / 'data/official_sources/reviewed_official_profile_identities_20260927.json'
    profile_identity_checks = {}
    if identity_path.exists():
        for proof in json.loads(identity_path.read_text())['reviews']:
            if all((ROOT / item['path']).is_file() and hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest() == item['sha256'] for item in proof['raw_sources']):
                profile_identity_checks[(proof['bank'], proof['speaker'])] = proof
    profile_archive = ROOT / 'data/audits/official_profile_original_claims_20260927.json'
    profile_originals = {(r['bank'], r['name']): r for r in json.loads(profile_archive.read_text())['rows']} if profile_archive.exists() else {}
    speech_inventory: List[Dict[str, Any]] = []
    for country in ("US", "UK", "EA"):
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            communications = conn.execute(
                """SELECT id,bank,published_date,official_name,title,signal,summary,source_url
                   FROM central_bank_communications ORDER BY published_date DESC,id"""
            ).fetchall()
            officials = conn.execute(
                """SELECT bank,name,role,stance,signal,evidence_date,source_url
                   FROM central_bank_officials ORDER BY name"""
            ).fetchall()
        for row in communications:
            check = OFFICIAL_SOURCE_EXCERPT_CHECKS.get((row["bank"], row["published_date"], row["official_name"], row["source_url"])) or OFFICIAL_COMMUNICATION_CHECKS.get((row["bank"], row["published_date"], row["title"]))
            matched = bool(check and row["official_name"] == check["speaker"]
                           and row["summary"] == check["summary"]
                           and row["source_url"] == check["source_url"]
                           and row["signal"] == "unclassified"
                           and ("title" not in check or row["title"] == check["title"]))
            if matched:
                reason = ("已核對官方決議原文中的日期、發布主體、利率行動與目標區間；未推定個人立場" if check.get("verification_scope") == "reviewed_decision_facts" else "已核對官方頁面的講者、日期、標題及官方介紹節錄；介紹不是官員發言原話，未核實發言正文或立場" if check.get("verification_scope") == "official_page_description_only" else "已核對官方文件及原始發布頁的講者、日期、標題及封面節錄；未核對發言正文或官員立場" if check.get("verification_scope") == "identity_and_cover_excerpt_only" else "已核對官方講者、日期、標題及所展示的 20 字原文節錄；此核對範圍不含全文摘要或官員立場"
                          if check.get("response_sha256") else "已逐條比對官方原文的講者、日期及此摘要；未推定個人立場" if check.get("original_excerpt") else "已對照央行原文的日期、發布主體、決議內容及來源；未推定個人立場")
            elif check:
                reason = "既有資料與已核對官方聲明不一致；須重新同步"
            elif row["source_url"] in SPEECH_REVIEW_BLOCKERS:
                reason = "已開啟原始來源但無法核實：" + SPEECH_REVIEW_BLOCKERS[row["source_url"]]
            elif not row["source_url"]:
                reason = "缺少官方原文網址"
            elif row["source_url"].endswith("fomccalendars.htm"):
                reason = "僅指向公告索引，無法證明本筆發言與摘要"
            else:
                reason = "尚未逐條核對官方原文的講者、日期、摘要及立場；立場標籤屬桌面判讀"
            speech_inventory.append({
                "kind": "communication", "country": country, "bank": row["bank"],
                "original_claim": original_speech_claims.get((row["bank"], row["id"]), {}).get("summary", ""),
                "original_stance": original_speech_claims.get((row["bank"], row["id"]), {}).get("signal", ""),
                "original_speaker": original_speech_claims.get((row["bank"], row["id"]), {}).get("official_name", ""),
                "original_date": original_speech_claims.get((row["bank"], row["id"]), {}).get("published_date", ""),
                "original_source_url": original_speech_claims.get((row["bank"], row["id"]), {}).get("source_url", ""),
                "signal_review": ("原有摘要及立場推論已撤回；目前僅核對展示的原文節錄，沒有核實官員鷹鴿立場" if (row["bank"], row["id"]) in original_speech_claims else ""),
                "date": row["published_date"], "speaker": row["official_name"],
                "title": row["title"], "summary": row["summary"],
                "stance": row["signal"], "source_url": row["source_url"],
                "status": "verified" if matched else "mismatch" if check else "unverified",
                "reason": reason, "current_source": row["source_url"],
                "next_action": ("無" if matched else
                                "開啟該日期官方原文，逐句核對講者、摘要及是否明示立場；移除不能歸屬於原文的推論"),
                "official_source_url": check["source_url"] if check else "",
                "verified_at": check.get("verified_at", "2026-09-25") if matched else "",
                "original_excerpt": check.get("original_excerpt", "") if matched else "",
                "event_date": check.get("event_date", "") if matched else "",
                "identity_source_url": check.get("identity_source_url", "") if matched else "",
                "date_scope": check.get("date_scope", "") if matched else "",
                "source_section": check.get("source_section", "") if matched else "",
                "verification_scope": check.get("verification_scope", "displayed_excerpt_only" if check.get("response_sha256") else "reviewed_summary_or_decision") if matched else "",
            })
            if check and not matched:
                findings.append({
                    "severity": "error", "code": "official_communication_mismatch",
                    "country": country, "series_id": row["title"], "message": reason,
                    "source_url": check["source_url"],
                })
        for row in officials:
            proof = profile_source_checks.get((row['bank'], row['name']))
            matched = bool(proof and row['role'] == proof['role'] and row['signal'] == proof['signal'] and row['stance'] == proof['stance'] and row['evidence_date'] == proof['date'] and row['source_url'] == proof['source_url'])
            original = profile_originals.get((row['bank'], row['name']), {})
            identity = profile_identity_checks.get((row['bank'], row['name']))
            identity_matched = bool(identity and row['role'] == identity['role'] and row['source_url'] == identity['source_url'])
            speech_inventory.append({
                "kind": "official_profile", "country": country, "bank": row["bank"],
                "date": row["evidence_date"], "speaker": row["name"],
                "title": row["role"], "summary": row["signal"],
                "stance": row["stance"], "source_url": row["source_url"],
                "status": "verified" if matched else "unverified",
                "original_claim": original.get('signal', ''), "original_stance": original.get('stance', ''),
                "original_date": original.get('evidence_date', ''), "original_source_url": original.get('source_url', ''),
                "verification_scope": proof['verification_scope'] if matched else '',
                "source_section": proof['source_section'] if matched else '',
                "date_scope": proof.get('date_scope', '') if matched else '',
                "identity_source_url": proof['identity_source_url'] if matched else identity['source_url'] if identity_matched else '',
                "identity_status": "verified" if matched or identity_matched else "unverified",
                "identity_verified_at": proof['verified_at'] if matched else identity['verified_at'] if identity_matched else '',
                "signal_review": ('原有個人立場推論已撤回；只核實指定會議的逐名投票與官方職稱' if proof['verification_scope']=='explicit_meeting_vote_only' else '已核對原文摘要及官方職稱；未推定鷹鴿立場或利率預測') if matched else '',
                "reason": ('已核對官方名單中的姓名、職稱，及正式會議紀錄逐名列出的投票；未推定目前鷹鴿立場' if proof['verification_scope']=='explicit_meeting_vote_only' else '已逐句核對原文摘要的依據及官方職稱；不把演講主題推定成貨幣政策立場') if matched else ("姓名與職稱已核對；名單不能證明個人政策立場。原記錄來源查核結果：" if identity_matched else "") + profile_reviews.get((row["bank"], row["name"]), {}).get("reason", "官員個人訊號及鷹鴿標籤尚未逐句對照指定日期官方原文"),
                "next_action": "無；核對範圍限指定原文，未核實個人鷹鴿立場" if matched else "取得具名且有日期的官員原文，逐句核對政策摘要；未明示個人立場時保留未分類",
                "current_source": row["source_url"], "official_source_url": proof['source_url'] if matched else "", "verified_at": proof['verified_at'] if matched else "",
            })

    with connect(SHARED_DB) as conn:
        report_rows = conn.execute(
            """SELECT id,source_url,pdf_filename,original_format,source_name,report_type,
                      title,published_date,
                      CASE WHEN original_format='html' THEN body ELSE '' END AS body
               FROM reports"""
        ).fetchall()
    report_findings, report_counts = audit_report_sources(
        ROOT / "data" / "uploads" / "reports", report_rows
    )
    findings.extend(report_findings)

    # Verify the exact API contract used by both macro summary cards and the
    # detailed official paths.  Every displayed field must come from the same
    # series object, including period, value text and source URL.
    surface_series_checked = 0
    surface_mismatches = 0
    macro = get_macro_data("ALL", "all", "12m")
    for country, market in macro.get("markets", {}).items():
        for dimension, detail in market.get("dimensions", {}).items():
            indicators = detail.get("indicators", [])
            if not indicators:
                continue
            headline = detail.get("headline", {})
            primary = indicators[0]
            surface_series_checked += 1
            headline_fields = ("series_id", "period", "display", "source_url")
            if any(headline.get(field) != primary.get(field) for field in headline_fields):
                surface_mismatches += 1
                findings.append({
                    "severity": "error",
                    "code": "macro_surface_mismatch",
                    "country": country,
                    "series_id": str(primary.get("series_id", "")),
                    "message": f"{dimension} 摘要與官方統計路徑的主序列不一致",
                    "source_url": primary.get("source_url"),
                })
            expected_summary = indicators[1:] if dimension in {"inflation", "growth"} else []
            summary_indicators = detail.get("summary_indicators", [])
            surface_series_checked += len(expected_summary)
            expected_by_id = {item.get("series_id"): item for item in expected_summary}
            summary_by_id = {item.get("series_id"): item for item in summary_indicators}
            for series_id, expected in expected_by_id.items():
                actual = summary_by_id.get(series_id)
                comparable_fields = ("period", "display", "source_url", "history_12m")
                if actual is None or any(actual.get(field) != expected.get(field) for field in comparable_fields):
                    surface_mismatches += 1
                    findings.append({
                        "severity": "error",
                        "code": "macro_surface_mismatch",
                        "country": country,
                        "series_id": str(series_id or ""),
                        "message": f"{dimension} 延伸摘要與官方統計路徑不一致",
                        "source_url": expected.get("source_url"),
                    })

    # One bad URL can be referenced by every point in a time series.  Report the
    # issue once while keeping the raw reference count in the summary.
    deduped_findings: List[Dict[str, Any]] = []
    seen_findings: set[tuple[str, str, str, str]] = set()
    for item in findings:
        code = str(item.get("code", ""))
        key = (
            code,
            str(item.get("country", "")),
            str(item.get("series_id", "")),
            str(item.get("source_url", "")) if code != "missing_core_series" else str(item.get("series_id", "")),
        )
        if key in seen_findings:
            continue
        seen_findings.add(key)
        deduped_findings.append(item)
    findings = deduped_findings
    errors = sum(item["severity"] == "error" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    available_count = sum(item["status"] == "verified" for item in coverage)
    return {
        "generated_at": utc_now(),
        "status": "blocked" if errors else "review_required" if warnings or any(item["status"] != "verified" for item in observation_inventory + speech_inventory) else "verified",
        "summary": {
            "config_urls_checked": checked_urls,
            "unique_urls": len(unique_urls),
            "database_rows_checked": checked_rows,
            "errors": errors,
            "warnings": warnings,
            "verified_report_web_originals": report_counts["verified_report_web_originals"],
            "report_news_references": report_counts["report_news_references"],
            "core_series_available": available_count,
            "core_series_expected": len(coverage),
            "surface_series_checked": surface_series_checked,
            "surface_mismatches": surface_mismatches,
            "corrected_imports": sum(bool(item.get("original_vintage")) for item in observation_inventory),
            "unverified_observations": sum(item["status"] not in {"verified", "official_missing", "superseded"} for item in observation_inventory),
            "superseded_observations": sum(item["status"] == "superseded" for item in observation_inventory),
            "verified_bloomberg_observations": sum(item["status"] == "verified" and item["verification_kind"] == "bloomberg" for item in observation_inventory),
            "verified_calculated_observations": sum(item["status"] == "verified" and item["verification_kind"] == "calculated" for item in observation_inventory),
            "official_missing_observations": sum(item['status'] == 'official_missing' for item in observation_inventory),
            "verified_observations": sum(item["status"] == "verified" for item in observation_inventory),
            "communications_checked": len(speech_inventory),
            "unverified_communications": sum(item["status"] != "verified" for item in speech_inventory),
            "verified_communications": sum(item["status"] == "verified" for item in speech_inventory),
            "verified_official_identities": sum(item["kind"] == "official_profile" and item.get("identity_status") == "verified" for item in speech_inventory),
            "verified_profile_summaries": sum(item.get("verification_scope") == "reviewed_profile_summary_only" and item["status"] == "verified" for item in speech_inventory),
            "verified_explicit_votes": sum(item.get("verification_scope") == "explicit_meeting_vote_only" and item["status"] == "verified" for item in speech_inventory),
            "verified_decision_facts": sum(item.get("verification_scope") == "reviewed_decision_facts" and item["status"] == "verified" for item in speech_inventory),
            "unverified_official_profiles": sum(item["kind"] == "official_profile" and item["status"] != "verified" for item in speech_inventory),
            "verified_pdf_identities": sum(item.get("verification_scope") == "identity_and_cover_excerpt_only" and item["status"] == "verified" for item in speech_inventory),
            "withdrawn_signal_claims": sum(bool(item.get("original_claim")) for item in speech_inventory),
            "verified_page_descriptions": sum(item.get("verification_scope") == "official_page_description_only" and item["status"] == "verified" for item in speech_inventory),
            "verified_body_excerpts": sum(item.get("verification_scope") == "displayed_excerpt_only" and item["status"] == "verified" for item in speech_inventory),
        },
        "findings": findings[:300],
        "observation_inventory": observation_inventory,
        "speech_inventory": speech_inventory,
        "coverage": coverage,
        "source_domains": [{"domain": key, "references": value} for key, value in domain_counts.most_common()],
        "methodology": "結構、來源與跨畫面一致性稽核；摘要卡與官方統計路徑逐一核對 series_id、期別、顯示值、來源及 12M 路徑。來源網址及結構一致均不構成數值核實；依同一期別與口徑核對官方發布版本。Supercore 年增率與密西根大學一年期通膨預期月中位數採用 Bloomberg，以代碼和全球識別碼交叉查詢。原始快照保留供追溯，不計入已核實值。",
    }


# The audit checks source artifacts and mutates in-memory proof maps while building.
# Concurrent Dashboard tabs must share one complete snapshot rather than race over
# those maps or open hundreds of copies of the same PDFs and databases.
_quality_lock = RLock()
_quality_cached: Dict[str, Any] | None = None
_quality_cached_at = 0.0
_quality_cached_db_stamp: tuple = ()


def _quality_db_stamp() -> tuple:
    from backend.validation.observation_calculations import load_checks
    paths = [*sorted(COUNTRY_DIR.glob("*.sqlite3"))]
    # Refresh-job heartbeats and progress messages also live in SHARED_DB, but
    # they do not change quality evidence. Track only report fields consumed by
    # the audit so a progress update cannot trigger a full recheck.
    with connect(SHARED_DB) as conn:
        report_stamp = tuple(
            tuple(row) for row in conn.execute(
                """SELECT id,source_url,pdf_filename,original_format,source_name,report_type,
                          CASE WHEN original_format='html' THEN updated_at ELSE '' END
                   FROM reports ORDER BY id"""
            ).fetchall()
        )
    # Proof files can be replaced without changing a database. Include their
    # metadata so a withdrawn or amended official artifact invalidates cache.
    for folder in (ROOT / "data/official_sources", ROOT / "data/uploads/reports"):
        if folder.exists():
            paths.extend(path for path in folder.rglob("*") if path.is_file())
    return (id(OFFICIAL_OBSERVATION_CHECKS), id(load_checks), report_stamp,
            tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size)
                  for path in paths if path.exists()))


def build_data_quality_report() -> Dict[str, Any]:
    global _quality_cached, _quality_cached_at, _quality_cached_db_stamp
    with _quality_lock:
        stamp = _quality_db_stamp()
        if _quality_cached is not None and stamp == _quality_cached_db_stamp:
            return _quality_cached
        result = _build_data_quality_report_uncached()
        _quality_cached = result
        _quality_cached_at = monotonic()
        _quality_cached_db_stamp = _quality_db_stamp()
        return result



def reload_dynamic_official_checks() -> None:
    """Keep refreshed proof maps atomic relative to audit and receipt readers."""
    global _quality_cached
    with _quality_lock:
        _clear_history()
        _reload_dynamic_official_checks_unlocked()
        _quality_cached = None


def verified_checks_snapshot() -> dict:
    """Return one immutable-to-callers view of exactly reviewed observations."""
    with _quality_lock:
        audit = build_data_quality_report()
        keys = {(row['country'], row['series_id'], row['period'], row['release_vintage'])
                for row in audit['observation_inventory'] if row['status'] == 'verified'}
        return {key: value for key, value in OFFICIAL_OBSERVATION_CHECKS.items() if key in keys}


def current_official_checks_snapshot() -> dict:
    """Return the already-loaded proof map without rebuilding the full audit."""
    with _quality_lock:
        return {key: value for key, value in OFFICIAL_OBSERVATION_CHECKS.items()
                if (path := OBSERVATION_PROOF_PATHS.get(key)) and (ROOT / path).is_file()}
