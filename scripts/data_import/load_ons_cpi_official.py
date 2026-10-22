"""Capture ONS CPI/CPIH annual rates from the dated official bulletin.

Only the monthly table in the August 2026 bulletin is imported.  The saved
snapshot includes the HTML digest so the verification evidence is reviewable.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import lxml.html
import requests

from backend.storage.sqlite_store import ROOT

URL = "https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/august2026"
DESTINATION = ROOT / "data" / "official_sources" / "ons_cpi_august_2026.json"
MONTHS = {month: f"{index:02d}" for index, month in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}


def parse(html: bytes) -> list[dict]:
    document = lxml.html.fromstring(html)
    tables = document.xpath("//table")
    if not tables:
        raise ValueError("ONS bulletin has no data table")
    table = tables[0]
    rows = table.xpath(".//tr")
    header = [" ".join(cell.itertext()).strip() for cell in rows[0].xpath("./th|./td")]
    if (len(header) < 7 or "CPIH 12" not in header[3] or "CPI 12" not in header[6]):
        raise ValueError("ONS table columns changed; refusing to import")
    year = ""
    result = []
    for row in rows[1:]:
        cells = [" ".join(cell.itertext()).strip() for cell in row.xpath("./th|./td")]
        if len(cells) < 7:
            continue
        if cells[0]:
            year = cells[0]
        month = MONTHS.get(cells[1])
        if not month or not year:
            continue
        period = f"{year}-{month}"
        for series_id, value in (("CPIH_UK", cells[3]), ("CPI_UK", cells[6])):
            result.append({"country": "UK", "series_id": series_id, "period": period,
                           "value": float(value), "unit": "% y/y"})
    if len(result) != 26 or result[-2:] != [
        {"country": "UK", "series_id": "CPIH_UK", "period": "2026-08", "value": 3.3, "unit": "% y/y"},
        {"country": "UK", "series_id": "CPI_UK", "period": "2026-08", "value": 3.1, "unit": "% y/y"},
    ]:
        raise ValueError("ONS table periods or latest observations changed; review manually")
    return result


def capture() -> dict:
    response = requests.get(URL, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    rows = parse(response.content)
    evidence = {
        "source_name": "Office for National Statistics",
        "source_url": URL,
        "bulletin_period": "2026-08",
        "published_date": "2026-09-16",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "html_sha256": hashlib.sha256(response.content).hexdigest(),
        "table": "Table 1: CPIH and CPI annual rates",
        "observations": rows,
    }
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return evidence


if __name__ == "__main__":
    result = capture()
    print(json.dumps({"source_url": result["source_url"], "observations": len(result["observations"]),
                      "html_sha256": result["html_sha256"]}, ensure_ascii=False))
