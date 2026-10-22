"""Manually reviewed ECB profile summaries; no inferred monetary-policy stance."""

import hashlib
import json

import lxml.html
from pypdf import PdfReader

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

SPECS = {
    "Philip R. Lane": (
        "a4d6526f00",
        "Cantillon 講座投影片比較 ECB 工作人員總體預測，並列示利率遠期曲線及貨幣分析師調查；圖表中的市場或調查預期不等於 Lane 個人的利率承諾。",
        [
            "September 2026 projections vs December 2025 projections",
            "Forward curve and risk-free rates",
            "Survey of Monetary Analysts: DFR expectations and balance of risks",
        ],
    ),
    "Christine Lagarde": (
        "fafa4b35b0",
        "原文討論歐洲整合如何支持諾曼第的地域優勢，並主張加強能源連結、單一市場與歐洲儲蓄及投資；此摘要不把當日演講寫成利率決議。",
        [
            "The European Union was built to protect",
            "The first involves combining our local and European strengths",
            "The second priority is to bring wealth and growth back together",
        ],
    ),
    "Boris Vujčić": (
        "bb28f33f54",
        "原文說明家戶預期如何影響支出、儲蓄、借貸及薪資要求，並影響貨幣政策傳導；強調高品質預期調查與清楚、易懂的央行溝通。",
        [
            "They therefore play a key role in shaping the transmission mechanism",
            "High-quality surveys need to remain a priority",
        ],
    ),
    "Piero Cipollone": (
        "3641116314",
        "原文討論以央行貨幣為核心建構歐洲代幣化金融市場，說明 Pontes 與 Appia 專案，並指出避免市場分割與外部依賴的重要性。",
        [
            "We have transformed those findings into a coherent strategy",
            "The third risk is external dependence",
        ],
    ),
    "Frank Elderson": (
        "3652aa828f",
        "原文指出歐洲銀行的資本、流動性及獲利能力改善，並把沿國界分割的銀行市場列為長期競爭力的主要限制；此對談不等同氣候政策演講。",
        [
            "European banks are indeed in a strong position",
            "the main constraint to the long-term competitiveness of European banks is persisting fragmentation along national lines",
        ],
    ),
    "Isabel Schnabel": (
        "fe9afc86e8",
        "原文討論代幣化與批發金融，指出安全且可隨流動性需求擴張的結算資產不可或缺；穩定幣可補充央行貨幣，但不能取代其最終結算角色。",
        [
            "Stablecoins are best understood as complements to central bank money",
            "a safe and scalable settlement asset is indispensable",
        ],
    ),
}


def run():
    evidence = json.loads(
        (ROOT / "data/official_sources/european_speech_reviews.json").read_text()
    )["reviews"]
    roster_path = (
        ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    )
    roster = lxml.html.fromstring(roster_path.read_bytes())
    archive = ROOT / "data/audits/official_profile_original_claims_20260927.json"
    old = json.loads(archive.read_text())
    ids = {r["id"] for r in old["rows"]}
    proof_file = (
        ROOT / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
    )
    proofs = (
        [
            p
            for p in json.loads(proof_file.read_text())["reviews"]
            if p["speaker"] not in SPECS
        ]
        if proof_file.exists()
        else []
    )
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        schema = c.execute(
            "SELECT sql FROM sqlite_master WHERE name='central_bank_officials'"
        ).fetchone()[0]
        if "unclassified" not in schema:
            c.execute(
                schema.replace(
                    "central_bank_officials", "officials_review_migration", 1
                ).replace(
                    "CHECK(stance IN ('hawkish','neutral','dovish'))",
                    "CHECK(stance IN ('hawkish','neutral','dovish','unclassified'))",
                )
            )
            c.execute(
                "INSERT INTO officials_review_migration SELECT * FROM central_bank_officials"
            )
            c.execute("DROP TABLE central_bank_officials")
            c.execute(
                "ALTER TABLE officials_review_migration RENAME TO central_bank_officials"
            )
            c.execute(
                "CREATE INDEX idx_cb_officials_bank_stance ON central_bank_officials(bank,stance,sort_order)"
            )
        for name, (url_token, summary, anchors) in SPECS.items():
            review = next(
                r["check"]
                for r in evidence
                if url_token in r["source_url"] and r["status"] == "verified_excerpt"
            )
            path = ROOT / review["local_source_path"]
            if path.suffix == ".pdf":
                pdf = PdfReader(path)
                text = " ".join(
                    " ".join(
                        pdf.pages[i].extract_text() for i in (0, 1, 27, 33)
                    ).split()
                )
            else:
                doc = lxml.html.fromstring(path.read_bytes())
                text = " ".join(" ".join(doc.itertext()).split())
            if review["speaker"] != name or any(s not in text for s in anchors):
                raise ValueError("Summary supporting text or speaker absent: " + name)
            cards = [
                n.getparent().getparent()
                for n in roster.xpath('//div[@class="header"]/div[@class="title"]')
                if "".join(n.itertext()) == name
            ]
            if len(cards) != 1:
                raise ValueError("Official roster identity ambiguous: " + name)
            role = " ".join(
                " ".join(
                    cards[0].xpath('./div[@class="content-box"]/p')[0].itertext()
                ).split()
            )
            row = dict(
                c.execute(
                    "SELECT * FROM central_bank_officials WHERE bank=? AND name=?",
                    ("ECB", name),
                ).fetchone()
            )
            if row["id"] not in ids:
                old["rows"].append(row)
                ids.add(row["id"])
            signal = summary + " 未依此摘要推定目前鷹鴿立場或未來利率。"
            proof = dict(
                bank="ECB",
                speaker=name,
                role=role,
                signal=signal,
                date=review["date"],
                stance="unclassified",
                source_url=review["source_url"],
                verification_scope="reviewed_profile_summary_only",
                verified_at="2026-09-27",
                source_section="Manually reviewed original speech/conversation passages; exact retained support anchors; official role from Governing Council roster",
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
            proofs.append(proof)
            c.execute(
                "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE id=?",
                (
                    role,
                    signal,
                    proof["date"],
                    proof["source_url"],
                    utc_now(),
                    row["id"],
                ),
            )
            if path.suffix == ".pdf":
                proof["source_section"] = (
                    "Manually reviewed official lecture slides, physical PDF pages 1, 2, 28 and 34; topic headings only, not numerical chart claims or personal rate commitments"
                )
        archive.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
    (
        ROOT / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
    ).write_text(json.dumps({"reviews": proofs}, ensure_ascii=False, indent=2) + "\n")
    return dict(
        verified=len(proofs),
        scope="reviewed summary and official role; no personal stance inference",
    )


if __name__ == "__main__":
    print(run())
