"""Rebuild neutral, attributed reference maps from open boundary files.

No political or economic data is copied from legacy regional snapshots. The
geometry is projected for navigation, not used to join statistical observations.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from backend.settings import ROOT
from scripts.exports.export_admin_maps import (
    US_URL,
    bounds,
    label_point,
    polygon_rings,
    projector,
)

CACHE = ROOT / "data/reference-source/open-region-maps"
OUTPUT = ROOT / "config/reference_region_maps.json"
HOSTS = {
    "www.geoboundaries.org",
    "github.com",
    "raw.githubusercontent.com",
    "media.githubusercontent.com",
    "tigerweb.geo.census.gov",
    "services1.arcgis.com",
}
UK_URL = (
    "https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/"
    "International_Territorial_Level_1_January_2021_UK_BGC_2022/FeatureServer/0/query?"
    + urlencode(
        {
            "where": "1=1",
            "outFields": "ITL121CD,ITL121NM",
            "outSR": "4326",
            "returnGeometry": "true",
            "geometryPrecision": "5",
            "maxAllowableOffset": "0.005",
            "f": "geojson",
        }
    )
)
UK_REGIONS = {
    "TLC": "North East",
    "TLD": "North West",
    "TLE": "Yorkshire and The Humber",
    "TLF": "East Midlands",
    "TLG": "West Midlands",
    "TLH": "East of England",
    "TLI": "London",
    "TLJ": "South East",
    "TLK": "South West",
    "TLL": "Wales",
    "TLM": "Scotland",
    "TLN": "Northern Ireland",
}
EA_MEMBERS = {
    "AUT": "AT",
    "BEL": "BE",
    "BGR": "BG",
    "HRV": "HR",
    "CYP": "CY",
    "EST": "EE",
    "FIN": "FI",
    "FRA": "FR",
    "DEU": "DE",
    "GRC": "EL",
    "IRL": "IE",
    "ITA": "IT",
    "LVA": "LV",
    "LTU": "LT",
    "LUX": "LU",
    "MLT": "MT",
    "NLD": "NL",
    "PRT": "PT",
    "SVK": "SK",
    "SVN": "SI",
    "ESP": "ES",
}


def fetch_json(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in HOSTS:
        raise ValueError("unsupported map source")
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    receipt = path.with_suffix(".receipt.json")
    if path.exists() and receipt.exists():
        raw = path.read_bytes()
        proof = json.loads(receipt.read_text())
        if proof["url"] == url and proof["sha256"] == hashlib.sha256(raw).hexdigest():
            return json.loads(raw), proof
    with urlopen(
        Request(url, headers={"User-Agent": "RatesDesk open reference maps/1.0"}),
        timeout=45,
    ) as response:
        raw = response.read()
    payload = json.loads(raw)
    proof = {
        "url": url,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "artifact": str(path.relative_to(ROOT)),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
    path.write_bytes(raw)
    receipt.write_text(json.dumps(proof, indent=2) + "\n")
    return payload, proof


def gb(iso, level):
    url = f"https://www.geoboundaries.org/api/current/gbOpen/{iso}/{level}/"
    metadata, meta_proof = fetch_json(url)
    if metadata["boundaryISO"] != iso or metadata["boundaryType"] != level:
        raise ValueError("geoBoundaries layer does not match its requested scope")
    geometry, geometry_proof = fetch_json(metadata["simplifiedGeometryGeoJSON"])
    if len(geometry["features"]) != int(metadata["admUnitCount"]):
        raise ValueError("geoBoundaries unit count does not match the metadata")
    return metadata, geometry, [meta_proof, geometry_proof]


def europe_only(feature):
    """Keep European polygon components; overseas areas are disclosed as omitted."""
    result = copy.deepcopy(feature)
    geometry = result["geometry"]
    polygons = (
        [geometry["coordinates"]]
        if geometry["type"] == "Polygon"
        else geometry["coordinates"]
    )
    selected = [
        p
        for p in polygons
        if any(-32 <= pt[0] <= 45 and 25 <= pt[1] <= 73 for pt in p[0])
    ]
    if not selected:
        raise ValueError("member country has no European geometry")
    result["geometry"] = {"type": "MultiPolygon", "coordinates": selected}
    return result


def compact_ring(points, tolerance=0.35):
    """Douglas–Peucker in display pixels; no statistical precision is implied."""
    if len(points) < 4:
        return points
    keep = {0, len(points) - 1}
    pending = [(0, len(points) - 1)]
    while pending:
        start, end = pending.pop()
        ax, ay = points[start]
        bx, by = points[end]
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        greatest, selected = 0, None
        for index in range(start + 1, end):
            x, y = points[index]
            t = (
                max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length))
                if length
                else 0
            )
            distance = (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2
            if distance > greatest:
                greatest, selected = distance, index
        if selected is not None and greatest > tolerance**2:
            keep.add(selected)
            pending.extend([(start, selected), (selected, end)])
    reduced = [points[i] for i in sorted(keep)]
    return reduced if len(reduced) >= 4 else points


def compact_path(feature, project):
    paths = []
    for ring in polygon_rings(feature["geometry"]):
        if len(ring) < 3:
            continue
        points = compact_ring([project(float(p[0]), float(p[1])) for p in ring])
        paths.append("M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in points) + " Z")
    return " ".join(paths)


def group(features, target, code_key="shapeID", name_key="shapeName"):
    project = projector(bounds(features), target)
    result = []
    for feature in sorted(features, key=lambda f: str(f["properties"][name_key])):
        properties = feature["properties"]
        x, y = label_point(feature, project)
        result.append(
            {
                "id": str(properties[code_key]),
                "name": str(properties[name_key]),
                "path": compact_path(feature, project),
                "label_x": round(x, 2),
                "label_y": round(y, 2),
            }
        )
    return result


def us_map():
    payload, proof = fetch_json(US_URL)
    features = [
        f
        for f in payload["features"]
        if f["properties"]["GEOID"] not in {"60", "66", "69", "72", "78"}
    ]
    alaska = [copy.deepcopy(f) for f in features if f["properties"]["GEOID"] == "02"]
    # Aleutian islands cross the antimeridian. Unwrap them next to mainland Alaska.
    for feature in alaska:
        geometry = feature["geometry"]
        polygons = (
            [geometry["coordinates"]]
            if geometry["type"] == "Polygon"
            else geometry["coordinates"]
        )
        for polygon in polygons:
            for ring in polygon:
                for point in ring:
                    if point[0] > 0:
                        point[0] -= 360
    hawaii = [f for f in features if f["properties"]["GEOID"] == "15"]
    mainland = [f for f in features if f["properties"]["GEOID"] not in {"02", "15"}]
    regions = group(mainland, (24, 12, 592, 245), "STUSAB", "NAME")
    regions += group(alaska, (24, 270, 200, 76), "STUSAB", "NAME")
    regions += group(hawaii, (256, 290, 146, 48), "STUSAB", "NAME")
    return {
        "title": "美國州區域地圖",
        "classification": "50 州與 District of Columbia",
        "vintage": "2024",
        "scope": "美國州界；Alaska 與 Hawaii 以插圖顯示，位置與比例不等同主圖。",
        "note": "Census 官方概化邊界投影為導航圖；不是測量或法定邊界用途。顏色不代表政黨或經濟數值。",
        "attribution": "Source: U.S. Census Bureau · TIGERweb ACS 2024",
        "license_url": "https://www.census.gov/about/policies/open-gov/open-data.html",
        "sources": [{"name": "Census TIGERweb · States 20M", "url": US_URL}],
        "regions": regions,
        "panels": [
            {"name": "Alaska", "x": 24, "y": 268},
            {"name": "Hawaii", "x": 256, "y": 282},
        ],
        "provenance": [proof],
    }


def country_map(country, iso, level, title, classification):
    metadata, geometry, proofs = gb(iso, level)
    regions = group(geometry["features"], (35, 14, 570, 330))
    return {
        "title": title,
        "classification": classification,
        "vintage": metadata["boundaryYearRepresented"],
        "scope": f"{metadata['admUnitCount']} 個區域；{metadata['boundarySource']}。",
        "note": "geoBoundaries 開放參考邊界；已概化並投影。不是官方統計區域的直接對照表，不與 NUTS／ITL 數據自動合併。顏色不代表政黨或經濟數值。",
        "attribution": "geoBoundaries · William & Mary geoLab · gbOpen (CC BY 4.0)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "sources": [
            {
                "name": "geoBoundaries · " + iso + " " + level,
                "url": f"https://www.geoboundaries.org/api/current/gbOpen/{iso}/{level}/",
            }
        ],
        "regions": regions,
        "panels": [],
        "provenance": proofs,
        "source_license": metadata["boundaryLicense"],
    }


def uk_map():
    payload, proof = fetch_json(UK_URL)
    features = copy.deepcopy(payload["features"])
    if {f["properties"]["ITL121CD"] for f in features} != set(UK_REGIONS) or len(
        features
    ) != 12:
        raise ValueError(
            "UK ITL1 inventory must contain nine English regions and three nations"
        )
    for feature in features:
        feature["properties"]["name"] = UK_REGIONS[feature["properties"]["ITL121CD"]]
    return {
        "title": "英國區域地圖（英格蘭九區）",
        "classification": "英格蘭 9 區＋Scotland、Wales、Northern Ireland；12 個 ITL1 單位",
        "vintage": "2021",
        "scope": "英格蘭九個區域分別框出；Scotland、Wales 與 Northern Ireland 各為獨立選區，保留完整英國範圍。",
        "note": "ONS 2021 ITL1 官方概化邊界（2022 版），供區域導航；英格蘭九區不是九個權力下放政府。TLC–TLN 與統計來源 UKC–UKN 依行政身份明確對照，不宣稱邊界年份與統計版本相同。",
        "attribution": "Source: Office for National Statistics licensed under the Open Government Licence v.3.0 · Contains OS data © Crown copyright and database right 2022",
        "license_url": "https://www.ons.gov.uk/methodology/geography/licences/",
        "sources": [{"name": "ONS · ITL1 January 2021 · BGC 2022", "url": UK_URL}],
        "regions": group(features, (35, 14, 570, 330), "ITL121CD", "name"),
        "panels": [],
        "provenance": [proof],
    }


def ea_map():
    def member(pair):
        iso, code = pair
        metadata, geometry, proofs = gb(iso, "ADM0")
        if len(geometry["features"]) != 1:
            raise ValueError("EA member should have a single ADM0 record")
        feature = europe_only(geometry["features"][0])
        feature["properties"].update(code=code, name=metadata["boundaryName"])
        return feature, metadata, proofs

    with ThreadPoolExecutor(max_workers=6) as pool:
        members = list(pool.map(member, EA_MEMBERS.items()))
    return {
        "title": "歐元區成員國地圖",
        "classification": "EA21；2026 年成員範圍",
        "vintage": "各國圖資年份不同，詳見來源",
        "scope": "21 個成員國；只繪歐洲主要範圍，海外領地未完整繪出。",
        "note": "開放參考國界，不代表官方法定邊界或年度 EA20 統計範圍。顏色不代表政黨或經濟數值。",
        "attribution": "geoBoundaries · William & Mary geoLab · gbOpen (CC BY 4.0)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "sources": [
            {
                "name": f"{m['boundaryName']} · {m['boundaryYearRepresented']}",
                "url": f"https://www.geoboundaries.org/api/current/gbOpen/{m['boundaryISO']}/ADM0/",
            }
            for _, m, _ in members
        ],
        "regions": group(
            [f for f, _, _ in members], (30, 12, 580, 330), "code", "name"
        ),
        "panels": [],
        "provenance": [proof for _, _, proofs in members for proof in proofs],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", choices=["US", "UK", "EA", "DE", "FR", "IT", "ES"])
    args = parser.parse_args()
    specs = [
        ("DE", "DEU", "ADM1", "德國邦區域地圖", "16 個 Länder"),
        ("FR", "FRA", "ADM1", "法國本土大區地圖", "13 個本土大區；不含海外大區"),
        ("IT", "ITA", "ADM2", "義大利大區地圖", "20 個行政大區；非 21 個 NUTS2 單位"),
        ("ES", "ESP", "ADM1", "西班牙自治區地圖", "17 個自治區與 2 個自治市"),
    ]
    builders = {
        "US": us_map,
        "UK": uk_map,
        "EA": ea_map,
        **{spec[0]: lambda spec=spec: country_map(*spec) for spec in specs},
    }
    if args.country:
        maps = json.loads(OUTPUT.read_text())["markets"]
        maps[args.country] = builders[args.country]()
    else:
        with ThreadPoolExecutor(max_workers=5) as pool:
            maps = dict(pool.map(lambda code: (code, builders[code]()), builders))
    expected = {"US": 51, "UK": 12, "EA": 21, "DE": 16, "FR": 13, "IT": 20, "ES": 19}
    for code, count in expected.items():
        regions = maps[code]["regions"]
        if (
            len(regions) != count
            or len({r["id"] for r in regions}) != count
            or any(not r["path"] for r in regions)
        ):
            raise ValueError(f"{code} region geometry is incomplete")
        print(code, count, "regions", flush=True)
        if args.country and code != args.country:
            continue
        # Browser loads only the currently selected country's geometry.
        asset = ROOT / "public/maps" / f"reference-{code.lower()}.json"
        raw = (
            json.dumps(
                {"country": code, "regions": regions, "panels": maps[code]["panels"]},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        ).encode()
        asset.write_bytes(raw)
        maps[code]["asset"] = "/maps/" + asset.name
        maps[code]["asset_sha256"] = hashlib.sha256(raw).hexdigest()
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(), "markets": maps}
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    temporary.replace(OUTPUT)


if __name__ == "__main__":
    main()
