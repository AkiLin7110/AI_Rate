"""Decode and retain native-frequency Eurostat evidence for policy heatmaps.

This module never writes business databases or verification manifests. Callers
can re-run ``decode`` against the retained bytes before trusting any proof row.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from backend.storage.sqlite_store import ROOT
from backend.validation.evidence_store import retain_response

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
HICP_TITLE = (
    "Harmonised index of consumer prices (HICP) - ECOICOP ver.2 - indices and "
    "rates of change, monthly data"
)
WAGES_TITLE = (
    "Labour cost index by NACE Rev. 2 activity - nominal value, quarterly data"
)
GEOGRAPHY_LABELS = {
    "EA21": "Euro area – 21 countries (from 2026)",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "ES": "Spain",
}
WAGE_ACTIVITY = (
    "Industry, construction and services (except activities of households as "
    "employers and extra-territorial organisations and bodies)"
)
HICP_CATEGORIES = {
    "ALL": ("TOTAL", "Total"),
    "CORE": (
        "TOT_X_NRG_FOOD",
        "Overall index excluding energy, food, alcohol and tobacco",
    ),
}
SERIES_IDS = tuple(
    f"HICP_{country}_{suffix}"
    for country in ("DE", "FR", "IT", "ES")
    for suffix in HICP_CATEGORIES
) + tuple(f"{country}_WAGES" for country in ("EA", "DE", "FR", "IT", "ES"))


def _spec(local_id: str) -> dict:
    if local_id not in SERIES_IDS:
        raise ValueError(f"Unsupported heatmap Eurostat series: {local_id}")
    if local_id.startswith("HICP_"):
        _, country, suffix = local_id.split("_")
        category, category_label = HICP_CATEGORIES[suffix]
        params = {
            "freq": "M",
            "unit": "RCH_A",
            "coicop18": category,
            "geo": country,
        }
        return {
            "country": country,
            "geo": country,
            "dataset": "prc_hicp_minr",
            "title": HICP_TITLE,
            "params": params,
            "labels": {
                "freq": "Monthly",
                "unit": "Annual rate of change",
                "coicop18": category_label,
                "geo": GEOGRAPHY_LABELS[country],
            },
            "unit": "% HICP y/y",
            "definition": (
                f"Eurostat ECOICOP ver.2; {GEOGRAPHY_LABELS[country]} ({country}); "
                f"{category_label}; monthly annual rate of change (RCH_A), "
                "not a monthly change or annual/YTD aggregate"
            ),
            "limit": 12,
            "spacing": 1,
            "freshness": 4,
        }
    country = local_id.removesuffix("_WAGES")
    geo = "EA21" if country == "EA" else country
    params = {
        "freq": "Q",
        "s_adj": "CA",
        "unit": "PCH_SM",
        "nace_r2": "B-S",
        "lcstruct": "D11",
        "geo": geo,
    }
    return {
        "country": country,
        "geo": geo,
        "dataset": "lc_lci_r2_q",
        "title": WAGES_TITLE,
        "params": params,
        "labels": {
            "freq": "Quarterly",
            "s_adj": "Calendar adjusted data, not seasonally adjusted data",
            "unit": "Percentage change compared to same period in previous year",
            "nace_r2": WAGE_ACTIVITY,
            "lcstruct": "Wages and salaries (total)",
            "geo": GEOGRAPHY_LABELS[geo],
        },
        "unit": f"% y/y, hourly wages and salaries, CA, NACE B-S [{geo}]",
        "definition": (
            f"Eurostat lc_lci_r2_q; {GEOGRAPHY_LABELS[geo]} ({geo}); "
            "nominal hourly wages and salaries (D11, including bonuses), "
            "NACE Rev.2 B-S; calendar adjusted, not seasonally adjusted; "
            "quarterly percentage change from the same quarter a year earlier "
            "(PCH_SM); not total labour costs, negotiated wages or YTD. "
            f"Whole retained history uses geography {geo}; no composition splicing."
        ),
        "limit": 8,
        "spacing": 3,
        "freshness": 6,
    }


def source_url(local_id: str, as_of: date) -> str:
    """Build the exact native-frequency request without writing anything."""
    spec = _spec(local_id)
    since = f"{as_of.year - 2}-01" if spec["spacing"] == 1 else f"{as_of.year - 3}-Q1"
    return (
        BASE
        + spec["dataset"]
        + "?"
        + urlencode({**spec["params"], "sinceTimePeriod": since})
    )


def _period_month(period: str, spacing: int) -> int:
    pattern = r"(\d{4})-(\d{2})" if spacing == 1 else r"(\d{4})-Q([1-4])"
    match = re.fullmatch(pattern, period)
    if not match:
        raise ValueError(f"Invalid native-frequency period: {period}")
    year, part = map(int, match.groups())
    month = part if spacing == 1 else part * 3
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid native-frequency period: {period}")
    return year * 12 + month - 1


def decode(content: bytes, local_id: str, source_url: str, as_of: date) -> list[dict]:
    """Verify dimensions and definitions, then decode deterministic proof rows.

    Missing observations remain missing. A future release is rejected, and the
    latest three available observations must be consecutive and recent enough
    to support the heatmap's short-term comparison.
    """
    spec = _spec(local_id)
    parsed = urlparse(source_url)
    expected_path = urlparse(BASE + spec["dataset"]).path
    query = parse_qs(parsed.query, keep_blank_values=True)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "ec.europa.eu"
        or parsed.path != expected_path
        or any(query.get(key) != [value] for key, value in spec["params"].items())
        or set(query)
        - set(spec["params"])
        - {"lang", "sinceTimePeriod", "untilTimePeriod"}
    ):
        raise ValueError("Unexpected Eurostat source URL or measurement filters")
    dataset = json.loads(content)
    if dataset.get("source") != "ESTAT" or dataset.get("class") != "dataset":
        raise ValueError("Eurostat source metadata is missing or invalid")
    if dataset.get("label") != spec["title"]:
        raise ValueError("Eurostat dataset title changed")
    try:
        vintage = datetime.fromisoformat(
            dataset["updated"].replace("Z", "+00:00")
        ).date()
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Eurostat update date is missing or invalid") from exc
    if vintage > as_of:
        raise ValueError("Eurostat release is later than the verification date")
    ids = [*spec["params"], "time"]
    if dataset.get("id") != ids:
        raise ValueError("Eurostat response has unexpected or ambiguous dimensions")
    sizes = dataset.get("size")
    if (
        not isinstance(sizes, list)
        or len(sizes) != len(ids)
        or any(size != 1 for size in sizes[:-1])
    ):
        raise ValueError("Eurostat response has ambiguous dimension sizes")
    for dimension, expected in spec["params"].items():
        category = dataset["dimension"][dimension]["category"]
        if category.get("index") != {expected: 0}:
            raise ValueError(f"Eurostat returned the wrong {dimension} dimension")
        if category.get("label", {}).get(expected) != spec["labels"][dimension]:
            raise ValueError(f"Eurostat {dimension} definition changed")
    times = dataset["dimension"]["time"]["category"]["index"]
    if (
        not isinstance(times, dict)
        or sizes[-1] != len(times)
        or sorted(times.values()) != list(range(len(times)))
    ):
        raise ValueError("Eurostat time dimension is ambiguous or incomplete")
    values = dataset.get("value", {})
    statuses = dataset.get("status", {})
    positions = {str(index) for index in times.values()}
    if (
        not isinstance(values, dict)
        or not isinstance(statuses, dict)
        or set(values) - positions
        or set(statuses) - positions
    ):
        raise ValueError("Eurostat observation positions do not match time metadata")
    now = as_of.year * 12 + as_of.month - 1
    points = []
    for period, position in times.items():
        month = _period_month(period, spec["spacing"])
        value = values.get(str(position))
        if value is None:
            continue
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError(f"Eurostat observation is not a finite number: {period}")
        if month > now:
            raise ValueError(f"Eurostat observation is in the future: {period}")
        flag = statuses.get(str(position), "")
        if not isinstance(flag, str):
            raise ValueError(f"Eurostat status flag is invalid: {period}")
        points.append((month, period, float(value), flag))
    points.sort()
    if len(points) < 3 or any(
        points[index][0] - points[index - 1][0] != spec["spacing"]
        for index in range(len(points) - 2, len(points))
    ):
        raise ValueError(
            "Eurostat latest history lacks three consecutive native periods"
        )
    if now - points[-1][0] > spec["freshness"]:
        raise ValueError(
            "Eurostat latest observation exceeds the heatmap freshness limit"
        )
    latest = points[-1][0]
    points = [
        point
        for point in points
        if point[0] >= latest - (spec["limit"] - 1) * spec["spacing"]
    ]
    digest = hashlib.sha256(content).hexdigest()
    rows = []
    for _, period, value, flags in points:
        notes = []
        if "e" in flags:
            notes.append("官方估計（e）")
        if "p" in flags:
            notes.append("官方初值（p）")
        if flags and not notes:
            notes.append(f"官方狀態旗標：{flags}")
        definition = spec["definition"] + ("；" + "；".join(notes) if notes else "")
        rows.append(
            {
                "country": spec["country"],
                "series_id": local_id,
                "period": period,
                "release_vintage": vintage.isoformat(),
                "value": value,
                "unit": spec["unit"],
                "source": "Eurostat",
                "source_url": source_url,
                "definition": definition,
                "response_sha256": digest,
                "verified_at": as_of.isoformat(),
                "version_label": "Eurostat API 更新版本",
                "flags": flags,
                "dataset": spec["dataset"],
                "geo": spec["geo"],
                "source_updated": dataset["updated"],
            }
        )
    return rows


def capture(as_of: date, progress=None) -> tuple[list[dict], list[dict]]:
    """Capture each source independently and retain exactly the decoded bytes."""
    observations = []
    errors = []
    for index, local_id in enumerate(SERIES_IDS, start=1):
        url = source_url(local_id, as_of)
        try:
            if progress:
                progress(f"Eurostat · {local_id}（{index}/{len(SERIES_IDS)}）")
            response = requests.get(url, timeout=(10, 35))
            response.raise_for_status()
            rows = decode(response.content, local_id, response.url, as_of)
            (ROOT / "data/official_sources").mkdir(parents=True, exist_ok=True)
            artifact = retain_response(response)
            observations.extend({**row, "source_artifact": artifact} for row in rows)
        except Exception as exc:
            errors.append(
                {
                    "country": _spec(local_id)["country"],
                    "series_id": local_id,
                    "source_url": url,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return observations, errors
