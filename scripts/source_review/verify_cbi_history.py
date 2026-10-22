"""Install individually read CBI public historical releases from saved web captures."""

import hashlib
import json

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)

BASE = "https://www.cbi.org.uk/media-centre/articles/"
SPECS = [
    (
        "CBI_UK_INDUSTRIAL_ORDERS",
        "2026-05",
        "2026-05-21",
        -41,
        "manufacturing-order-books-at-their-weakest-since-2020-cbi-industrial-trends-survey-may-2026/",
        "cbi_web_capture_20260927.json",
        "Total order books",
        "(-41%, from -38% in April)",
    ),
    (
        "CBI_UK_OUTPUT_EXPECTATIONS",
        "2026-05",
        "2026-05-21",
        -13,
        "manufacturing-order-books-at-their-weakest-since-2020-cbi-industrial-trends-survey-may-2026/",
        "cbi_web_capture_20260927.json",
        "Expected production over next three months",
        "three months to August (-13%)",
    ),
    (
        "CBI_UK_INDUSTRIAL_ORDERS",
        "2026-06",
        "2026-06-23",
        -45,
        "manufacturing-order-books-sink-to-a-six-year-low-cbi-industrial-trends-survey/",
        "cbi_web_capture_20260927.json",
        "Total order books",
        "(-45%, from -41% in May)",
    ),
    (
        "CBI_UK_OUTPUT_EXPECTATIONS",
        "2026-06",
        "2026-06-23",
        -31,
        "manufacturing-order-books-sink-to-a-six-year-low-cbi-industrial-trends-survey/",
        "cbi_web_capture_20260927.json",
        "Expected production over next three months",
        "three months to September (-31%)",
    ),
    (
        "CBI_UK_OUTPUT_EXPECTATIONS",
        "2026-07",
        "2026-07-23",
        -30,
        "orders-fall-as-manufacturers-struggle-to-absorb-cost-pressures-cbi-industrial-trends-survey/",
        "cbi_web_capture_20260927.json",
        "Expected production over next three months",
        "three months to October (-30%)",
    ),
    (
        "CBI_UK_INDUSTRIAL_ORDERS",
        "2026-07",
        "2026-08-20",
        -45,
        "manufacturing-order-books-improve-cbi-industrial-trends-survey-aug-2026/",
        "cbi_august_web_capture_20260927.json",
        "July total order books explicitly repeated in August release",
        "from -45% in July",
    ),
    (
        "CBI_UK_DISTRIBUTIVE_TRADES",
        "2026-04",
        "2026-04-27",
        -68,
        "retail-conditions-darken-in-april-cbi-distributive-trades-survey/",
        "cbi_web_details_20260927.json",
        "Retail sales volumes compared with a year ago",
        "weighted balance of -68% from -52% in March",
    ),
    (
        "CBI_UK_DISTRIBUTIVE_TRADES",
        "2026-06",
        "2026-06-25",
        -54,
        "retail-sales-slump-deepens-in-june-2026-cbi-distributive-trades-survey/",
        "cbi_web_details_20260927.json",
        "Retail sales volumes compared with a year ago",
        "(-54% from -46% in May)",
    ),
    (
        "CBI_UK_DISTRIBUTIVE_TRADES",
        "2026-07",
        "2026-07-27",
        -26,
        "retail-sales-decline-slows-in-july-cbi-distributive-trades-survey/",
        "cbi_web_details_20260927.json",
        "Retail sales volumes compared with a year ago",
        "weighted balance of -26% from -54% in June",
    ),
    (
        "CBI_UK_BUSINESS_OPTIMISM",
        "2026-Q2",
        "2026-04-23",
        -65,
        "manufacturing-sentiment-tumbles-as-output-and-orders-decline-cbi-industrial-trends-survey/",
        "cbi_web_details_20260927.json",
        "Business situation optimism; quarterly April survey, not export optimism",
        "weighted balance of -65%",
    ),
]


def parse():
    rows = []
    for sid, period, vintage, value, slug, filename, definition, fragment in SPECS:
        raw = (ROOT / "data/official_sources" / filename).read_bytes()
        capture = json.loads(raw)
        plain = " ".join(capture.split())
        fragment = " ".join(fragment.split())
        if BASE + slug not in capture or fragment not in plain:
            raise ValueError(
                "Saved primary web capture does not contain reviewed URL/observation: "
                + sid
                + period
            )
        rows.append(
            dict(
                country="UK",
                series_id=sid,
                period=period,
                release_vintage=vintage,
                value=value,
                unit="balance",
                source="CBI public release",
                source_url=BASE + slug,
                definition=definition
                + "; weighted survey balance, percentage points; not a percentage change in output/sales",
                reviewed_excerpt=fragment,
                response_sha256=hashlib.sha256(raw).hexdigest(),
                local_source_path="data/official_sources/" + filename,
                review_method="Official source page opened and read through web tool; local HTTP is 403; exact measure and period reviewed individually",
                verified_at="2026-09-27",
            )
        )
    return rows


if __name__ == "__main__":
    rows = parse()
    p = ROOT / "data/official_sources/reviewed_numeric_cbi_history_20260927.json"
    p.write_text(
        json.dumps(
            dict(source_name="Confederation of British Industry", observations=rows),
            indent=2,
        )
        + "\n"
    )
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as c:
        old = []
        for r in rows:
            old.extend(
                dict(x)
                for x in c.execute(
                    "SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period=?",
                    (r["series_id"], r["period"]),
                )
            )
        archive = ROOT / "data/audits/cbi_history_originals_20260927.json"
        if not archive.exists():
            archive.write_text(json.dumps(dict(old_rows=old), indent=2) + "\n")
        for r in rows:
            c.execute(
                "DELETE FROM macro_release_vintages WHERE series_id=? AND reference_period=?",
                (r["series_id"], r["period"]),
            )
            c.execute(
                "INSERT INTO macro_release_vintages(series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    r["series_id"],
                    r["period"],
                    r["release_vintage"],
                    r["value"],
                    r["unit"],
                    r["source"],
                    r["source_url"],
                    utc_now(),
                ),
            )
        config = json.loads(MACRO_DETAIL_PATH.read_text())
        market = next(m for m in config["markets"] if m["code"] == "UK")
        for d in market["dimensions"].values():
            for i in d.get("indicators", []):
                if not i.get("series_id", "").startswith("CBI_"):
                    continue
                points = [
                    dict(x)
                    for x in c.execute(
                        "SELECT reference_period,value,source_url FROM macro_release_vintages WHERE series_id=? ORDER BY reference_period",
                        (i["series_id"],),
                    )
                ]
                i["history_12m"] = [
                    dict(
                        period=x["reference_period"],
                        value=x["value"],
                        source_url=x["source_url"],
                    )
                    for x in points[-12:]
                ]
        MACRO_DETAIL_PATH.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        )
    print(dict(verified=len(rows)))
