"""Review BoE primary pages opened through the web reader when local HTTP returns 403."""

import hashlib
import json
import re
from datetime import datetime
from urllib.parse import urlparse

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_european_speech_sources import DESTINATION


def clean(text):
    text = re.sub(r"cite[^†]+†([^]*)", r"\1", text)
    return " ".join(re.sub(r"L\d+:\s*", "", text).split())


def extract(raw, url, row):
    if urlparse(url).netloc != "www.bankofengland.co.uk" or not urlparse(
        url
    ).path.startswith(("/speech/", "/monetary-policy-summary-and-minutes/")):
        raise ValueError("Not a dedicated BoE speech or decision")
    if url not in raw.splitlines()[0]:
        raise ValueError("Reader did not identify requested original source")
    title = raw.splitlines()[0].split(" | Bank of England")[0].strip()
    date = re.search(r"Published on (\d{1,2} [A-Za-z]+ \d{4})", raw)
    if not date:
        raise ValueError("Official publication date absent")
    date = datetime.strptime(date.group(1), "%d %B %Y").date().isoformat()
    if urlparse(url).path.startswith("/monetary-policy-summary-and-minutes/"):
        decisions = [
            clean(x)
            for x in raw.splitlines()
            if re.match(r"L\d+: At its meeting ending", x)
            and "Monetary Policy Committee" in x
            and "Bank Rate" in x
        ]
        if len(decisions) != 1:
            raise ValueError("No unique official MPC decision paragraph")
        excerpt = " ".join(decisions[0].split()[:20])
        if len(excerpt.split()) != 20:
            raise ValueError("Decision excerpt too short")
        return dict(
            bank="BOE",
            date=date,
            speaker="Monetary Policy Committee",
            title=title,
            source_url=url,
            summary="官方決議原文節錄（非全文摘要）：" + excerpt,
            original_excerpt=excerpt,
            source_section="MPC official summary; decision paragraph; first 20 words",
            verification_scope="displayed_excerpt_only",
            verified_at="2026-09-27",
        )
    # A named page title or the page's own author credit (before related speeches)
    # is required; presence in navigation or in another speech is insufficient.
    own = re.split(r"## (?:Other|Latest) speeches", raw, maxsplit=1)[0]
    author = re.search(
        r"\bby ([A-Z][\w.]*(?:\s+[A-Z][\w.]*){1,4})(?:\s+(?:at|given|to)\b.*)?$", title
    )
    if author:
        speaker = re.split(
            r"\s+(?:at|given|to)\s+", author.group(1).strip(), maxsplit=1
        )[0]
        title = title[: author.start()].rstrip(" −–-").strip()
    else:
        credits = re.findall(r"cite[^†]+†([^]+)", own)
        allowed = [
            x
            for x in credits
            if x.startswith(row["official_name"] + " ")
            and re.search(r"Governor|Member of|Chief Economist|Executive Director", x)
        ]
        if len(allowed) != 1:
            raise ValueError("No unique original-page speaker credit")
        speaker = row["official_name"]
    body = re.search(
        r"L\d+: ## (?:Speech|Remarks|Lecture|Opening remarks)\s*\n(.*)", own, re.S
    )
    if not body:
        # The introduction is a bank-authored description, not the official's
        # spoken words. Its separate verification scope must remain visible.
        after_date = own.split("Published on ", 1)[1].split("\n", 1)[1]
        descriptions = []
        for line in after_date.splitlines():
            p = clean(line)
            if (
                not re.match(r"^L\d+:\s*cite", line)
                and len(p.split()) >= 20
                and not p.startswith(
                    ("##", "[Button", "This video", "This event", "This content")
                )
            ):
                descriptions.append(p)
        if not descriptions:
            raise ValueError(
                "No published speech body or substantive official introduction; linked PDF requires review"
            )
        excerpt = " ".join(descriptions[0].split()[:20])
        return dict(
            bank="BOE",
            date=date,
            speaker=speaker,
            title=title,
            source_url=url,
            summary="官方頁面介紹節錄（非官員發言摘要）：" + excerpt,
            original_excerpt=excerpt,
            source_section="Official primary-page introduction opened through web reader; 20-word excerpt; not speech body",
            verification_scope="official_page_description_only",
            verified_at="2026-09-27",
        )
    paragraphs = []
    for line in body.group(1).splitlines():
        p = clean(line)
        if len(p.split()) >= 20 and not p.startswith(("[Button", "##", "Opinions")):
            paragraphs.append(p)
    if not paragraphs:
        raise ValueError("No substantive source paragraph")
    excerpt = " ".join(paragraphs[0].split()[:20])
    return dict(
        bank="BOE",
        date=date,
        speaker=speaker,
        title=title,
        source_url=url,
        summary="官方原文節錄（非全文摘要）：" + excerpt,
        original_excerpt=excerpt,
        source_section="Official speech body opened through web reader; first paragraph; 20-word excerpt",
        verification_scope="displayed_excerpt_only",
        verified_at="2026-09-27",
    )


def run():
    evidence = json.loads(DESTINATION.read_text())
    prior = {(r["country"], r["id"]): r for r in evidence["reviews"]}
    results = []
    with connect(COUNTRY_DIR / "market_uk.sqlite3") as conn:
        lookup = {
            r["source_url"]: dict(r)
            for r in conn.execute("SELECT * FROM central_bank_communications")
        }
        for path in sorted(
            (ROOT / "data/official_sources/boe_web_captures").glob("capture_*.json")
        ):
            capture = json.loads(path.read_text())
            row = lookup.get(capture["url"])
            if not row:
                continue
            result = dict(
                bank="BOE",
                country="UK",
                id=row["id"],
                source_url=capture["url"],
                checked_at=utc_now(),
            )
            try:
                check = extract(capture["raw"], capture["url"], row)
                check.update(
                    response_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    local_source_path=str(path.relative_to(ROOT)),
                    date_corrected=check["date"] != row["published_date"],
                )
                result.update(status="verified_excerpt", check=check)
            except Exception as exc:
                result.update(
                    status="unverified", reason=f"{type(exc).__name__}: {exc}"
                )
            # Keep a previous passed HTML/PDF review if this reader yields no body.
            if (
                result["status"] == "verified_excerpt"
                or prior.get(("UK", row["id"]), {}).get("status") != "verified_excerpt"
            ):
                prior[("UK", row["id"])] = result
            results.append(result)
        passed = [r for r in results if r["status"] == "verified_excerpt"]
        archive = ROOT / "data/audits/boe_speech_original_claims.json"
        old = json.loads(archive.read_text())
        ids = {r["id"] for r in old["rows"]}
        for r in passed:
            if r["id"] not in ids:
                old["rows"].append(lookup[r["source_url"]])
                ids.add(r["id"])
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        for r in passed:
            x = r["check"]
            conn.execute(
                "UPDATE central_bank_communications SET published_date=?,official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (x["date"], x["speaker"], x["title"], x["summary"], utc_now(), r["id"]),
            )
        evidence["reviews"] = list(prior.values())
        DESTINATION.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )
    return dict(
        captures=len(results),
        verified=len(passed),
        unverified=len(results) - len(passed),
    )


if __name__ == "__main__":
    print(run())
