"""Resolve the retained interview announcement and linked Carney PDF explicitly."""

import hashlib
import json
import re

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_european_speech_sources import DESTINATION


def run():
    evidence = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in evidence["reviews"]}
    archive = ROOT / "data/audits/boe_speech_original_claims.json"
    old = json.loads(archive.read_text())
    results = []
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        for filename, kind in [
            ("capture_000.json", "announcement"),
            ("capture_050.json", "pdf"),
        ]:
            parent_path = ROOT / "data/official_sources/boe_web_captures" / filename
            parent = json.loads(parent_path.read_text())
            row = dict(
                conn.execute(
                    "SELECT * FROM central_bank_communications WHERE source_url=?",
                    (parent["url"],),
                ).fetchone()
            )
            if kind == "announcement":
                path = parent_path
                raw = parent["raw"]
                assert "Published on 10 September 2026" in raw
                title = "Announcement of the publication of the Governor's interview transcript"
                assert raw.startswith(title)
                paragraph = re.search(
                    r"^L5: (Following the publication.*)$", raw, re.M
                ).group(1)
                speaker, date, scope = (
                    "Bank of England",
                    "2026-09-10",
                    "official_page_description_only",
                )
                section = "Official institutional announcement; interview publication arrangements; not the Governor's spoken words or an MPC decision"
                prefix = "官方公告節錄（訪談發布安排，非官員發言或政策決議）："
                extra = {}
            else:
                path = (
                    ROOT / "data/official_sources/boe_pdf_web_captures/capture_022.json"
                )
                capture = json.loads(path.read_text())
                raw = capture["raw"]
                assert (
                    capture["page_url"] == parent["url"]
                    and capture["capture"] == filename
                )
                url = re.search(r"\((https://[^)]+)\)", raw.splitlines()[0]).group(1)
                assert (
                    url
                    == "https://www.bankofengland.co.uk/-/media/boe/files/speech/2019/remarks-by-mark-carney-at-the-us-climate-action-centre-madrid.pdf"
                )
                assert (
                    "Content type: application/pdf" in raw
                    and "Published on 10 December 2019" in parent["raw"]
                )
                cover = " ".join(
                    re.sub(r"^L\d+@P0(?:-\d+)?:\s*", "", x)
                    for x in raw.splitlines()
                    if re.match(r"^L\d+@P0(?:-\d+)?:", x)
                )
                title = "Remarks given at a panel to launch the third annual America’s Pledge report, at the 25th Annual Conference of the Parties"
                assert (
                    title in cover
                    and "Mark Carney" in cover
                    and "10 December 2019" in cover
                )
                paragraph = " ".join(
                    re.search(r"^L" + str(n) + r"@P1: (.*)$", raw, re.M).group(1)
                    for n in (12, 13)
                )
                speaker, date, scope = (
                    "Mark Carney",
                    "2019-12-10",
                    "displayed_excerpt_only",
                )
                section = "Official linked PDF physical page 2, Introduction, first 20 words; PDF cover and primary parent confirm speaker/title/date"
                prefix = "官方原文節錄（PDF 第 2 頁，非全文摘要）："
                extra = dict(
                    pdf_source_url=url,
                    parent_source_path=str(parent_path.relative_to(ROOT)),
                    parent_response_sha256=hashlib.sha256(
                        parent_path.read_bytes()
                    ).hexdigest(),
                )
            excerpt = " ".join(paragraph.split()[:20])
            assert len(excerpt.split()) == 20
            check = dict(
                bank="BOE",
                date=date,
                speaker=speaker,
                title=title,
                source_url=row["source_url"],
                summary=prefix + excerpt,
                original_excerpt=excerpt,
                source_section=section,
                verification_scope=scope,
                response_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                local_source_path=str(path.relative_to(ROOT)),
                verified_at="2026-09-27",
                **extra,
            )
            if row["id"] not in {r["id"] for r in old["rows"]}:
                old["rows"].append(row)
            result = dict(
                bank="BOE",
                country="UK",
                id=row["id"],
                source_url=row["source_url"],
                checked_at=utc_now(),
                status="verified_excerpt",
                check=check,
            )
            prior[("UK", row["id"])] = result
            results.append(result)
            conn.execute(
                "UPDATE central_bank_communications SET published_date=?,official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (date, speaker, title, check["summary"], utc_now(), row["id"]),
            )
    old_text = json.dumps(old, ensure_ascii=False, indent=2) + "\n"
    archive.write_text(old_text)
    evidence["reviews"] = list(prior.values())
    DESTINATION.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    (ROOT / "data/audits/boe_last_sources_20260927.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(verified=len(results))


if __name__ == "__main__":
    print(run())
