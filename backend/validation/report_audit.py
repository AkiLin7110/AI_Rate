"""Validate the saved original required for each report's provenance."""

import re
from collections import Counter
from pathlib import Path

from backend.crawlers.citi_originals import validate_saved_web_original
from backend.research.pdf_validation import (
    report_pdf_available,
    report_pdf_digest,
    report_pdf_matches,
)


def audit_report_sources(directory, reports):
    findings = []
    counts = Counter()
    seen_pdf_hashes = {}
    for report in reports:
        report_id = str(report["id"])
        source_url = report["source_url"]
        filename = report["pdf_filename"]
        reason = ""
        if report["original_format"] == "html":
            code = "unverified_report_web_original"
            if not re.fullmatch(r"download-citi-[0-9a-f]{24}", report_id):
                reason = "網頁原文缺少支援的來源識別碼"
            else:
                try:
                    validate_saved_web_original(
                        directory / f"{report_id}.web.json", report
                    )
                except OSError:
                    reason = "Citi 網頁原文快照缺少或無法讀取"
                except (KeyError, TypeError, ValueError) as exc:
                    reason = f"Citi 網頁原文核對失敗：{exc}"
                else:
                    counts["verified_report_web_originals"] += 1
        elif report["report_type"] == "BBG News" and not filename:
            code = "unverified_report_news_reference"
            if (
                report["source_name"] == "Bloomberg Terminal · BFW"
                and re.fullmatch(r"bbg_news_[A-Z0-9]+", report_id)
                and source_url
                == f"https://blinks.bloomberg.com/news/stories/{report_id.removeprefix('bbg_news_')}"
            ):
                counts["report_news_references"] += 1
            else:
                reason = "Bloomberg 新聞連結與來源識別碼不符"
        else:
            code = "unverified_report_pdf"
            path = directory / Path(str(filename)).name if filename else None
            if not source_url:
                reason = "缺少報告來源連結"
            elif not path or not report_pdf_available(path, str(filename)):
                reason = (
                    "PDF 沒有可讀頁面或無法解析"
                    if path and report_pdf_matches(path, str(filename))
                    else "缺少原版 PDF，或 PDF 與報告不符"
                )
            else:
                digest = report_pdf_digest(path)
                if prior := seen_pdf_hashes.get(digest):
                    code = "duplicate_report_pdf"
                    reason = f"與報告 {prior} 使用相同 PDF 內容，需核對歸屬"
                else:
                    seen_pdf_hashes[digest] = report_id

        if reason:
            findings.append(
                {
                    "severity": "error",
                    "code": code,
                    "country": "ALL",
                    "series_id": report_id,
                    "message": reason,
                    "source_url": source_url,
                }
            )
    return findings, counts
