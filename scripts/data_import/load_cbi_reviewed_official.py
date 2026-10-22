"""Store individually reviewed values from public CBI release pages.

CBI returns HTTP 403 to the local automated downloader. These seven facts
were checked against the linked public release text on 2026-09-25; this is a
reviewed snapshot, not an unattended CBI crawler.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

DESTINATION = ROOT / "data" / "official_sources" / "cbi_reviewed_20260925.json"
ITS_AUG = "https://www.cbi.org.uk/media-centre/articles/manufacturing-order-books-improve-cbi-industrial-trends-survey-aug-2026/"
ITS_SEP = "https://www.cbi.org.uk/media-centre/articles/order-books-strengthen-and-output-decline-eases-cbi-industrial-trends/"
DTS_AUG = "https://www.cbi.org.uk/media-centre/articles/hot-weather-cool-sales-retail-activity-slumps-in-august-cbi-distributive-trades-survey/"
DTS_SEP = "https://www.cbi.org.uk/media-centre/articles/retail-conditions-deteriorate-further-in-september-2026-cbi-distributive-trades-survey/"
ITS_JUL = "https://www.cbi.org.uk/media-centre/articles/orders-fall-as-manufacturers-struggle-to-absorb-cost-pressures-cbi-industrial-trends-survey/"
CHECKED = (
    ("CBI_UK_INDUSTRIAL_ORDERS", "2026-08", "2026-08-20", -25.0, ITS_AUG, "Total order books below normal in August (-25%)"),
    ("CBI_UK_OUTPUT_EXPECTATIONS", "2026-08", "2026-08-20", -7.0, ITS_AUG, "Expected output in three months to November (-7%)"),
    ("CBI_UK_DISTRIBUTIVE_TRADES", "2026-08", "2026-08-26", -48.0, DTS_AUG, "August retail sales volume weighted balance (-48%)"),
    ("CBI_UK_BUSINESS_OPTIMISM", "2026-Q3", "2026-07-23", -36.0, ITS_JUL, "July business situation optimism weighted balance (-36%)"),
    ("CBI_UK_INDUSTRIAL_ORDERS", "2026-09", "2026-09-22", -9.0, ITS_SEP, "Total order books below normal in September (-9%)"),
    ("CBI_UK_OUTPUT_EXPECTATIONS", "2026-09", "2026-09-22", -6.0, ITS_SEP, "Expected output in three months to December (-6%)"),
    ("CBI_UK_DISTRIBUTIVE_TRADES", "2026-09", "2026-09-24", -55.0, DTS_SEP, "September retail sales volume weighted balance (-55%)"),
)


def capture() -> dict:
    rows = [{"country": "UK", "series_id": series_id, "period": period,
             "release_vintage": vintage, "value": value, "unit": "balance",
             "source": "CBI public release", "source_url": url, "reviewed_excerpt": excerpt,
             "review_method": "CBI public release page read individually; local direct HTTP returned 403"}
            for series_id, period, vintage, value, url, excerpt in CHECKED]
    evidence = {"source_name": "Confederation of British Industry",
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
                "method": "Manual comparison of period, survey measure and weighted balance on official public release",
                "observations": rows}
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        for row in rows:
            conn.execute("""INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                source_url=excluded.source_url,received_at=excluded.received_at""",
                (row["series_id"], row["period"], row["release_vintage"], row["value"],
                 row["unit"], row["source"], row["source_url"], utc_now()))
    return {"observations": len(rows), "series": 4}


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False))
