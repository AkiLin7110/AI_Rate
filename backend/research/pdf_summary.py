"""Source-grounded, extractive broker report preview.

The preview only repeats text present on a numbered PDF page.  It does not
translate, reconcile broker claims with official data, or add a trade view.
"""

from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader

from backend.research.pdf_validation import report_pdf_matches

_SKIP = re.compile(
    r"institutional investors|important disclosures|analyst certifications|"
    r"not subject to|all rights reserved|confidential|FINRA Rule|"
    r"please see|click here|unsubscribe|distribution of this",
    re.IGNORECASE,
)
_MARKET = re.compile(
    r"inflation|rate|yield|growth|employment|payroll|funding|bond|"
    r"treasury|central bank|econom|oil|energy|currency|policy|"
    r"spread|credit|market|gdp|cpi|fed|ecb|boe",
    re.IGNORECASE,
)


def extractive_report_preview(path: Path, filename: str, max_pages: int = 5) -> dict:
    if not report_pdf_matches(path, filename):
        return {
            "status": "unavailable",
            "reason": "原版 PDF 缺失或與報告不符",
            "excerpts": [],
        }
    try:
        reader = PdfReader(str(path), strict=False)
        excerpts = []
        for index, page in enumerate(reader.pages[:max_pages], start=1):
            raw = page.extract_text() or ""
            blocks = re.split(r"(?<=[.!?])\s+|\n\s*\n", raw)
            for block in blocks:
                excerpt = " ".join(block.split())
                if (
                    55 <= len(excerpt) <= 500
                    and _MARKET.search(excerpt)
                    and not _SKIP.search(excerpt)
                    and excerpt not in {item["text"] for item in excerpts}
                ):
                    excerpts.append({"page": index, "text": excerpt})
                    if len(excerpts) == 3:
                        return {
                            "status": "extractive",
                            "reason": "僅摘錄原文；券商主張未經官方數值核實",
                            "excerpts": excerpts,
                        }
        if excerpts:
            return {
                "status": "extractive",
                "reason": "僅摘錄原文；券商主張未經官方數值核實",
                "excerpts": excerpts,
            }
        return {
            "status": "unavailable",
            "reason": "PDF 前五頁沒有足夠可讀的市場文字可供原文摘錄",
            "excerpts": [],
        }
    except Exception as exc:
        return {
            "status": "unavailable",
            "reason": f"PDF 文字擷取失敗：{type(exc).__name__}",
            "excerpts": [],
        }
