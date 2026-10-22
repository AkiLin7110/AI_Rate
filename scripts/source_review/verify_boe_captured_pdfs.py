"""Verify linked BoE PDF identity using retained primary web-reader captures."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_ecb_speech_pdfs import normalize
from scripts.source_review.verify_european_speech_sources import DESTINATION


def extract(capture, parent, row, path):
    raw = capture["raw"]
    url = re.search(r"\((https://[^)]+)\)", raw.splitlines()[0]).group(1)
    if (
        urlparse(url).netloc != "www.bankofengland.co.uk"
        or "Content type: application/pdf" not in raw
    ):
        raise ValueError("Not a primary BoE PDF")
    if parent["url"] != capture["page_url"] or parent["url"] != row["source_url"]:
        raise ValueError("Parent source mismatch")
    date = re.search(r"Published on (\d{1,2} [A-Za-z]+ \d{4})", parent["raw"])
    if not date:
        raise ValueError("Parent publication date absent")
    date = datetime.strptime(date.group(1), "%d %B %Y")
    title = parent["raw"].splitlines()[0].split(" | Bank of England")[0].strip()
    m = re.search(
        r"\bby ([A-Z][\w.]*(?:\s+[A-Z][\w.]*){1,4})(?:\s+(?:at|given|to)\b.*)?$", title
    )
    if m:
        speaker = m.group(1)
        title = title[: m.start()].rstrip(" −–-").strip()
    else:
        speaker = row["official_name"]
        title = row["title"]
    title = re.sub(
        r"\s*[−–-]\s*(?:speech|remarks|lecture|slides|presentation)$",
        "",
        title,
        flags=re.I,
    )
    # Explicit transcription of actual PDF headings, not inferred event names.
    corrected = {
        "capture_004.json": (
            "Addressing the Growing Challenges in the International Monetary and Financial System",
            "Mark Carney",
        ),
        "capture_006.json": ("Update and outlook", "Huw Pill"),
        "capture_007.json": (
            "Economic Update – is 2023 a time for growth or survival?",
            "Huw Pill",
        ),
        "capture_009.json": ("Recent developments in UK monetary policy", "Huw Pill"),
        "capture_011.json": ("The Future of Work", "Mark Carney"),
        "capture_013.json": ("QE The story so far", "Andrew G Haldane"),
        "capture_014.json": ("AI and the Global Economy", "Mark Carney"),
        "capture_015.json": (
            "Recent experiences in macroeconomic forecasting",
            "Huw Pill",
        ),
        "capture_019.json": (
            "The Health, Wealth and Happiness of Nations",
            "Andrew G Haldane",
        ),
    }
    if path.name in corrected:
        title, speaker = corrected[path.name]
    cover = " ".join(
        re.sub(r"^L\d+@P0(?:-\d+)?:\s*", "", x)
        for x in raw.splitlines()
        if re.match(r"^L\d+@P0(?:-\d+)?:", x)
    )
    normal = normalize(cover)
    for label, value in [("speaker", speaker), ("title", title)]:
        if normalize(value) not in normal:
            raise ValueError(
                "Linked PDF first-page text does not confirm " + label + ": " + value
            )
    # Publication day comes from the linked primary page. Some PDFs give only a
    # month or no date, and an event day can differ from the publication day.
    # Do not claim that the PDF independently proves an exact event day.
    if path.name == "capture_012.json":
        if normalize("Emma Hatwell and Huw Pill") not in normal:
            raise ValueError("Joint author credit absent")
        speaker = "Emma Hatwell and Huw Pill"
    event_date = "2018-04-12" if path.name == "capture_011.json" else ""
    # A merged web-reader line may span pages; retain only the identity paragraph's
    # leading words and state that the source is the reader's page-zero text.
    excerpt = " ".join(cover.split()[:20])
    if not excerpt:
        raise ValueError("No extractable PDF identity text")
    return dict(
        bank="BOE",
        date=date.date().isoformat(),
        speaker=speaker,
        title=title,
        source_url=row["source_url"],
        pdf_source_url=url,
        summary="官方 PDF 封面節錄（僅身分核對，非發言摘要）：" + excerpt,
        original_excerpt=excerpt,
        event_date=event_date,
        date_scope="Official parent-page publication date; PDF does not independently confirm an exact event day",
        source_section="Official linked PDF page-zero text for author/title; original parent page for publication date; identity only",
        verification_scope="identity_and_cover_excerpt_only",
        response_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        local_source_path=str(path.relative_to(ROOT)),
        verified_at="2026-09-27",
    )


def run():
    evidence = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in evidence["reviews"]}
    results = []
    archive = ROOT / "data/audits/boe_speech_original_claims.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        lookup = {
            r["source_url"]: dict(r)
            for r in conn.execute("SELECT * FROM central_bank_communications")
        }
        for path in sorted(
            (ROOT / "data/official_sources/boe_pdf_web_captures").glob("*.json")
        ):
            capture = json.loads(path.read_text())
            row = lookup.get(capture["page_url"])
            if not row:
                continue
            result = dict(
                bank="BOE",
                country="UK",
                id=row["id"],
                source_url=row["source_url"],
                checked_at=utc_now(),
            )
            try:
                parent = json.loads(
                    (
                        ROOT
                        / "data/official_sources/boe_web_captures"
                        / Path(capture["capture"]).name
                    ).read_text()
                )
                check = extract(capture, parent, row, path)
                parent_path = (
                    ROOT
                    / "data/official_sources/boe_web_captures"
                    / Path(capture["capture"]).name
                )
                check.update(
                    parent_source_path=str(parent_path.relative_to(ROOT)),
                    parent_response_sha256=hashlib.sha256(
                        parent_path.read_bytes()
                    ).hexdigest(),
                )
                result.update(status="verified_excerpt", check=check)
            except Exception as exc:
                result.update(
                    status="unverified", reason=f"{type(exc).__name__}: {exc}"
                )
            if result["status"] == "verified_excerpt":
                if row["id"] not in ids:
                    old["rows"].append(row)
                    ids.add(row["id"])
                x = result["check"]
                conn.execute(
                    "UPDATE central_bank_communications SET published_date=?,official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                    (
                        x["date"],
                        x["speaker"],
                        x["title"],
                        x["summary"],
                        utc_now(),
                        row["id"],
                    ),
                )
                prior[("UK", row["id"])] = result
            elif prior.get(("UK", row["id"]), {}).get("status") != "verified_excerpt":
                prior[("UK", row["id"])] = result
            results.append(result)
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        evidence["reviews"] = list(prior.values())
        DESTINATION.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )
    report = ROOT / "data/audits/boe_captured_pdf_reviews_20260927.json"
    report.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    return dict(
        attempted=len(results),
        verified=sum(r["status"] == "verified_excerpt" for r in results),
        failures=[r["reason"] for r in results if r["status"] != "verified_excerpt"],
    )


if __name__ == "__main__":
    print(run())
