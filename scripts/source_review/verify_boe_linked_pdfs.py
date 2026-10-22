"""Inspect PDF links on legacy BoE speech pages with no published HTML body."""

import hashlib
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import lxml.html
import requests
from pypdf import PdfReader

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_ecb_speech_pdfs import normalize
from scripts.source_review.verify_european_speech_sources import DESTINATION, DIRECTORY


def review(row):
    result = dict(
        id=row["id"],
        bank="BOE",
        country="UK",
        source_url=row["source_url"],
        checked_at=utc_now(),
    )
    try:
        r = requests.get(
            row["source_url"], headers={"User-Agent": "Mozilla/5.0"}, timeout=25
        )
        r.raise_for_status()
        d = lxml.html.fromstring(r.content)
        title = d.xpath('//h1[@itemprop="name"]')
        dates = d.xpath('//div[@class="published-date"]')
        if len(title) != 1 or len(dates) != 1:
            raise ValueError("Official page identity metadata absent")
        heading = " ".join(" ".join(title[0].itertext()).split())
        m = re.fullmatch(
            r"(.+?)\s*[−–-]\s*(?:speech|remarks|lecture|opening remarks|keynote address|slides|presentation) by (.+)",
            heading,
            re.I,
        )
        if not m:
            raise ValueError("Official heading does not identify one speaker")
        title, speaker = m.groups()
        date = datetime.strptime(
            " ".join(" ".join(dates[0].itertext()).split()).replace(
                "Published on ", ""
            ),
            "%d %B %Y",
        ).date()
        if date.isoformat() != row["published_date"]:
            raise ValueError(
                "Official page date differs from stored date: " + date.isoformat()
            )
        urls = {
            urljoin(row["source_url"], a.get("href"))
            for a in d.xpath('//a[contains(@href,".pdf")]')
        }
        urls = {
            u
            for u in urls
            if urlparse(u).netloc == "www.bankofengland.co.uk"
            and "/files/speech/" in urlparse(u).path
        }
        if len(urls) != 1:
            raise ValueError(
                "Official page has no unique linked speech PDF; a video or unpublished transcript cannot verify speech content"
            )
        pdf_url = next(iter(urls))
        p = requests.get(pdf_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        p.raise_for_status()
        if not p.content.startswith(b"%PDF"):
            raise ValueError("Linked official source is not a PDF")
        digest = hashlib.sha256(p.content).hexdigest()
        path = DIRECTORY / (digest + ".pdf")
        path.write_bytes(p.content)
        reader = PdfReader(io.BytesIO(p.content))
        text = " ".join((reader.pages[0].extract_text() or "").split())
        normalized = normalize(text)
        for label, value in [
            ("speaker", speaker),
            ("title", title),
            ("date", f"{date.day} {date:%B %Y}"),
        ]:
            if normalize(value) not in normalized:
                raise ValueError(
                    "Linked official PDF first page does not explicitly confirm "
                    + label
                )
        if len(text.split()) < 20:
            raise ValueError(
                "Official PDF first page lacks twenty words for a cover excerpt"
            )
        excerpt = " ".join(text.split()[:20])
        check = dict(
            bank="BOE",
            date=date.isoformat(),
            speaker=speaker,
            title=title,
            source_url=row["source_url"],
            pdf_source_url=pdf_url,
            summary="官方 PDF 封面節錄（僅身分核對，非發言摘要）：" + excerpt,
            original_excerpt=excerpt,
            source_section="Linked official PDF physical page 1; title, speaker and date only",
            verification_scope="identity_and_cover_excerpt_only",
            response_sha256=digest,
            local_source_path=str(path.relative_to(ROOT)),
            verified_at=datetime.now(timezone.utc).date().isoformat(),
        )
        result.update(status="verified_excerpt", check=check)
    except Exception as e:
        result.update(status="unverified", reason=f"{type(e).__name__}: {e}")
    return result


if __name__ == "__main__":
    previous = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in previous["reviews"]}
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as c:
        rows = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM central_bank_communications WHERE bank='BOE'"
            )
            if prior.get(("UK", r["id"]), {})
            .get("reason", "")
            .startswith("ValueError: Official page has neither")
        ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(review, rows))
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as c:
        archive = ROOT / "data/audits/boe_speech_original_claims.json"
        old = json.loads(archive.read_text())
        ids = {r["id"] for r in old["rows"]}
        for r in results:
            if r["status"] == "verified_excerpt" and r["id"] not in ids:
                old["rows"].append(
                    dict(
                        c.execute(
                            "SELECT * FROM central_bank_communications WHERE id=?",
                            (r["id"],),
                        ).fetchone()
                    )
                )
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        for r in results:
            if r["status"] == "verified_excerpt":
                x = r["check"]
                c.execute(
                    "UPDATE central_bank_communications SET official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                    (x["speaker"], x["title"], x["summary"], utc_now(), r["id"]),
                )
        prior.update({("UK", r["id"]): r for r in results})
        previous["reviews"] = list(prior.values())
        DESTINATION.write_text(
            json.dumps(previous, ensure_ascii=False, indent=2) + "\n"
        )
    print(
        dict(
            attempted=len(results),
            verified_identity=sum(r["status"] == "verified_excerpt" for r in results),
        )
    )
