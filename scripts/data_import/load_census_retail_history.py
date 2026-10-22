"""Import historical U.S. advance retail-sales monthly changes from Census releases."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from pypdf import PdfReader

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

START_PERIOD = "2023-09"
END_PERIOD = "2026-07"
DESTINATION = (
    ROOT
    / "data"
    / "official_sources"
    / "reviewed_numeric_monthly_us_retail_20261011.json"
)
UNIT = "% m/m, current-dollar retail and food services, SA, advance estimate"
XLSX_URL = "https://www2.census.gov/retail/releases/historical/marts/rs{ym}.xlsx"
PDF_URL = "https://www2.census.gov/retail/releases/historical/marts/adv{ym}.pdf"
MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|"
    "November|December"
)


def periods(start: str = START_PERIOD, end: str = END_PERIOD) -> list[str]:
    year, month = map(int, start.split("-"))
    result = []
    while f"{year:04d}-{month:02d}" <= end:
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return result


def fetch(url: str) -> bytes:
    if urlparse(url).netloc != "www2.census.gov":
        raise ValueError("Historical release is not hosted by Census")
    request = Request(url, headers={"User-Agent": "RatesDesk official-data verifier"})
    with urlopen(request, timeout=45) as response:
        content = response.read()
    if not content:
        raise ValueError(f"Empty Census response: {url}")
    return content


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    namespace = {"m": root.tag[1:].split("}", 1)[0]}
    return [
        "".join(node.text or "" for node in item.findall(".//m:t", namespace))
        for item in root.findall("m:si", namespace)
    ]


def _sheet_rows(content: bytes, sheet_name: str) -> dict[int, dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        strings = _shared_strings(archive)
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        workbook_ns = {"m": workbook.tag[1:].split("}", 1)[0]}
        sheets = workbook.find("m:sheets", workbook_ns)
        matches = [
            sheet
            for sheet in ([] if sheets is None else list(sheets))
            if sheet.attrib.get("name", "").strip().rstrip(".")
            == sheet_name.strip().rstrip(".")
        ]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous worksheet: {sheet_name}")
        rel_keys = [key for key in matches[0].attrib if key.endswith("}id")]
        if len(rel_keys) != 1:
            raise ValueError(f"Missing worksheet relationship ID: {sheet_name}")
        rel_id = matches[0].attrib[rel_keys[0]]
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = [rel.attrib["Target"] for rel in relationships if rel.attrib["Id"] == rel_id]
        if len(targets) != 1:
            raise ValueError(f"Missing worksheet relationship: {sheet_name}")
        target = targets[0]
        sheet_path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        sheet = ET.fromstring(archive.read(sheet_path))
        sheet_ns = {"m": sheet.tag[1:].split("}", 1)[0]}
        rows: dict[int, dict[str, str]] = {}
        for row in sheet.findall(".//m:sheetData/m:row", sheet_ns):
            values = {}
            for cell in row.findall("m:c", sheet_ns):
                column = re.match(r"[A-Z]+", cell.attrib["r"]).group()
                kind = cell.attrib.get("t")
                if kind == "inlineStr":
                    value = "".join(
                        node.text or "" for node in cell.findall(".//m:is/m:t", sheet_ns)
                    )
                else:
                    node = cell.find("m:v", sheet_ns)
                    if node is None or node.text is None:
                        continue
                    value = strings[int(node.text)] if kind == "s" else node.text
                values[column] = value
            rows[int(row.attrib["r"])] = values
        return rows


def parse_workbook(content: bytes, period: str) -> tuple[float, str]:
    rows = _sheet_rows(content, "Table 2.")
    title = rows.get(1, {}).get("A", "")
    if "Estimated Change in Monthly Sales for Retail and Food Services" not in title:
        raise ValueError("Unexpected Census Table 2 title")
    period_date = datetime.strptime(period, "%Y-%m")
    expected = rf"\b{period_date.strftime('%b')}\.?\s+{period_date.year}\b"
    header_text = " ".join(value for row in rows.values() for value in row.values())
    if not re.search(expected, header_text):
        raise ValueError(f"Workbook does not describe {period}")
    candidates = []
    for row_number in sorted(rows):
        if row_number <= 10 or "C" not in rows[row_number]:
            continue
        try:
            value = float(rows[row_number]["C"])
        except ValueError:
            continue
        candidates.append((row_number, value))
    if not candidates:
        raise ValueError("Retail and food services total was not found")
    row_number, value = candidates[0]
    if not -25 <= value <= 25:
        raise ValueError(f"Implausible monthly retail-sales change: {value}")
    return value, f"C{row_number}"


def parse_release_date(content: bytes, period: str) -> str:
    page = PdfReader(io.BytesIO(content)).pages[0]
    text = " ".join((page.extract_text() or "").split())
    expected_title = datetime.strptime(period, "%Y-%m").strftime("%B %Y").upper()
    if expected_title not in text.upper():
        raise ValueError(f"PDF does not describe {period}")
    match = re.search(
        rf"FOR RELEASE AT.{{0,100}}?((?:{MONTHS})\s+\d{{1,2}},\s+20\d{{2}})",
        text,
        re.IGNORECASE,
    )
    if not match:
        raise ValueError(f"Release date absent from PDF for {period}")
    return datetime.strptime(match.group(1).title(), "%B %d, %Y").date().isoformat()


def retain(content: bytes, suffix: str) -> tuple[str, str]:
    digest = hashlib.sha256(content).hexdigest()
    path = ROOT / "data" / "official_sources" / f"raw_{digest}.{suffix}"
    if not path.exists():
        path.write_bytes(content)
    return digest, str(path.relative_to(ROOT))


def capture() -> dict:
    observations = []
    artifacts = []
    for period in periods():
        ym = period[2:].replace("-", "")
        workbook_url = XLSX_URL.format(ym=ym)
        pdf_url = PDF_URL.format(ym=ym)
        workbook = fetch(workbook_url)
        release = fetch(pdf_url)
        try:
            value, cell = parse_workbook(workbook, period)
            vintage = parse_release_date(release, period)
        except Exception as error:
            raise ValueError(f"Could not verify Census retail release for {period}") from error
        digest, artifact = retain(workbook, "xlsx")
        artifacts.append(artifact)
        observations.append(
            {
                "country": "US",
                "series_id": "US_RETAIL_SALES",
                "period": period,
                "release_vintage": vintage,
                "value": value,
                "unit": UNIT,
                "source": "U.S. Census Bureau",
                "source_url": workbook_url,
                "response_sha256": digest,
                "workbook_sheet": "Table 2.",
                "workbook_cell": cell,
                "version_label": "初次發布日",
                "verified_at": date.today().isoformat(),
                "definition": (
                    "美國零售與餐飲服務名目銷售額，經季節、假日及交易日調整；"
                    "各期採該月 Advance Monthly Retail Trade 首次發布的月增率，未經物價調整"
                ),
                "source_attribution": f"Census Table 2, {cell}",
            }
        )
    evidence = {
        "source_name": "U.S. Census Bureau, Advance Monthly Retail Trade Survey",
        "source_index": "https://www.census.gov/retail/marts/historic_releases.html",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "method": "Each period uses Table 2's advance month-over-month total from its original monthly release.",
        "observations": observations,
    }
    DESTINATION.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        conn.execute(
            """DELETE FROM macro_release_vintages
            WHERE series_id = 'US_RETAIL_SALES'
              AND reference_period BETWEEN ? AND ?""",
            (START_PERIOD, END_PERIOD),
        )
        for row in observations:
            conn.execute(
                """INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(series_id,reference_period,release_vintage) DO UPDATE SET
                value=excluded.value,unit=excluded.unit,source=excluded.source,
                source_url=excluded.source_url,received_at=excluded.received_at""",
                (
                    row["series_id"],
                    row["period"],
                    row["release_vintage"],
                    row["value"],
                    row["unit"],
                    row["source"],
                    row["source_url"],
                    utc_now(),
                ),
            )
    return {
        "observations": len(observations),
        "first_period": observations[0]["period"],
        "last_period": observations[-1]["period"],
        "artifacts": len(set(artifacts)),
    }


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
