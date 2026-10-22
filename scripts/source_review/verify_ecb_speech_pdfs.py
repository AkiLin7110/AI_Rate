"""Verify literal identity/date/title on ECB PDF cover; no speech stance inference."""

import hashlib
import io
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from pypdf import PdfReader

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from backend.validation.official_downloads import fetch_official_document
from scripts.source_review.verify_european_speech_sources import DESTINATION, DIRECTORY


def normalize(text):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", text)).casefold()


def extract(content, row):
    reader = PdfReader(io.BytesIO(content))
    page = reader.pages[0].extract_text() or ""
    clean = " ".join(page.split())
    normal = normalize(clean)
    for field in ["official_name", "title"]:
        if not row[field] or normalize(row[field]) not in normal:
            raise ValueError("Official PDF cover does not literally confirm " + field)
    date = datetime.strptime(row["published_date"], "%Y-%m-%d")
    date_text = f"{date.day} {date:%B %Y}"
    alternatives = [
        date_text,
        date.strftime("%d/%m/%Y"),
        f"{date.day}/{date.month}/{date.year}",
    ]
    if not any(normalize(t) in normal for t in alternatives):
        raise ValueError("Official PDF cover does not confirm stored date")
    # This excerpt is explicitly a cover excerpt, not the speech or a chart interpretation.
    clean = re.sub(r"^www\.ecb\.europa\.eu\s*©\s*", "", clean)
    words = clean.split()
    if not words:
        raise ValueError("PDF cover has no extractable text")
    excerpt = " ".join(words[:20])
    digest = hashlib.sha256(content).hexdigest()
    return dict(
        bank="ECB",
        date=row["published_date"],
        speaker=row["official_name"],
        title=row["title"],
        source_url=row["source_url"],
        summary="官方 PDF 封面節錄（僅身分核對，非發言摘要）：" + excerpt,
        original_excerpt=excerpt,
        source_section="Official PDF physical page 1 cover; title, speaker and date only",
        response_sha256=digest,
        verified_at=datetime.now(timezone.utc).date().isoformat(),
        local_source_path=str((DIRECTORY / (digest + ".pdf")).relative_to(ROOT)),
        verification_scope="identity_and_cover_excerpt_only",
    )


def review(row):
    result = dict(
        id=row["id"],
        bank="ECB",
        country="EA",
        source_url=row["source_url"],
        checked_at=utc_now(),
    )
    try:
        content = fetch_official_document(row["source_url"])
        if not content.startswith(b"%PDF"):
            raise ValueError("Official URL did not return a PDF")
        digest = hashlib.sha256(content).hexdigest()
        path = DIRECTORY / (digest + ".pdf")
        path.write_bytes(content)
        result.update(status="verified_excerpt", check=extract(content, row))
    except Exception as exc:
        result.update(status="unverified", reason=f"{type(exc).__name__}: {exc}")
    return result


def run():
    previous = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in previous["reviews"]}
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM central_bank_communications WHERE source_url LIKE 'https://www.ecb.europa.eu/press/key/%.pdf'"
            )
        ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(review, rows))
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        archive = ROOT / "data/audits/ecb_speech_original_claims.json"
        old = json.loads(archive.read_text())
        ids = {r["id"] for r in old["rows"]}
        for result in results:
            if result["status"] != "verified_excerpt":
                continue
            c = result["check"]
            if result["id"] not in ids:
                old["rows"].append(
                    dict(
                        conn.execute(
                            "SELECT * FROM central_bank_communications WHERE id=?",
                            (result["id"],),
                        ).fetchone()
                    )
                )
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        for result in results:
            if result["status"] == "verified_excerpt":
                c = result["check"]
                conn.execute(
                    "UPDATE central_bank_communications SET summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                    (c["summary"], utc_now(), result["id"]),
                )
        prior.update({("EA", r["id"]): r for r in results})
        previous["reviews"] = list(prior.values())
        DESTINATION.write_text(
            json.dumps(previous, ensure_ascii=False, indent=2) + "\n"
        )
    return dict(
        attempted=len(results),
        verified_identity=sum(r["status"] == "verified_excerpt" for r in results),
    )


if __name__ == "__main__":
    print(run())
