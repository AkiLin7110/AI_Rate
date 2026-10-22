"""Verify one-year SCE expected inflation median from its exact official worksheet."""

import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

from backend.official_data.ecfin_sentiment import NAMESPACE, _cells
from backend.storage.sqlite_store import ROOT
from scripts.maintenance.update_reviewed_observations import apply

URL = "https://www.newyorkfed.org/medialibrary/interactives/sce/sce/downloads/data/frbny-sce-data.xlsx"
ATTRIBUTION = "Source: Survey of Consumer Expectations, © 2013-2026 Federal Reserve Bank of New York (FRBNY). The SCE data are available without charge at http://www.newyorkfed.org/microeconomics/sce and may be used subject to license terms posted there. FRBNY disclaims any responsibility for this analysis and interpretation of Survey of Consumer Expectations data."


def parse(content):
    archive = zipfile.ZipFile(io.BytesIO(content))
    shared = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    strings = [
        "".join(t.text or "" for t in item.findall(".//m:t", NAMESPACE))
        for item in shared.findall("m:si", NAMESPACE)
    ]
    relations = {
        r.attrib["Id"]: r.attrib["Target"]
        for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    }
    book = ET.fromstring(archive.read("xl/workbook.xml"))
    matches = [
        s
        for s in book.find("m:sheets", NAMESPACE)
        if s.attrib["name"] == "Inflation expectations"
    ]
    if len(matches) != 1:
        raise ValueError("Inflation expectation sheet ambiguous")
    target = relations[
        matches[0].attrib[
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        ]
    ]
    path = target.lstrip("/") if target.startswith("/") else "xl/" + target
    rows = ET.fromstring(archive.read(path)).findall(".//m:sheetData/m:row", NAMESPACE)
    cells = {int(r.attrib["r"]): _cells(r, strings) for r in rows}
    if cells[4].get("B") != "Median one-year ahead expected inflation rate":
        raise ValueError("Wrong SCE measure")
    result = []
    for number, values in cells.items():
        raw = values.get("A", "")
        if len(raw) != 6 or not raw.isdigit() or raw < "202508":
            continue
        period = raw[:4] + "-" + raw[4:]
        value = float(
            Decimal(values["B"]).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        )
        result.append(
            dict(
                country="US",
                series_id="NYFED_SCE_1Y",
                period=period,
                release_vintage="2026-09-08",
                value=value,
                unit="% expected inflation, one-year median",
                source="New York Fed SCE",
                source_url=URL,
                definition="Median one-year-ahead expected inflation rate; B column, not median point prediction; rounded to one decimal",
                workbook_sheet="Inflation expectations",
                workbook_cell=f"B{number}",
                original_value=values["B"],
                source_attribution=ATTRIBUTION,
                response_sha256=hashlib.sha256(content).hexdigest(),
                verified_at="2026-09-27",
            )
        )
    if (
        len(result) != 13
        or result[-1]["period"] != "2026-08"
        or result[-1]["value"] != 3.6
    ):
        raise ValueError(
            "Incomplete/current SCE edition differs from reviewed August release"
        )
    return result


if __name__ == "__main__":
    rows = parse((ROOT / "data/official_sources/frbny_sce_20260927.xlsx").read_bytes())
    destination = ROOT / "data/official_sources/reviewed_numeric_nyfed_20260927.json"
    destination.write_text(
        json.dumps(
            dict(
                source_name="Federal Reserve Bank of New York",
                captured_at=datetime.now(timezone.utc).isoformat(),
                observations=rows,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(apply(destination))
