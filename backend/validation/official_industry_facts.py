"""Reviewed regional and industry data with explicit source boundaries."""

import json
import math
from urllib.parse import urlsplit

from backend.market.region_maps import reference_maps
from backend.storage.sqlite_store import ROOT
from backend.validation.regional_review import regional_review

ISSUER_HOSTS = {
    "www.franklintempleton.com",
    "www.ishares.com",
    "www.amundietf.com",
    "www.amundietf.lu",
    "live.euronext.com",
}
STATISTICS_HOSTS = {"www.bls.gov", "www.ons.gov.uk", "ec.europa.eu"}
REGIONAL_HOSTS = STATISTICS_HOSTS | {
    "www.bea.gov",
    "tigerweb.geo.census.gov",
    "geoportal.statistics.gov.uk",
}


def _source(url, hosts):
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname in hosts
        and not parsed.username
        and not parsed.password
    )


def validate_regional_industry(data):
    """Reject invalid percentages, unsupported provenance and false completion."""
    if not data.get("verified_at") or not data.get("methodology"):
        raise ValueError("regional-industry dataset is missing review metadata")
    expected = {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
    if set(data.get("markets", {})) != expected:
        raise ValueError(
            "regional-industry dataset does not cover every workspace market"
        )
    for code, market in data["markets"].items():
        equity = market.get("equity", {})
        labor = market.get("labor", {})
        regional = market.get("regional", {})
        if not _source(equity.get("source_url", ""), ISSUER_HOSTS):
            raise ValueError(f"{code} equity structure is missing issuer proof")
        sectors = equity.get("sectors", [])
        if equity.get("status") == "unverified":
            if sectors or not equity.get("reason"):
                raise ValueError(
                    f"{code} unverified equity must not expose numerical weights"
                )
        else:
            if not sectors or not equity.get("period"):
                raise ValueError(f"{code} equity structure is missing reviewed weights")
            values = [row.get("value") for row in sectors]
            if any(
                type(value) not in (int, float)
                or not math.isfinite(value)
                or not 0 <= value <= 100
                for value in values
            ):
                raise ValueError(f"{code} equity contains invalid percentages")
            if (
                len({row.get("label") for row in sectors}) != len(sectors)
                or abs(sum(values) - 100) > 0.05
            ):
                raise ValueError(
                    f"{code} equity weights are duplicated or do not total 100"
                )
        if not _source(labor.get("source_url", ""), STATISTICS_HOSTS):
            raise ValueError(f"{code} labour data is missing an official source")
        if (
            not labor.get("period")
            or not labor.get("headline")
            or not labor.get("observations")
        ):
            raise ValueError(f"{code} labour data is missing reviewed observations")
        sources = regional.get("sources", [])
        if not sources or not all(
            _source(source.get("url", ""), REGIONAL_HOSTS) for source in sources
        ):
            raise ValueError(f"{code} regional data is missing official sources")
    return data


def verified_regional_industry():
    data = json.loads(
        (ROOT / "config/verified_regional_industry.json").read_text(encoding="utf-8")
    )
    review = regional_review()
    for country, market in review["markets"].items():
        if market.get("equity"):
            data["markets"][country]["equity"] = market["equity"]
    validate_regional_industry(data)
    maps = reference_maps()
    for country, market in data["markets"].items():
        market["map"] = maps[country]
    return data
