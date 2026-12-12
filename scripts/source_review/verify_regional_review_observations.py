"""Replay the published economic values against the retained primary downloads.

No network access and no writes. Geographic codes, source table selectors and
statistical units are kept separate; source suppression never becomes zero.
"""

import csv
import hashlib
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET

from backend.settings import ROOT
from backend.validation.regional_review import DATA_FILE, validate_regional_review


def numeric(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def eurostat_values(raw):
    data = json.loads(raw)
    dimensions, sizes = data["id"], data["size"]
    if any(
        size != 1
        for key, size in zip(dimensions, sizes)
        if key not in {"geo", "nace_r2"}
    ):
        raise ValueError(
            "Unfiltered Eurostat dimensions would make the observation ambiguous"
        )
    inverse = {
        key: {v: k for k, v in data["dimension"][key]["category"]["index"].items()}
        for key in dimensions
    }
    result = {}
    for position, value in data["value"].items():
        flat, coordinates = int(position), []
        for size in reversed(sizes):
            coordinates.append(flat % size)
            flat //= size
        selected = {
            key: inverse[key][coordinate]
            for key, coordinate in zip(dimensions, reversed(coordinates))
        }
        code = selected["geo"]
        if selected.get("nace_r2", "TOTAL") != "TOTAL":
            code += ":" + selected["nace_r2"]
        result[code] = numeric(value)
    return result


def ons_values(raw, release):
    namespace = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        strings = [
            "".join(item.itertext())
            for item in ET.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        rows = []
        for row in ET.fromstring(book.read("xl/worksheets/sheet7.xml")).find(
            "s:sheetData", namespace
        ):
            cells = {}
            for cell in row:
                value = cell.find("s:v", namespace)
                value = value.text if value is not None else ""
                if cell.attrib.get("t") == "s":
                    value = strings[int(value)]
                cells[re.sub(r"\d", "", cell.attrib["r"])] = value
            rows.append(cells)
    year_column = next(
        key for key, value in rows[1].items() if value == release["period"]
    )
    result = {}
    for row in rows:
        if not re.fullmatch(r"TL[C-N]", row.get("A", "")):
            continue
        code = "UK" + row["A"][2:]
        if "industry" in release["id"]:
            sector = re.match(r"^([A-T]) \(", row.get("C", ""))
            if not sector:
                continue
            code += ":" + sector[1]
        elif row.get("C") != "Total":
            continue
        result[code] = numeric(row.get(year_column))
    return result


def source_values(raw, release):
    url = release["source_url"]
    if "ec.europa.eu/eurostat/api/" in url:
        return eurostat_values(raw)
    if "apps.bea.gov/regional/zip/" in url:
        table = (
            "SQGDP2__ALL_AREAS" if "industry" in release["id"] else "SQGDP1__ALL_AREAS"
        )
        column = release["period"].replace(" Q", ":Q")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            name = next(name for name in archive.namelist() if table in name)
            result = {}
            for row in csv.DictReader(
                io.StringIO(archive.read(name).decode("utf-8-sig"))
            ):
                fips = row.get("GeoFIPS", "").strip().strip('"')
                if len(fips) != 5 or not fips.endswith("000"):
                    continue
                code = fips[:2]
                if table.startswith("SQGDP2"):
                    code += ":" + row["IndustryClassification"].strip().strip('"')
                elif row["LineCode"] != "3":
                    continue
                result[code] = numeric(row.get(column))
            return result
    if "data.bls.gov/cew/data/api/" in url:
        return {
            row["area_fips"][:2]: numeric(row["avg_wkly_wage"])
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            if row["area_fips"].endswith("000")
            and row["own_code"] == "0"
            and row["industry_code"] == "10"
            and row["agglvl_code"] == "50"
            and row["size_code"] == "0"
            and not row["disclosure_code"]
        }
    if "census.gov" in url:
        return {
            row["STATE"]: numeric(row["POPESTIMATE2025"])
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            if row["SUMLEV"] == "040" and row["STATE"] != "72"
        }
    if "www.ons.gov.uk/file?" in url:
        return ons_values(raw, release)
    if release["id"] == "ons-uk-population-provisional-2026":
        if "69,564,000" not in raw.decode("utf-8"):
            raise ValueError("ONS national population statement is absent")
        return {"UK": 69564000}
    raise ValueError("No replay parser for " + url)


def verify():
    data = validate_regional_review(json.loads(DATA_FILE.read_text(encoding="utf-8")))
    manifest = {r["id"]: r for r in data["evidence"]}
    folder = ROOT / "data/official_sources/regional-review-2026-12-12"
    parsed = {}
    count = missing = 0
    for market in data["markets"].values():
        for release in market["economics"]:
            evidence = manifest[release["evidence_ids"][0]]
            raw = (folder / evidence["file"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != evidence["sha256"]:
                raise ValueError("Evidence fingerprint differs")
            key = evidence["id"], release["id"]
            if key not in parsed:
                parsed[key] = source_values(raw, release)
            values = parsed[key]
            for row in release["rows"]:
                if values.get(row["code"]) != row["value"]:
                    raise ValueError(
                        f"Observation differs: {release['id']}/{row['code']}"
                    )
                count += 1
            for row in release.get("missing_rows", []):
                if values.get(row["code"]) is not None:
                    raise ValueError(
                        f"Supposedly missing observation exists: {row['code']}"
                    )
                missing += 1
    return count, missing


if __name__ == "__main__":
    count, missing = verify()
    print(
        f"Verified {count} economic values and {missing} missing observations against primary downloads"
    )
