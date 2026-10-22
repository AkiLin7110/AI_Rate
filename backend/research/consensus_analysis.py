"""Count distinct research houses using explicit, source-linked PDF passages."""

import re
import sqlite3
import threading
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TOPICS = {
    "supply": (
        "發債與供給",
        r"issuance|auction|bond supply|treasury supply|fiscal deficit|term premium",
        "供給／期限溢價壓力增加",
        r"increas|higher|rising|rise|heavy|weak demand|larger|widen",
        "供給壓力緩解",
        r"decreas|lower|fall|reduc|strong demand|less supply",
    ),
    "growth": (
        "經濟成長",
        r"\bgrowth\b|\bgdp\b|recession|economic activity|\bpmi\b",
        "成長韌性／加速",
        r"strong|resilien|accelerat|improv|expand|upside|higher",
        "成長放緩／下行",
        r"weak|slow|recession|contract|downside|lower|deteriorat",
    ),
    "inflation": (
        "通膨",
        r"inflation|\bcpi\b|\bpce\b|disinflation|price pressures",
        "通膨回落",
        r"\b(?:disinflation|eas\w*|cool\w*|declin\w*|lower|fall\w*|soften\w*|slow\w*)\b",
        "通膨黏性／上行",
        r"\b(?:sticky|persist\w*|higher|rising|rise|rose|accelerat\w*|upside|rebound\w*|hot\w*)\b",
    ),
    "policy": (
        "央行政策",
        r"\bfed\b|\bfomc\b|\becb\b|\bboe\b|central bank|policy rate|rate cut|rate hike",
        "寬鬆／降息",
        r"cut|easing|dovish|lower rates",
        "緊縮／升息",
        r"hike|tighten|hawkish|higher rates",
    ),
}
STRATEGIES = {
    "long_duration": (
        "做多久期／Receive",
        r"\blong\b.{0,35}(?:treasur|bond|gilt|bund|ust|duration|\d+[ -]?y)|\breceiv(?:e|ing)\b.{0,30}(?:swap|ois|irs|sofr|estr|sonia|\d+[ -]?y)|buy.{0,20}(?:bond|duration|treasur)",
    ),
    "short_duration": (
        "做空久期／Pay",
        r"\bshort\b.{0,35}(?:treasur|bond|gilt|bund|ust|duration|\d+[ -]?y)|\bpay(?:ing)?\b.{0,30}(?:swap|ois|irs|sofr|estr|sonia|\d+[ -]?y)",
    ),
    "steepener": (
        "曲線 Steepener",
        r"\bsteepener\b|steepening (?:trade|position|strategy)",
    ),
    "flattener": (
        "曲線 Flattener",
        r"\bflattener\b|flattening (?:trade|position|strategy)",
    ),
    "spread": (
        "利差／跨市場 RV",
        r"(?:long|short|buy|sell|pay|receive).{0,45}(?:spread|versus|\bvs\b)|(?:spread|cross.market|relative.value).{0,20}(?:trade|position|strategy)",
    ),
}
_SKIP = re.compile(
    r"important disclosures|analyst certification|not an offer|copyright|all rights reserved|past performance",
    re.I,
)
_ACTION = re.compile(
    r"\bwe (?:recommend|prefer|maintain|remain|position|like|favou?r|buy|sell|receive|pay|are|go|stay|hold|initiat|enter|add)\b"
    r"|\bour (?:trade|position|recommendation)\b|\b(?:recommend|prefer|favou?r|initiat\w*)\b|take profit"
    r"|^(?:buy|sell|receive|pay|go long|go short)\b"
    r"|\b(?:long|short|receive|pay)\b.{0,45}\b(?:position|trade|recommendation)\b",
    re.I,
)


def broker_name(source):
    for key, pattern in (
        ("Barclays", r"barclays"),
        ("HSBC", r"hsbc"),
        ("J.P. Morgan", r"j\.?\s?p\.?\s?morgan|jpm"),
        ("Morgan Stanley", r"morgan stanley"),
        ("Nomura", r"nomura"),
        ("ANZ", r"\banz\b"),
    ):
        if re.search(pattern, source or "", re.I):
            return key
    return None


def market_for(text, tags=""):
    patterns = {
        "US": r"\bus\b|\bu\.s\.|treasur|\bust\b|\bfed\b|\bfomc\b|sofr",
        "UK": r"\buk\b|united kingdom|\bboe\b|bank of england|gilt|sonia",
        "EA": r"euro area|eurozone|\becb\b|\bbund\b|€str|estr",
        "JP": r"japan|japanese|\bboj\b|\bjgb\b|tona",
        "AU": r"australia|australian|\brba\b|acgb",
        "NZ": r"new zealand|\brbnz\b|nzgb",
    }
    matches = [
        key for key, pattern in patterns.items() if re.search(pattern, text, re.I)
    ]
    if len(matches) == 1:
        return matches[0]
    tag_matches = [
        key for key in patterns if re.search(r"\b" + key + r"\b", tags, re.I)
    ]
    return tag_matches[0] if not matches and len(tag_matches) == 1 else "GLOBAL"


def build_consensus(reports, window=7, today=None):
    today = today or date.today()
    eligible = []
    for report in reports:
        try:
            published = date.fromisoformat(
                (report.get("published_date") or report.get("report_date") or "")[:10]
            )
        except ValueError:
            continue
        broker = broker_name(report.get("source_name", ""))
        if (
            broker
            and report.get("source_url")
            and published <= today
            and report.get("pages")
        ):
            eligible.append({**report, "broker": broker, "published": published})
    newest = max((report["published"] for report in eligible), default=None)
    cutoff = newest - timedelta(days=window - 1) if newest and window else date.min
    selected = sorted(
        (report for report in eligible if report["published"] >= cutoff),
        key=lambda report: (report["published"], report["id"]),
        reverse=True,
    )
    buckets = defaultdict(list)
    strategy_passages = []
    for report in selected:
        for page in report["pages"]:
            for raw in re.split(r"(?<=[.!?])\s+|\n\s*\n", page["text"]):
                quote = " ".join(raw.split())
                if not 32 <= len(quote) <= 1000 or _SKIP.search(quote):
                    continue
                market = market_for(quote, report.get("tags", ""))
                strategies = [
                    {"id": key, "label": value[0]}
                    for key, value in STRATEGIES.items()
                    if re.search(value[1], quote, re.I) and _ACTION.search(quote)
                ]
                if strategies:
                    strategy_passages.append(
                        {
                            "report_id": report["id"],
                            "report_title": report["title"],
                            "broker": report["broker"],
                            "published_date": report["published"].isoformat(),
                            "source_url": report["source_url"],
                            "page": page["page"],
                            "quote": quote,
                            "stance": "unclassified",
                            "strategies": strategies,
                            "market": market,
                        }
                    )
                for topic_id, (
                    label,
                    keywords,
                    positive_label,
                    positive,
                    negative_label,
                    negative,
                ) in TOPICS.items():
                    if not re.search(keywords, quote, re.I):
                        continue
                    # Classify clauses containing the topic, not another topic
                    # elsewhere in the sentence (e.g. lower oil, higher GDP).
                    clauses = [
                        clause
                        for clause in re.split(
                            r";|\bwhile\b|\bbut\b|\band\b", quote, flags=re.I
                        )
                        if re.search(keywords, clause, re.I)
                    ]
                    yes = any(re.search(positive, clause, re.I) for clause in clauses)
                    no = any(re.search(negative, clause, re.I) for clause in clauses)
                    stance = (
                        "mixed"
                        if yes and no
                        else "positive" if yes else "negative" if no else "unclassified"
                    )
                    buckets[(market, topic_id)].append(
                        {
                            "report_id": report["id"],
                            "report_title": report["title"],
                            "broker": report["broker"],
                            "published_date": report["published"].isoformat(),
                            "source_url": report["source_url"],
                            "page": page["page"],
                            "quote": quote,
                            "stance": stance,
                            "strategies": strategies,
                            "stance_label": (
                                positive_label
                                if stance == "positive"
                                else (
                                    negative_label
                                    if stance == "negative"
                                    else (
                                        "方向混合"
                                        if stance == "mixed"
                                        else "僅提及議題"
                                    )
                                )
                            ),
                        }
                    )
    rows = []
    for (market, topic_id), evidence in buckets.items():
        label, _, positive_label, _, negative_label, _ = TOPICS[topic_id]
        latest = {}
        for item in evidence:
            latest.setdefault(item["broker"], item["published_date"])
        current = [
            item
            for item in evidence
            if item["published_date"] == latest[item["broker"]]
        ]
        votes = {"positive": [], "negative": [], "mixed": [], "unclassified": []}
        for broker in latest:
            stances = {
                item["stance"] for item in current if item["broker"] == broker
            } - {"unclassified"}
            stance = (
                next(iter(stances))
                if len(stances) == 1
                else "mixed" if stances else "unclassified"
            )
            votes[stance].append(broker)
        directional = (
            len(votes["positive"]) + len(votes["negative"]) + len(votes["mixed"])
        )
        winner = max(("positive", "negative"), key=lambda key: len(votes[key]))
        support = len(votes[winner])
        status = (
            "偏一致"
            if support >= 2
            and support / max(directional, 1) >= 2 / 3
            and not votes["mixed"]
            else "存在分歧" if directional >= 2 else "共識證據不足"
        )
        strategy_rows = []
        current_reports = {item["report_id"] for item in current}
        for key, (strategy_label, _) in STRATEGIES.items():
            matched = [
                {
                    **item,
                    "relationship": (
                        "同段原文"
                        if any(item["quote"] == source["quote"] for source in current)
                        else "同篇研報；因果連結需判讀"
                    ),
                }
                for item in strategy_passages
                if item["report_id"] in current_reports
                and item["market"] == market
                and any(strategy["id"] == key for strategy in item["strategies"])
            ]
            if matched:
                strategy_rows.append(
                    {
                        "id": key,
                        "label": strategy_label,
                        "brokers": sorted({item["broker"] for item in matched}),
                        "evidence": matched[:6],
                    }
                )
        rows.append(
            {
                "id": f"{market}-{topic_id}",
                "market": market,
                "topic": label,
                "status": status,
                "direction": (
                    (positive_label if winner == "positive" else negative_label)
                    if support
                    else "僅提及議題，方向未明"
                ),
                "supporting_brokers": votes[winner],
                "opposing_brokers": votes[
                    "negative" if winner == "positive" else "positive"
                ],
                "mixed_brokers": votes["mixed"],
                "unclassified_brokers": votes["unclassified"],
                "broker_count": len(latest),
                "directional_broker_count": directional,
                "report_count": len({item["report_id"] for item in evidence}),
                "report_ids": sorted({item["report_id"] for item in current}),
                "strategies": strategy_rows,
                "evidence": current[:18],
            }
        )
    rows.sort(key=lambda row: (-row["broker_count"], -row["report_count"], row["id"]))
    return {
        "as_of": today.isoformat(),
        "newest_report_date": newest.isoformat() if newest else None,
        "window_start": cutoff.isoformat() if newest and window else None,
        "window_days": window,
        "stale_days": (today - newest).days if newest else None,
        "report_count": len(selected),
        "broker_count": len({report["broker"] for report in selected}),
        "selected_report_ids": [report["id"] for report in selected],
        "scope": "在庫研報共識候選；同一券商以最新發布日計一票。文字方向分類不代表完整研報立場，請展開原文核對。",
        "rows": rows,
    }


_CACHE = {}
_LOCK = threading.Lock()


def load_consensus(db, uploads, window=7):
    """Use readable original PDFs, not legacy generated summary fields."""
    from pypdf import PdfReader

    from backend.research.pdf_validation import report_pdf_matches
    from backend.research.report_changes import annotate_activity, load_report_receipts

    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        reports = [
            dict(row)
            for row in conn.execute(
                "SELECT id,title,source_name,source_url,published_date,report_date,tags,pdf_filename,created_at,updated_at FROM reports"
            )
        ]
        receipts = load_report_receipts(conn, reports, uploads, today.isoformat())
    readable = []
    signature = []
    for report in reports:
        pdf = Path(uploads) / Path(report["pdf_filename"] or "").name
        published = (report["published_date"] or report["report_date"] or "")[:10]
        if (
            broker_name(report["source_name"])
            and pdf.is_file()
            and published <= today.isoformat()
        ):
            try:
                date.fromisoformat(published)
            except ValueError:
                continue
            readable.append((report, pdf, published))
            signature.append(
                (
                    report["id"],
                    report["updated_at"],
                    published,
                    pdf.stat().st_mtime_ns,
                    pdf.stat().st_size,
                )
            )
    cache_key = (str(db), today.isoformat(), window, tuple(sorted(signature)))
    with _LOCK:
        if cache_key in _CACHE:
            return annotate_activity(
                _CACHE[cache_key], reports, today.isoformat(), receipts
            )
        newest = max((item[2] for item in readable), default=None)
        cutoff = (
            (date.fromisoformat(newest) - timedelta(days=window - 1)).isoformat()
            if newest and window
            else ""
        )
        inputs = []
        failures = 0
        for report, pdf, published in readable:
            if published < cutoff:
                continue
            try:
                if not report_pdf_matches(pdf, pdf.name):
                    failures += 1
                    continue
                reader = PdfReader(str(pdf), strict=False)
                pages = [
                    {
                        "page": index,
                        "text": re.sub(
                            r"(?<!\n)\n(?!\n)", " ", page.extract_text() or ""
                        ),
                    }
                    for index, page in enumerate(reader.pages[:3], 1)
                ]
                inputs.append({**report, "pages": pages})
            except Exception:
                failures += 1
        result = build_consensus(inputs, window, today)
        result["unreadable_reports"] = failures
        result["extraction_scope"] = (
            "每篇原版 PDF 前三頁；全文與更多策略可在研報庫查閱。"
        )
        _CACHE.clear()
        _CACHE[cache_key] = result
        return annotate_activity(result, reports, today.isoformat(), receipts)
