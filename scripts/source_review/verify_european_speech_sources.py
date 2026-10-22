"""Verify dedicated BoE/ECB speech metadata and bounded official excerpts."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.official_downloads import fetch_official_document

DIRECTORY = ROOT / "data/official_sources/european_speech_pages"
DESTINATION = ROOT / "data/official_sources/european_speech_reviews.json"


def extract(content, url, bank):
    doc = lxml.html.fromstring(content)
    if any(
        "access denied" in " ".join(h.itertext()).lower() for h in doc.xpath("//h1")
    ):
        raise ValueError(
            "Official website returned Access Denied instead of speech content"
        )
    if bank == "BOE":
        if urlparse(url).netloc != "www.bankofengland.co.uk" or not urlparse(
            url
        ).path.startswith("/speech/"):
            raise ValueError("Not a dedicated official BoE speech")
        title_nodes = doc.xpath('//h1[@itemprop="name"]')
        dates = doc.xpath('//div[@class="published-date"]')
        if len(title_nodes) != 1 or len(dates) != 1:
            raise ValueError("BoE title/date metadata ambiguous")
        heading = " ".join(" ".join(title_nodes[0].itertext()).split())
        match = re.fullmatch(
            r"(.+?)\s*[−–-]\s*(?:speech|remarks|lecture|opening remarks|keynote address|slides|presentation) by (.+)",
            heading,
            re.I,
        )
        if not match:
            raise ValueError("Official heading does not identify one speech speaker")
        title, speaker = match.groups()
        date_text = (
            " ".join(" ".join(dates[0].itertext()).split())
            .replace("Published on ", "")
            .strip()
        )
        date = datetime.strptime(date_text, "%d %B %Y").date().isoformat()
        hero = doc.xpath('//div[@class="hero-paragraph"]')
        headings = doc.xpath(
            '//section[@class="page-section"]/h2[normalize-space(.)="Speech"]'
        )
        if len(headings) != 1 and len(hero) != 1:
            raise ValueError(
                "Official page has neither a published speech body nor an official introduction"
            )
        paragraphs = ([hero[0]] if len(hero) == 1 else []) + (
            headings[0].getparent().xpath("./p") if len(headings) == 1 else []
        )
    elif bank == "ECB":
        if urlparse(url).netloc != "www.ecb.europa.eu" or not urlparse(
            url
        ).path.startswith(("/press/key/", "/press/press_conference/")):
            raise ValueError("Not a dedicated official ECB speech/interview page")
        heading = doc.xpath('//div[@class="title"]/h1')
        subtitles = doc.xpath('//h2[@class="ecb-pressContentSubtitle"]')
        dates = doc.xpath('//*[@class="ecb-publicationDate"]')
        if len(heading) != 1 or len(subtitles) != 1 or len(dates) > 1:
            raise ValueError("ECB title/speaker/date metadata ambiguous")
        title = " ".join(" ".join(heading[0].itertext()).split())
        subtitle = " ".join(" ".join(subtitles[0].itertext()).split())
        if urlparse(url).path.startswith("/press/press_conference/"):
            joint = re.fullmatch(
                r"(.+, President of the ECB,\s*.+, Vice-President of the ECB)(?:,\s*[^,]+,\s*\d{1,2} [A-Za-z]+ \d{4})?",
                subtitle,
            )
            if not joint:
                raise ValueError("ECB joint speaker credits ambiguous")
            speaker = joint.group(1)
        else:
            match = re.search(r"^Conversation between ([^,]+),", subtitle) or re.search(
                r"(?:by|with|par) ([^,]+),", subtitle
            )
            if (
                not match
                and title.upper() == "PRESS CONFERENCE"
                and re.fullmatch(
                    r".+, President of the ECB, .+, Member of the Executive Board of the ECB",
                    subtitle,
                )
            ):
                speaker = subtitle
            elif not match:
                raise ValueError("ECB subtitle does not identify one speaker")
            else:
                speaker = match.group(1)
            credits = doc.xpath('//div[@class="author-details"]/div[@class="name"]')
            if len(credits) == 1:
                credited = " ".join(" ".join(credits[0].itertext()).split())
                named = re.sub(r"^(?:Mr|Ms|Mrs|Dr)\.?\s+", "", speaker)
                if named == credited or (
                    named.split()[-1] == credited.split()[-1]
                    and speaker.startswith(("Mr ", "Ms ", "Mrs ", "Dr "))
                ):
                    speaker = credited
                elif "Conversation between" in subtitle and speaker != credited:
                    raise ValueError(
                        "Conversation speaker disagrees with explicit author credit"
                    )
        # Older joint introductory statements print the date in their speaker subtitle.
        date_text = " ".join(dates[0].itertext()) if dates else subtitle
        date_match = re.search(r"(\d{1,2} [A-Za-z]+ \d{4})", date_text)
        if not date_match:
            first_paragraphs = subtitles[0].getparent().xpath("./p")
            if first_paragraphs:
                first_text = " ".join(" ".join(first_paragraphs[0].itertext()).split())
                # A short standalone place/date line is metadata; dates in
                # substantive prose, a URL or the site navigation are not.
                if len(first_text.split()) <= 8:
                    date_match = re.search(r"(\d{1,2} [A-Za-z]+ \d{4})", first_text)
        if not date_match:
            published = doc.xpath('//meta[@property="article:published_time"]/@content')
            if len(published) != 1:
                raise ValueError("ECB publication date absent")
            date = datetime.strptime(published[0], "%Y-%m-%d").date().isoformat()
        else:
            date = datetime.strptime(date_match.group(1), "%d %B %Y").date().isoformat()
        paragraphs = [
            p
            for p in subtitles[0].getparent().xpath("./p")
            if p.get("class") != "ecb-publicationDate"
        ]
        if not paragraphs:
            # Older press conferences put introductory paragraphs in the next
            # section. Never read the Q&A section or navigation as the statement.
            following = subtitles[0].getparent().getnext()
            if following is not None and following.get("class") == "ecb-pressCategory":
                following = following.getnext()
            if (
                following is not None
                and following.get("class") == "section"
                and not following.xpath('.//*[@id="qa"]')
            ):
                paragraphs = following.xpath("./p")
    else:
        raise ValueError("Unsupported source bank")
    selected = []
    interview = bank == "ECB" and bool(
        re.search(r"^Conversation between|Transcript of Q&A|^Interview", subtitle, re.I)
    )
    for p in paragraphs:
        if (
            interview
            and p.xpath("./strong")
            and not "".join(p.xpath("./text()")).strip()
        ):
            continue

        words = " ".join(" ".join(p.itertext()).split()).split()
        if len(words) >= 20 and not re.search(
            r"to be published|will be published", " ".join(words), re.I
        ):
            selected.append(words)
    if not selected:
        raise ValueError("No published original paragraph available")
    excerpt = " ".join(selected[0][:20])
    introduction_only = (
        bank == "BOE"
        and len(hero) == 1
        and excerpt in " ".join(" ".join(hero[0].itertext()).split())
    )
    return dict(
        bank=bank,
        date=date,
        speaker=speaker,
        title=title,
        source_url=url,
        summary=(
            "官方頁面介紹節錄（非官員發言摘要）："
            if introduction_only
            else "官方原文節錄（非全文摘要）："
        )
        + excerpt,
        original_excerpt=excerpt,
        verification_scope=(
            "official_page_description_only"
            if introduction_only
            else "displayed_excerpt_only"
        ),
        source_section=(
            "Official named answer in Q&A; interviewer questions excluded; 20-word excerpt"
            if interview
            else "Official hero paragraph or speech body; 20-word excerpt"
        ),
        response_sha256=hashlib.sha256(content).hexdigest(),
        verified_at=datetime.now(timezone.utc).date().isoformat(),
    )


def review(row):
    result = dict(
        id=row["id"],
        bank=row["bank"],
        country=row["country"],
        source_url=row["source_url"],
        checked_at=utc_now(),
    )
    try:
        domain = {"BOE": "www.bankofengland.co.uk", "ECB": "www.ecb.europa.eu"}[
            row["bank"]
        ]
        if urlparse(row["source_url"]).netloc != domain:
            raise ValueError("Origin is not the expected official bank")
        if row["source_url"].endswith(".pdf"):
            raise ValueError("PDF source requires separate page/date/speaker review")
        content = fetch_official_document(row["source_url"])
        check = extract(content, row["source_url"], row["bank"])
        check["date_corrected"] = check["date"] != row["published_date"]
        check["speaker_corrected"] = check["speaker"] != row["official_name"]
        path = DIRECTORY / (check["response_sha256"] + ".html")
        path.write_bytes(content)
        check["local_source_path"] = str(path.relative_to(ROOT))
        result.update(status="verified_excerpt", check=check)
    except Exception as exc:
        result.update(status="unverified", reason=f"{type(exc).__name__}: {exc}")
    return result


def run(bank, limit=50, retry_unverified=False):
    country = {"BOE": "UK", "ECB": "EA"}[bank]
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    previous = (
        json.loads(DESTINATION.read_text()) if DESTINATION.exists() else {"reviews": []}
    )
    prior = {(r["country"], r["id"]): r for r in previous["reviews"]}
    with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
        candidates = [
            dict(r, country=country)
            for r in conn.execute(
                "SELECT * FROM central_bank_communications WHERE bank=? ORDER BY published_date DESC",
                (bank,),
            )
            if (
                (country, r["id"]) not in prior
                or (
                    retry_unverified
                    and prior[(country, r["id"])]["status"] == "unverified"
                )
            )
            and r["published_date"] not in {"2026-09-23", "2026-09-24", "2026-09-17"}
        ][:limit]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(review, candidates))
    successful = [r for r in results if r["status"] == "verified_excerpt"]
    with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
        old = [
            dict(
                conn.execute(
                    "SELECT * FROM central_bank_communications WHERE id=?", (r["id"],)
                ).fetchone()
            )
            for r in successful
        ]
        archive = ROOT / f"data/audits/{bank.lower()}_speech_original_claims.json"
        previous_claims = (
            json.loads(archive.read_text()) if archive.exists() else {"rows": []}
        )
        ids = {r["id"] for r in previous_claims["rows"]}
        previous_claims["rows"].extend(r for r in old if r["id"] not in ids)
        archive.write_text(
            json.dumps(previous_claims, ensure_ascii=False, indent=2) + "\n"
        )
        for result in successful:
            c = result["check"]
            conn.execute(
                "UPDATE central_bank_communications SET published_date=?,official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (
                    c["date"],
                    c["speaker"],
                    c["title"],
                    c["summary"],
                    utc_now(),
                    result["id"],
                ),
            )
        prior.update({(r["country"], r["id"]): r for r in results})
        DESTINATION.write_text(
            json.dumps(
                dict(
                    review_method="Exact official metadata and displayed excerpt only; no stance inference",
                    reviews=list(prior.values()),
                ),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    return dict(
        bank=bank,
        attempted=len(results),
        verified_excerpts=len(successful),
        unverified=len(results) - len(successful),
        total_reviewed=len(prior),
    )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("bank", choices=["BOE", "ECB"])
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--retry-unverified", action="store_true")
    a = p.parse_args()
    print(run(a.bank, a.limit, a.retry_unverified))
