"""Verify Rehn's original OMFIF slides, preserving uncertainty in the summary."""

import hashlib
import json

import lxml.html
from pypdf import PdfReader

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    path = ROOT / "data/official_sources/rehn_omfif_20260917.pdf"
    pdf = PdfReader(path)
    text = " ".join(" ".join(pdf.pages[i].extract_text() for i in (0, 2, 8)).split())
    assert "Governor Olli Rehn" in text and "OMFIF, 17 September 2026" in text
    anchors = [
        "For euro area inflation, the driver is energy prices, while wage growth is moderate and second-round effects are absent, so far",
        "So far, no clear signs of inflation becoming broad- based",
        "upward risks may be creeping in",
    ]
    assert all(x in text for x in anchors)
    roster_path = (
        ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    )
    roster = lxml.html.fromstring(roster_path.read_bytes())
    cards = [
        n.getparent().getparent()
        for n in roster.xpath('//div[@class="header"]/div[@class="title"]')
        if "".join(n.itertext()) == "Olli Rehn"
    ]
    assert len(cards) == 1
    role = " ".join(
        " ".join(cards[0].xpath('./div[@class="content-box"]/p')[0].itertext()).split()
    )
    url = "https://www.suomenpankki.fi/globalassets/bof/en/news-and-topical/speeches-and-interviews/documents/260917_omfif_rehn.pdf"
    signal = "9 月 17 日 OMFIF 投影片指出，能源價格推動歐元區通膨，薪資成長溫和，當時尚未出現次輪效應；同時提醒上行風險可能漸增，並保留「目前為止」的限制。此摘要不推定目前鷹鴿立場或未來利率。"
    proof = dict(
        bank="ECB",
        speaker="Olli Rehn",
        role=role,
        signal=signal,
        date="2026-09-17",
        stance="unclassified",
        source_url=url,
        verification_scope="reviewed_profile_summary_only",
        verified_at="2026-09-27",
        source_section="Official OMFIF presentation; physical PDF pages 1, 3 and 9; speaker/date and explicit text bullets only, no chart values inferred",
        supporting_text_anchors=anchors,
        identity_source_url="https://www.ecb.europa.eu/ecb/decisions/govc/html/index.en.html",
        raw_sources=[
            dict(
                path=str(p.relative_to(ROOT)),
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            )
            for p in (path, roster_path)
        ],
    )
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        conn.execute(
            "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE bank='ECB' AND name='Olli Rehn'",
            (role, signal, proof["date"], url, utc_now()),
        )
    dest = (
        ROOT / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
    )
    evidence = json.loads(dest.read_text())
    evidence["reviews"] = [
        r for r in evidence["reviews"] if r["speaker"] != proof["speaker"]
    ] + [proof]
    dest.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    return dict(verified=1, scope=proof["verification_scope"])


if __name__ == "__main__":
    print(run())
