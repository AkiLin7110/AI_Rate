"""Validate and expose reference-map metadata, keeping geometry lazy-loaded."""

import hashlib
import json
import math
import re
from functools import lru_cache
from urllib.parse import urlsplit

from backend.storage.sqlite_store import ROOT

COUNTS = {"US": 51, "UK": 12, "EA": 21, "DE": 16, "FR": 13, "IT": 20, "ES": 19}
HOSTS = {
    "www.geoboundaries.org",
    "github.com",
    "raw.githubusercontent.com",
    "media.githubusercontent.com",
    "tigerweb.geo.census.gov",
    "services1.arcgis.com",
}


def validate_reference_maps(data):
    if not data.get("generated_at") or set(data.get("markets", {})) != set(COUNTS):
        raise ValueError("reference maps must cover all seven markets")
    for country, count in COUNTS.items():
        market = data["markets"][country]
        if not all(
            market.get(key)
            for key in (
                "title",
                "classification",
                "vintage",
                "scope",
                "note",
                "attribution",
                "license_url",
            )
        ):
            raise ValueError(f"{country} reference map is missing scope or attribution")
        asset = f"/maps/reference-{country.lower()}.json"
        if market.get("asset") != asset:
            raise ValueError("reference map asset must be a fixed local path")
        raw = (ROOT / "public" / asset.lstrip("/")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != market.get("asset_sha256"):
            raise ValueError("reference map asset fingerprint is inconsistent")
        geometry = json.loads(raw)
        regions = market.get("regions", [])
        if geometry.get("country") != country or geometry.get("regions") != regions:
            raise ValueError("reference geometry and reviewed snapshot differ")
        if len(regions) != count or len({r.get("id") for r in regions}) != count:
            raise ValueError(
                f"{country} reference map has missing or duplicate regions"
            )
        for region in regions:
            if not region.get("name") or not re.fullmatch(
                r"M [MLZ\d.,\s-]+", region.get("path", "")
            ):
                raise ValueError("reference map contains invalid SVG geometry")
            for key, limit in (("label_x", 640), ("label_y", 360)):
                value = region.get(key)
                if (
                    type(value) not in (int, float)
                    or not math.isfinite(value)
                    or not 0 <= value <= limit
                ):
                    raise ValueError("reference map label is out of bounds")
            if set(region) != {"id", "name", "path", "label_x", "label_y"}:
                raise ValueError(
                    "reference map must not inherit political or economic estimates"
                )
        if not market.get("sources") or not market.get("provenance"):
            raise ValueError("reference map provenance is missing")
        for source in market["sources"]:
            url = urlsplit(source["url"])
            if (
                url.scheme != "https"
                or url.hostname not in HOSTS
                or url.username
                or url.password
            ):
                raise ValueError("reference map source is unsupported")
        for proof in market["provenance"]:
            path = ROOT / proof["artifact"]
            cache = ROOT / "data/reference-source/open-region-maps"
            if (
                cache not in path.resolve().parents
                or hashlib.sha256(path.read_bytes()).hexdigest() != proof["sha256"]
            ):
                raise ValueError(
                    "reference map original evidence is missing or inconsistent"
                )
    return data


@lru_cache(maxsize=1)
def reference_maps():
    data = validate_reference_maps(
        json.loads((ROOT / "config/reference_region_maps.json").read_text())
    )
    return {
        country: {
            **{
                key: value
                for key, value in market.items()
                if key not in {"regions", "panels", "provenance"}
            },
            "unit_count": len(market["regions"]),
        }
        for country, market in data["markets"].items()
    }
