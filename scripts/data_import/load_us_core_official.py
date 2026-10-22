"""Check three dated U.S. growth releases against their official text."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import lxml.html
import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.evidence_store import retain_response

DESTINATION = ROOT / "data" / "official_sources" / "us_core_20261009.json"
RELEASES = (
    ("US_GDP", "2026-Q2", "2026-09-30", 2.2, "% q/q, SAAR, real, third estimate",
     "https://www.bea.gov/news/2026/gdp-third-estimate-industries-corporate-profits-state-gdp-and-state-personal-income-2nd",
     r"Real gross domestic product \(GDP\) increased at an annual rate of 2\.2 percent in the second quarter of 2026"),
    ("US_RETAIL_SALES", "2026-08", "2026-09-16", 1.2,
     "% m/m, current-dollar retail and food services, SA, advance estimate",
     "https://www.census.gov/retail/sales.html",
     r"Advance estimates of U\.S\. retail and food services sales for August 2026.{0,350}?up 1\.2 percent"),
    ("US_INDUSTRIAL_PRODUCTION", "2026-08", "2026-09-18", 0.0,
     "% m/m, total industrial production, SA",
     "https://www.federalreserve.gov/releases/g17/20260918/default.htm",
     r"Industrial production \(IP\) was unchanged in August"),
)


def capture() -> dict:
    rows = []
    for series_id, period, vintage, value, unit, url, pattern in RELEASES:
        response = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        retain_response(response)
        plain = " ".join(lxml.html.fromstring(response.content).text_content().split())
        match = re.search(pattern, plain, re.IGNORECASE)
        if not match:
            raise ValueError(f"Official statement changed or missing: {series_id}")
        rows.append({"country": "US", "series_id": series_id, "period": period,
                     "release_vintage": vintage, "value": value, "unit": unit,
                     "source": "BEA" if series_id == "US_GDP" else "Census" if series_id == "US_RETAIL_SALES" else "Federal Reserve",
                     "source_url": url, "source_excerpt": match.group(0),
                     "html_sha256": hashlib.sha256(response.content).hexdigest()})
    evidence = {"source_name": "United States official releases",
                "captured_at": datetime.now(timezone.utc).isoformat(), "observations": rows}
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        for row in rows:
            conn.execute("""INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                source_url=excluded.source_url,received_at=excluded.received_at""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], utc_now()))
    return {"observations": len(rows), "series": len(rows)}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
