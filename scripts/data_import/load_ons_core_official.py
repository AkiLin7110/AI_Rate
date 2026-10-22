"""Capture five dated ONS headline observations from the primary bulletins."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import lxml.html
import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.evidence_store import retain_response

DESTINATION = ROOT / "data" / "official_sources" / "ons_core_20260925.json"
RELEASES = (
    ("UK_GDP_MONTHLY", "2026-07", "2026-09-11", 0.4, "% m/m, real GDP",
     "https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpmonthlyestimateuk/july2026",
     r"Monthly GDP grew by 0\.4% in July 2026"),
    ("UK_RETAIL_SALES", "2026-08", "2026-09-18", 0.5, "% m/m, volume SA, Great Britain",
     "https://www.ons.gov.uk/businessindustryandtrade/retailindustry/bulletins/retailsales/august2026",
     r"Total sales volumes \(including automotive fuel\) rose by 0\.5% over the month to August 2026"),
    ("UK_INDUSTRIAL_PRODUCTION", "2026-07", "2026-09-11", 0.2, "% m/m, production output",
     "https://www.ons.gov.uk/economy/economicoutputandproductivity/output/bulletins/indexofproduction/july2026",
     r"Monthly production output was estimated to have increased by 0\.2% in July 2026"),
    ("UK_UNEMPLOYMENT", "2026-05/07", "2026-09-15", 4.9, "%, age 16+, LFS",
     "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/september2026",
     r"unemployment rate for people aged 16 years and over was estimated at 4\.9% in May to July 2026"),
    ("UK_PAYE", "2026-08", "2026-09-15", 30.2, "million persons, provisional PAYE RTI",
     "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/september2026",
     r"early estimate of payrolled employees for August 2026.{0,240}?to 30\.2 million"),
)


def capture() -> dict:
    documents = {}
    rows = []
    for series_id, period, vintage, value, unit, url, pattern in RELEASES:
        if url not in documents:
            response = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            retain_response(response)
            plain = " ".join(lxml.html.fromstring(response.content).text_content().split())
            documents[url] = (plain, hashlib.sha256(response.content).hexdigest())
        text, digest = documents[url]
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            raise ValueError(f"Expected ONS statement missing or changed: {series_id}")
        rows.append({"country": "UK", "series_id": series_id, "period": period,
                     "release_vintage": vintage, "value": value, "unit": unit,
                     "source": "ONS", "source_url": url, "source_excerpt": match.group(0),
                     "html_sha256": digest})
    evidence = {"source_name": "Office for National Statistics",
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "method": "Exact statement in dated primary ONS bulletin; period and geography preserved",
                "observations": rows}
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    now = utc_now()
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        for row in rows:
            conn.execute(
                """INSERT INTO macro_release_vintages
                   (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                   VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                   DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                   source_url=excluded.source_url,received_at=excluded.received_at""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], now),
            )
    return {"observations": len(rows), "series": len(rows)}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
