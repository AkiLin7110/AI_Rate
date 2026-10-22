"""Replace the broken Nagel source with an explicitly dated official interview."""

import hashlib
import json

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    path = ROOT / "data/official_sources/nagel_interview_20260902_web.json"
    source = json.loads(path.read_text())
    raw = source["raw"]
    url = source["url"]
    assert (
        raw.splitlines()[0].endswith("(" + url + ")")
        and "02.09.2026 Joachim Nagel" in raw
    )
    anchors = [
        "Beyond this September meeting, however, I am cautious about giving any indication of what comes next.",
        "But the meeting-by-meeting approach has served us well in the past",
        "the probability of second-round effects increases when inflation remains elevated for an extended period",
    ]
    assert all(x in raw for x in anchors)
    roster_path = (
        ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    )
    roster = lxml.html.fromstring(roster_path.read_bytes())
    cards = [
        n.getparent().getparent()
        for n in roster.xpath('//div[@class="header"]/div[@class="title"]')
        if "".join(n.itertext()) == "Joachim Nagel"
    ]
    assert len(cards) == 1
    role = " ".join(
        " ".join(cards[0].xpath('./div[@class="content-box"]/p')[0].itertext()).split()
    )
    signal = "9 月 2 日訪談指出，通膨長期偏高會提高次輪效應風險；對 9 月會議之後的利率指引保持審慎，並支持逐次會議決策。這是當日原文摘要，未推定目前鷹鴿立場或後續利率。"
    proof = dict(
        bank="ECB",
        speaker="Joachim Nagel",
        role=role,
        signal=signal,
        date="2026-09-02",
        stance="unclassified",
        source_url=url,
        verification_scope="reviewed_profile_summary_only",
        verified_at="2026-09-27",
        source_section="Official Bundesbank reproduction of Le Monde interview; author/date and answers to first two questions; interviewer questions are not attributed to Nagel",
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
            "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE bank='ECB' AND name='Joachim Nagel'",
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
    return dict(
        verified=1,
        old_source="404; preserved in original claim archive",
        scope=proof["verification_scope"],
    )


if __name__ == "__main__":
    print(run())
