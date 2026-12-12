"""Reconcile three unsupported claims against named official publications."""

import hashlib
import json
from pathlib import Path

import lxml.html
import requests

from backend.storage.sqlite_store import (
    CENTRAL_BANKS_PATH,
    COUNTRY_DIR,
    ROOT,
    connect,
    utc_now,
)

SOURCES = ROOT / "data/official_sources"
URLS = {
    "roster": "https://www.ecb.europa.eu/ecb/decisions/govc/html/index.en.html",
    "wunsch": "https://www.nbb.be/en/nieuws/welcome-and-introductory-speech-nbb-biennial-international-research-conference-2026",
    "pereira": "https://www.bis.org/speeches/20261013-opening-remarks-conference-main-findings-portugals-financial-sector-assessment-program",
    "raposo": "https://www.bis.org/speeches/20261013-introduction-panel-financial-risks-and-macroprudential-policy",
    "boe_release": "https://www.bankofengland.co.uk/news/2020/july/learning-about-money-and-financial-literacy-needs-jokes-and-games-say-children",
}
BOE_ID = "boe:2020-07-16:234"
DATE = "2026-12-13"


def save(path, data):
    content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content)
    tmp.replace(path)


def require(text, *anchors):
    if not all(s in text for s in anchors):
        raise ValueError("Official text no longer supports the reviewed passage")


def review(directory=None):
    documents, evidence, text = {}, {}, {}
    for name, url in URLS.items():
        if directory:
            raw = (Path(directory) / f"{name}.html").read_bytes()
        else:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            if response.url != url:
                raise ValueError("Unexpected source redirect")
            raw = response.content
        doc = lxml.html.fromstring(raw.decode())
        if doc.xpath('//link[@rel="canonical"]/@href') != [url]:
            raise ValueError("Unexpected official document")
        documents[name] = doc
        text[name] = " ".join(" ".join(doc.itertext()).split())
        digest = hashlib.sha256(raw).hexdigest()
        path = SOURCES / f"bank_{digest}.html"
        path.write_bytes(raw)
        evidence[name] = dict(path=str(path.relative_to(ROOT)), sha256=digest, url=url)

    require(
        text["wunsch"],
        "8 Oct 2026",
        "Opening remarks by Pierre Wunsch, Governor of the National Bank of Belgium",
        "trade-off between inflation and output",
        "destabilisation of inflation expectations",
    )
    require(
        text["pereira"],
        "Opening remarks by Mr Álvaro Santos Pereira, Governor of the Banco de Portugal",
        "Lisbon, 22 September 2026",
        "strengthened their capital and liquidity positions",
        "very severe adverse scenarios",
    )
    require(
        text["raposo"],
        "Clara Raposo",
        "Financial Sector Assessment Program (FSAP), Lisbon, 22 September 2026",
    )
    if documents["pereira"].xpath(
        '//meta[@name="citation_publication_date"]/@content'
    ) != ["2026-10-13"]:
        raise ValueError("BIS publication date changed")
    profiles = []
    for name, source, date, summary, section, scope in [
        (
            "Pierre Wunsch",
            "wunsch",
            "2026-10-08",
            "Wunsch 在比利時央行研究會議說明，暫時性供給衝擊可能同時推升通膨、壓低產出。若通膨大幅偏離目標並影響預期，央行也要考慮忽略衝擊的風險。",
            "比利時央行研究會議開場致詞，供給衝擊與通膨預期段落。",
            "比利時央行原文刊載日。",
        ),
        (
            "Álvaro Santos Pereira",
            "pereira",
            "2026-10-13",
            "Pereira 在葡萄牙金融部門評估會議指出，銀行資本與流動性已改善，壓力測試顯示銀行體系可承受嚴峻情境。日期採 BIS 刊載日。",
            "BIS 轉載具名開場致詞，Progress Recognised by the FSAP 段落。",
            "2026-10-13 為 BIS 出版欄位日期。Pereira 與 Raposo 兩篇介紹均載活動日期為 2026-09-22，與頁面 Date delivered 不一致，未據此認定實際演講日期。",
        ),
    ]:
        (node,) = documents["roster"].xpath(
            '//div[@class="header"]/div[@class="title" and normalize-space(.)=$speaker]',
            speaker=name,
        )
        (role,) = node.getparent().getparent().xpath('./div[@class="content-box"]/p')
        profiles.append(
            dict(
                bank="ECB",
                speaker=name,
                role=" ".join(role.text_content().split()),
                date=date,
                signal=summary,
                stance="unclassified",
                source_url=URLS[source],
                identity_source_url=URLS["roster"],
                source_section=section,
                date_scope=scope,
                verified_at=DATE,
                verification_scope="reviewed_profile_summary_only",
                raw_sources=[evidence[source], evidence["roster"]]
                + ([evidence["raposo"]] if source == "pereira" else []),
            )
        )
    parent = SOURCES / "boe_web_captures/capture_039.json"
    capture = json.loads(parent.read_text())
    title = capture["raw"].split(" | ")[0]
    require(
        title,
        "Everyday economics: the importance of financial education post-Covid - speech by Andrew Bailey",
    )
    require(
        capture["raw"],
        "Published on 16 July 2020",
        "Andrew Bailey Governor, Bank of England",
    )
    quote = "The current economic situation has demonstrated the importance of financial education."
    require(
        text["boe_release"],
        "16 July 2020",
        "Money and Me will be launched",
        "Everyday Economics: the importance of financial education post-Covid",
        "Andrew Bailey, Governor of the Bank of England, said: “" + quote,
    )
    paragraph = text["boe_release"].split("said: “" + quote, 1)[1]
    excerpt = " ".join((quote + paragraph).split()[:20])
    proof = evidence["boe_release"]
    check = dict(
        bank="BOE",
        speaker="Andrew Bailey",
        date="2020-07-16",
        title=title,
        source_url=URLS["boe_release"],
        summary="英國央行同日新聞稿引述 Bailey，當時的經濟情況凸顯金融教育的重要性。僅核對新聞稿具名引言，未取得活動逐字稿。",
        original_excerpt=excerpt,
        source_section="Money and Me 發布新聞稿中 Andrew Bailey 的具名引言，另以活動頁核對講者與日期。",
        verification_scope="displayed_excerpt_only",
        verified_at=DATE,
        response_sha256=proof["sha256"],
        local_source_path=proof["path"],
        parent_source_path=str(parent.relative_to(ROOT)),
        parent_response_sha256=hashlib.sha256(parent.read_bytes()).hexdigest(),
    )
    return profiles, check, capture["url"]


def apply(directory=None):
    profiles, check, old_url = review(directory)
    config = json.loads(CENTRAL_BANKS_PATH.read_text())
    banks = {b["country"]: b for b in config["banks"]}
    (event,) = [
        r
        for r in banks["UK"]["communications"]
        if r["title"] == check["title"] and r["date"] == check["date"]
    ]
    officials = {r["name"]: r for r in banks["EA"]["officials"]}
    archive = ROOT / "data/audits/bank_claims_20261213.json"
    with (
        connect(COUNTRY_DIR / "market_ea.sqlite3") as ea,
        connect(COUNTRY_DIR / "market_uk.sqlite3") as uk,
    ):
        original = dict(
            uk.execute(
                "SELECT * FROM central_bank_communications WHERE id=?", (BOE_ID,)
            ).fetchone()
        )
        if (
            original["source_url"] not in (old_url, check["source_url"])
            or original["title"] != check["title"]
        ):
            raise ValueError("Unexpected BoE record")
        if not archive.exists():
            save(
                archive,
                dict(
                    rows=[original],
                    event=event,
                    profiles=[officials[p["speaker"]] for p in profiles],
                ),
            )
        for p in profiles:
            fields = dict(
                role=p["role"],
                signal=p["signal"],
                stance=p["stance"],
                evidence_date=p["date"],
                source_url=p["source_url"],
            )
            if (
                ea.execute(
                    """UPDATE central_bank_officials SET role=:role,signal=:signal,stance=:stance,evidence_date=:evidence_date,
                source_url=:source_url,updated_at=:now WHERE bank='ECB' AND name=:speaker AND source_url IN (:roster,:source_url)""",
                    dict(
                        **fields,
                        now=utc_now(),
                        speaker=p["speaker"],
                        roster=URLS["roster"],
                    ),
                ).rowcount
                != 1
            ):
                raise ValueError("Unexpected ECB profile")
            officials[p["speaker"]].update(fields)
        event.update(
            summary=check["summary"],
            signal="unclassified",
            stance_score=0,
            trigger_reason="",
            focus="education",
            reaction_weights={},
            source_url=check["source_url"],
        )
        uk.execute(
            """UPDATE central_bank_communications SET summary=?,source_url=?,signal='unclassified',stance_score=0,
            focus='education',trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?""",
            (check["summary"], check["source_url"], utc_now(), BOE_ID),
        )
        save(
            SOURCES / "reviewed_official_profile_summaries_20261213.json",
            dict(reviews=profiles),
        )
        save(
            SOURCES / "boe_news_reviews_20261213.json",
            dict(reviews=[dict(status="verified_excerpt", check=check)]),
        )
        save(CENTRAL_BANKS_PATH, config)
    print("Verified and applied", [p["speaker"] for p in profiles], check["speaker"])


if __name__ == "__main__":
    apply()
