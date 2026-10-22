"""Open every official signal source; identity checks never verify a stance."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.official_downloads import fetch_official_document
from scripts.source_review.verify_european_speech_sources import (
    extract as extract_europe,
)
from scripts.source_review.verify_fed_speech_sources import extract as extract_fed

DIRECTORY = ROOT / "data/official_sources/profile_pages"


def review(row):
    result = dict(
        country=row["country"],
        id=row["id"],
        bank=row["bank"],
        speaker=row["name"],
        date=row["evidence_date"],
        source_url=row["source_url"],
        original_signal=row["signal"],
        original_stance=row["stance"],
        checked_at=utc_now(),
        status="unverified",
    )
    try:
        u = row["source_url"]
        host = urlparse(u).netloc
        if host == "www.ecb.europa.eu":
            existing = json.loads(
                (
                    ROOT / "data/official_sources/european_speech_reviews.json"
                ).read_text()
            )["reviews"]
            matches = [
                r["check"]
                for r in existing
                if r["source_url"] == u and r["status"] == "verified_excerpt"
            ]
            if matches:
                check = matches[0]
            else:
                content = fetch_official_document(u)
                path = DIRECTORY / (
                    hashlib.sha256(content).hexdigest()
                    + (".pdf" if content.startswith(b"%PDF") else ".html")
                )
                path.write_bytes(content)
                if content.startswith(b"%PDF"):
                    raise ValueError(
                        "Official PDF identity has not matched stored speaker/date"
                    )
                check = extract_europe(content, u, "ECB")
        else:
            response = requests.get(
                u, headers={"User-Agent": "Mozilla/5.0"}, timeout=25
            )
            response.raise_for_status()
            content = response.content
            path = DIRECTORY / (hashlib.sha256(content).hexdigest() + ".html")
            path.write_bytes(content)
            if host == "www.federalreserve.gov":
                check = extract_fed(content, u)
            elif host == "www.bankofengland.co.uk":
                check = extract_europe(content, u, "BOE")
            else:
                raise ValueError(
                    "Source opened but has no reviewed speaker/date parser; generic index or regional-bank page needs exact statement identification"
                )
        result["official_metadata"] = {
            k: check[k] for k in ["speaker", "date", "title", "source_url"]
        }
        result["original_excerpt"] = check["original_excerpt"]
        reasons = []
        if check["speaker"] != row["name"]:
            reasons.append(
                "來源明示講者為 "
                + check["speaker"]
                + "，與本筆官員 "
                + row["name"]
                + " 不一致"
            )
        if check["date"] != row["evidence_date"]:
            reasons.append(
                "官方原文日期 "
                + check["date"]
                + " 與記錄日期 "
                + row["evidence_date"]
                + " 不一致"
            )
        reasons.append(
            "既有中文官員訊號及 "
            + row["stance"]
            + " 分類沒有逐句引用依據；原文節錄或身分匹配不能證明此立場"
        )
        result["reason"] = "；".join(reasons)
    except Exception as e:
        result["reason"] = f"{type(e).__name__}: {e}；官員訊號仍無可逐句核對的原文依據"
    return result


if __name__ == "__main__":
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    rows = []
    for country in ["US", "UK", "EA"]:
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as c:
            rows.extend(
                dict(r, country=country)
                for r in c.execute("SELECT * FROM central_bank_officials")
            )
    with ThreadPoolExecutor(max_workers=3) as pool:
        reviews = list(pool.map(review, rows))
    p = ROOT / "data/official_sources/official_profile_source_reviews_20260927.json"
    p.write_text(json.dumps(dict(reviews=reviews), ensure_ascii=False, indent=2) + "\n")
    print(
        dict(
            reviewed=len(reviews),
            verified_stances=0,
            identity_conflicts=sum("不一致" in r["reason"] for r in reviews),
        )
    )
