"""Verify original ECB slide identities against both linked page and cover."""

import hashlib
import json
import re
from datetime import datetime

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_ecb_speech_pdfs import normalize
from scripts.source_review.verify_european_speech_sources import DESTINATION


def run():
    evidence = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in evidence["reviews"]}
    covers = json.loads(
        (ROOT / "data/audits/ecb_legacy_linked_pdf_covers_20260927.json").read_text()
    )
    results = []
    names = {
        "ecb.sp171123_1.fr.html": "Benoît Cœuré",
        "ecb.sp171123.en.html": "Peter Praet",
        "ecb.sp171109_1.en.html": "Sabine Lautenschläger",
    }
    archive = ROOT / "data/audits/ecb_speech_original_claims.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        for item in covers:
            row = dict(
                c.execute(
                    "SELECT * FROM central_bank_communications WHERE source_url=?",
                    (item["source_url"],),
                ).fetchone()
            )
            html_path = ROOT / item["html_path"]
            pdf_path = ROOT / item["pdf_path"]
            doc = lxml.html.fromstring(html_path.read_bytes())
            title = " ".join(
                " ".join(doc.xpath('//div[@class="title"]/h1')[0].itertext()).split()
            )
            subtitle = " ".join(
                " ".join(
                    doc.xpath('//h2[@class="ecb-pressContentSubtitle"]')[0].itertext()
                ).split()
            )
            name = names[item["source_url"].rsplit("/", 1)[-1]]
            date_match = re.search(r"(\d{1,2}) (?:November|novembre) (2017)", subtitle)
            if not date_match:
                raise ValueError("Explicit subtitle publication/event date absent")
            date = (
                datetime(int(date_match.group(2)), 11, int(date_match.group(1)))
                .date()
                .isoformat()
            )
            if normalize(name) not in normalize(subtitle) or normalize(
                name
            ) not in normalize(item["cover"]):
                raise ValueError("Speaker not independently confirmed")
            pdf_title = title.split(" (fiches")[0]
            if normalize(pdf_title) not in normalize(item["cover"]):
                raise ValueError("Linked PDF heading differs from primary-page title")
            if date != row["published_date"]:
                raise ValueError("Source publication date differs")
            excerpt = " ".join(item["cover"].split()[:20])
            check = dict(
                bank="ECB",
                date=date,
                speaker=name,
                title=title,
                source_url=item["source_url"],
                pdf_source_url=item["pdf_source_url"],
                summary="官方 PDF 封面節錄（僅身分核對，非發言摘要）：" + excerpt,
                original_excerpt=excerpt,
                source_section="Official primary-page publication metadata and named subtitle; linked PDF page 1 title/author",
                date_scope="Publication date from original ECB page; linked PDF is slide identity evidence",
                verification_scope="identity_and_cover_excerpt_only",
                response_sha256=hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
                local_source_path=str(pdf_path.relative_to(ROOT)),
                parent_source_path=str(html_path.relative_to(ROOT)),
                parent_response_sha256=hashlib.sha256(
                    html_path.read_bytes()
                ).hexdigest(),
                verified_at="2026-09-27",
            )
            if row["id"] not in ids:
                old["rows"].append(row)
                ids.add(row["id"])
            c.execute(
                "UPDATE central_bank_communications SET official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (name, title, check["summary"], utc_now(), row["id"]),
            )
            result = dict(
                bank="ECB",
                country="EA",
                id=row["id"],
                source_url=item["source_url"],
                status="verified_excerpt",
                check=check,
                checked_at=utc_now(),
            )
            prior[("EA", row["id"])] = result
            results.append(result)
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        evidence["reviews"] = list(prior.values())
        DESTINATION.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )
    return dict(verified=len(results), scope="primary metadata and linked cover only")


if __name__ == "__main__":
    print(run())
