"""Read official PCE price annual rates, not real expenditure annual rates."""

import hashlib
import io
import json
import zipfile
from xml.etree import ElementTree as ET

from backend.official_data.ecfin_sentiment import NAMESPACE, _cells
from backend.storage.sqlite_store import ROOT
from scripts.maintenance.update_reviewed_observations import apply

URL = "https://apps.bea.gov/national/Release/XLS/Survey/Section2All_xls.xlsx"


def parse(content):
    z = zipfile.ZipFile(io.BytesIO(content))
    strings = [
        "".join(t.text or "" for t in s.findall(".//m:t", NAMESPACE))
        for s in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(
            "m:si", NAMESPACE
        )
    ]
    rel = {
        r.attrib["Id"]: r.attrib["Target"]
        for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    }
    sheets = ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NAMESPACE)
    sheet = next(s for s in sheets if s.attrib["name"] == "T20811-M")
    target = rel[
        sheet.attrib[
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        ]
    ]
    path = target.lstrip("/") if target.startswith("/") else "xl/" + target
    cells = {
        int(r.attrib["r"]): _cells(r, strings)
        for r in ET.fromstring(z.read(path)).findall(".//m:sheetData/m:row", NAMESPACE)
    }
    if (
        cells[5]["A"] != "Data published August 26, 2026"
        or cells[41]["B"].strip() != "Price indexes (chain-type):"
    ):
        raise ValueError("Wrong publication or price index section")
    output = []
    for sid, number, code in [
        ("PCE_US_ALL", 42, "BPCERO"),
        ("PCE_US_CORE", 47, "BPCCRO"),
    ]:
        if cells[number]["C"] != code:
            raise ValueError("PCE measure changed")
        for column, period in cells[8].items():
            if len(period) != 7 or "M" not in period or period < "2025M07":
                continue
            output.append(
                dict(
                    country="US",
                    series_id=sid,
                    period=period.replace("M", "-"),
                    release_vintage="2026-08-26",
                    value=float(cells[number][column]),
                    unit="% PCE price y/y, SA",
                    source="BEA NIPA Table 2.8.11 price index addendum",
                    source_url=URL,
                    definition="Seasonally adjusted chain-type PCE price index, percent change from month one year ago; "
                    + (
                        "excluding food and energy"
                        if sid.endswith("CORE")
                        else "all PCE"
                    ),
                    workbook_sheet="T20811-M",
                    workbook_cell=f"{column}{number}",
                    response_sha256=hashlib.sha256(content).hexdigest(),
                    verified_at="2026-09-27",
                )
            )
    if len(output) != 26 or output[12]["value"] != 3.7 or output[-1]["value"] != 3.3:
        raise ValueError(
            "Incomplete PCE history/latest differs from official July release"
        )
    return output


if __name__ == "__main__":
    rows = parse(
        (ROOT / "data/official_sources/bea_section2_20260927.xlsx").read_bytes()
    )
    p = ROOT / "data/official_sources/reviewed_numeric_bea_pce_20260927.json"
    p.write_text(
        json.dumps(
            dict(source_name="Bureau of Economic Analysis", observations=rows), indent=2
        )
        + "\n"
    )
    print(apply(p))
