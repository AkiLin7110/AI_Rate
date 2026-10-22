"""Verify Germany's headline climate index, not balances or sector aggregates."""

import hashlib
import io
import json
import zipfile
from datetime import datetime
from xml.etree import ElementTree as ET

from backend.official_data.ecfin_sentiment import NAMESPACE, _cells
from backend.storage.sqlite_store import COUNTRY_DIR, MACRO_DETAIL_PATH, ROOT, connect
from scripts.maintenance.update_reviewed_observations import apply

URL = "https://www.ifo.de/sites/default/files/secure/timeseries/gsk-e-202609.xlsx"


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
    sheet = next(
        s
        for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NAMESPACE)
        if s.attrib["name"] == "ifo Business Climate"
    )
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
        cells[6]["B"] != "Germany"
        or cells[7]["B"] != "Index, 2015 = 100, seasonally adjusted"
        or cells[8]["B"].strip() != "Business Climate"
    ):
        raise ValueError("Wrong country/index/measure")
    out = []
    for number, c in cells.items():
        try:
            period = datetime.strptime(c.get("A", "").strip(), "%m/%Y").strftime(
                "%Y-%m"
            )
        except ValueError:
            continue
        if period < "2025-09":
            continue
        out.append(
            dict(
                country="DE",
                series_id="IFO_GERMANY_BUSINESS",
                period=period,
                release_vintage="2026-09-24",
                value=float(c["B"]),
                unit="index, 2015=100, SA",
                source="ifo Institute official time series",
                source_url=URL,
                definition="Germany business climate index, including services; seasonally adjusted; B column, not balances or Industry and Trade sector index",
                workbook_sheet="ifo Business Climate",
                workbook_cell=f"B{number}",
                response_sha256=hashlib.sha256(content).hexdigest(),
                verified_at="2026-09-27",
            )
        )
    if len(out) != 13 or out[-1]["value"] != 89.9:
        raise ValueError("Incomplete Ifo history/latest mismatch")
    return out


if __name__ == "__main__":
    rows = parse((ROOT / "data/official_sources/ifo_gsk_202609.xlsx").read_bytes())
    p = ROOT / "data/official_sources/reviewed_numeric_ifo_20260927.json"
    p.write_text(
        json.dumps(dict(source_name="ifo Institute", observations=rows), indent=2)
        + "\n"
    )
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    de = next(m for m in config["markets"] if m["code"] == "DE")
    moved = []
    for m in config["markets"]:
        if m["code"] == "DE":
            continue
        for dimension in m["dimensions"].values():
            moved.extend(
                i
                for i in dimension.get("indicators", [])
                if i.get("series_id") == "IFO_GERMANY_BUSINESS"
            )
            dimension["indicators"] = [
                i
                for i in dimension.get("indicators", [])
                if i.get("series_id") != "IFO_GERMANY_BUSINESS"
            ]
    if moved:
        archive = ROOT / "data/audits/ifo_wrong_country_20260927.json"
        with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
            originals = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM macro_release_vintages WHERE series_id='IFO_GERMANY_BUSINESS'"
                )
            ]
            if not archive.exists():
                archive.write_text(
                    json.dumps(
                        dict(
                            reason="German survey incorrectly stored as euro-area observation and percent unit",
                            old_indicators=moved,
                            old_rows=originals,
                        ),
                        indent=2,
                    )
                    + "\n"
                )
            de["dimensions"].setdefault("surveys", {"indicators": []}).setdefault(
                "indicators", []
            ).extend(moved)
            MACRO_DETAIL_PATH.write_text(
                json.dumps(config, ensure_ascii=False, indent=2) + "\n"
            )
            conn.execute(
                "DELETE FROM macro_release_vintages WHERE series_id='IFO_GERMANY_BUSINESS'"
            )
    print(apply(p))
