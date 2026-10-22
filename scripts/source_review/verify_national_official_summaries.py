"""Apply manually reviewed national-bank source passages with exact evidence."""

import hashlib
import json
import re

import lxml.html

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now

SPECS = [
    dict(
        index=16,
        name="Ante Žigman",
        host="www.sabor.hr",
        date="2026-06-12",
        date_text="12 June 2026",
        credit="Candidate for Governor of the Croatian National Bank Ante Žigman",
        anchors=[
            "He said his priorities would be protecting citizens’ living standards through price stability",
            "the HNB must distinguish between external shocks and domestic inflationary pressures",
        ],
        summary="6 月 12 日克羅埃西亞國會刊載的 Hina 報導記載，當時仍是行長候選人的 Žigman 強調物價穩定、金融體系韌性，並區分外部衝擊及國內通膨壓力。核對範圍限此具名報導，並非完整演講逐字稿，也不是目前利率承諾。",
        section="Parliament-published Hina article, 12 June candidacy hearing, named descriptions only; not a verbatim transcript; candidate at event, present governor identity independently confirmed by current ECB roster",
    ),
    dict(
        index=13,
        name="Ülo Kaasik",
        host="www.eestipank.ee",
        date="2026-09-11",
        date_text="11.09.2026",
        credit="### Ülo Kaasik",
        anchors=[
            "Olukord on aga endiselt äärmiselt ebakindel.",
            "Praegu on väga keeruline ennustada, milliseks majanduskeskkond lähikuudel kujuneb",
        ],
        summary="9 月 11 日愛沙尼亞央行具名文章指出，情況仍高度不確定，難以預測未來幾個月的經濟環境及後續會議需要作出的決策。此中文摘要對照愛沙尼亞語原文，不把市場升息預期寫成官員承諾。",
        section="Manually reviewed Estonian governor-authored blog, final monetary-policy paragraph; explicit uncertainty statement only, no numerical forecast or market expectation attributed as a commitment",
    ),
    dict(
        index=15,
        name="Gaston Reinesch",
        host="www.bcl.lu",
        date="2026-07-14",
        date_text="14 juillet 2026",
        credit="Gaston Reinesch, Gouverneur de la BCL",
        anchors=[
            "This blog post was finalised on 2 July 2026",
            "deliberately abstracts from developments and data releases that materialised after the June 2026 Governing Council meeting.",
        ],
        summary="7 月 14 日發布的具名文章說明 6 月 ECB 升息的考量及情境分析；原文註明文章於 7 月 2 日定稿，刻意排除 6 月決策後的數據與變化，因此不能視為 9 月即時政策觀點。",
        section="Original governor-authored blog; publication date differs from stated finalisation date; discussion limited to June decision evidence, no present-day stance inferred",
    ),
    dict(
        index=10,
        name="Dimitar Radev",
        host="www.bnb.bg",
        date="2026-09-24",
        date_text="24 September 2026",
        credit="Opening remarks by Mr Dimitar Radev, Governor of the Bulgarian National Bank",
        anchors=[
            "it did not place us on a predetermined path.",
            "This is not a call for automatic tightening.",
        ],
        summary="9 月 24 日具名開場發言指出，9 月升息並未預設後續利率路徑；耐心仍重要，但警戒應稍佔較大權重，且這不代表自動緊縮。需要給先前決策時間發揮作用，並依持續性證據準備回應。",
        section="Original MNI Connect opening remarks; explicit conditional assessment after September, not a preset rate path",
    ),
    dict(
        index=11,
        name="Christodoulos Patsalides",
        host="www.centralbank.cy",
        date="2026-02-10",
        date_text="Date Published: 10/02/2026",
        date_index=14,
        credit="Address by the Governor of the Central Bank of Cyprus Mr Christodoulos Patsalides to the EUIFI Conference",
        anchors=[
            "elevated debt and reduced fiscal space",
            "High debt and stretched public finances could trigger a repricing of sovereign risks",
        ],
        summary="2 月 10 日 EUIFI 演講指出，危機期間財政支援留下較高債務及較少財政空間，高債务與財政壓力可能引發主權風險重新定價；這是財政風險評論，並非利率承諾。",
        section="Original EUIFI address; fiscal-space and sovereign-risk paragraph; publication date independently confirmed by exact matching entry in the official speeches registry",
    ),
    dict(
        index=12,
        name="Alexander Demarco",
        host="www.centralbankmalta.org",
        date="2026-06-19",
        date_text="19/06/2026 13:01:00",
        credit="In his opening remarks, Governor Alexander Demarco",
        anchors=[
            "financial stability risks are becoming increasingly complex",
            "a more forward-looking and holistic macroprudential approach",
        ],
        summary="6 月 19 日馬爾他央行新聞稿記載，Demarco 在金融穩定論壇提醒風險日益複雜、隱藏弱點可能突然顯現，並主張以更前瞻、全面的總體審慎方式及情境分析支援韌性；核對範圍為官方新聞稿的具名記載。",
        section="Official institutional news release explicitly describing Governor Demarco opening remarks; not a reviewed full transcript or verbatim quotation",
    ),
    dict(
        index=7,
        name="Yannis Stournaras",
        host="www.bankofgreece.gr",
        date="2026-07-10",
        date_text="10/07/2026 - Speeches",
        credit="Speech by the Bank of Greece Governor Yannis Stournaras",
        anchors=[
            "These developments, if sustained, could lead to higher growth and lower inflation compared to previous forecasts.",
            "No one can actually predict what will happen next.",
        ],
        summary="7 月 10 日演講指出，能源價格下跌若能持續，可能支持成長並降低通膨；但衝突再起凸顯能源價格與通膨預測的不確定性。原文沒有承諾特定後續利率路徑。",
        section="Original speech, opening paragraphs on energy-price volatility; retains conditional wording, not a system forecast",
    ),
    dict(
        index=8,
        name="Primož Dolenc",
        host="www.bsi.si",
        date="2026-06-12",
        date_text="June 12, 2026",
        credit="Keynote Address by Governor Primož Dolenc",
        anchors=[
            "Preserving this singleness is a precondition for financial stability",
            "every innovation must be accompanied by an appropriate level of resilience, security, and risk management.",
        ],
        summary="6 月 12 日演講原稿討論數位歐元、代幣化及貨幣單一性，強調創新須配合韌性、安全與風險管理。核對的是公開原稿；官方明示實際演說優先，尚未核對現場錄音。",
        section="Published ACI Slovenia speech manuscript; singleness of money and innovation-risk paragraphs; actual delivery not independently verified",
    ),
    dict(
        index=9,
        name="Olaf Sleijpen",
        host="www.dnb.nl",
        date="2026-02-17",
        date_text="17 February 2026",
        credit="L2@P0: Olaf Sleijpen",
        anchors=[
            "this is an economic analysis, not a forecast or political statement.",
            "Geopolitical shocks typically exert inflationary pressure in the short to medium term",
            "a credible and independent central bank is essential to anchor inflation",
        ],
        summary="2 月 17 日官方投影片明示這是經濟分析，而非預測或政治聲明；內容討論地緣供給衝擊對通膨的壓力，以及可信、獨立央行對預期定錨的重要性。",
        section="Official presentation with speaker notes; physical PDF pages 1 and 11; explicit qualitative text, no chart values or rate path inferred",
    ),
    dict(
        index=5,
        name="Peter Kažimír",
        host="nbs.sk",
        date="2026-07-27",
        date_text="27 Jul 2026",
        credit="Peter Kažimír: Endure unease first, then rejoice",
        anchors=[
            "at least one more hike will be needed as part of our measured adjustment to inflation risks.",
            "We are data-dependent and will continue to make decisions meeting by meeting.",
        ],
        summary="7 月 27 日具名評論認為，為因應通膨風險仍至少需要一次升息，並保留數據依賴、逐次會議決策的條件；這是當時官員明示觀點，並非系統預測或目前立場標籤。",
        section="Original governor comment; explicit conditional policy view, not inferred from a group decision",
    ),
    dict(
        index=6,
        name="Mārtiņš Kazāks",
        host="www.bank.lv",
        date="2026-06-15",
        date_text="15.06.2026",
        credit="Mārtiņš Kazāks Governor of Latvijas Banka",
        anchors=[
            "Significant second round effects so far are not present and medium-to-long term inflation expectations remain anchored.",
            "data dependent, meeting-by-meeting decisions without a preset rate path.",
        ],
        summary="6 月 15 日具名文章指出，當時尚無明顯次輪效應，中長期通膨預期仍定錨；主張依數據逐次會議決策，不預設利率路徑。摘要保留「當時、目前為止」的時間限制。",
        section="Original governor-authored article in official English version; explicit expectations and policy-framework text, not a forecast inferred by the system",
    ),
    dict(
        index=3,
        name="Emmanuel Moulin",
        host="www.banque-france.fr",
        date="2026-09-18",
        date_text="Published on 18th of September 2026",
        credit="Speech by Emmanuel Moulin, Governor of the Banque de France",
        anchors=[
            "simplification is not deregulation.",
            "simplifying the prudential framework while preserving resilience and a global level playing field",
        ],
        summary="9 月 18 日 Eurofi 演講主張降低歐洲銀行市場分割、簡化審慎監理架構並支援融資需求；明確區分簡化與放鬆監管，要求保留韌性及全球公平競爭。",
        section="Original Eurofi speech; introduction and section II, principles of regulatory simplification; no monetary-policy stance inferred",
    ),
    dict(
        index=4,
        name="Gediminas Šimkus",
        host="www.lb.lt",
        date="2026-03-10",
        date_text="2026-03-10",
        credit="says Gediminas Šimkus, Chairman of the Board of Lietuvos bankas.",
        anchors=[
            "The risk does not scare investors but they do avoid uncertainty and ambiguity.",
            "The role of the state, strategic consistency and predictability therefore remain key factors of trust",
        ],
        summary="3 月 10 日立陶宛央行新聞稿具名引述 Šimkus：投資者會承擔風險，但避免不確定與模糊；政府角色、策略一致性及可預測性是維持信任的關鍵。這是經濟韌性評論，非利率政策立場。",
        section="Official Bank of Lithuania news release; direct named quotation on investor uncertainty and trust; not a complete independently reviewed speech",
    ),
    dict(
        index=0,
        name="Fabio Panetta",
        host="www.bancaditalia.it",
        date="2026-09-21",
        date_text="21 September 2026",
        credit="by Fabio Panetta",
        anchors=[
            "Central banks should remain pragmatic and data driven.",
            "actual developments in demand, economic activity and inflation should carry greater weight in guiding monetary policy than estimates of the neutral rate",
        ],
        summary="9 月 21 日演講討論科技與地緣變化下的央行可信度，主張貨幣政策保持務實、依據數據；判斷政策時應更重視需求、經濟活動及通膨的實際變化，而非中性利率估計。",
        section="Original speech, section 3; policy text, not numerical forecasts",
    ),
    dict(
        index=1,
        name="Gabriel Makhlouf",
        host="www.centralbank.ie",
        date="2026-09-17",
        date_text="17 September 2026 Press Release",
        credit="Governor Makhlouf said:",
        anchors=[
            "We need to create One Single Market",
            "It means finishing the Banking Union and completing the Single Market.",
        ],
        summary="9 月 17 日官方新聞稿直接引述 Makhlouf，主張同步整合商品、服務與資本市場，並完成銀行聯盟及單一市場；此摘要只涵蓋新聞稿中的具名引語。",
        section="Official press release, direct quotations attributed to Governor Makhlouf; not an independently reviewed full speech",
    ),
    dict(
        index=2,
        name="Martin Kocher",
        host="www.oenb.at",
        date="2026-07-24",
        date_text="(24.07.2026)",
        credit="Gouverneur Martin Kocher",
        anchors=[
            "spiegelt einen Angebotsschock wider.",
            "längerfristigen Inflationserwartungen dauerhaft auf einem höheren Niveau verankern.",
        ],
        summary="7 月 24 日具名央行文章指出，通膨展望惡化主要反映外部供給衝擊；能源成本可能傳至其他價格及通膨預期，因此需要防止長期預期持續在較高水準定錨。",
        section="Governor-authored OeNB blog; explicit paragraphs on supply shocks and expectations, not a new interest-rate forecast",
    ),
]


def run():
    roster_path = (
        ROOT / "data/official_sources/ecb_governing_council_roster_20260927.html"
    )
    roster = lxml.html.fromstring(roster_path.read_bytes())
    dest = (
        ROOT / "data/official_sources/reviewed_official_profile_summaries_20260927.json"
    )
    evidence = json.loads(dest.read_text())
    proofs = {r["speaker"]: r for r in evidence["reviews"]}
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as conn:
        for spec in SPECS:
            path = (
                ROOT
                / f"data/official_sources/national_profile_manual_{spec['index']}_20260927.json"
            )
            raw = json.loads(path.read_text())["raw"]
            url = re.search(r"\((https://[^)]+)\)", raw.splitlines()[0]).group(1)
            from urllib.parse import urlparse

            assert urlparse(url).netloc == spec["host"] and spec["credit"] in raw
            source_paths = [path, roster_path]
            if "date_index" in spec:
                registry = (
                    ROOT
                    / f"data/official_sources/national_profile_manual_{spec['date_index']}_20260927.json"
                )
                registry_raw = json.loads(registry.read_text())["raw"]
                assert (
                    "https://www.centralbank.cy/en/the-governor/governor-speeches"
                    in registry_raw.splitlines()[0]
                )
                assert (
                    spec["date_text"] in registry_raw and spec["credit"] in registry_raw
                )
                assert re.search(
                    re.escape(spec["date_text"])
                    + r"\s*L\d+:.*"
                    + re.escape(spec["credit"]),
                    registry_raw,
                )
                source_paths.append(registry)
            else:
                assert " ".join(spec["date_text"].split()) in " ".join(raw.split())
            clean = " ".join(raw.split())
            assert all(x in clean for x in spec["anchors"])
            cards = [
                n.getparent().getparent()
                for n in roster.xpath('//div[@class="header"]/div[@class="title"]')
                if "".join(n.itertext()) == spec["name"]
            ]
            assert len(cards) == 1
            role = " ".join(
                " ".join(
                    cards[0].xpath('./div[@class="content-box"]/p')[0].itertext()
                ).split()
            )
            signal = spec["summary"] + " 未推定目前鷹鴿立場或未來利率。"
            proof = dict(
                bank="ECB",
                speaker=spec["name"],
                role=role,
                signal=signal,
                date=spec["date"],
                stance="unclassified",
                source_url=url,
                verification_scope="reviewed_profile_summary_only",
                verified_at="2026-09-27",
                source_section=spec["section"],
                supporting_text_anchors=spec["anchors"],
                identity_source_url="https://www.ecb.europa.eu/ecb/decisions/govc/html/index.en.html",
                raw_sources=[
                    dict(
                        path=str(p.relative_to(ROOT)),
                        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    )
                    for p in source_paths
                ],
            )
            proofs[spec["name"]] = proof
            conn.execute(
                "UPDATE central_bank_officials SET role=?,stance='unclassified',signal=?,evidence_date=?,source_url=?,updated_at=? WHERE bank='ECB' AND name=?",
                (role, signal, proof["date"], url, utc_now(), spec["name"]),
            )
    evidence["reviews"] = list(proofs.values())
    dest.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    return dict(verified=len(SPECS))


if __name__ == "__main__":
    print(run())
