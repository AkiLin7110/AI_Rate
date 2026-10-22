"""Import ESI from DG ECFIN's official seasonally adjusted workbook."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

import lxml.html
import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.evidence_store import retain_response

INDEX = "https://economy-finance.ec.europa.eu/economic-forecast-and-surveys/business-and-consumer-surveys/download-business-and-consumer-survey-data/time-series_en"
DESTINATION = ROOT / "data" / "official_sources" / "ecfin_esi_latest.json"
NAMESPACE = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
COUNTRIES = ("EA", "DE", "FR", "IT", "ES")


def _cells(row: ET.Element, strings: list[str]) -> dict[str, str]:
    values = {}
    for cell in row.findall("m:c", NAMESPACE):
        node = cell.find("m:v", NAMESPACE)
        if node is None or not node.text:
            continue
        column = re.match(r"[A-Z]+", cell.attrib["r"]).group()
        values[column] = strings[int(node.text)] if cell.attrib.get("t") == "s" else node.text
    return values


def parse(content: bytes, source_url: str) -> list[dict]:
    archive = zipfile.ZipFile(io.BytesIO(content))
    members = [name for name in archive.namelist() if name.endswith(".xlsx")]
    if len(members) != 1:
        raise ValueError("ECFIN archive does not contain one workbook")
    workbook = zipfile.ZipFile(io.BytesIO(archive.read(members[0])))
    shared = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
    strings = ["".join(text.text or "" for text in item.findall(".//m:t", NAMESPACE))
               for item in shared.findall("m:si", NAMESPACE)]
    sheet = ET.fromstring(workbook.read("xl/worksheets/sheet3.xml"))
    rows = sheet.findall(".//m:sheetData/m:row", NAMESPACE)
    headers = _cells(rows[0], strings)
    columns = {}
    for country in COUNTRIES:
        matches = [column for column, label in headers.items() if label == f"{country}.ESI"]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous ESI column for {country}")
        columns[country] = matches[0]
    months = []
    for row in rows[1:]:
        values = _cells(row, strings)
        if "A" not in values:
            continue
        period = (datetime(1899, 12, 30) + timedelta(days=float(values["A"]))).strftime("%Y-%m")
        if all(values.get(column, "NA") != "NA" for column in columns.values()):
            months.append((period, values))
    months = sorted(months, key=lambda item: item[0])[-12:]
    if len(months) != 12 or any(months[i][0] >= months[i + 1][0] for i in range(11)):
        raise ValueError("ECFIN ESI monthly series is incomplete")
    vintage = months[-1][0]
    return [{"country": country, "series_id": f"{country}_ECONOMIC_SENTIMENT",
             "period": period, "release_vintage": vintage,
             "value": round(float(values[columns[country]]), 1), "unit": "index, SA",
             "source": "European Commission DG ECFIN", "source_url": source_url,
             "workbook_sheet": "MONTHLY", "workbook_column": columns[country],
             "workbook_row": int(next(row.attrib["r"] for row in rows[1:] if _cells(row, strings).get("A") == values["A"])),
             "response_sha256": hashlib.sha256(content).hexdigest()}
            for period, values in months for country in COUNTRIES]


def capture() -> dict:
    page = requests.get(INDEX, timeout=30)
    page.raise_for_status()
    links = [urljoin(INDEX, href) for href in lxml.html.fromstring(page.content).xpath("//a/@href")
             if "main_indicators_sa_nace2.zip" in href]
    if len(set(links)) != 1:
        raise ValueError("ECFIN main-indicators ZIP link is ambiguous")
    url = links[0]
    if urlparse(url).netloc != "ec.europa.eu":
        raise ValueError("ECFIN ZIP is not hosted by the European Commission")
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    rows = parse(response.content, url)
    retain_response(response)
    evidence = {"source_name": "European Commission DG ECFIN", "source_index": INDEX,
                "source_url": url, "captured_at": datetime.now(timezone.utc).isoformat(),
                "method": "MONTHLY sheet; country.ESI column; seasonally adjusted index",
                "observations": rows}
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for country in COUNTRIES:
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            for row in rows:
                if row["country"] != country:
                    continue
                conn.execute("""INSERT INTO macro_release_vintages
                    (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                    DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                    source_url=excluded.source_url,received_at=excluded.received_at""",
                    (row["series_id"], row["period"], row["release_vintage"], row["value"],
                     row["unit"], row["source"], row["source_url"], utc_now()))
    return {"observations": len(rows), "series": len(COUNTRIES), "latest_period": rows[-1]["period"]}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
