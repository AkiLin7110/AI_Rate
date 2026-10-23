"""
backend/research/theme_analysis.py
研報交易主題與零推論核心觀點提煉引擎（Zero-Generator Architecture）
嚴格依據真實研報文字層內容提煉結構化交易主題 (Trading Themes)、
核心結論 (Zero Inference)、關鍵論據與策略建議，並同步入庫至 trading_themes 與 reports。
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

from backend.settings import SHARED_DB


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_complete_sentence(text: str, max_chars: int = 240) -> str:
    """Return complete sentence or clause without cutting words/sentences in half."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned

    sub = cleaned[:max_chars]
    for delim in ["。", "；", "！", "？", ". ", "! ", "? "]:
        idx = sub.rfind(delim)
        if idx >= 30:
            return cleaned[: idx + len(delim.strip())]

    for delim in ["，", "、", "; ", ", "]:
        idx = sub.rfind(delim)
        if idx >= 30:
            return cleaned[:idx] + "..."

    idx = sub.rfind(" ")
    if idx >= 30:
        return cleaned[:idx] + "..."

    return sub


def _sentences(text: str) -> List[str]:
    cleaned = re.sub(r"\r\n|\r", "\n", text)
    parts = re.split(r"(?<=[.!?•\n])\s+", cleaned)
    return [p.strip() for p in parts if len(p.strip()) > 15]


def _detect_country(title: str, text: str) -> str:
    combined = (title + " " + text[:600]).lower()
    if any(k in combined for k in ["australia", "rba", "acgb", "aussie", "aud"]):
        return "AU"
    if any(k in combined for k in ["new zealand", "rbnz", "nzgb", "kiwi", "nzd"]):
        return "NZ"
    if any(k in combined for k in ["mexico", "banxico", "pemex", "peso", "mxn"]):
        return "MX"
    if any(k in combined for k in ["japan", "boj", "jgb", "tonar", "yen", "jpy"]):
        return "JP"
    if any(
        k in combined for k in ["gilt", "boe", "mpc", "sonia", "uk rates", "sterling"]
    ):
        return "UK"
    if any(
        k in combined
        for k in [
            "ecb",
            "bund",
            "oat",
            "btp",
            "bonos",
            "estr",
            "€str",
            "euro area",
            "eur/uk",
        ]
    ):
        return "EA"
    if any(
        k in combined
        for k in [
            "treasury",
            "fomc",
            "fed",
            "ust",
            "sofr",
            "us rates",
            "united states",
            "dollar",
        ]
    ):
        return "US"
    return "US"


# 個股、活動邀請等非利率研報不產生交易主題。
_NON_RATES_TITLE = [
    "corporate access",
    "webinar",
    "replay",
    "reminder",
    "invitation",
    "invite",
    "expert access",
    "road freight",
    "fireside chat",
    "retail detail",
    "call series",
    "corp.",
    "corporation",
    "inc.",
    "co.",
    "holdings",
    "technology",
    "equity",
    "energy services",
    "therapeutics",
    "aviation",
    "small cap",
    "consumer discretionary",
]
# 交易主題只收利率、外匯與信用部位，個股評等與目標價不列入。
_RATES_FX_TRADE = re.compile(
    r"\b(?:\d+s\s*/?\s*\d+s|\d+(?:y|yr|-year)\b|steepen\w*|flatten\w*|swaps?|"
    r"swaptions?|curve|duration|bonds?|treasur\w*|gilts?|bunds?|jgbs?|oats?|btps?|"
    r"acgbs?|ndirs|ois|irs|sofr|€str|estr|sonia|tona|tiie|breakevens?|tips|linkers?|"
    r"basis|receivers?|payers?|butterfl\w*|belly|front[- ]end|long[- ]end|usd|eur|"
    r"jpy|gbp|aud|nzd|cad|chf|sek|nok|cny|cnh|krw|inr|myr|fx|hy|ig|cds|credit)",
    re.I,
)
_EQUITY_RATING = re.compile(
    r"\b(?:buy|hold|sell|neutral|overweight|underweight|reduce)\s+(?:rating|rated)\b"
    r"|\b(?:tp|target\s+price)\b",
    re.I,
)


def extract_themes_from_report(
    rep: Dict[str, Any], analysis: Dict[str, Any] | None = None
) -> List[Dict[str, Any]]:
    """
    從研報原文的建議句提煉交易主題 (Trading Themes)，每個主題對應一句原文建議。
    遵循 Zero-Generator 原則：核心驅動、風險與出處皆為原句；原文沒有的欄位留空。
    """
    title = rep.get("title", "") or ""
    if any(k in title.lower() for k in _NON_RATES_TITLE):
        return []
    analysis = analysis or _analyze_report(rep)
    rep_id = rep.get("id", "")
    prose = analysis["prose"]
    core = analysis["core"]
    risk = analysis["risk"]

    themes: List[Dict[str, Any]] = []
    trades = [
        s
        for s in analysis["strategy"]
        if _RATES_FX_TRADE.search(s["text"]) and not _EQUITY_RATING.search(s["text"])
    ]
    for index, rec in enumerate(trades, start=1):
        before = [
            s for s in prose if s["unit"] == rec["unit"] and s["pos"] < rec["pos"]
        ]
        driver = before[-1] if before else core
        if driver and driver["pos"] == rec["pos"]:
            driver = None
        paragraph = " ".join(s["text"] for s in prose if s["unit"] == rec["unit"])
        themes.append(
            {
                "id": f"{rep_id}-theme-{index}",
                "report_id": rep_id,
                "country": _detect_country(title, rec["text"]),
                "title": _clip(rec["text"], 90),
                "driver": _clip(driver["text"], 400) if driver else "",
                "driver_zh": "",
                "recommended_expression": _clip(rec["text"], 400),
                "research_recommendation": "",
                "original_section": "",
                "original_page": f"Page {rec['page']}" if rec["page"] else "",
                "original_paragraph": _clip(paragraph, 800),
                "horizon": "",
                "risk_catalyst": _clip(risk["text"], 300) if risk else "",
                "asset_class": rep.get("asset_class") or "bond",
                "source": rep.get("source_name", "Broker Research"),
            }
        )
    return themes


DISCLAIMER_PHRASES = [
    "solely for informational purposes",
    "not intended to be an invitation",
    "solicitation or offer",
    "does not constitute investment advice",
    "in accordance with the laws",
    "people's republic of china",
    "people’s republic of china",
    "excluding hong kong",
    "analysts responsible for preparing",
    "received compensation based upon",
    "past performance is not",
    "barclays does not provide",
    "disclaimer",
    "terms and conditions",
    "copyright",
    "all rights reserved",
    "rating suspended",
    "investment bank of barclays",
    "rating system using terms",
    "important disclosures",
    "analyst certifications",
    "intended for use by",
    "price target",
    "potential upside/downside",
    "source: bloomberg",
    "chpc & beverages",
    "specialty retail",
    "energy services &",
    "receive fees",
    "fees from customers",
    "introducers of business",
    "share in such fees",
    "regulatory requirements",
    "not personal advice",
    "does not consider your financial situation",
    "important notice at the end",
    "view full report on",
    "back to top",
    "compiled from research reports",
    "full list of all publications",
    "barclays capital inc",
    "exclusive use of",
    "bank sinopac",
    "for the exclusive use",
    "summary of changes",
    "table of contents",
    "target price changes",
    "equity research",
    "stock rating",
    "industry view",
    "reproduced without permission",
    "neither the information nor any opinion",
    "for institutional investors and is not subject",
    "finra rule",
    "trades the securities covered",
    "trading interests may be contrary",
    "please see analyst certifications",
    "trading desks may have",
    "long and / or short position",
    "long and/or short",
    "have or have had interests",
    "customers may have",
    "own account and on a discretionary basis",
    "conflicts of interest",
    "refer to the important notice",
    "financial situation or goals",
    # 監管揭露與投資人憲章等合規噪音 (SEBI, Compliance, Registry, Template Noise)
    "investor charter",
    "sebi",
    "securities and exchange board of india",
    "compliance officer",
    "private limited regd",
    "registered office",
    "mahatma gandhi road",
    "cin-u",
    "cin -",
    "fort, mumbai",
    "mumbai-400",
    "vision and mission statements for investors",
    "disclosures & disclaimer",
    "subheadline, 16pt",
    "title of report",
    "play video with",
    "grievance redressal",
    "regulatory requirements only",
    "statutory disclosure",
    "research analyst (ra)",
    "to provide an independent unbiased view",
    "invest with knowledge & safety",
    "coverage on listed indian securities only",
    "characters or 30+ words",
    "characters or 80+ words",
    "words can fill each bullet point",
    "best that analysts keep to a maximum",
    "filled this space 80mm",
    "hard return, for 2 lines",
    "title - 1 line",
    "subheadline - 1 line",
    "date spotlightasset",
    "asset | subcategory",
    "www.research.hsbc.com",
    "filing complaints",
    "smartodr",
    "scores 2.0",
    "raasb",
    "bandra-kurla",
    "rights of investors",
    "expectations from the investors",
    "responsibilities of investors",
    # 評等分布與投資銀行業務揭露
    "mandatory disclosures",
    "supplied material services",
    "investment banking services",
]

METADATA_PATTERNS = [
    r"@jpmorgan\.com",
    r"@barclays\.com",
    r"@morganstanley\.com",
    r"@nomura\.com",
    r"@anz\.com",
    r"@hsbc\.co",
    r"\(\d+-\d+\)\s*\d+-\d+",
    r"\+\d{1,3}\s*\d{3,4}",
    r"Securities LLC",
    r"Bank PLC",
    r"Global Markets Research",
    r"Statistics for .* auctions",
    r"Date\s+Yield\s+\(%\)\s+Size",
    r"Figure \d+:",
    r"Chart \d+:",
    r"CIN-[A-Z0-9]+",
    r"Regd\.\s*Off",
    r"Compliance Officer:",
    r"Investor Charter",
    r"Mahatma Gandhi Road",
    r"\bSEBI\b",
    r"Telephone:\s*\+?\d+",
    r"Website:\s*http",
    r"Email:\s*[\w\.-]+@",
    r"Subheadline,\s*\d+pt",
    r"characters or \d+\+? words",
    r"filled this space",
    r"Title of report",
    r"Play video with",
]


def _clean_sentence(text: str) -> str:
    cleaned = re.sub(r"[\w\.-]+@[\w\.-]+\.\w+", "", text)
    cleaned = re.sub(
        r"\+?\d{1,3}[- ]?\(?\d{2,4}\)?[- ]?\d{3,4}[- ]?\d{3,4}", "", cleaned
    )
    # Nomura 分析師署名（Kyohei Morita - NSC / ...）
    cleaned = re.sub(
        r"(?:\b[A-Z][\w'’-]+(?: [A-Z][\w'’-]+)+ - (?:NSC|NIplc|NSL|NIHK|NFASL|NSFSPL)"
        r"\b\s*/?\s*)+",
        "",
        cleaned,
    )
    cleaned = re.sub(
        r"This document is being provided for the exclusive use of.*",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # 圖表參照括號常夾帶文字層錯亂的圖說
    cleaned = re.sub(
        r"\s*\((?:see\s+)?(?:Figure|Fig\.|Exhibit|Chart)\s*\d+[^)]*\)", "", cleaned
    )
    cleaned = re.sub(r"^[•\-*◆■]\s*", "", cleaned)
    # 修正字元間隔過大問題 (例如 I n t e r m e d i a t e y i e l d s)
    if re.search(r"(?:[A-Za-z]\s){4,}[A-Za-z]", cleaned):
        cleaned = re.sub(r"(?<=\b[A-Za-z]) (?=[A-Za-z]\b)", "", cleaned)
        cleaned = re.sub(
            r"\b((?:[A-Za-z]\s+){3,}[A-Za-z])\b",
            lambda m: m.group(0).replace(" ", ""),
            cleaned,
        )
    return cleaned


def _is_disclaimer_or_noise(text: str) -> bool:
    t = text.strip()
    t_lower = t.lower()
    if any(p in t_lower for p in DISCLAIMER_PHRASES):
        return True
    if any(re.search(pat, text, re.I) for pat in METADATA_PATTERNS):
        return True
    if len(t) < 25:
        return True
    # 過濾未格式化的利率統計表格數值串 (例如 4wk 3.67 0.0 0.0 4.5 15.4 3.63 3.56 3.71 71% 8wk 3.76...)
    if (
        len(re.findall(r"\b(?:[0-9]+(?:wk|w|m|y)|[0-9]+s/[0-9]+s)\s+[-\d\.]+", t, re.I))
        >= 3
    ):
        return True
    # 過濾公債標售連續數值串 (例如 11-Mar 4.217 39 0.8 2.45...)
    if len(re.findall(r"\b\d{2}-[a-zA-Z]{3}\s+\d+\.\d+", t)) >= 2:
        return True
    # 過濾表格欄位標題與標記
    if any(
        p in t_lower
        for p in [
            "statistics for various on-the-run",
            "statistics for 10-year treasury",
            "1d chg (bp)",
            "wtd chg (bp)",
            "qtd chg (bp)",
            "ytd chg (bp)",
            "3m avg 3m low",
            "3m pctl",
            "bid/ cover",
            "bid/cover",
            "direct (%)",
            "indirect (%)",
            "end user (%)",
            "inv. mgr (%)",
        ]
    ):
        return True
    # 過濾圖表座標軸數值刻度 (例如 0 100 200 300 400 500 600)
    if re.match(r"^(?:\d+\s+){3,}", t):
        return True
    # 過濾章節開頭標籤與頁碼 (例如 1 Demographics ● Economics September 2026 或 Source: HSBC)
    if t_lower.startswith("source:") or t_lower.startswith("spotlight"):
        return True
    if re.match(r"^\d+\s+[A-Za-z]+(?:\s*[●•-]\s*[A-Za-z]+)?\s+[A-Za-z]+\s+\d{4}", t):
        return True
    if re.match(r"^[A-Za-z]+(?:\s*[●•-]\s*[A-Za-z]+)?\s+[A-Za-z]+\s+\d{4}\s+\d+", t):
        return True
    return False


_PAGE_MARKER = re.compile(r"^\[Page (\d+)\]$")
_BULLET_PREFIX = re.compile(r"^(?:[•◆■▪●◦▶►]|[-*–](?=\s))\s*")
_ABBREVIATION_END = re.compile(
    r"\b(?:U\.S|U\.K|e\.g|i\.e|vs|etc|approx|est|Inc|Co|Ltd|No|Mr|Ms|Dr|Fig|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.$"
)
# PDF 文字層的寬度約 80-95 字元；較短且未接續的行視為標題或段落結尾。
_WRAPPED_LINE_MIN = 45
_CONTINUED_LINE = re.compile(
    r"\b(?:vs\.?|of|the|and|on|in|to|for|a|an|with|at|by|from|or|than|as|our|"
    r"we|is|are)$",
    re.I,
)


def _report_units(body: str) -> List[Dict[str, Any]]:
    """依 [Page N] 標記與 PDF 硬換行重組段落，bullet、空行與短行皆為分段點。"""
    units: List[Dict[str, Any]] = []
    lines: List[str] = []
    page = None
    unit_page = None

    def flush() -> None:
        if lines:
            units.append({"text": " ".join(lines), "page": unit_page})
            lines.clear()

    for raw in re.sub(r"\r\n|\r", "\n", body or "").split("\n"):
        line = raw.strip()
        marker = _PAGE_MARKER.match(line)
        if marker:
            flush()
            page = int(marker.group(1))
            continue
        if not line:
            flush()
            continue
        bullet = _BULLET_PREFIX.match(line)
        if bullet:
            flush()
            line = line[bullet.end() :].strip()
            if not line:
                continue
        if not lines:
            unit_page = page
        if lines and lines[-1].endswith("-") and not lines[-1].endswith(" -"):
            # 斷字換行（multi-\ndecade、AI-\nrelated）直接接回。
            lines[-1] += line
        else:
            lines.append(line)
        if len(line) < _WRAPPED_LINE_MIN and not (
            line.endswith((",", "-")) or _CONTINUED_LINE.search(line)
        ):
            flush()
    flush()
    return units


def _split_sentences(text: str) -> List[str]:
    pieces = re.split(
        r"(?<=[.!?])\s+(?=[\"“'(\[]?[A-Z0-9])|(?<=[。！？])|\s+[•◆■▪]\s+"
        r"|(?<=[.!?])[•◆■▪]\s*",
        text,
    )
    sentences: List[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if sentences and _ABBREVIATION_END.search(sentences[-1]):
            sentences[-1] += " " + piece
        else:
            sentences.append(piece)
    return sentences


def _report_sentences(body: str) -> List[Dict[str, Any]]:
    """回傳原文句子與所在頁碼、段落序號；句子內容只做空白與聯絡資訊清理。"""
    sentences: List[Dict[str, Any]] = []
    for unit_index, unit in enumerate(_report_units(body)):
        for text in _split_sentences(unit["text"]):
            cleaned = _clean_sentence(text)
            if cleaned:
                sentences.append(
                    {
                        "text": cleaned,
                        "page": unit["page"],
                        "unit": unit_index,
                        "pos": len(sentences),
                    }
                )
    return sentences


def _is_prose(text: str) -> bool:
    """排除表格數值列、目錄、聯絡資訊與標題，只保留完整敘述句。"""
    if _is_disclaimer_or_noise(text):
        return False
    if re.search(r"https?://|www\.|@|(?:\.\s?){5,}", text):
        return False
    if re.match(r"(?:Fig\.?|Figure|Exhibit|Chart|Table)\s*\d+", text):
        return False
    # 文字層字距錯亂後黏成一串的字（yearyieldshadtheirlargest…）
    if re.search(r"[A-Za-z]{30,}", text):
        return False
    if len(re.findall(r"\b\d{1,2}-[A-Z][a-z]{2}-\d{2}\b", text)) >= 2 or re.search(
        r"\s-\s-\s", text
    ):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z'’-]*", text)
    cjk = re.findall(r"[぀-ヿ一-鿿]", text)
    if len(words) < 7 and len(cjk) < 20:
        return False
    letters = sum(ch.isalpha() for ch in text)
    if letters < 0.55 * len(text.replace(" ", "")):
        return False
    upper = sum(ch.isupper() for ch in text)
    return not (len(words) >= 7 and upper > 0.5 * letters)


# 作者明確提出的建議（第一人稱建議動詞、交易部位用語）。
_STRONG_RECOMMENDATION = [
    r"\b(?:we|i)\s+(?:would\s+|still\s+|continue\s+to\s+|now\s+|also\s+)?"
    r"(?:recommend|favou?r)\b",
    r"\bcontinu(?:e|ing)\s+to\s+recommend\b",
    r"\brecommend(?:ed|s)?\s+(?:holding|buying|selling|receiving|paying|entering|"
    r"adding|taking|maintaining|staying|positioning|going|being)\b",
    r"\b(?:our|top)\s+(?:trade\s+idea|trade\s+recommendation|recommended\s+trade|"
    r"preferred\s+trade|trade)s?\s*(?:is|are|:)",
    r"\b(?:we|i)\s+(?:remain|stay|are|turn|go)\s+(?:tactically\s+|structurally\s+)?"
    r"(?:long|short|overweight|underweight|received|paid)\b",
]
# 需搭配交易標的才算建議，避免把行情描述或經濟預測當成建議。
_WEAK_RECOMMENDATION = [
    r"\b(?:we|i)\s+(?:would\s+|still\s+|continue\s+to\s+)?(?:like|prefer|suggest|advise|"
    r"maintain|keep|hold|reiterate|initiate|enter|add|close|exit|unwind|fade|buy|"
    r"sell|receive|pay|look\s+to|see\s+value\s+in)\b",
    r"\b(?:stay|remain|go)\s+(?:long|short|overweight|underweight)\b",
    r"^(?:favou?r|buy|sell|receive|pay|stay|maintain|hold|enter|initiate|add|fade|"
    r"retain|take\s+profits?|use\s+any)\b",
    r"^(?:go\s+)?(?:long|short)\s+(?!term\b|end\b|run\b|dated\b)",
]
# 維持「預測／基準情境」屬經濟觀點，不是交易建議。
_MAINTAINED_VIEW = re.compile(
    r"\b(?:maintain|keep|hold|reiterate)\s+(?:the\s+|our\s+)?(?:[\w-]+\s+){0,3}?"
    r"(?:base\s+case|view|forecasts?|expectations?|call|assumptions?|outlook|"
    r"estimates?|bias)\b"
)
_TRADE_INSTRUMENT = re.compile(
    r"\b(?:\d+s\s*/?\s*\d+s|\d+(?:y|m|yr|-year)\b|steepen\w*|flatten\w*|swaps?|"
    r"swaptions?|spreads?|curve|duration|bonds?|notes?|bills?|treasur\w*|gilts?|"
    r"bunds?|jgbs?|oats?|btps?|acgbs?|ois|irs|sofr|€str|estr|sonia|tona|tiie|"
    r"breakevens?|tips|linkers?|futures?|basis|receivers?|payers?|butterfly|fly|"
    r"belly|front[- ]end|long[- ]end|carry|usd|eur|jpy|gbp|aud|nzd|cny|cnh|krw|"
    r"inr|fx|hy|ig|cds|credit|equit(?:y|ies)|stocks?|positions?|exposure)",
    re.I,
)


def _recommendation_score(text: str) -> int:
    """0 表示不是建議；3 以上為作者明確建議，分數越高語氣越明確。"""
    lowered = text.lower().strip(" \"“'")
    if re.search(
        r"\brecommend\w*\s+(?:that\s+)?(?:you|investors|readers|clients)\s+"
        r"(?:read|consult|refer|review|seek)",
        lowered,
    ):
        return 0
    if any(re.search(p, lowered) for p in _STRONG_RECOMMENDATION):
        score = 3
    elif any(re.search(p, lowered) for p in _WEAK_RECOMMENDATION):
        if _MAINTAINED_VIEW.search(lowered) or re.search(
            r"\bprefer\s+to\s+(?:look|use|measure|focus|think|view|wait|assess|"
            r"analy[sz]e|compare|rely)\b",
            lowered,
        ):
            return 0
        score = 2
    else:
        return 0
    if _TRADE_INSTRUMENT.search(text):
        score += 1
    return score if score >= 3 else 0


# 作者對市場或經濟的明確觀點。
_AUTHOR_VIEW = re.compile(
    r"\b(?:we|i)\s+(?:now\s+|still\s+|continue\s+to\s+|also\s+|therefore\s+|\w+ly\s+)?"
    r"(?:expect|think|believe|forecast|anticipate|estimate|project|argue|judge|"
    r"look\s+for|(?:remain|are)\s+(?:constructive|cautious|bullish|bearish|neutral))\b"
    r"|\bour\s+(?:base\s+case|central\s+scenario|view|forecast|baseline|core\s+view|"
    r"house\s+view|call)\b"
    r"|\bin\s+our\s+(?:view|opinion)\b"
    r"|\bwe\s+(?:revise[sd]?|lower(?:ed)?|raise[sd]?|upgrade[sd]?|downgrade[sd]?)\b"
    r"|と予想|と考え|見込ん|と見て|と判断",
    re.I,
)
_KEY_DATA = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|bps?\b|bn\b|tn\b|billion|trillion|ppt|pts?\b|k\b|億|兆)"
    r"|\d+(?:\.\d+)?%?\s*(?:m-o-m|y-o-y|q-o-q|m/m|y/y|q/q|yoy|mom|qoq)\b",
    re.I,
)
_KEY_DATA_TOPICS = [
    "forecast",
    "expect",
    "inflation",
    "growth",
    "yield",
    "target",
    "auction",
    "deficit",
    "rates",
    "spread",
    "curve",
    "pce",
    "cpi",
    "ppi",
    "gdp",
    "payroll",
    "unemployment",
    "spending",
    "policy",
    "hike",
    "cut",
]
_RISK_STATEMENT = re.compile(
    r"\b(?:key|main|biggest|upside|downside|primary)\s+risks?\b"
    r"|\brisks?\s+(?:to\s+(?:our|this|the)\s+(?:view|call|trade|forecast)|include)\b"
    r"|\bthe\s+risk\s+is\b",
    re.I,
)
_MAX_STRATEGY_SENTENCES = 3
_MAX_KEY_DATA_SENTENCES = 4
# 核心結論只看報告前段，避免挑到附錄或內文深處的次要觀點。
_CORE_SEARCH_WINDOW = 15


def _dedupe_key(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower())[:60]


def _analyze_report(rep: Dict[str, Any]) -> Dict[str, Any]:
    """挑出原文中的核心結論、交易建議、關鍵數據與風險句，全部為原句，找不到即留空。"""
    prose = [s for s in _report_sentences(rep.get("body") or "") if _is_prose(s["text"])]

    scored = [(s, _recommendation_score(s["text"])) for s in prose]
    strategy: List[Dict[str, Any]] = []
    seen = set()
    for s, _ in sorted(
        (item for item in scored if item[1]), key=lambda x: (-x[1], x[0]["pos"])
    ):
        key = _dedupe_key(s["text"])
        if key not in seen:
            seen.add(key)
            strategy.append(s)
        if len(strategy) == _MAX_STRATEGY_SENTENCES:
            break
    strategy.sort(key=lambda s: s["pos"])

    used = {_dedupe_key(s["text"]) for s in strategy}
    remaining = [s for s in prose if _dedupe_key(s["text"]) not in used]
    lead = remaining[:_CORE_SEARCH_WINDOW]
    core = next((s for s in lead if _AUTHOR_VIEW.search(s["text"])), None) or (
        lead[0] if lead else None
    )
    if core:
        used.add(_dedupe_key(core["text"]))

    data = [
        s
        for s in prose
        if _KEY_DATA.search(s["text"]) and _dedupe_key(s["text"]) not in used
    ]
    data.sort(
        key=lambda s: (
            -(
                sum(2 for k in _KEY_DATA_TOPICS if k in s["text"].lower())
                + (2 if (s["page"] or 1) <= 2 else 0)
            ),
            s["pos"],
        )
    )
    key_data: List[Dict[str, Any]] = []
    for s in data:
        key = _dedupe_key(s["text"])
        if key not in used:
            used.add(key)
            key_data.append(s)
        if len(key_data) == _MAX_KEY_DATA_SENTENCES:
            break
    key_data.sort(key=lambda s: s["pos"])

    risk = next((s for s in prose if _RISK_STATEMENT.search(s["text"])), None)
    return {
        "prose": prose,
        "core": core,
        "strategy": strategy,
        "key_data": key_data,
        "risk": risk,
    }


def _clip(text: str, limit: int) -> str:
    """過長原句在字詞邊界截斷並標示省略，不改寫內容。"""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] if " " in text[:limit] else text[:limit]
    return cut.rstrip(",;: ") + "…"


def _quote(sentence: Dict[str, Any] | None) -> str:
    if not sentence:
        return ""
    quote = f'Quote: "{_clip(sentence["text"], 300)}"'
    return f"{quote} (Page {sentence['page']})" if sentence["page"] else quote


def extract_tables_from_report(rep: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    從研報中擷取結構化統計表格 (例如美國公債各天期殖利率/利差/TIPS 平衡率表、10Y 國債標售統計表)。
    保留完整欄位與結構化數據，供前端直接渲染高階互動表格與殖利率曲線圖。
    """
    body = rep.get("body", "") or ""
    lines = body.split("\n")
    tables = []

    # 1. 美國公債全天期利率、利差與抗通膨債統計表 (Treasury Yields, Curves & TIPS)
    rates_row_re = re.compile(
        r"^\s*(?P<tenor>[0-9]+(?:wk|w|m|y)|[0-9]+s/[0-9]+s)\s+"
        r"(?P<close>[-\d\.]+)\s+"
        r"(?P<d1>[-\d\.]+)\s+"
        r"(?P<wtd>[-\d\.]+)\s+"
        r"(?P<qtd>[-\d\.]+)\s+"
        r"(?P<ytd>[-\d\.]+)\s+"
        r"(?P<avg3m>[-\d\.]+)\s+"
        r"(?P<low3m>[-\d\.]+)\s+"
        r"(?P<high3m>[-\d\.]+)\s+"
        r"(?P<pctl3m>\d+%|\d+)\s*$"
    )

    parsed_rates_rows = []
    category_stage = 0  # 0: yields, 1: curves, 2: be
    for line in lines:
        m = rates_row_re.match(line.strip())
        if m:
            row = m.groupdict()
            tenor = row["tenor"]
            if "/" in tenor:
                cat = "Curves (bp)"
                category_stage = 1
            elif category_stage >= 1 and tenor in ["5y", "10y", "30y"]:
                cat = "TIPS B/E (bp)"
                category_stage = 2
            else:
                cat = "Yields (%)"
            row["category"] = cat
            parsed_rates_rows.append(row)

    if len(parsed_rates_rows) >= 5:
        # 製作公債殖利率曲線專用圖表數據
        yield_chart_data = []
        for r in parsed_rates_rows:
            if r.get("category") == "Yields (%)":
                try:
                    yield_chart_data.append(
                        {
                            "tenor": r["tenor"],
                            "close": float(r["close"]),
                            "avg3m": float(r["avg3m"]) if r.get("avg3m") else None,
                            "low3m": float(r["low3m"]) if r.get("low3m") else None,
                            "high3m": float(r["high3m"]) if r.get("high3m") else None,
                            "d1": float(r["d1"]) if r.get("d1") else None,
                            "category": "Yields (%)",
                        }
                    )
                except Exception:
                    pass

        tables.append(
            {
                "id": "rates-statistics",
                "type": "rates_statistics",
                "title": "美國公債市場利率、利差與抗通膨債統計表 (Treasury Yields, Curves & TIPS)",
                "subtitle": "來源：J.P. Morgan On-The-Run Treasury & TIPS Statistics",
                "columns": [
                    {"key": "tenor", "label": "天期 / 指標", "type": "string"},
                    {"key": "category", "label": "類別", "type": "badge"},
                    {"key": "close", "label": "收盤 (Close)", "type": "number"},
                    {"key": "d1", "label": "1D 變動 (bp)", "type": "change"},
                    {"key": "wtd", "label": "WTD 變動 (bp)", "type": "change"},
                    {"key": "qtd", "label": "QTD 變動 (bp)", "type": "change"},
                    {"key": "ytd", "label": "YTD 變動 (bp)", "type": "change"},
                    {"key": "avg3m", "label": "3M 平均", "type": "number"},
                    {"key": "low3m", "label": "3M 最低", "type": "number"},
                    {"key": "high3m", "label": "3M 最高", "type": "number"},
                    {"key": "pctl3m", "label": "3M 百分位", "type": "percentile"},
                ],
                "rows": parsed_rates_rows,
                "chart_data": yield_chart_data,
            }
        )

    # 2. 10 年期美國公債標售統計 (10Y Treasury Auction Statistics)
    auction_row_re = re.compile(
        r"^\s*(?P<date>\d+-[a-zA-Z]+|\d+-aucn avg)\s+"
        r"(?P<yield>[-\d\.]+)\s+"
        r"(?P<size>[-\d\.]+)\s+"
        r"(?P<tail>[-\d\.]+)\s+"
        r"(?P<bid_cover>[-\d\.]+)\s+"
        r"(?P<direct>[-\d\.]+)\s+"
        r"(?P<indirect>[-\d\.]+)\s+"
        r"(?P<end_user>[-\d\.]+)\s+"
        r"(?P<foreign>[-\d\.]+)\s+"
        r"(?P<inv_mgr>[-\d\.]+)\s*$"
    )
    parsed_auction_rows = []
    for line in lines:
        m = auction_row_re.match(line.strip())
        if m:
            parsed_auction_rows.append(m.groupdict())

    if len(parsed_auction_rows) >= 3:
        tables.append(
            {
                "id": "treasury-auctions",
                "type": "auction_statistics",
                "title": "10 年期美國公債標售統計表 (10Y Treasury Auction Statistics)",
                "subtitle": "來源：US Treasury, J.P. Morgan",
                "columns": [
                    {"key": "date", "label": "標售日期", "type": "string"},
                    {"key": "yield", "label": "得標利率 (%)", "type": "number"},
                    {"key": "size", "label": "規模 ($bn)", "type": "number"},
                    {"key": "tail", "label": "Tail (bp)", "type": "change"},
                    {
                        "key": "bid_cover",
                        "label": "投標倍數 (Bid/Cover)",
                        "type": "number",
                    },
                    {"key": "direct", "label": "Direct (%)", "type": "number"},
                    {"key": "indirect", "label": "Indirect (%)", "type": "number"},
                    {"key": "end_user", "label": "End User (%)", "type": "number"},
                    {"key": "foreign", "label": "Foreign (%)", "type": "number"},
                    {"key": "inv_mgr", "label": "Inv. Mgr (%)", "type": "number"},
                ],
                "rows": parsed_auction_rows,
            }
        )

    return tables


def _categorize_argument(text: str) -> str:
    t = text.lower()
    if any(
        k in t for k in ["pce", "cpi", "inflation", "hicp", "通膨", "ppi", "breakeven"]
    ):
        return "【通膨數據】"
    if any(
        re.search(rf"\b{re.escape(k)}\b", t) if len(k) <= 4 else k in t
        for k in [
            "fed",
            "fomc",
            "ecb",
            "boe",
            "boj",
            "rba",
            "rbnz",
            "hike",
            "cut",
            "easing",
            "tightening",
            "terminal rate",
            "升息",
            "降息",
            "央行",
            "cash rate",
        ]
    ):
        return "【央行政策】"
    if any(
        re.search(rf"\b{re.escape(k)}s?\b", t) if len(k) <= 4 else k in t
        for k in [
            "issuance",
            "auction",
            "supply",
            "deficit",
            "buyback",
            "t-bill",
            "treasury bill",
            "treasury",
            "gilt",
            "bund",
            "發債",
            "供給",
            "標售",
            "赤字",
        ]
    ):
        return "【發債與流動性】"
    if any(
        re.search(rf"\b{re.escape(k)}\b", t) if len(k) <= 5 else k in t
        for k in [
            "spread",
            "curve",
            "steep",
            "flat",
            "basis",
            "2s10s",
            "10s30s",
            "5s30s",
            "利差",
            "曲線",
        ]
    ):
        return "【利差與曲線】"
    if any(
        re.search(rf"\b{re.escape(k)}\b", t) if len(k) <= 4 else k in t
        for k in [
            "gdp",
            "pmi",
            "growth",
            "employment",
            "payroll",
            "labor",
            "claims",
            "consumer",
            "spending",
            "demographic",
            "失業",
            "經濟",
            "就業",
        ]
    ):
        return "【總體景氣】"
    return "【關鍵論據】"


def is_rates_strategy_flagship(rep: Dict[str, Any]) -> bool:
    """檢查研報是否標明 Rate Strategy / Rates Strategy (旗艦利率策略報告)"""
    title = (rep.get("title") or "").strip()
    body_head = (rep.get("body") or "")[:1000]
    rep_type = (rep.get("report_type") or "").strip()
    tags = (rep.get("tags") or "").strip()
    tier = (rep.get("report_tier") or "").strip().lower()

    if tier == "flagship":
        return True
    combined = f"{title} {rep_type} {tags}"
    if re.search(r"\brates?\s+strategy\b", combined, re.I):
        return True
    if re.search(r"(?:^|\n)\s*[\w/\s-]*rates?\s+strategy\b", body_head, re.I):
        return True
    return False


# 萃取規則版本；規則變更時遞增，舊版本的研報會自動重新萃取。
EXTRACTOR_VERSION = 2


def extract_report_summaries(
    rep: Dict[str, Any], analysis: Dict[str, Any] | None = None
) -> Dict[str, Any]:
    """
    依據零推論架構 (Zero-Generator Architecture) 提煉研報四大維度：
    1. 研報核心結論 (Core Conclusion)
    2. 關鍵論據與數值摘要 (Key Arguments & Quantitative Data)
    3. 交易或策略建議 (Strategy Recommendations)
    4. 原文關鍵依據 (Verbatim Quote Evidence)
    同時提取並保留圖表數據 (Structured Tables & Chart Data)。
    所有內容皆為原文句子；原文沒有寫的維度留空，不補任何預設建議。
    """
    analysis = analysis or _analyze_report(rep)
    is_flagship = is_rates_strategy_flagship(rep)
    core = analysis["core"]
    core_conc = _clip(core["text"], 400) if core else ""
    key_args = [_clip(s["text"], 400) for s in analysis["key_data"]]
    strat_rec = "\n".join(_clip(s["text"], 400) for s in analysis["strategy"])
    evidence = analysis["strategy"][0] if analysis["strategy"] else core

    zero_inf = {
        "broker_id": (rep.get("source_name") or "").lower()[:12],
        "broker_name": rep.get("source_name") or "",
        "report_title": rep.get("title") or "",
        "core_conclusion": core_conc,
        "key_arguments_and_data": key_args,
        "strategy_recommendations": strat_rec,
        "quote_evidence": _quote(evidence),
        "is_flagship": is_flagship,
        "flagship_badge": "⭐ 旗艦利率策略" if is_flagship else "",
        "report_tier": "flagship" if is_flagship else "regular",
        "tables": extract_tables_from_report(rep),
        "extractor_version": EXTRACTOR_VERSION,
    }
    bullets = "\n".join(f"• {a}" for a in key_args)
    return {
        "key_points": bullets,
        "inference": core_conc,
        "outcome": strat_rec,
        "zh_key_points": bullets,
        "zh_inference": f"• 核心推論：{core_conc}" if core_conc else "",
        "zh_outcome": f"• 交易策略：{strat_rec}" if strat_rec else "",
        "zero_inference": zero_inf,
    }


def sync_all_existing_reports(
    force: bool = False, db_path=None, report_ids=None
) -> Dict[str, Any]:
    """
    掃描 shared.db 中所有 reports，提煉交易策略主題並寫入 trading_themes 表。
    同時補齊 reports 表的 key_points, inference, outcome, zh_*, zero_inference_json, trading_themes_json。
    """
    now = _iso_now()
    themes_added = 0
    themes_updated = 0
    reports_enriched = 0

    conn = sqlite3.connect(str(db_path or SHARED_DB))
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    try:
        if report_ids is None:
            rows = c.execute("SELECT * FROM reports").fetchall()
        elif not report_ids:
            rows = []
        else:
            rows = c.execute(
                "SELECT * FROM reports WHERE id IN ("
                + ",".join("?" for _ in report_ids)
                + ")",
                report_ids,
            ).fetchall()
        for r_row in rows:
            rep = dict(r_row)
            rep_id = rep["id"]

            # 1. 提煉交易主題
            themes = extract_themes_from_report(rep)

            # 2. 提煉摘要與零推論
            summary_fields = extract_report_summaries(rep)

            # 寫入 / 更新 trading_themes 表
            for t in themes:
                t_id = t["id"]
                c.execute("SELECT id FROM trading_themes WHERE id=?", (t_id,))
                exists = c.fetchone() is not None
                if exists:
                    c.execute(
                        """
                        UPDATE trading_themes SET
                            title = ?, driver = ?, driver_zh = ?, recommended_expression = ?,
                            research_recommendation = ?, horizon = ?, risk_catalyst = ?,
                            country = ?, source = ?, asset_class = ?, updated_at = ?,
                            original_section = ?, original_page = ?, original_paragraph = ?,
                            report_id = ?
                        WHERE id = ?
                    """,
                        (
                            t.get("title", ""),
                            t.get("driver", ""),
                            t.get("driver_zh", ""),
                            t.get("recommended_expression", ""),
                            t.get("research_recommendation", ""),
                            t.get("horizon", "核心配置"),
                            t.get("risk_catalyst", ""),
                            t.get("country", "US"),
                            t.get("source", rep.get("source_name", "")),
                            t.get("asset_class", "bond"),
                            now,
                            t.get("original_section", ""),
                            t.get("original_page", ""),
                            t.get("original_paragraph", ""),
                            rep_id,
                            t_id,
                        ),
                    )
                    themes_updated += 1
                else:
                    c.execute(
                        """
                        INSERT INTO trading_themes (
                            id, report_id, country, title, driver, driver_zh,
                            recommended_expression, research_recommendation, horizon,
                            risk_catalyst, source, asset_class, created_at, updated_at,
                            original_section, original_page, original_paragraph
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (
                            t_id,
                            rep_id,
                            t.get("country", "US"),
                            t.get("title", ""),
                            t.get("driver", ""),
                            t.get("driver_zh", ""),
                            t.get("recommended_expression", ""),
                            t.get("research_recommendation", ""),
                            t.get("horizon", "核心配置"),
                            t.get("risk_catalyst", ""),
                            t.get("source", rep.get("source_name", "")),
                            t.get("asset_class", "bond"),
                            now,
                            now,
                            t.get("original_section", ""),
                            t.get("original_page", ""),
                            t.get("original_paragraph", ""),
                        ),
                    )
                    themes_added += 1

            # 更新 reports 表結構
            themes_json = json.dumps(themes, ensure_ascii=False)
            zero_inf_json = json.dumps(
                summary_fields["zero_inference"], ensure_ascii=False
            )

            if force:
                update_sql = """
                    UPDATE reports SET
                        trading_themes_json = ?,
                        zero_inference_json = ?,
                        key_points = ?,
                        inference = ?,
                        outcome = ?,
                        zh_key_points = ?,
                        zh_inference = ?,
                        zh_outcome = ?,
                        updated_at = ?
                    WHERE id = ?
                """
            else:
                update_sql = """
                    UPDATE reports SET
                        trading_themes_json = ?,
                        zero_inference_json = ?,
                        key_points = COALESCE(NULLIF(key_points, ''), ?),
                        inference = COALESCE(NULLIF(inference, ''), ?),
                        outcome = COALESCE(NULLIF(outcome, ''), ?),
                        zh_key_points = COALESCE(NULLIF(zh_key_points, ''), ?),
                        zh_inference = COALESCE(NULLIF(zh_inference, ''), ?),
                        zh_outcome = COALESCE(NULLIF(zh_outcome, ''), ?),
                        updated_at = ?
                    WHERE id = ?
                """
            c.execute(
                update_sql,
                (
                    themes_json,
                    zero_inf_json,
                    summary_fields["key_points"],
                    summary_fields["inference"],
                    summary_fields["outcome"],
                    summary_fields["zh_key_points"],
                    summary_fields["zh_inference"],
                    summary_fields["zh_outcome"],
                    now,
                    rep_id,
                ),
            )
            if is_rates_strategy_flagship(rep):
                c.execute(
                    "UPDATE reports SET report_tier='flagship' WHERE id=?", (rep_id,)
                )
            reports_enriched += 1

        conn.commit()
    finally:
        conn.close()

    return {
        "status": "success",
        "themes_added": themes_added,
        "themes_updated": themes_updated,
        "reports_enriched": reports_enriched,
        "as_of": now,
    }


if __name__ == "__main__":
    res = sync_all_existing_reports()
    print("Theme Extraction Result:", json.dumps(res, indent=2, ensure_ascii=False))
