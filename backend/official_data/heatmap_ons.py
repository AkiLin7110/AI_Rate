"""Decode the exact native-frequency ONS series used by the policy heatmap.

The decoder is deliberately pure: a reviewed manifest can be reproduced from
the retained response bytes without trusting values written into that manifest.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import math
import re
from datetime import date, datetime
from urllib.parse import urlparse

import requests

from backend.validation.evidence_store import retain_response

_LABOUR_DATASET = (
    "/employmentandlabourmarket/peopleinwork/employmentandemployeetypes"
    "/datasets/labourmarketstatistics"
)
SERIES = {
    "UK_GDP_MONTHLY": {
        "path": "/economy/grossdomesticproductgdp/timeseries/ecyx/mgdp",
        "code": "ECYX",
        "dataset": "MGDP",
        "dataset_uri": "/economy/grossdomesticproductgdp/datasets/gdpmonthlyestimateuktimeseriesdataset",
        "title": "Gross Value Added - Monthly (period on period growth) :CVM SA",
        "official_unit": "",
        "unit": "% m/m, real GDP, CVM, SA",
        "definition": "UK monthly real GDP/GVA, chained volume measure (CVM), seasonally adjusted; percentage change from the previous month",
    },
    "UK_UNEMPLOYMENT": {
        "path": "/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
        "code": "MGSX",
        "dataset": "LMS",
        "dataset_uri": _LABOUR_DATASET,
        "title": "Unemployment rate (aged 16 and over, seasonally adjusted): %",
        "official_unit": "%",
        "unit": "%, age 16+, LFS, SA, rolling 3m",
        "definition": "UK Labour Force Survey unemployment rate, age 16 and over, seasonally adjusted, rolling three-month period; local period records the end month, not the ONS middle-month date",
    },
    "UK_WAGES": {
        "path": "/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms",
        "code": "KAI9",
        "dataset": "LMS",
        "dataset_uri": _LABOUR_DATASET,
        "title": "AWE: Whole Economy Year on Year Three Month Average Growth (%): Seasonally Adjusted Regular Pay Excluding Arrears",
        "official_unit": "%",
        "unit": "% y/y, regular AWE, SA, rolling 3m, Great Britain",
        "definition": "Great Britain whole-economy regular average weekly earnings, seasonally adjusted, three-month average year-on-year growth, excluding bonuses and arrears; not an annual/YTD aggregate or a pay-level calculation",
    },
}
_MONTHS = {calendar.month_abbr[i].upper(): i for i in range(1, 13)}


def _month_index(year: int, month: int) -> int:
    return year * 12 + month - 1


def _month_parts(index: int) -> tuple[int, int]:
    year, month = divmod(index, 12)
    return year, month + 1


def _numeric(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("ONS observation is not a numeric value")
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("ONS observation is missing or nonnumeric") from exc
    if not math.isfinite(number):
        raise ValueError("ONS observation is not finite")
    return number


def _period(item: dict, local_id: str, dataset: str) -> tuple[int, str]:
    match = re.fullmatch(r"(\d{4}) ([A-Z]{3})", str(item.get("date", "")))
    if not match or match[2] not in _MONTHS:
        raise ValueError("ONS monthly observation has an invalid date")
    year, month = int(match[1]), _MONTHS[match[2]]
    index = _month_index(year, month)
    if (
        item.get("year") != str(year)
        or item.get("month") != calendar.month_name[month]
        or item.get("quarter") != ""
        or item.get("sourceDataset") != dataset
    ):
        raise ValueError("ONS monthly observation metadata does not match")
    if local_id == "UK_UNEMPLOYMENT":
        start_year, start_month = _month_parts(index - 1)
        _, end_month = _month_parts(index + 1)
        expected = (
            f"{start_year} {calendar.month_abbr[start_month].upper()}-"
            f"{calendar.month_abbr[end_month].upper()}"
        )
        if item.get("label") != expected:
            raise ValueError("ONS rolling period label disagrees with its middle month")
        index += 1
    elif item.get("label") != item["date"]:
        raise ValueError("ONS monthly period label disagrees with its date")
    end_year, end_month = _month_parts(index)
    return index, f"{end_year:04}-{end_month:02}"


def decode(content: bytes, local_id: str, source_url: str, as_of: date) -> list[dict]:
    """Validate metadata and return at least twelve actual monthly observations."""
    spec = SERIES[local_id]
    origin = urlparse(source_url)
    if (
        origin.scheme != "https"
        or origin.netloc != "www.ons.gov.uk"
        or origin.path != spec["path"] + "/data"
        or origin.query
        or origin.fragment
    ):
        raise ValueError("Unexpected ONS primary-source URL")
    dataset = json.loads(content)
    if not isinstance(dataset, dict):
        raise ValueError("ONS response is not a timeseries object")
    description = dataset.get("description", {})
    if not isinstance(description, dict):
        raise ValueError("ONS description is not an object")
    expected = {
        "title": spec["title"],
        "cdid": spec["code"],
        "datasetId": spec["dataset"],
        "datasetUri": spec["dataset_uri"],
        "unit": spec["official_unit"],
    }
    if (
        dataset.get("type") != "timeseries"
        or dataset.get("uri") != spec["path"]
        or any(description.get(key) != value for key, value in expected.items())
    ):
        raise ValueError("ONS series definition, dataset or URI does not match")
    if local_id == "UK_UNEMPLOYMENT" and (
        description.get("monthLabelStyle") != "three month average"
        or description.get("keyNote", "").strip() != "UK: Aged 16 and over"
    ):
        raise ValueError(
            "ONS unemployment population or rolling-period definition changed"
        )
    if local_id == "UK_WAGES" and (
        description.get("keyNote", "").strip() != "Year on year 3 months average"
    ):
        raise ValueError("ONS regular earnings growth definition changed")
    try:
        published = datetime.fromisoformat(
            description["releaseDate"].replace("Z", "+00:00")
        )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("ONS release date is invalid") from exc
    if published.tzinfo is None or published.date() > as_of:
        raise ValueError("ONS release version is not available at the snapshot date")
    months = dataset.get("months")
    if not isinstance(months, list) or not months:
        raise ValueError("ONS response lacks monthly history")
    parsed = []
    for item in months:
        if not isinstance(item, dict):
            raise ValueError("ONS monthly observation is not an object")
        index, period = _period(item, local_id, spec["dataset"])
        parsed.append((index, period, item, _numeric(item.get("value"))))
    parsed.sort(key=lambda point: point[0])
    if len(parsed) < 12 or len({point[0] for point in parsed}) != len(parsed):
        raise ValueError("ONS response lacks twelve distinct monthly observations")
    latest = parsed[-1]
    if (
        description.get("date") != latest[2]["date"]
        or _numeric(description.get("number")) != latest[3]
    ):
        raise ValueError("ONS latest metadata disagrees with monthly history")
    snapshot_month = _month_index(as_of.year, as_of.month)
    if latest[0] > snapshot_month or snapshot_month - latest[0] > 4:
        raise ValueError("ONS latest observation is future or older than four months")
    if any(b[0] - a[0] != 1 for a, b in zip(parsed[-3:], parsed[-2:])):
        raise ValueError("ONS latest three monthly observations are not continuous")
    digest = hashlib.sha256(content).hexdigest()
    rows = []
    for _, period, item, value in parsed[-12:]:
        rows.append(
            {
                "country": "UK",
                "series_id": local_id,
                "period": period,
                "release_vintage": published.date().isoformat(),
                "value": value,
                "unit": spec["unit"],
                "source": "ONS " + spec["code"],
                "source_url": source_url,
                "definition": (
                    spec["definition"]
                    + f"; official period label: {item['label']}; current published edition, subject to ONS revisions"
                ),
                "response_sha256": digest,
                "verified_at": as_of.isoformat(),
                "version_label": "官方序列發布版本（可能修訂）",
            }
        )
    return rows


def capture(as_of: date, progress=None) -> tuple[list[dict], list[dict]]:
    """Fetch independently; retain only actual successful primary responses."""
    rows, failures = [], []
    for local_id, spec in SERIES.items():
        url = "https://www.ons.gov.uk" + spec["path"] + "/data"
        if progress:
            progress(f"UK · {local_id} · ONS {spec['code']}")
        try:
            response = requests.get(
                url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30
            )
            response.raise_for_status()
            selected = decode(response.content, local_id, response.url, as_of)
            artifact = retain_response(response)
            for row in selected:
                row["source_artifact"] = artifact
            rows.extend(selected)
        except (
            requests.RequestException,
            ValueError,
            KeyError,
            TypeError,
            OSError,
        ) as exc:
            failures.append(
                {
                    "country": "UK",
                    "series_id": local_id,
                    "source_url": url,
                    "reason": str(exc),
                }
            )
    return rows, failures
