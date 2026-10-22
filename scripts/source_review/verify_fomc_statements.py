"""Replace index-only FOMC records with exact dated official decision excerpts."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fractions import Fraction
from urllib.parse import urlparse

import lxml.html
import requests

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

DEST = ROOT / "data/official_sources/fomc_statement_reviews.json"
DIRECTORY = ROOT / "data/official_sources/fomc_statement_pages"


def extract(content, url):
    if urlparse(url).netloc != "www.federalreserve.gov" or not re.fullmatch(
        r"/newsevents/pressreleases/monetary\d{8}a.htm", urlparse(url).path
    ):
        raise ValueError("Not a dated official FOMC statement")
    doc = lxml.html.fromstring(content)

    def text(xpath):
        ns = doc.xpath(xpath)
        if len(ns) != 1:
            raise ValueError("Ambiguous statement metadata")
        return " ".join(" ".join(ns[0].itertext()).split())

    date = (
        datetime.strptime(text('//p[@class="article__time"]'), "%B %d, %Y")
        .date()
        .isoformat()
    )
    if date.replace("-", "") not in urlparse(url).path:
        raise ValueError("Official date and dated URL disagree")
    title = text('//h3[@class="title"]')
    paragraphs = [
        " ".join(" ".join(n.itertext()).split())
        for n in doc.xpath('//div[@class="col-xs-12 col-sm-8 col-md-8"]//p')
    ]
    decisions = [
        p
        for p in paragraphs
        if re.search(
            r"(?:Committee decided|Committee has decided).*target range for the federal funds rate",
            p,
        )
    ]
    if len(decisions) != 1:
        raise ValueError("No unique official interest-rate decision paragraph")
    words = decisions[0].split()
    if len(words) < 20:
        raise ValueError("Decision paragraph too short")
    excerpt = " ".join(words[:20])
    digest = hashlib.sha256(content).hexdigest()
    plain = re.sub("[‑–−]", "-", decisions[0])
    action = re.search(r"Committee (?:has )?decided to (maintain|lower|raise)", plain)
    rate = re.search(
        r"target range for the federal funds rate(?: by ([\d/]+) percentage point)? (?:at|to) ([\d/-]+) to ([\d/-]+) percent",
        plain,
    )
    if not action or not rate:
        raise ValueError("Unrecognized official rate decision syntax")

    def number(s):
        pieces = s.split("-")
        return (
            float(Fraction(pieces[0]) + Fraction(pieces[1]))
            if len(pieces) == 2
            else float(Fraction(s))
        )

    lower, upper = number(rate.group(2)), number(rate.group(3))
    if lower >= upper:
        raise ValueError("Invalid target range")
    move = {"maintain": "維持", "lower": "降息", "raise": "升息"}[action.group(1)]
    if rate.group(1):
        move += f" {number(rate.group(1))*100:g}bp 至"
    summary = f"FOMC 官方決議：{move}聯邦基金利率目標區間 {lower:.2f}%–{upper:.2f}%。"
    explicit = re.search(r"by a (\d+)\s*[–-]\s*(\d+) vote:", " ".join(paragraphs))
    if explicit:
        summary += f"聲明以 {explicit.group(1)}–{explicit.group(2)} 通過。"
    return dict(
        bank="FED",
        date=date,
        speaker="Federal Open Market Committee",
        title=title,
        source_url=url,
        summary=summary,
        original_excerpt=excerpt,
        decision_facts=dict(
            action=action.group(1),
            lower=lower,
            upper=upper,
            change_bp=number(rate.group(1)) * 100 if rate.group(1) else 0,
        ),
        source_section="FOMC official statement; complete monetary-policy decision paragraph parsed for action and target range",
        verification_scope="reviewed_decision_facts",
        response_sha256=digest,
        local_source_path=str((DIRECTORY / (digest + ".html")).relative_to(ROOT)),
        verified_at="2026-09-27",
    )


def review(row):
    result = dict(
        id=row["id"],
        country="US",
        bank="FED",
        source_url=row["source_url"],
        checked_at=utc_now(),
    )
    try:
        url = (
            "https://www.federalreserve.gov/newsevents/pressreleases/monetary"
            + row["published_date"].replace("-", "")
            + "a.htm"
        )
        r = requests.get(url, timeout=25)
        r.raise_for_status()
        c = extract(r.content, r.url)
        if c["date"] != row["published_date"]:
            raise ValueError("Official date does not match database")
        (ROOT / c["local_source_path"]).write_bytes(r.content)
        result.update(source_url=url, status="verified_excerpt", check=c)
    except Exception as exc:
        result.update(status="unverified", reason=f"{type(exc).__name__}: {exc}")
    return result


def run():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with connect(COUNTRY_DIR / "market_us.sqlite3") as c:
        rows = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM central_bank_communications WHERE source_url LIKE '%fomccalendars.htm'"
            )
        ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(review, rows))
    with connect(COUNTRY_DIR / "market_us.sqlite3") as c:
        archive = ROOT / "data/audits/fed_speech_original_claims.json"
        old = json.loads(archive.read_text())
        ids = {r["id"] for r in old["rows"]}
        for r in results:
            if r["status"] != "verified_excerpt":
                continue
            if r["id"] not in ids:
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
            if r["status"] != "verified_excerpt":
                continue
            x = r["check"]
            c.execute(
                "UPDATE central_bank_communications SET official_name=?,title=?,summary=?,source_url=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                (
                    x["speaker"],
                    x["title"],
                    x["summary"],
                    x["source_url"],
                    utc_now(),
                    r["id"],
                ),
            )
    prior = json.loads(DEST.read_text())["reviews"] if DEST.exists() else []
    lookup = {r["id"]: r for r in prior}
    lookup.update({r["id"]: r for r in results})
    DEST.write_text(
        json.dumps(dict(reviews=list(lookup.values())), ensure_ascii=False, indent=2)
        + "\n"
    )
    return dict(
        attempted=len(results),
        verified=sum(r["status"] == "verified_excerpt" for r in results),
    )


if __name__ == "__main__":
    print(run())
