"""Generate compact SVG administrative maps from official public boundaries.

Sources:
- U.S. Census Bureau TIGERweb generalized state boundaries (2024 vintage)
- Eurostat GISCO NUTS 1 boundaries (2021 vintage) for the UK
- Eurostat GISCO country boundaries (2024 vintage) for the euro area
"""

from __future__ import annotations

import html
import json
import math
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from backend.settings import ROOT

OUTPUT_DIR = ROOT / "public" / "maps"
CACHE_DIR = ROOT / "data" / "reference-source" / "admin-boundaries"

US_URL = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/"
    "Generalized_ACS2024/State_County/MapServer/9/query?"
    + urllib.parse.urlencode(
        {
            "where": "1=1",
            "outFields": "GEOID,NAME,STUSAB",
            "outSR": "4326",
            "returnGeometry": "true",
            "f": "geojson",
        }
    )
)
UK_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_20M_2021_4326_LEVL_1.geojson"
NUTS1_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_20M_2024_4326_LEVL_1.geojson"
NUTS2_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_20M_2024_4326_LEVL_2.geojson"
EA_URL = "https://gisco-services.ec.europa.eu/distribution/v2/countries/geojson/CNTR_RG_20M_2024_4326.geojson"

EA_MEMBERS = {
    "AT",
    "BE",
    "BG",
    "HR",
    "CY",
    "EE",
    "FI",
    "FR",
    "DE",
    "EL",
    "IE",
    "IT",
    "LV",
    "LT",
    "LU",
    "MT",
    "NL",
    "PT",
    "SK",
    "SI",
    "ES",
}
US_EXCLUDED = {"60", "66", "69", "72", "78"}


def download(url: str, filename: str) -> Dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = CACHE_DIR / filename
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    request = urllib.request.Request(
        url, headers={"User-Agent": "RatesWorkbench/0.1 local research tool"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        target.write_bytes(response.read())
    return json.loads(target.read_text(encoding="utf-8"))


def polygon_rings(geometry: Dict[str, Any]) -> Iterable[Sequence[Sequence[float]]]:
    if geometry.get("type") == "Polygon":
        yield from geometry.get("coordinates", [])
    elif geometry.get("type") == "MultiPolygon":
        for polygon in geometry.get("coordinates", []):
            yield from polygon


def geometry_points(geometry: Dict[str, Any]) -> Iterable[Tuple[float, float]]:
    for ring in polygon_rings(geometry):
        for longitude, latitude, *_ in ring:
            yield float(longitude), float(latitude)


def bounds(features: Sequence[Dict[str, Any]]) -> Tuple[float, float, float, float]:
    points = [
        point for feature in features for point in geometry_points(feature["geometry"])
    ]
    return (
        min(point[0] for point in points),
        min(point[1] for point in points),
        max(point[0] for point in points),
        max(point[1] for point in points),
    )


def projector(
    source_bounds: Tuple[float, float, float, float],
    target: Tuple[float, float, float, float],
):
    min_x, min_y, max_x, max_y = source_bounds
    x, y, width, height = target
    center_latitude = (min_y + max_y) / 2
    longitude_scale = max(math.cos(math.radians(center_latitude)), 0.35)
    source_width = max((max_x - min_x) * longitude_scale, 0.0001)
    source_height = max(max_y - min_y, 0.0001)
    scale = min(width / source_width, height / source_height)
    used_width = source_width * scale
    used_height = source_height * scale
    offset_x = x + (width - used_width) / 2
    offset_y = y + (height - used_height) / 2

    def project(longitude: float, latitude: float) -> Tuple[float, float]:
        return (
            offset_x + (longitude - min_x) * longitude_scale * scale,
            offset_y + (max_y - latitude) * scale,
        )

    return project


def feature_path(feature: Dict[str, Any], project) -> str:
    sections: List[str] = []
    for ring in polygon_rings(feature["geometry"]):
        if len(ring) < 3:
            continue
        points = [project(float(point[0]), float(point[1])) for point in ring]
        command = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in points) + " Z"
        sections.append(command)
    return " ".join(sections)


def label_point(feature: Dict[str, Any], project) -> Tuple[float, float]:
    points = list(geometry_points(feature["geometry"]))
    min_x = min(point[0] for point in points)
    max_x = max(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_y = max(point[1] for point in points)
    return project((min_x + max_x) / 2, (min_y + max_y) / 2)


def svg_document(title: str, source: str, body: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" role="img" aria-labelledby="title desc">
  <title id="title">{html.escape(title)}</title>
  <desc id="desc">{html.escape(source)}</desc>
  <rect width="640" height="360" rx="22" fill="#f8fafc"/>
  <g stroke="#ffffff" stroke-width="1.2" stroke-linejoin="round">{body}</g>
</svg>
"""


def political_metadata() -> Dict[str, Dict[str, Any]]:
    path = ROOT / "config" / "regional_structure.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        region["code"]: region
        for market in payload.get("markets", [])
        if market.get("code") in {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        for region in market.get("administration", {}).get("regions", [])
        if isinstance(region, dict)
    }


def compact_party_label(value: str) -> str:
    replacements = {
        "centre-right": "C-right",
        "centre-left": "C-left",
        " minority": "",
        " coalition": "",
        "-led": "",
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    return value[:18] + ("…" if len(value) > 18 else "")


def render_political_group(
    features: Sequence[Dict[str, Any]],
    target: Tuple[float, float, float, float],
    metadata: Dict[str, Dict[str, Any]],
    code_key: str = "NUTS_ID",
    fallback_name_key: str = "NAME_LATN",
    label_key: str | None = None,
    label_codes: set[str] | None = None,
) -> str:
    if not features:
        return ""
    project = projector(bounds(features), target)
    paths: List[str] = []
    labels: List[str] = []
    for feature in sorted(
        features, key=lambda item: str(item["properties"].get(code_key, ""))
    ):
        code = str(feature["properties"].get(code_key, ""))
        region = metadata.get(code, {})
        name = str(
            region.get("name") or feature["properties"].get(fallback_name_key, code)
        )
        government = str(region.get("governing_party", "—"))
        opposition = str(region.get("opposition", "—"))
        wage = region.get("wage_level", 0)
        wage_unit = str(region.get("wage_unit", ""))
        dominant = str(region.get("dominant_industry", "—"))
        fill = str(region.get("party_color", "#cbd5e1"))
        title = f"{name} · Government: {government} · Opposition: {opposition} · {dominant} · {wage} {wage_unit}"
        paths.append(
            f'<path d="{feature_path(feature, project)}" fill="{fill}" fill-opacity="0.78"><title>{html.escape(title)}</title></path>'
        )
        if label_codes is not None and code not in label_codes:
            continue
        x, y = label_point(feature, project)
        display_code = (
            str(feature["properties"].get(label_key, code)) if label_key else code
        )
        labels.append(
            f'<text x="{x:.1f}" y="{y - 3:.1f}" text-anchor="middle" fill="#0f172a" stroke="none" '
            f'font-family="ui-monospace,monospace" font-size="7.5" font-weight="800">{html.escape(display_code)}</text>'
            f'<text x="{x:.1f}" y="{y + 5:.1f}" text-anchor="middle" fill="#0f172a" stroke="none" '
            f'font-family="ui-sans-serif,sans-serif" font-size="5.2" font-weight="700">{html.escape(compact_party_label(government))}</text>'
        )
    return "".join(paths + labels)


def generate_us(payload: Dict[str, Any]) -> None:
    metadata = political_metadata()
    features = [
        feature
        for feature in payload["features"]
        if str(feature["properties"].get("GEOID", "")) not in US_EXCLUDED
    ]
    alaska = [
        feature for feature in features if feature["properties"].get("GEOID") == "02"
    ]
    hawaii = [
        feature for feature in features if feature["properties"].get("GEOID") == "15"
    ]
    contiguous = [feature for feature in features if feature not in alaska + hawaii]
    body = render_political_group(
        contiguous, (24, 20, 592, 286), metadata, "GEOID", "NAME", "STUSAB"
    )
    body += render_political_group(
        alaska, (30, 266, 130, 76), metadata, "GEOID", "NAME", "STUSAB"
    )
    body += render_political_group(
        hawaii, (176, 292, 104, 44), metadata, "GEOID", "NAME", "STUSAB"
    )
    (OUTPUT_DIR / "us-admin.svg").write_text(
        svg_document(
            "United States state boundaries",
            "U.S. Census Bureau TIGERweb, 2024 generalized boundaries",
            body,
        ),
        encoding="utf-8",
    )


def generate_uk(payload: Dict[str, Any]) -> None:
    metadata = political_metadata()
    features = [
        feature
        for feature in payload["features"]
        if str(feature["properties"].get("NUTS_ID", "")).startswith("UK")
    ]
    label_codes = {str(feature["properties"].get("NUTS_ID")) for feature in features}
    body = render_political_group(
        features, (120, 15, 400, 330), metadata, label_codes=label_codes
    )
    (OUTPUT_DIR / "uk-admin.svg").write_text(
        svg_document(
            "United Kingdom ITL1-equivalent statistical regions",
            "Eurostat GISCO NUTS 1 boundaries, 2021 vintage",
            body,
        ),
        encoding="utf-8",
    )


def generate_ea(payload: Dict[str, Any]) -> None:
    metadata = political_metadata()
    features = [
        feature
        for feature in payload["features"]
        if str(feature["properties"].get("CNTR_ID", "")) in EA_MEMBERS
    ]
    label_codes = {
        "DE",
        "FR",
        "ES",
        "IT",
        "NL",
        "BE",
        "AT",
        "PT",
        "IE",
        "FI",
        "EL",
        "BG",
        "HR",
    }
    body = render_political_group(
        features,
        (20, 15, 600, 330),
        metadata,
        "CNTR_ID",
        "NAME_ENGL",
        label_codes=label_codes,
    )
    (OUTPUT_DIR / "ea-admin.svg").write_text(
        svg_document(
            "Euro area member-country boundaries",
            "Eurostat GISCO country boundaries, 2024 vintage; EA21 membership in 2026",
            body,
        ),
        encoding="utf-8",
    )


def generate_europe_country_maps(nuts1: Dict[str, Any], nuts2: Dict[str, Any]) -> None:
    metadata = political_metadata()
    level1 = nuts1["features"]
    level2 = nuts2["features"]

    germany = [
        feature
        for feature in level1
        if str(feature["properties"].get("NUTS_ID", "")) in metadata
        and str(feature["properties"].get("NUTS_ID", "")).startswith("DE")
    ]
    body = render_political_group(germany, (90, 12, 460, 336), metadata)
    (OUTPUT_DIR / "de-admin.svg").write_text(
        svg_document(
            "Germany Länder political map",
            "Eurostat GISCO NUTS 2024; political snapshot 2026-08-30",
            body,
        ),
        encoding="utf-8",
    )

    france_main = [
        feature
        for feature in level1
        if str(feature["properties"].get("NUTS_ID", "")) in metadata
        and str(feature["properties"].get("NUTS_ID", "")).startswith("FR")
    ]
    france_overseas = [
        feature
        for feature in level2
        if str(feature["properties"].get("NUTS_ID", "")) in metadata
        and str(feature["properties"].get("NUTS_ID", "")).startswith("FRY")
    ]
    body = render_political_group(france_main, (100, 8, 440, 260), metadata)
    for index, feature in enumerate(france_overseas):
        body += render_political_group(
            [feature], (18 + index * 124, 286, 108, 56), metadata
        )
    (OUTPUT_DIR / "fr-admin.svg").write_text(
        svg_document(
            "France regional political map",
            "Eurostat GISCO NUTS 2024; political snapshot 2026-08-30",
            body,
        ),
        encoding="utf-8",
    )

    italy = [
        feature
        for feature in level2
        if str(feature["properties"].get("NUTS_ID", "")) in metadata
        and str(feature["properties"].get("NUTS_ID", "")).startswith("IT")
    ]
    body = render_political_group(italy, (105, 8, 430, 344), metadata)
    (OUTPUT_DIR / "it-admin.svg").write_text(
        svg_document(
            "Italy regional political map",
            "Eurostat GISCO NUTS 2024; political snapshot 2026-08-30",
            body,
        ),
        encoding="utf-8",
    )

    spain_main = [
        feature
        for feature in level2
        if str(feature["properties"].get("NUTS_ID", "")) in metadata
        and str(feature["properties"].get("NUTS_ID", ""))
        not in {"ES70", "ES63", "ES64"}
        and str(feature["properties"].get("NUTS_ID", "")).startswith("ES")
    ]
    spain_islands = [
        feature
        for feature in level2
        if str(feature["properties"].get("NUTS_ID", "")) == "ES70"
    ]
    spain_cities = [
        feature
        for feature in level2
        if str(feature["properties"].get("NUTS_ID", "")) in {"ES63", "ES64"}
    ]
    body = render_political_group(spain_main, (40, 8, 560, 270), metadata)
    body += render_political_group(spain_islands, (28, 292, 190, 54), metadata)
    for index, feature in enumerate(spain_cities):
        body += render_political_group(
            [feature], (430 + index * 96, 298, 78, 42), metadata
        )
    (OUTPUT_DIR / "es-admin.svg").write_text(
        svg_document(
            "Spain autonomous-community political map",
            "Eurostat GISCO NUTS 2024; political snapshot 2026-08-30",
            body,
        ),
        encoding="utf-8",
    )


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    generate_us(download(US_URL, "us-states-2024.geojson"))
    generate_uk(download(UK_URL, "uk-nuts1-2021.geojson"))
    generate_ea(download(EA_URL, "countries-2024.geojson"))
    generate_europe_country_maps(
        download(NUTS1_URL, "nuts1-2024.geojson"),
        download(NUTS2_URL, "nuts2-2024.geojson"),
    )
    print(
        "Generated:",
        ", ".join(str(path) for path in sorted(OUTPUT_DIR.glob("*-admin.svg"))),
    )


if __name__ == "__main__":
    main()
