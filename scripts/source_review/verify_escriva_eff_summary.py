"""Resolve a reprint date conflict using the originating central bank programme."""

import hashlib
import json

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    html = ROOT / "data/official_sources/escriva_bis_20260922.html"
    program = ROOT / "data/official_sources/escriva_eff_programme_20260927.json"
    roster = ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    text = " ".join(
        " ".join(lxml.html.fromstring(html.read_bytes()).itertext()).split()
    )
    raw = json.loads(program.read_text())["raw"]
    assert (
        "Friday, 4th September 2026" in raw
        and "Remarks by Governor José Luis Escrivá" in raw
    )
    assert (
        "Madrid, 4 September 2026." in text
        and "Remarks by Mr José Luis Escrivá, Governor of the Bank of Spain" in text
    )
    anchors = [
        "understanding the aggregate consequences of economic shocks definitely requires disaggregated information on household income, wealth and debt.",
        "data is a public good that needs to be shared and made available to researchers without constraints.",
    ]
    assert all(a in text for a in anchors)
    doc = lxml.html.fromstring(roster.read_bytes())
    nodes = [
        n.getparent().getparent()
        for n in doc.xpath('//div[@class="header"]/div[@class="title"]')
        if "".join(n.itertext()) == "José Luis Escrivá"
    ]
    assert len(nodes) == 1
    role = " ".join(
        " ".join(nodes[0].xpath('./div[@class="content-box"]/p')[0].itertext()).split()
    )
    signal = "9 月 4 日 EFF 研討會發言指出，評估經濟衝擊與金融脆弱性需要家庭所得、財富及負債的分布資料；主張公共資料供研究者使用並結合調查與行政紀錄。摘要依 BIS 官方轉載正文核對，演講日期另以西班牙央行原始議程確認；未推定目前鷹鴿立場或未來利率。"
    url = "https://www.bis.org/speeches/20260922-spanish-survey-household-finances-eff-more-20-years-research-experience-and-way-forward"
    proof = dict(
        bank="ECB",
        speaker="José Luis Escrivá",
        role=role,
        signal=signal,
        date="2026-09-04",
        stance="unclassified",
        source_url=url,
        verification_scope="reviewed_profile_summary_only",
        verified_at="2026-09-27",
        source_section="BIS official reproduced speech body, disaggregated data and public-good paragraphs; Banco de España original programme page 2 confirms named remarks on 4 September; not an independently recovered original bank transcript",
        date_scope="Speech date 2026-09-04 independently confirmed by originating Banco de España programme; BIS date field 2026-09-22 conflicts with event and is not treated as delivery date",
        supporting_text_anchors=anchors,
        identity_source_url="https://www.ecb.europa.eu/ecb/decisions/govc/html/index.en.html",
        raw_sources=[
            dict(
                path=str(p.relative_to(ROOT)),
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            )
            for p in [html, program, roster]
        ],
    )
    dest = (
        ROOT / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
    )
    j = json.loads(dest.read_text())
    j["reviews"] = [r for r in j["reviews"] if r["speaker"] != proof["speaker"]] + [
        proof
    ]
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        c.execute(
            "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE name=?",
            (role, signal, proof["date"], url, utc_now(), proof["speaker"]),
        )
    dest.write_text(json.dumps(j, ensure_ascii=False, indent=2) + "\n")
    print({"verified_summary": proof["speaker"], "speech_date": proof["date"]})


if __name__ == "__main__":
    run()
