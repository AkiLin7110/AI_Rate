"""Verify exact Fed speech metadata and a bounded verbatim passage; no stance inference."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

import lxml.html
import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

DIRECTORY = ROOT / "data/official_sources/fed_speech_pages"
DESTINATION = ROOT / "data/official_sources/fed_speech_reviews.json"


def extract(content, url):
    if urlparse(url).netloc != "www.federalreserve.gov" or not re.fullmatch(
        r"/newsevents/speech/[a-z]+\d{8}[a-z]?\.htm", urlparse(url).path
    ):
        raise ValueError("Source is not a dedicated official Fed speech page")
    doc = lxml.html.fromstring(content)

    def one(xpath):
        nodes = doc.xpath(xpath)
        if len(nodes) != 1:
            raise ValueError("Official speech metadata ambiguous: " + xpath)
        return " ".join(" ".join(nodes[0].itertext()).split())

    date = (
        datetime.strptime(one('//p[@class="article__time"]'), "%B %d, %Y")
        .date()
        .isoformat()
    )
    title = one('//h3[@class="title"]')
    speaker_with_role = one('//p[@class="speaker"]')
    speaker = re.sub(
        r"^(Vice Chair for Supervision|Vice Chairman|Vice Chair|Chairman|Chair|Governor)\s+",
        "",
        speaker_with_role,
    )
    if not speaker or speaker == speaker_with_role:
        raise ValueError("Unrecognized official speaker role")
    # Fed uses this container for the speech body, separate from site navigation.
    bodies = doc.xpath('//div[@class="col-xs-12 col-sm-8 col-md-8"]')
    paragraphs = []
    for body in bodies:
        for node in body.xpath(".//p"):
            if node.xpath(".//a[@name]") or node.get("class") in {
                "speaker",
                "article__time",
                "location",
            }:
                continue
            words = " ".join(" ".join(node.itertext()).split()).split()
            if (
                len(words) >= 20
                and not words[0].isdigit()
                and "Return to text" not in " ".join(words)
            ):
                paragraphs.append(words)
    if not paragraphs:
        raise ValueError("No substantive official speech paragraph found")
    words = next(
        (
            words
            for words in paragraphs
            if not re.match(
                r"^(Thank|Good|It is|I am (deeply|delighted|pleased))", " ".join(words)
            )
        ),
        paragraphs[0],
    )
    excerpt = " ".join(words[:20])
    return dict(
        bank="FED",
        date=date,
        speaker=speaker,
        title=title,
        source_url=url,
        summary="官方原文節錄（非全文摘要）：" + excerpt,
        original_excerpt=excerpt,
        source_section="Speech body; beginning of selected paragraph; 20-word excerpt",
        response_sha256=hashlib.sha256(content).hexdigest(),
        speaker_with_role=speaker_with_role,
        verified_at=datetime.now(timezone.utc).date().isoformat(),
    )


def review(row):
    result = dict(id=row["id"], source_url=row["source_url"], checked_at=utc_now())
    try:
        if urlparse(row["source_url"]).netloc != "www.federalreserve.gov":
            raise ValueError("Non-Fed origin")
        response = requests.get(
            row["source_url"], headers={"User-Agent": "Mozilla/5.0"}, timeout=20
        )
        response.raise_for_status()
        check = extract(response.content, response.url)
        # Publication date and identity must match before replacing an existing claim.
        if check["date"] != row["published_date"]:
            raise ValueError(
                "Official date differs from database date: " + check["date"]
            )
        check["speaker_corrected"] = check["speaker"] != row["official_name"]
        path = DIRECTORY / (check["response_sha256"] + ".html")
        path.write_bytes(response.content)
        check["local_source_path"] = str(path.relative_to(ROOT))
        result.update(status="verified_excerpt", check=check)
    except Exception as exc:
        result.update(status="unverified", reason=f"{type(exc).__name__}: {exc}")
    return result


def run(limit=50, retry_unverified=False):
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    previous = (
        json.loads(DESTINATION.read_text()) if DESTINATION.exists() else {"reviews": []}
    )
    prior = {r["id"]: r for r in previous["reviews"]}
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        candidates = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM central_bank_communications WHERE source_url LIKE 'https://www.federalreserve.gov/newsevents/speech/%' ORDER BY published_date DESC"
            )
            if r["id"] not in prior
            or (retry_unverified and prior[r["id"]]["status"] == "unverified")
        ][:limit]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(review, candidates))
    successful = [r for r in results if r["status"] == "verified_excerpt"]
    with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
        originals = [
            dict(
                conn.execute(
                    "SELECT * FROM central_bank_communications WHERE id=?", (r["id"],)
                ).fetchone()
            )
            for r in successful
        ]
        archive = ROOT / "data/audits/fed_speech_original_claims.json"
        old = json.loads(archive.read_text()) if archive.exists() else {"rows": []}
        ids = {r["id"] for r in old["rows"]}
        old["rows"].extend(r for r in originals if r["id"] not in ids)
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        for result in successful:
            check = result["check"]
            conn.execute(
                "UPDATE central_bank_communications SET official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (
                    check["speaker"],
                    check["title"],
                    check["summary"],
                    utc_now(),
                    result["id"],
                ),
            )
        prior.update({r["id"]: r for r in results})
        DESTINATION.write_text(
            json.dumps(
                dict(
                    review_method="Exact official speech metadata and 20-word original excerpt; no whole-speech conclusion or policy stance classification",
                    reviews=list(prior.values()),
                ),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    return dict(
        attempted=len(results),
        verified_excerpts=len(successful),
        unverified=len(results) - len(successful),
        total_reviewed=len(prior),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--retry-unverified", action="store_true")
    args = parser.parse_args()
    print(run(args.limit, args.retry_unverified))
