"""Source-text themes and conditional transmission channels, without invented surprises."""

import re

THEMES = (
    dict(
        id="inflation",
        label="通膨與能源價格",
        pattern=r"\b(?:inflation|cpi|pce|consumer prices?|oil|crude|energy prices?|tariffs?)\b|通膨|通脹|油價|關稅",
        condition="若通膨或成本壓力高於市場原先預期；低於預期則需檢查反向影響。",
        rates="降息預期可能延後，短端利率及通膨補償可能上修；能源衝擊也可能同時壓低成長。",
        bonds="名目殖利率上升通常壓低固定利率債價格；需拆分實質利率、通膨補償與存續期間。",
        fx="相對升息預期可能支撐該幣，但進口能源成本、貿易條件及避險流量可能抵銷。",
    ),
    dict(
        id="policy",
        label="央行與政策路徑",
        pattern=r"\b(?:fed|federal reserve|fomc|ecb|boe|boj|pboc|central bank|interest rates?|rate cuts?|rate hikes?|hawkish|dovish|monetary policy)\b|央行|降息|升息",
        condition="先比較決議、指引與市場定價；不能只憑升息或降息字樣判定政策驚喜。",
        rates="若路徑比定價更偏緊，短端利率可能上移；較寬鬆則可能下移，另看曲線斜率。",
        bonds="偏緊訊號可能壓低短中天期債價；長端還受成長、通膨與期限溢酬影響。",
        fx="較高的相對利率預期通常支撐該幣；需比較另一幣別的政策路徑與避險需求。",
    ),
    dict(
        id="growth",
        label="成長、就業與消費",
        pattern=r"\b(?:gdp|growth|recession|payrolls?|jobs?|employment|unemployment|wages?|retail sales|pmi|manufacturing|consumer spending|layoffs?)\b|就業|失業|薪資|經濟成長|衰退",
        condition="需核對實際數據、共識及前值修正；數據較強或較弱本身不等於超出預期。",
        rates="若成長或就業強於預期，寬鬆定價可能收斂；轉弱時可能增加降息定價。",
        bonds="成長轉弱可能支撐高品質公債，但企業債信用利差可能擴大；轉強時方向可能相反。",
        fx="強於預期可能透過相對成長與利差支撐該幣；衰退與避險環境可能改變效果。",
    ),
    dict(
        id="risk",
        label="地緣政治與避險",
        pattern=r"\b(?:war|conflict|missiles?|invasion|geopolitical|sanctions?|risk.off|safe.haven|ceasefire|trade war)\b|戰爭|衝突|制裁|停火|避險",
        condition="先辨識事件是否升級、降溫，以及是否衝擊能源、運輸或金融流動性。",
        rates="避險與成長擔憂可能壓低利率，但能源通膨或財政壓力可能推升長端利率。",
        bonds="高品質公債可能受避險買盤支持，信用債及受衝擊國家債券可能承壓。",
        fx="美元、日圓及瑞郎可能受避險流量影響；能源進口國與事件當事國貨幣需分開看。",
    ),
    dict(
        id="supply",
        label="財政、公債供給與拍賣",
        pattern=r"\b(?:bond auction|treasury auction|gilt auction|bond issuance|debt issuance|government borrowing|fiscal|budget|deficits?|debt ceiling)\b|公債供給|發債|拍賣|財政|赤字",
        condition="需比較發行量與預期、拍賣需求、尾差及央行資產負債表安排。",
        rates="供給超預期或拍賣偏弱可能推升期限溢酬與長端殖利率，未必等同政策利率上升。",
        bonds="長天期債可能對供給壓力更敏感；需求強或供給低於預期時需檢查反向影響。",
        fx="較高殖利率可能吸引資金，但財政可信度下滑可能拖累貨幣，不能只用利差判斷。",
    ),
    dict(
        id="liquidity",
        label="銀行、流動性與信用",
        pattern=r"\b(?:banking crisis|bank failure|liquidity|funding stress|credit spreads?|default|repo|deposit outflows?)\b|流動性|違約|信用利差|存款流失",
        condition="需區分短暫資金壓力、信用損失與政策流動性支援。",
        rates="資金緊張可能推升短期融資利率；若引發政策支援，政策利率預期可能下修。",
        bonds="信用利差可能擴大，公債可能受避險支持；流動性折價可能同時壓低多類資產。",
        fx="美元融資需求與跨幣別資金成本可能上升，需核對基差與實際資金流向。",
    ),
    dict(
        id="fx",
        label="匯率政策與干預",
        pattern=r"\b(?:currency intervention|yen intervention|fx intervention|exchange.rate policy|currency peg|devaluation|capital controls?)\b|匯市干預|貶值政策|資本管制",
        condition="先確認官方措施、執行規模與市場是否已事先定價。",
        rates="干預及資金回收可能影響貨幣市場流動性，持續性仍取決於政策利差。",
        bonds="外匯存底調整可能改變債券需求；需實際交易或資金流資料才能確認。",
        fx="干預可能短期改變匯率與波動，持續方向還需利差、政策可信度及資金流支持。",
    ),
)


def analyze_news(title, summary=""):
    text = f"{title} {summary}"
    drivers = []
    for theme in THEMES:
        matches = list(re.finditer(theme["pattern"], text, re.I))
        if not matches:
            continue
        drivers.append(
            {
                **{key: value for key, value in theme.items() if key != "pattern"},
                "evidence": list(dict.fromkeys(match.group(0) for match in matches))[
                    :4
                ],
            }
        )
    return dict(
        method="keyword_scenarios",
        basis="標題與 RSS 摘要" if summary else "僅標題",
        drivers=drivers[:4],
        note="條件式傳導分析；未取得市場共識、完整原文或事件窗行情，不判定實際驚喜或因果。",
    )


def market_relevant(title, summary=""):
    text = f"{title} {summary}"
    return bool(analyze_news(title, summary)["drivers"]) or bool(
        re.search(
            r"\b(?:markets?|stocks?|bonds?|yields?|currenc(?:y|ies)|forex|dollar|sterling|euro|yen|yuan|econom(?:y|ic)|finance|trade|investment|investors?)\b",
            text,
            re.I,
        )
    )
