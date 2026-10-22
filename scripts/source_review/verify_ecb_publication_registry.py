"""Resolve unsigned ECB slide covers against exact official publication records."""

import hashlib
import json
from datetime import datetime, timezone

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_ecb_speech_pdfs import normalize
from scripts.source_review.verify_european_speech_sources import DESTINATION

BASE = "https://www.ecb.europa.eu/foedb/dbs/foedb/publications.en/1790347925/h239FXH5/"
CHUNKS = {
    "b1d33dc78fd2a1a959223382564d35d79bf10035627d03c51986622805fc7acc": 1,
    "4dc9cd68d623ed168c4dbf2f5412082d08c90174cbc7d683b7e3ebbdd58fa09c": 2,
    "df67bfff65f95cffbe0724e0db29da5f59d4ea78a461039dece9b0f691d1487b": 3,
}
HEADER = [
    "id",
    "pub_timestamp",
    "year",
    "issue_number",
    "type",
    "JEL_Code",
    "Taxonomy",
    "boardmember",
    "Authors",
    "documentTypes",
    "publicationProperties",
    "childrenPublication",
    "relatedPublications",
]


def run():
    covers = json.loads(
        (ROOT / "data/audits/ecb_remaining_pdf_covers_20260927.json").read_text()
    )
    cover_lookup = {r["url"]: r for r in covers}
    evidence = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in evidence["reviews"]}
    archive = ROOT / "data/audits/ecb_speech_original_claims.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    results = []
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        for digest, chunk in CHUNKS.items():
            path = (
                ROOT
                / "data/official_sources"
                / ("ecb_publications_" + digest + ".json")
            )
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Registry raw hash mismatch")
            flat = json.loads(path.read_text())
            for i in range(0, len(flat), len(HEADER)):
                record = dict(zip(HEADER, flat[i : i + len(HEADER)]))
                urls = record["documentTypes"] or []
                target = next(
                    (
                        u
                        for u in urls
                        if any(
                            t in u for t in ("bc724e42c1", "3336189bc9", "408eabd85f")
                        )
                    ),
                    None,
                )
                if not target:
                    continue
                url = "https://www.ecb.europa.eu" + target
                row = dict(
                    c.execute(
                        "SELECT * FROM central_bank_communications WHERE source_url=?",
                        (url,),
                    ).fetchone()
                )
                cover = cover_lookup[url]
                pdf_path = ROOT / cover["path"]
                title = record["publicationProperties"]["Title"]
                name = record["boardmember"]
                date = (
                    datetime.fromtimestamp(record["pub_timestamp"], timezone.utc)
                    .date()
                    .isoformat()
                )
                subtitle = " ".join(record["publicationProperties"]["Subtitle"])
                if (
                    name != "Luis de Guindos"
                    or "Presentation slides by Luis de Guindos" not in subtitle
                    or date != row["published_date"]
                ):
                    raise ValueError("Exact registry identity does not match")
                if normalize(title) not in normalize(cover["cover"]):
                    raise ValueError("Registry title differs from PDF cover")
                excerpt = " ".join(cover["cover"].split()[:20])
                check = dict(
                    bank="ECB",
                    date=date,
                    speaker=name,
                    title=title,
                    source_url=url,
                    summary="官方 PDF 封面節錄（僅身分核對，非發言摘要）：" + excerpt,
                    original_excerpt=excerpt,
                    source_section="Exact ECB publication database record matched to PDF URL; named presenter and timestamp; PDF cover title",
                    verification_scope="identity_and_cover_excerpt_only",
                    date_scope="Date and named presenter verified in exact ECB publication database record; unsigned cover alone is insufficient",
                    identity_source_url=BASE + "data/0/chunk_" + str(chunk) + ".json",
                    registry_record_id=record["id"],
                    response_sha256=hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
                    local_source_path=str(pdf_path.relative_to(ROOT)),
                    parent_source_path=str(path.relative_to(ROOT)),
                    parent_response_sha256=digest,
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
                    source_url=url,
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
    (ROOT / "data/audits/ecb_remaining_publication_metadata_20260927.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(
        verified=len(results),
        scope="exact official publication metadata and cover only",
    )


if __name__ == "__main__":
    print(run())
