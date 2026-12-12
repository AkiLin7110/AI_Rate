from __future__ import annotations

import argparse
import base64
import binascii
import csv
import hashlib
import io
import json
import math
import mimetypes
import re
import shutil
import threading
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urlparse

from backend.crawlers.crawler_jobs import (
    get_crawler_job,
    get_crawler_status,
    run_daily_crawler_batch,
    start_crawler_job,
)
from backend.market.bloomberg_client import (
    connection_status,
    create_job,
    request_reconnect,
    run_refresh,
)
from backend.research.pdf_validation import report_pdf_available, report_pdf_matches
from backend.storage.document_library import persist_runtime_documents
from backend.storage.sqlite_store import (
    DATA_DIR,
    ROOT,
    SHARED_DB,
    atomic_connection,
    connect,
    decode_row,
    get_position,
    init_databases,
    insert_position,
    list_positions,
    list_table,
    list_trading_themes,
    new_id,
    utc_now,
)
from backend.validation.data_audit import build_data_quality_report

ASSET_CLASSES = {"cash", "bond", "irs", "future", "fx_swap"}
COUNTRIES = {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
LOCAL_UI_ORIGINS = {
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:7110",
    "http://127.0.0.1:7110",
    "http://localhost:8765",
    "http://127.0.0.1:8765",
    # LAN access – allow any client on 10.5.x.x subnet
    "http://10.5.20.5:7110",
    "http://10.5.20.5:8765",
}
WEB_DIR = ROOT / "dist"
REPORT_UPLOAD_DIR = DATA_DIR / "uploads" / "reports"
MAX_REPORT_PDF_BYTES = 20 * 1024 * 1024


def cors_origin(origin: str) -> str:
    """Echo only an approved local dashboard origin."""
    if not origin:
        return "http://localhost:7110"
    if origin in LOCAL_UI_ORIGINS:
        return origin
    if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
        return origin
    # Allow any host on the internal 10.5.x.x subnet (meeting room access)
    if origin.startswith("http://10.5."):
        return origin
    return "http://localhost:7110"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def decode_report_pdf(payload: Dict[str, Any]) -> tuple[str, bytes]:
    encoded_pdf = payload.get("pdf_base64")
    if not encoded_pdf:
        raise ValueError("pdf_base64 is required")
    filename = Path(str(payload.get("pdf_filename") or "report.pdf")).name
    if not filename.lower().endswith(".pdf"):
        raise ValueError("only PDF attachments are supported")
    try:
        pdf_bytes = base64.b64decode(str(encoded_pdf), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid PDF encoding") from exc
    if len(pdf_bytes) > MAX_REPORT_PDF_BYTES:
        raise ValueError("PDF exceeds 20 MB limit")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("attachment is not a valid PDF")
    return filename, pdf_bytes


def _sentences(text: str) -> List[str]:
    normalized = re.sub(r"[\t\r ]+", " ", text)
    normalized = re.sub(r"\n(?=\[Page \d+\]|\s*[•●▪])", "\u241e", normalized)
    normalized = re.sub(r"\n+", " ", normalized)
    normalized = normalized.replace("\u241e", "\n")
    pieces = re.split(r"(?<=[.!?。！？；;])\s+|\n+|(?=\s*[•●▪])", normalized)
    result: List[str] = []
    seen = set()
    for piece in pieces:
        sentence = re.sub(r"^\s*[•●▪\-–—]+\s*", "", piece).strip()
        if len(sentence) < 30 or sentence in seen:
            continue
        seen.add(sentence)
        result.append(sentence[:700])
    return result


def extract_report_text(pdf_bytes: bytes) -> Dict[str, Any]:
    """Read numbered original pages without generating translations or views."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        pages = [
            f"[Page {index}]\n{page.extract_text() or ''}"
            for index, page in enumerate(reader.pages, 1)
        ]
    except Exception as exc:
        raise ValueError("PDF 無法讀取，請確認檔案完整且未加密") from exc
    text = "\n\n".join(pages).strip()
    if not any(len(page.split("\n", 1)[-1].strip()) >= 20 for page in pages):
        raise ValueError("PDF 沒有可讀文字層，請提供可搜尋文字的 PDF 或手動輸入筆記")
    return {
        "page_count": len(pages),
        "character_count": len(text),
        "body": text,
        "key_points": "\n\n".join(pages[:2])[:3000],
        "inference": "",
        "outcome": "",
        "zh_key_points": "",
        "zh_inference": "",
        "zh_outcome": "",
        "source_verified": False,
        "method": "原版 PDF 逐頁文字擷取；摘要及交易筆記由使用者確認",
    }


def find_matching_barclays_pdf(
    rep: Dict[str, Any], downloads_dir: Path
) -> Optional[Path]:
    if not downloads_dir.exists():
        return None
    pdf_source = rep.get("pdf_source") or rep.get("pdf_filename") or ""
    # 1. Exact filename check
    if pdf_source:
        candidate = downloads_dir / pdf_source
        if candidate.exists() and candidate.stat().st_size > 50000:
            return candidate

    all_pdfs = list(downloads_dir.glob("*Barclays*.pdf")) + list(
        downloads_dir.glob("*barclays*.pdf")
    )

    # 2. Normalized basename match (ignoring underscores, spaces, hyphens)
    if pdf_source:
        norm_source = re.sub(r"[^a-z0-9]", "", pdf_source.lower())
        for f in all_pdfs:
            if re.sub(r"[^a-z0-9]", "", f.name.lower()) == norm_source:
                return f

    # Similar titles can refer to different dates or reports. Do not guess.
    return None


def sync_single_barclays_pdf(report_id: str) -> Dict[str, Any]:
    downloads_dir = Path.home() / "Downloads"
    REPORT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect(SHARED_DB) as conn:
        row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        if not row:
            return {"status": "error", "message": f"找不到報告 ID {report_id}"}
        rep = dict(row)
        pdf_filename = rep.get("pdf_filename") or f"{report_id}.pdf"
        target_path = REPORT_UPLOAD_DIR / pdf_filename

        # If already exists and is an authentic size (> 50KB), return ready
        if report_pdf_matches(target_path, pdf_filename):
            size = target_path.stat().st_size
            conn.execute(
                "UPDATE reports SET pdf_filename=?, pdf_size=? WHERE id=?",
                (pdf_filename, size, report_id),
            )
            return {
                "status": "ok",
                "synced": True,
                "filename": pdf_filename,
                "size": size,
                "path": f"/api/reports/{report_id}/pdf",
                "message": f"本地已妥善存有官方原版 PDF 檔案 ({round(size/1024)} KB)",
            }

        # Check Downloads folder for matching Barclays official PDF
        matched = find_matching_barclays_pdf(rep, downloads_dir)
        if matched and report_pdf_matches(matched, pdf_filename):
            shutil.copyfile(matched, target_path)
            size = target_path.stat().st_size
            conn.execute(
                "UPDATE reports SET pdf_filename=?, pdf_size=? WHERE id=?",
                (pdf_filename, size, report_id),
            )
            return {
                "status": "ok",
                "synced": True,
                "filename": pdf_filename,
                "size": size,
                "source_file": matched.name,
                "path": f"/api/reports/{report_id}/pdf",
                "message": f"已成功從本機 Downloads 同步官方原版 PDF：{matched.name} ({round(size/1024)} KB)",
            }

        if report_pdf_matches(target_path, pdf_filename):
            size = target_path.stat().st_size
            return {
                "status": "ok",
                "synced": True,
                "filename": pdf_filename,
                "size": size,
                "path": f"/api/reports/{report_id}/pdf",
                "message": f"本地已有該篇官方原版 PDF 檔案 ({round(size/1024)} KB)",
            }

        # If not present in downloads or local, fallback generate or return pending
        return {
            "status": "pending_download",
            "message": "本機 Downloads 尚未偵測到該篇 PDF。請點擊直達報告本人前往 Barclays Live 下載，系統將自動偵測並存入 Local！",
            "source_url": rep.get("source_url"),
        }


def build_overview() -> Dict[str, Any]:
    # No yield curve is published until exact points are checked against the
    # dated Treasury/BoE/ECB series, including tenor and observation date.
    curves = []
    return {
        "as_of": date.today().isoformat(),
        "connection": connection_status(),
        "risk": None,
        "risk_status": "unverified_market_marks_and_fx",
        # Only publish meeting pricing when a dated, traceable OIS/futures feed exists.
        "policies": [],
        "curves": curves,
        # Calendars and auction amounts require a dated primary release; old
        # hand-written examples must never appear as upcoming events.
        "supply": [],
        "events": [],
    }


def validate_position(payload: Dict[str, Any]) -> List[str]:
    # Auto-populate defaults for simplified position entry
    if not payload.get("country"):
        payload["country"] = "US"
    country = str(payload.get("country", "US")).upper()
    curr_map = {
        "US": "USD",
        "UK": "GBP",
        "EA": "EUR",
        "DE": "EUR",
        "FR": "EUR",
        "IT": "EUR",
        "ES": "EUR",
    }
    if not payload.get("currency"):
        payload["currency"] = curr_map.get(country, "USD")
    if not payload.get("tenor_bucket"):
        payload["tenor_bucket"] = "10Y"
    if not payload.get("external_position_id"):
        payload["external_position_id"] = (
            f"{country}-{payload.get('tenor_bucket', '10Y')}-{int(time.time()*1000)%1000000:06d}"
        )
    raw_ac = str(payload.get("asset_class", "bond")).strip().lower()
    if raw_ac in ("bond", "cash"):
        payload["asset_class"] = "bond"
    elif raw_ac in ("irs", "swap"):
        payload["asset_class"] = "irs"
    elif raw_ac in ("future", "futures"):
        payload["asset_class"] = "future"
    elif raw_ac in ("fx_swap", "fx swap", "fxswap"):
        payload["asset_class"] = "fx_swap"
    else:
        payload["asset_class"] = raw_ac

    if not payload.get("ticker"):
        tenor = payload.get("tenor_bucket", "10Y")
        ac = payload["asset_class"]
        if ac == "irs":
            payload["ticker"] = f"{country} {tenor} IRS"
        elif ac == "future":
            payload["ticker"] = f"{country} {tenor} Future"
        elif ac == "fx_swap":
            payload["ticker"] = f"{payload.get('currency', 'USD')}/TWD FX Swap"
        else:
            payload["ticker"] = f"{country} {tenor} Benchmark Bond"

    # Blank import cells mean no update, not a zero execution. New records
    # receive storage defaults; an explicit numeric zero remains a valid input.
    for key in ("direction", "entry_price", "quantity", "notional"):
        if payload.get(key) in (None, ""):
            payload.pop(key, None)
    if payload.get("dv01") in (None, ""):
        payload["dv01"] = 0
    if payload.get("fx_to_twd") in (None, ""):
        # No fabricated FX quote. Legacy storage uses an identity placeholder;
        # it is excluded from manual projections and all valuation is blocked.
        payload["fx_to_twd"] = None

    errors: List[str] = []
    if any(str(key).startswith("bbg_") for key in payload):
        from backend.workspace.position_bbg import settings

        try:
            details = payload.get("details")
            previous_config = (
                details.get("bbg_valuation") if isinstance(details, dict) else None
            )
            previous_config = previous_config or {}
            if not isinstance(previous_config, dict):
                raise ValueError("BBG 估值設定格式無效，請重新設定")
            settings_payload = {
                **{"bbg_" + key: value for key, value in previous_config.items()},
                **payload,
            }
            if "bbg_model" not in settings_payload:
                raise ValueError("請一併指定 BBG 估值方式")
            payload["details"] = {
                **(
                    payload.get("details")
                    if isinstance(payload.get("details"), dict)
                    else {}
                ),
                "bbg_valuation": settings(settings_payload),
            }
        except ValueError as exc:
            errors.append(str(exc))
    if "exit_rate" in payload:
        details = payload.get("details")
        details = details if isinstance(details, dict) else {}
        value = payload["exit_rate"]
        try:
            rate = None if value in (None, "") else float(value)
            if rate is not None:
                if not math.isfinite(rate):
                    raise ValueError("平倉利率必須是有限數字")
                cfg = details.get("bbg_valuation") or {}
                if not isinstance(cfg, dict) or cfg.get("model") != "yield_dv01":
                    raise ValueError("平倉利率試算需設定利率 DV01 估值方式")
            payload["details"] = {**details, "exit_rate": rate}
        except (TypeError, ValueError) as exc:
            errors.append(
                str(exc) if isinstance(exc, ValueError) else "平倉利率必須是數字"
            )
    required = (
        "external_position_id",
        "book",
        "asset_class",
        "country",
        "currency",
        "ticker",
    )
    for key in required:
        if not str(payload.get(key, "")).strip():
            errors.append(f"{key} is required")
    if payload.get("asset_class") not in ASSET_CLASSES:
        errors.append("asset_class must be IRS, future, fx swap or bond")
    if str(payload.get("country", "")).upper() not in COUNTRIES:
        errors.append("unsupported country")
    for key in (
        "direction",
        "quantity",
        "notional",
        "entry_price",
        "market_price",
        "dv01",
        "fx_to_twd",
    ):
        if payload.get(key) not in (None, ""):
            try:
                if not math.isfinite(float(payload[key])):
                    raise ValueError("non-finite input")
            except (TypeError, ValueError):
                errors.append(f"{key} must be numeric")
    return errors


def parse_positions_csv(text: str) -> Dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    with connect(SHARED_DB) as conn:
        deleted_ids = {
            r[0]
            for r in conn.execute(
                "SELECT external_position_id FROM positions WHERE deleted_at IS NOT NULL"
            )
        }
    for index, raw in enumerate(reader, start=2):
        row = {
            key.strip(): value.strip() if isinstance(value, str) else value
            for key, value in raw.items()
            if key
        }
        for key in (
            "direction",
            "quantity",
            "notional",
            "entry_price",
            "market_price",
            "dv01",
            "fx_to_twd",
        ):
            if row.get(key) not in (None, ""):
                try:
                    row[key] = float(row[key])
                except ValueError:
                    pass
        row["country"] = str(row.get("country", "")).upper()
        row_errors = validate_position(row)
        if row.get("external_position_id") in deleted_ids:
            row_errors.append("此外部部位編號已刪除，請先復原或使用新的編號")
        if row_errors:
            errors.append({"row": index, "errors": row_errors, "data": row})
        else:
            rows.append(row)
    with connect(SHARED_DB) as conn:
        existing = {
            row[0]
            for row in conn.execute(
                "SELECT external_position_id FROM positions"
            ).fetchall()
        }
    return {
        "valid_rows": rows,
        "errors": errors,
        "summary": {
            "total": len(rows) + len(errors),
            "valid": len(rows),
            "invalid": len(errors),
            "new": sum(1 for r in rows if r["external_position_id"] not in existing),
            "update": sum(1 for r in rows if r["external_position_id"] in existing),
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# 各券商機構零推論結構化字典 (Strict Zero-Inference Broker Catalog)
# 支援各大券商按下去自動更新與切換
# ─────────────────────────────────────────────────────────────────────────────
# Zero-Generator Architecture: No hardcoded broker inferences.
# All inferences must strictly be extracted from real report records in the database.
KNOWN_BROKER_ZERO_INFERENCES: Dict[str, Any] = {}


def score_report_for_rates(r: dict) -> int:
    """評估研報是否屬於利率/宏觀策略（Rates Desk 優先篩選與權重評分）"""
    title = (r.get("title") or "").lower()
    body = (r.get("body") or "")[:1500].lower()
    return _score_rates_text(title, body)


@lru_cache(maxsize=4096)
def _score_rates_text(title: str, body: str) -> int:
    score = 0

    rates_macro_terms = [
        "rates strategy",
        "rates",
        "treasury",
        "money market",
        "macro commentary",
        "economic brief",
        "yield",
        "duration",
        "fomc",
        "federal reserve",
        "ecb",
        "boe",
        "boj",
        "rba",
        "rbnz",
        "central bank",
        "inflation",
        "cpi",
        "ppi",
        "pce",
        "gilt",
        "bund",
        "jgb",
        "swap",
        "sofr",
        "euribor",
        "sonia",
        "fed funds",
        "steepener",
        "flattener",
        "curve",
        "deficit",
        "auction",
        "issuance",
        "日本経済・市場展望",
        "投資戦略",
        "morning focus",
        "daily commentary",
    ]
    for term in rates_macro_terms:
        if term in title:
            score += 40
        elif term in body:
            score += 5

    equity_noise_terms = [
        "stock rating",
        "price target",
        "eps fy",
        "market cap",
        "ticker",
        "industry view positive",
        "industry view neutral",
        "industry view negative",
        "equal weight",
        "overweight",
        "underweight",
        "q1 earnings",
        "q2 earnings",
        "q3 earnings",
        "q4 earnings",
        "fy26",
        "fy27",
        "inc.",
        "corp.",
        "plc",
        "ltd.",
    ]
    for term in equity_noise_terms:
        if term in title:
            score -= 60
        elif term in body:
            score -= 15

    event_noise_terms = [
        "webinar invite",
        "webinar",
        "analyst access",
        "expert access",
        "corporate access",
        "reminder:",
        "invite:",
        "starting soon",
        "replay:",
        "call series",
    ]
    for term in event_noise_terms:
        if term in title:
            score -= 100

    compliance_regulatory_noise_terms = [
        "investor charter",
        "sebi",
        "compliance officer",
        "private limited regd",
        "registered office",
        "mahatma gandhi road",
        "cin-u",
        "cin -",
        "vision and mission statements for investors",
        "disclosures & disclaimer",
        "subheadline, 16pt",
        "title of report",
        "play video with",
        "grievance redressal",
        "regulatory requirements only",
        "statutory disclosure",
        "fort, mumbai",
        "to provide an independent unbiased view",
    ]
    for term in compliance_regulatory_noise_terms:
        if term in title or term in body:
            score -= 200

    return score


def is_rates_strategy_flagship(r: dict) -> bool:
    """檢查是否標明 Rate Strategy / Rates Strategy (旗艦利率策略報告)"""
    title = (r.get("title") or "").strip()
    body_head = (r.get("body") or "")[:1000]
    rep_type = (r.get("report_type") or "").strip()
    tags = (r.get("tags") or "").strip()
    tier = (r.get("report_tier") or "").strip().lower()

    return _rates_flagship_text(title, body_head, rep_type, tags, tier)


@lru_cache(maxsize=4096)
def _rates_flagship_text(title, body_head, rep_type, tags, tier):
    if tier == "flagship":
        return True
    combined = f"{title} {rep_type} {tags}"
    if re.search(r"\brates?\s+strategy\b", combined, re.I):
        return True
    if re.search(r"(?:^|\n)\s*[\w/\s-]*rates?\s+strategy\b", body_head, re.I):
        return True
    return False


def rates_tier(r: dict) -> int:
    """
    利率策略層級：
    3 = 旗艦利率策略報告 (明確標明 Rate Strategy / Rates Strategy)
    2 = 專屬利率/FI/貨幣市場策略 (score >= 50)
    1 = 總體宏觀/央行評述 (score > 0)
    0 = 一般研報
    -1 = 個股/活動噪音/監管合規條款
    """
    s = score_report_for_rates(r)
    if s < 0:
        return -1
    if is_rates_strategy_flagship(r):
        return 3
    if s >= 50:
        return 2
    if s > 0:
        return 1
    if s == 0:
        return 0
    return -1


def extract_report_zero_inference(rep: dict, b_key: str = "") -> Optional[dict]:
    if not rep:
        return None
    rep_text = f"{rep.get('title','')} {rep.get('body','')[:800]}".lower()
    noise_signatures = [
        "investor charter",
        "compliance officer",
        "mahatma gandhi",
        "private limited regd",
        "cin-u",
        "sebi",
    ]
    if (
        any(sig in rep_text for sig in noise_signatures)
        or score_report_for_rates(rep) < 0
    ):
        return None

    is_flagship = is_rates_strategy_flagship(rep)
    if rep.get("zero_inference_json"):
        try:
            z = json.loads(rep["zero_inference_json"])
            if isinstance(z, dict) and (
                z.get("core_conclusion") or z.get("extractor_version")
            ):
                args_str = " ".join(z.get("key_arguments_and_data", [])).lower()
                if not any(sig in args_str for sig in noise_signatures):
                    if b_key and not z.get("broker_id"):
                        z["broker_id"] = b_key
                    z["is_flagship"] = is_flagship
                    z["flagship_badge"] = "⭐ 旗艦利率策略" if is_flagship else ""
                    z["report_tier"] = "flagship" if is_flagship else "regular"
                    if not z.get("tables"):
                        try:
                            from backend.research.theme_analysis import (
                                extract_tables_from_report,
                            )

                            z["tables"] = extract_tables_from_report(rep)
                        except Exception:
                            z["tables"] = []
                    return z
        except Exception:
            pass
    # 尚未萃取的研報：以同一套原文擷取規則即時計算，不寫入資料庫。
    from backend.research.theme_analysis import extract_report_summaries

    z = extract_report_summaries(rep)["zero_inference"]
    z["broker_id"] = b_key or z["broker_id"]
    return z


def build_report_themes_heatmap(timeframe: str = "1w") -> Dict[str, Any]:
    with connect(SHARED_DB) as conn:
        all_reports_cnt = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        all_themes_cnt = conn.execute("SELECT COUNT(*) FROM trading_themes").fetchone()[
            0
        ]

        if all_reports_cnt == 0:
            return {
                "reports": [],
                "trading_themes_summary": [],
                "macro_themes": [],
                "strategy_themes": [],
                "broker_views": [],
                "cross_broker_comparison": [],
                "country_focus_matrix": {},
                "market_takeaways": {
                    "headline": "",
                    "zero_inference": None,
                    "broker_zero_inference": {},
                    "top_macro_drivers": [],
                    "top_trade_expressions": [],
                },
                "thematic_timeline": {
                    "periods": [],
                    "paradigm_shifts": [],
                    "reaction_dimensions": [],
                    "daily_groups": [],
                    "weekly_groups": [],
                    "monthly_groups": [],
                    "timeline_items": [],
                    "summary": {
                        "total_items": 0,
                        "daily_count": 0,
                        "weekly_count": 0,
                        "monthly_count": 0,
                        "phase_counts": {},
                        "as_of": utc_now(),
                    },
                },
                "summary": {
                    "timeframe": timeframe,
                    "timeframe_label": "資料庫無研報",
                    "window_start": "",
                    "window_end": "",
                    "total_reports": 0,
                    "total_themes": 0,
                    "all_reports_cnt": 0,
                    "all_themes_cnt": 0,
                    "as_of": utc_now(),
                },
            }

        max_date_row = conn.execute("SELECT MAX(report_date) FROM reports").fetchone()
        max_date_str = (
            max_date_row[0] if max_date_row and max_date_row[0] else "2026-08-29"
        )
        max_dt = datetime.strptime(max_date_str, "%Y-%m-%d")
        start_dt = max_dt - timedelta(days=7)
        start_date_str = start_dt.strftime("%Y-%m-%d")

        if timeframe == "1w":
            report_filter = "WHERE report_date >= ?"
            report_params = (start_date_str,)
            theme_filter = "WHERE COALESCE(r.report_date, t.created_at) >= ?"
            theme_params = (start_date_str,)
            summary_label = f"過去一週 ({start_date_str} ~ {max_date_str})"
        else:
            report_filter = ""
            report_params = ()
            theme_filter = ""
            theme_params = ()
            summary_label = "全部歷史報告"

        reports = [
            dict(r)
            for r in conn.execute(
                f"""SELECT id, report_date, report_type, title, tags,
                      body, key_points, inference, outcome,
                      zh_key_points, zh_inference, zh_outcome,
                      trading_themes_json, source_name, source_url, published_date,
                      econ_score, strategy_score, theme_score, zero_inference_json
               FROM reports
               {report_filter}
               ORDER BY report_date DESC, updated_at DESC""",
                report_params,
            ).fetchall()
        ]
        # 針對利率交易台 (Rates Desk) 對報告進行利率/宏觀權重排序
        reports.sort(
            key=lambda r: (
                rates_tier(r),
                r.get("report_date", ""),
                score_report_for_rates(r),
            ),
            reverse=True,
        )
        themes = [
            dict(t)
            for t in conn.execute(
                f"""SELECT t.id, t.report_id, t.country, t.title, t.driver, t.driver_zh,
                      t.recommended_expression, t.research_recommendation,
                      t.original_section, t.original_page, t.original_paragraph,
                      t.horizon, t.risk_catalyst, t.source,
                      t.created_at, r.published_date, r.title as report_title, r.source_url as report_source_url,
                      r.pdf_filename, r.pdf_size
               FROM trading_themes t
               LEFT JOIN reports r ON t.report_id = r.id
               {theme_filter}
               ORDER BY COALESCE(r.published_date, t.created_at) DESC""",
                theme_params,
            ).fetchall()
        ]

        if not reports:
            return {
                "reports": [],
                "trading_themes_summary": [],
                "macro_themes": [],
                "strategy_themes": [],
                "broker_views": [],
                "cross_broker_comparison": [],
                "country_focus_matrix": {},
                "market_takeaways": {
                    "headline": "",
                    "zero_inference": None,
                    "broker_zero_inference": {},
                    "top_macro_drivers": [],
                    "top_trade_expressions": [],
                },
                "thematic_timeline": {
                    "periods": [],
                    "paradigm_shifts": [],
                    "reaction_dimensions": [],
                    "daily_groups": [],
                    "weekly_groups": [],
                    "monthly_groups": [],
                    "timeline_items": [],
                    "summary": {
                        "total_items": 0,
                        "daily_count": 0,
                        "weekly_count": 0,
                        "monthly_count": 0,
                        "phase_counts": {},
                        "as_of": utc_now(),
                    },
                },
                "summary": {
                    "timeframe": timeframe,
                    "timeframe_label": (
                        f"過去一週無研報 ({start_date_str} ~ {max_date_str})"
                        if timeframe == "1w"
                        else summary_label
                    ),
                    "window_start": start_date_str,
                    "window_end": max_date_str,
                    "total_reports": 0,
                    "total_themes": 0,
                    "all_reports_cnt": all_reports_cnt,
                    "all_themes_cnt": all_themes_cnt,
                    "as_of": utc_now(),
                },
            }

        if timeframe == "1w":
            themes_summary = [
                dict(t)
                for t in conn.execute(
                    """SELECT t.country, t.horizon, COUNT(*) as cnt
                   FROM trading_themes t
                   LEFT JOIN reports r ON t.report_id = r.id
                   WHERE COALESCE(r.report_date, t.created_at) >= ?
                   GROUP BY t.country, t.horizon
                   ORDER BY t.country, t.horizon""",
                    theme_params,
                ).fetchall()
            ]
        else:
            themes_summary = [
                dict(t)
                for t in conn.execute("""SELECT country, horizon, COUNT(*) as cnt
                   FROM trading_themes
                   GROUP BY country, horizon
                   ORDER BY country, horizon""").fetchall()
            ]

        # 全庫主題列表，供時間軸提供完整的 Daily/Weekly/Monthly 歷史演進追蹤
        all_themes_db = [
            dict(t)
            for t in conn.execute(
                """SELECT t.id, t.report_id, t.country, t.title, t.driver, t.driver_zh,
                      t.recommended_expression, t.research_recommendation,
                      t.original_section, t.original_page, t.original_paragraph,
                      t.horizon, t.risk_catalyst, t.source,
                      t.created_at, r.published_date, r.report_date, r.title as report_title, r.source_url as report_source_url,
                      r.pdf_filename, r.pdf_size
               FROM trading_themes t
               LEFT JOIN reports r ON t.report_id = r.id
               ORDER BY COALESCE(r.published_date, r.report_date, t.created_at) DESC"""
            ).fetchall()
        ]

    def identify_broker(text: str) -> str:
        t = (text or "").lower()
        if "standard chartered" in t or "渣打" in t or "download-sc-" in t:
            return "sc"
        if "barclays" in t:
            return "barclays"
        if "hsbc" in t:
            return "hsbc"
        if "j.p. morgan" in t or "jpm" in t or "jp morgan" in t:
            return "jpm"
        if "morgan stanley" in t or "matrix" in t or "ms-" in t:
            return "ms"
        if "nomura" in t:
            return "nomura"
        if "anz" in t:
            return "anz"
        if "goldman" in t or "gs" in t:
            return "gs"
        if "citi" in t:
            return "citi"
        if "bofa" in t or "bank of america" in t or "merrill" in t:
            return "bofa"
        if "deutsche" in t or "db" in t:
            return "db"
        if "ubs" in t:
            return "ubs"
        if "bnp" in t:
            return "bnp"
        if "socgen" in t or "societe" in t:
            return "socgen"
        cleaned = "".join(c if c.isalnum() else "_" for c in t.strip()).strip("_")
        return cleaned[:16] or "other"

    # 建立報告與券商對映表，確保 theme 繼承其母報告之正確券商身分
    report_broker_map = {}
    for r in reports:
        report_broker_map[r["id"]] = identify_broker(
            f"{r.get('source_name','')} {r.get('title','')} {r.get('id','')}"
        )

    def get_theme_broker(t: dict) -> str:
        rep_id = t.get("report_id")
        if rep_id and rep_id in report_broker_map:
            return report_broker_map[rep_id]
        return identify_broker(f"{t.get('source','')} {t.get('report_id','')}")

    def is_clean_expression(expr: str) -> bool:
        if not expr or len(expr.strip()) < 6:
            return False
        e_low = expr.lower()
        disclaimers = [
            "analyst certification",
            "contrary to",
            "important disclosure",
            "disclaimer",
            "terms and conditions",
            "regulatory information",
            "not an offer",
            "copyright",
            "all rights reserved",
            "confidential",
            "sales and trading personnel",
            "intended solely for",
            "public investor charter",
            "research analyst",
            "invite\nchina",
            "invite\r\nchina",
            # Japanese and Asian regulatory notices
            "本文書は",
            "機関投資家",
            "個人投資家",
            "ルール2242",
            "ディスクレーマー",
            "免責事項",
            "金融取引業",
            "アナリスト",
        ]
        return not any(d in e_low for d in disclaimers)

    def format_clean_clause(text: str, max_chars: int = 80) -> str:
        """Format text cleanly without cutting off words or sentences in half."""
        cleaned = " ".join((text or "").strip().split())
        if not cleaned:
            return ""
        if len(cleaned) <= max_chars:
            return cleaned

        sub = cleaned[:max_chars]
        # Check sentence delimiter
        for delim in ["。", "；", "！", "？", ". ", "! ", "? "]:
            idx = sub.rfind(delim)
            if idx >= 25:
                return cleaned[: idx + len(delim.strip())]

        # Check clause delimiter
        for delim in ["，", "、", "：", ", ", "; "]:
            idx = sub.rfind(delim)
            if idx >= 25:
                return cleaned[:idx]

        # Check word boundary
        idx = sub.rfind(" ")
        if idx >= 25:
            return cleaned[:idx]

        return sub

    macro_configs = [
        {
            "id": "monetary_policy",
            "name_zh": "央行政策路徑重估與終端利率",
            "name_en": "Central Bank Policy Paths & Terminal Rates",
            "category": "Monetary",
            "keywords": [
                "fomc",
                "fed",
                "ecb",
                "boe",
                "cut",
                "easing",
                "rate cut",
                "寬鬆",
                "降息",
                "央行",
                "政策分歧",
                "利率決策",
                "terminal rate",
                "hike",
                "升息",
            ],
            "affected_tenors": "短端 2Y-5Y / IRS (€STR, SOFR, SONIA)",
            "base_score": 96,
        },
        {
            "id": "fiscal_supply",
            "name_zh": "財政赤字與發債期限溢價",
            "name_en": "Fiscal Supply & Term Premium",
            "category": "Fiscal",
            "keywords": [
                "supply",
                "issuance",
                "treasury",
                "gilt",
                "bund",
                "auction",
                "deficit",
                "term premium",
                "concession",
                "發債",
                "供給",
                "溢價",
                "赤字",
                "標售",
                "折價",
                "期限溢價",
            ],
            "affected_tenors": "長端 10Y-30Y 現券 / 標售承接",
            "base_score": 88,
        },
        {
            "id": "inflation",
            "name_zh": "通膨二次反彈與能源轉嫁",
            "name_en": "Energy Shock & Inflation Persistence",
            "category": "Price",
            "keywords": [
                "inflation",
                "cpi",
                "hicp",
                "pce",
                "通膨",
                "物價",
                "disinflation",
                "服務通膨",
                "薪資與服務通膨",
                "ofgem",
            ],
            "affected_tenors": "Breakeven / 實質殖利率 / 2Y-10Y",
            "base_score": 85,
        },
        {
            "id": "growth",
            "name_zh": "景氣分歧與外部需求韌性",
            "name_en": "Growth Divergence & External Resilience",
            "category": "Macro",
            "keywords": [
                "growth",
                "gdp",
                "pmi",
                "recession",
                "soft landing",
                "成長",
                "衰退",
                "動能",
                "乏力",
                "景氣",
                "散戶資金",
            ],
            "affected_tenors": "全曲線基準 / 跨國利差",
            "base_score": 78,
        },
        {
            "id": "political_risk",
            "name_zh": "中東衝突擴散與主權利差重估",
            "name_en": "Geopolitical Spillovers & Sovereign Spreads",
            "category": "Risk",
            "keywords": [
                "political",
                "election",
                "budget",
                "france",
                "oat",
                "tariff",
                "政治",
                "預算",
                "僵局",
                "信評",
                "法德利差",
                "國會赤字",
                "btp",
                "middle east",
            ],
            "affected_tenors": "主權利差 (BTP, OAT, Bonos) / 信用利差",
            "base_score": 74,
        },
        {
            "id": "employment",
            "name_zh": "勞動市場緊俏與薪資結構",
            "name_en": "Labor Slack & Wage Trajectory",
            "category": "Labor",
            "keywords": [
                "employment",
                "labor",
                "payroll",
                "unemployment",
                "wage",
                "就業",
                "薪資",
                "非農",
                "勞動",
            ],
            "affected_tenors": "短端政策定價 / 降息步調",
            "base_score": 68,
        },
    ]

    strategy_configs = [
        {
            "id": "curve_steepener",
            "name_zh": "曲線陡峭化 (Curve Steepener)",
            "name_en": "Bull / Structural Steepening",
            "category": "Curve",
            "keywords": [
                "steepener",
                "steepening",
                "2s10s",
                "5s30s",
                "3s10s",
                "牛陡",
                "陡峭",
                "曲線結構性陡峭化",
            ],
            "typical_horizon": "波段配置 (1-3 個月)",
            "base_score": 96,
        },
        {
            "id": "duration_long",
            "name_zh": "逢低做多／降息交易 (Duration Long)",
            "name_en": "Front-End Easing & Dip Buying",
            "category": "Outright",
            "keywords": [
                "long 10y",
                "long 2y",
                "receive 2y",
                "逢低買進",
                "多頭",
                "降息交易",
                "schatz",
                "收 2y",
            ],
            "typical_horizon": "短期戰術 (2-4 週) ~ 波段配置",
            "base_score": 90,
        },
        {
            "id": "sovereign_spread",
            "name_zh": "主權利差擴大／收斂 (Sovereign Spreads)",
            "name_en": "Periphery & Semi-Core Spreads",
            "category": "Relative Value",
            "keywords": [
                "spread",
                "oat/bund",
                "btp",
                "利差",
                "法德",
                "義德",
                "主權利差",
            ],
            "typical_horizon": "戰術避險 (1-2 個月)",
            "base_score": 82,
        },
        {
            "id": "cross_market",
            "name_zh": "跨市場政策分歧 (Cross-Market Divergence)",
            "name_en": "Cross-Market Relative Value",
            "category": "Cross-Market",
            "keywords": [
                "cross-market",
                "ust vs gilt",
                "policy divergence",
                "跨市場",
                "美英",
                "政策分歧",
            ],
            "typical_horizon": "跨市場波段 (1-3 個月)",
            "base_score": 80,
        },
        {
            "id": "carry_roll",
            "name_zh": "息收與騎乘配置 (Carry & RollDown)",
            "name_en": "Carry & Roll Optimization",
            "category": "Carry",
            "keywords": [
                "carry",
                "roll",
                "rolldown",
                "騎乘",
                "息收",
                "高息收",
                "散戶資金",
            ],
            "typical_horizon": "息收持有 (1-3 個月)",
            "base_score": 75,
        },
        {
            "id": "auction_rv",
            "name_zh": "標售折價與相對價值 (Auction Concession & RV)",
            "name_en": "Post-Auction RV & Concession Catching",
            "category": "Tactical RV",
            "keywords": [
                "auction",
                "concession",
                "rv",
                "butterfly",
                "標售",
                "折價",
                "標售後逢低買進",
            ],
            "typical_horizon": "短期戰術 (2-4 週)",
            "base_score": 72,
        },
    ]

    macro_results = []
    for m in macro_configs:
        scored_themes = []
        matched_countries = set()
        matched_drivers = []
        matched_drivers_zh = []
        for t in themes:
            t_text = f"{t.get('title','')} {t.get('driver','')} {t.get('recommended_expression','')} {t.get('risk_catalyst','')}".lower()
            score = sum(
                (
                    3
                    if k in t.get("title", "").lower()
                    else (2 if k in t.get("driver", "").lower() else 1)
                )
                for k in m["keywords"]
                if k in t_text
            )
            if score > 0:
                scored_themes.append((score, t))
                if t.get("country"):
                    matched_countries.add(t["country"].upper())

        scored_themes.sort(key=lambda x: x[0], reverse=True)
        for _, t in scored_themes:
            drv = t.get("driver")
            if drv and drv not in matched_drivers:
                matched_drivers.append(drv)
            drv_zh = t.get("driver_zh")
            if drv_zh and drv_zh not in matched_drivers_zh:
                matched_drivers_zh.append(drv_zh)

        report_mentions = 0
        matched_rep_conclusions = []
        for r in reports:
            r_text = f"{r.get('title','')} {r.get('tags','')} {r.get('key_points','')} {r.get('zh_key_points','')}".lower()
            if any(k in r_text for k in m["keywords"]):
                report_mentions += 1
                zero_inf = extract_report_zero_inference(
                    r, identify_broker(r.get("source_name", ""))
                )
                if zero_inf and zero_inf.get("core_conclusion"):
                    matched_rep_conclusions.append(zero_inf["core_conclusion"])
                elif r.get("zh_inference"):
                    matched_rep_conclusions.append(r["zh_inference"])

        total_mentions = len(scored_themes) + report_mentions
        heat_score = min(99, m["base_score"] + min(total_mentions * 2, 8))
        level = (
            "VERY HIGH"
            if heat_score >= 85
            else ("HIGH" if heat_score >= 75 else "MEDIUM")
        )

        if matched_drivers_zh:
            dynamic_detail = f"【研報動態定調】{matched_drivers_zh[0]}"
        elif matched_rep_conclusions:
            dynamic_detail = f"【在庫研報觀點】{matched_rep_conclusions[0]}"
        elif matched_drivers:
            dynamic_detail = f"【研報動態定調】{matched_drivers[0]}"
        else:
            dynamic_detail = "本期在庫研報尚未收錄此面向之具體定調或數據"

        macro_results.append(
            {
                "id": m["id"],
                "name_zh": m["name_zh"],
                "name_en": m["name_en"],
                "category": m["category"],
                "heat_score": heat_score,
                "heat_level": level,
                "mention_count": total_mentions,
                "theme_count": len(scored_themes),
                "consensus_bias": dynamic_detail,
                "affected_countries": (
                    sorted(list(matched_countries)) if matched_countries else []
                ),
                "affected_tenors": m["affected_tenors"],
                "key_drivers": matched_drivers,
                "theme_ids": [t["id"] for _, t in scored_themes],
            }
        )

    strategy_results = []
    for s in strategy_configs:
        scored_themes = []
        matched_countries = set()
        matched_expressions = []
        for t in themes:
            t_text = f"{t.get('title','')} {t.get('recommended_expression','')} {t.get('horizon','')}".lower()
            score = sum(
                (
                    3
                    if k in t.get("title", "").lower()
                    else (2 if k in t.get("recommended_expression", "").lower() else 1)
                )
                for k in s["keywords"]
                if k in t_text
            )
            if score > 0:
                scored_themes.append((score, t))
                if t.get("country"):
                    matched_countries.add(t["country"].upper())

        scored_themes.sort(key=lambda x: x[0], reverse=True)
        for _, t in scored_themes:
            expr = t.get("recommended_expression")
            if (
                expr
                and len(expr) > 8
                and not any(
                    p in expr.lower()
                    for p in [
                        "analyst certification",
                        "contrary to",
                        "important disclosure",
                    ]
                )
            ):
                if expr not in matched_expressions:
                    matched_expressions.append(expr)

        report_mentions = 0
        rep_recommendations = []
        for r in reports:
            r_text = f"{r.get('title','')} {r.get('inference','')} {r.get('zh_inference','')}".lower()
            if any(k in r_text for k in s["keywords"]):
                report_mentions += 1
                zero_inf = extract_report_zero_inference(
                    r, identify_broker(r.get("source_name", ""))
                )
                if zero_inf and zero_inf.get("strategy_recommendations"):
                    rep_recommendations.append(zero_inf["strategy_recommendations"])
                elif r.get("zh_outcome"):
                    rep_recommendations.append(r["zh_outcome"])

        total_mentions = len(scored_themes) + report_mentions
        heat_score = min(99, s["base_score"] + min(total_mentions * 2, 8))
        level = (
            "VERY HIGH"
            if heat_score >= 85
            else ("HIGH" if heat_score >= 75 else "MEDIUM")
        )
        if matched_expressions:
            dominant_recs = matched_expressions
        elif rep_recommendations:
            dominant_recs = rep_recommendations[:3]
        else:
            dominant_recs = ["本期研報暫無此策略之具體推薦表達式"]

        strategy_results.append(
            {
                "id": s["id"],
                "name_zh": s["name_zh"],
                "name_en": s["name_en"],
                "category": s["category"],
                "heat_score": heat_score,
                "heat_level": level,
                "recommendation_count": len(scored_themes),
                "dominant_expressions": dominant_recs,
                "typical_horizon": s["typical_horizon"],
                "countries": (
                    sorted(list(matched_countries)) if matched_countries else []
                ),
                "theme_ids": [t["id"] for _, t in scored_themes],
            }
        )

    macro_results.sort(key=lambda x: x["heat_score"], reverse=True)
    strategy_results.sort(key=lambda x: x["heat_score"], reverse=True)

    active_countries = set()
    for t in themes:
        if t.get("country"):
            active_countries.add(t["country"].upper())
    for r in reports:
        for c in ["US", "EA", "UK", "DE", "FR", "IT", "JP", "AU", "NZ", "ES"]:
            if c in (r.get("tags") or ""):
                active_countries.add(c)

    # 100% 動態計算國家焦點矩陣 (完全根據在庫研報與交易主題動態提煉，零靜態硬編碼)
    country_matrix = {}
    for c in sorted(active_countries):
        c_themes = [t for t in themes if (t.get("country") or "").upper() == c]
        c_reports = [r for r in reports if c in (r.get("tags") or "")]

        macro_text = ""
        for ct in c_themes:
            txt = ct.get("driver_zh") or ct.get("driver") or ct.get("title") or ""
            if txt and is_clean_expression(txt):
                macro_text = txt
                break
        if not macro_text and c_reports:
            r0 = c_reports[0]
            macro_text = (
                r0.get("zh_inference") or r0.get("inference") or r0.get("title") or ""
            )
        if not macro_text or not is_clean_expression(macro_text):
            macro_text = f"追蹤 {c} 宏觀經濟數據與央行利率定價"
        if len(macro_text) > 85:
            macro_text = format_clean_clause(macro_text, 85)

        strat_text = ""
        for ct in c_themes:
            expr = ct.get("recommended_expression")
            if expr and is_clean_expression(expr):
                strat_text = expr
                break
        if not strat_text and c_reports:
            r0 = c_reports[0]
            strat_text = r0.get("zh_outcome") or r0.get("outcome") or ""
        if not strat_text or not is_clean_expression(strat_text):
            strat_text = f"{c} 主權債券配置與利差對沖"
        if len(strat_text) > 85:
            strat_text = format_clean_clause(strat_text, 85)

        cnt = len(c_themes) + len(c_reports)
        h_score = min(99, 70 + cnt * 4)

        country_matrix[c] = {
            "macro_focus": macro_text,
            "strategy_focus": strat_text,
            "heat_score": h_score,
        }

    # ─────────────────────────────────────────────────────────────────────────────
    # 動態券商機構觀點 (Dynamic Broker Institutional Perspectives)
    # 支援 6 大行 (Barclays, HSBC, JPM, MS, Nomura, ANZ) 及任何動態新加入之券商機構
    # ─────────────────────────────────────────────────────────────────────────────
    KNOWN_BROKER_PROFILES = {
        "barclays": {
            "id": "barclays",
            "broker_name": "Barclays Live Research",
            "name_zh": "巴克萊銀行 (Barclays Live)",
            "brand_color": "#00395D",
            "accent_color": "#00AEEF",
            "badge_class": "bg-sky-50 text-sky-700 border-sky-200",
            "flagship_product": "Thinking Macro / EA & UK Themes",
            "chief_analysts": "Ajay Rajadhyaksha (Global Chairman), Christian Keller, Silvia Ardagna",
        },
        "hsbc": {
            "id": "hsbc",
            "broker_name": "HSBC Global Investment Research",
            "name_zh": "滙豐全球研究 (HSBC Global Research)",
            "brand_color": "#DB0011",
            "accent_color": "#8B0000",
            "badge_class": "bg-rose-50 text-rose-700 border-rose-200",
            "flagship_product": "Fixed Income Focus (Reach P38 Series)",
            "chief_analysts": "Steven Major (Global Head of FI Research), Dominic Bunning, Mark McDonald",
        },
        "jpm": {
            "id": "jpm",
            "broker_name": "J.P. Morgan Research",
            "name_zh": "摩根大通 (J.P. Morgan Markets)",
            "brand_color": "#1E3A8A",
            "accent_color": "#3B82F6",
            "badge_class": "bg-blue-50 text-blue-800 border-blue-200",
            "flagship_product": "Daily Economic Brief / US Rates Strategy",
            "chief_analysts": "Michael Feroli (Chief US Economist), Jay Barry (Co-Head US Rates), Fabio Bassi",
        },
        "ms": {
            "id": "ms",
            "broker_name": "Morgan Stanley Research",
            "name_zh": "摩根士丹利 (Morgan Stanley Matrix)",
            "brand_color": "#002B49",
            "accent_color": "#475569",
            "badge_class": "bg-slate-100 text-slate-800 border-slate-300",
            "flagship_product": "Global Macro Commentary / Strategy Wire",
            "chief_analysts": "Ellen Zentner (Chief Economic Strategist), Matthew Hornbach (Global Head of Macro)",
        },
        "nomura": {
            "id": "nomura",
            "broker_name": "Nomura Global Markets Research",
            "name_zh": "野村證券 (Nomura Global Markets)",
            "brand_color": "#C41230",
            "accent_color": "#E11D48",
            "badge_class": "bg-red-50 text-red-700 border-red-200",
            "flagship_product": "Daily Commentary / US Rates & Cross-Asset Monitor",
            "chief_analysts": "David Seif (Head of Developed Market Economics), Charlie McElligott, Naka Matsuzawa",
        },
        "anz": {
            "id": "anz",
            "broker_name": "ANZ Research",
            "name_zh": "澳紐銀行 (ANZ Research)",
            "brand_color": "#004B87",
            "accent_color": "#0284C7",
            "badge_class": "bg-cyan-50 text-cyan-800 border-cyan-200",
            "flagship_product": "Australian & NZ Morning Focus",
            "chief_analysts": "Richard Yetsenga (Chief Economist), Sharon Zollner (Chief Economist NZ), David Plank",
        },
        "gs": {
            "id": "gs",
            "broker_name": "Goldman Sachs Global Investment Research",
            "name_zh": "高盛集團 (Goldman Sachs)",
            "brand_color": "#0B2341",
            "accent_color": "#2563EB",
            "badge_class": "bg-sky-50 text-blue-900 border-sky-300",
            "flagship_product": "Top of Mind / Global Rates Insights",
            "chief_analysts": "Jan Hatzius (Chief Economist), Praveen Korapaty (Chief Rates Strategist)",
        },
        "citi": {
            "id": "citi",
            "broker_name": "Citi Global Markets Research",
            "name_zh": "花旗集團 (Citi Research)",
            "brand_color": "#003B70",
            "accent_color": "#0284C7",
            "badge_class": "bg-blue-50 text-blue-900 border-blue-200",
            "flagship_product": "Global Macro Strategy / Rates Focus",
            "chief_analysts": "Nathan Sheets (Chief Global Economist), Jabaz Mathai (Head of US Rates)",
        },
        "bofa": {
            "id": "bofa",
            "broker_name": "BofA Global Research",
            "name_zh": "美銀證券 (BofA Global Research)",
            "brand_color": "#012169",
            "accent_color": "#DC2626",
            "badge_class": "bg-red-50 text-red-900 border-red-200",
            "flagship_product": "Liquid Insight / Global Rates",
            "chief_analysts": "Claudio Irigoyen, Mark Cabana (Head of US Rates)",
        },
        "db": {
            "id": "db",
            "broker_name": "Deutsche Bank Research",
            "name_zh": "德意志銀行 (Deutsche Bank Research)",
            "brand_color": "#0018A8",
            "accent_color": "#2563EB",
            "badge_class": "bg-indigo-50 text-indigo-900 border-indigo-200",
            "flagship_product": "Global Economic Perspectives / Fixed Income Weekly",
            "chief_analysts": "David Folkerts-Landau (Chief Economist), Francis Yared",
        },
        "ubs": {
            "id": "ubs",
            "broker_name": "UBS Global Research",
            "name_zh": "瑞銀集團 (UBS Investment Bank)",
            "brand_color": "#E60000",
            "accent_color": "#DC2626",
            "badge_class": "bg-rose-50 text-rose-900 border-rose-200",
            "flagship_product": "Global Rates & FX Strategy",
            "chief_analysts": "Arend Kapteyn, Bhanu Baweja",
        },
    }

    # 動態探索在庫現有券商清單
    active_broker_keys = set()
    for r in reports:
        b_key = report_broker_map.get(r["id"]) or identify_broker(
            f"{r.get('source_name','')} {r.get('title','')}"
        )
        active_broker_keys.add(b_key)
    for t in themes:
        b_key = get_theme_broker(t)
        active_broker_keys.add(b_key)

    broker_views = []
    # 依優先順序排序
    broker_order = [
        "barclays",
        "hsbc",
        "jpm",
        "ms",
        "nomura",
        "anz",
        "gs",
        "citi",
        "bofa",
        "db",
        "ubs",
    ]
    sorted_broker_keys = [k for k in broker_order if k in active_broker_keys] + [
        k for k in sorted(active_broker_keys) if k not in broker_order
    ]

    for b_id in sorted_broker_keys:
        b_reports = [
            r
            for r in reports
            if (
                report_broker_map.get(r["id"])
                or identify_broker(f"{r.get('source_name','')} {r.get('title','')}")
            )
            == b_id
        ]
        b_reports.sort(
            key=lambda r: (
                rates_tier(r),
                r.get("report_date", ""),
                score_report_for_rates(r),
            ),
            reverse=True,
        )
        b_themes = [t for t in themes if get_theme_broker(t) == b_id]
        b_theme_ids = [t["id"] for t in b_themes]

        if not b_reports and not b_themes and b_id not in KNOWN_BROKER_PROFILES:
            continue

        prof = KNOWN_BROKER_PROFILES.get(b_id)
        if not prof:
            sample_r = b_reports[0] if b_reports else {}
            src = sample_r.get("source_name") or b_id.upper()
            prof = {
                "id": b_id,
                "broker_name": src,
                "name_zh": f"{src} (外部研報機構)",
                "brand_color": "#334155",
                "accent_color": "#64748B",
                "badge_class": "bg-slate-100 text-slate-800 border-slate-300",
                "flagship_product": sample_r.get("report_type") or "Macro Research",
                "chief_analysts": sample_r.get("author") or "Research Team",
            }

        # 動態提取推薦交易表達式
        top_recs = []
        seen_recs = set()
        for t in b_themes:
            expr = (t.get("recommended_expression") or "").strip()
            if expr and is_clean_expression(expr) and expr not in seen_recs:
                seen_recs.add(expr)
                top_recs.append(expr)

        valid_b_reports = [
            r
            for r in b_reports
            if rates_tier(r) >= 0 and score_report_for_rates(r) >= 0
        ]
        latest_rep = valid_b_reports[0] if valid_b_reports else None
        latest_report_date = (
            latest_rep.get("published_date") or latest_rep.get("report_date") or ""
            if latest_rep
            else ""
        )
        latest_report_title = latest_rep.get("title") or "" if latest_rep else ""

        # 動態結合最新研報推論
        latest_inference = ""
        if latest_rep:
            latest_inference = (
                latest_rep.get("zh_inference") or latest_rep.get("inference") or ""
            ).strip()
            if len(latest_inference) > 140:
                latest_inference = format_clean_clause(latest_inference, 140)

        b_zero_inf = (
            extract_report_zero_inference(valid_b_reports[0], b_id)
            if valid_b_reports
            else None
        )

        if not top_recs:
            if b_zero_inf and b_zero_inf.get("strategy_recommendations"):
                top_recs = [b_zero_inf["strategy_recommendations"]]
            elif valid_b_reports and (
                valid_b_reports[0].get("zh_outcome")
                or valid_b_reports[0].get("outcome")
            ):
                top_recs = [
                    (
                        valid_b_reports[0].get("zh_outcome")
                        or valid_b_reports[0].get("outcome")
                    ).strip()
                ]
            else:
                top_recs = ["本期在庫研報尚未收錄此機構之具體交易表達式"]

        # 動態提取涵蓋市場
        covered_markets_set = set()
        for t in b_themes:
            if t.get("country"):
                covered_markets_set.add(t["country"].upper())
        for r in b_reports:
            for c in ["US", "EA", "UK", "DE", "FR", "IT", "JP", "AU", "NZ"]:
                if c in (r.get("tags") or ""):
                    covered_markets_set.add(c)
        if not covered_markets_set:
            covered_markets_set = {"US"}

        # 嚴格落實零虛構原則：在庫存在真實研報時，宏觀立場與曲線久期一律取自真實研報提煉，絕不拼接靜態硬編碼模板
        if b_zero_inf and b_zero_inf.get("core_conclusion"):
            core_macro_stance = b_zero_inf["core_conclusion"]
        elif latest_inference:
            core_macro_stance = latest_inference
        else:
            core_macro_stance = "本期在庫研報尚未收錄此機構之核心觀點"

        if b_zero_inf and b_zero_inf.get("strategy_recommendations"):
            core_curve_bias = b_zero_inf["strategy_recommendations"]
        elif valid_b_reports and (
            valid_b_reports[0].get("zh_outcome") or valid_b_reports[0].get("outcome")
        ):
            core_curve_bias = (
                valid_b_reports[0].get("zh_outcome")
                or valid_b_reports[0].get("outcome")
                or ""
            ).strip()
        else:
            core_curve_bias = "本期在庫研報尚未收錄此機構之具體策略建議"

        has_flagship = any(is_rates_strategy_flagship(r) for r in valid_b_reports)
        flagship_rep = next(
            (r for r in valid_b_reports if is_rates_strategy_flagship(r)), None
        )

        broker_views.append(
            {
                "id": b_id,
                "broker_name": prof["broker_name"],
                "name_zh": prof["name_zh"],
                "brand_color": prof["brand_color"],
                "accent_color": prof["accent_color"],
                "badge_class": prof["badge_class"],
                "flagship_product": (
                    flagship_rep.get("title")
                    if flagship_rep
                    else prof["flagship_product"]
                ),
                "chief_analysts": prof["chief_analysts"],
                "report_count": len(valid_b_reports),
                "theme_count": len(b_theme_ids),
                "core_macro_stance": core_macro_stance,
                "core_curve_bias": core_curve_bias,
                "top_recommendations": top_recs[:4],
                "covered_markets": sorted(list(covered_markets_set)),
                "theme_ids": b_theme_ids,
                "latest_report_date": latest_report_date,
                "latest_report_title": latest_report_title,
                "zero_inference": b_zero_inf,
                "has_flagship": has_flagship,
            }
        )

    # 動態建置券商 Zero Inference 與全市場焦點摘錄
    broker_zero_inference = {
        b["id"]: b["zero_inference"] for b in broker_views if b.get("zero_inference")
    }

    # 建立各券商可用宏觀與利率研報目錄，供前端自由切換多份研報
    broker_reports_catalog = {}
    for b in broker_views:
        b_id = b["id"]
        b_reps = [
            r
            for r in reports
            if (
                report_broker_map.get(r["id"])
                or identify_broker(f"{r.get('source_name','')} {r.get('title','')}")
            )
            == b_id
        ]
        b_reps.sort(
            key=lambda r: (
                rates_tier(r),
                r.get("report_date", ""),
                score_report_for_rates(r),
            ),
            reverse=True,
        )
        macro_reps = [
            r for r in b_reps if score_report_for_rates(r) >= 0 and rates_tier(r) >= 0
        ]
        broker_reports_catalog[b_id] = [
            {
                "id": r["id"],
                "title": r.get("title", ""),
                "date": r.get("published_date") or r.get("report_date") or "",
                "score": score_report_for_rates(r),
                "is_flagship": is_rates_strategy_flagship(r),
                "flagship_badge": (
                    "⭐ 旗艦利率策略" if is_rates_strategy_flagship(r) else ""
                ),
                "report_tier": (
                    "flagship" if is_rates_strategy_flagship(r) else "regular"
                ),
                "zero_inference": extract_report_zero_inference(r, b_id),
            }
            for r in macro_reps[:6]
            if extract_report_zero_inference(r, b_id) is not None
        ]

    # 優先選取標記為 Rate Strategy 旗艦研報作為市場核心代表
    valid_global_candidates = [
        r for r in reports if rates_tier(r) >= 0 and score_report_for_rates(r) >= 0
    ]
    flagship_candidates = [
        r for r in valid_global_candidates if is_rates_strategy_flagship(r)
    ]
    latest_global_rep = (
        flagship_candidates[0]
        if flagship_candidates
        else (valid_global_candidates[0] if valid_global_candidates else None)
    )
    if latest_global_rep:
        b_key = report_broker_map.get(latest_global_rep["id"]) or identify_broker(
            f"{latest_global_rep.get('source_name','')} {latest_global_rep.get('title','')}"
        )
        overall_zero_inf = extract_report_zero_inference(latest_global_rep, b_key)
        prefix = (
            "【⭐ 旗艦利率策略結論】"
            if is_rates_strategy_flagship(latest_global_rep)
            else "【研報核心結論】"
        )
        headline = (
            f"{prefix}{overall_zero_inf['core_conclusion']}"
            if overall_zero_inf.get("core_conclusion")
            else ""
        )
    else:
        overall_zero_inf = None
        headline = ""

    top_macro_drivers = []
    used_macro_quotes = set()
    for idx, m in enumerate(
        [x for x in macro_results if x["mention_count"] > 0 or x["theme_count"] > 0][
            :3
        ],
        start=1,
    ):
        chosen_quote = ""
        for q in m["key_drivers"]:
            if q not in used_macro_quotes:
                chosen_quote = q
                used_macro_quotes.add(q)
                break
        if not chosen_quote and m["key_drivers"]:
            chosen_quote = m["key_drivers"][0]

        top_macro_drivers.append(
            {
                "rank": idx,
                "dimension": f"{m['name_zh']} ({m['name_en']})",
                "detail": m["consensus_bias"],
                "bias": m["heat_level"],
                "affected": ", ".join(m["affected_countries"][:3]),
                "quote": chosen_quote,
            }
        )

    top_trade_expressions = []
    used_trade_exprs = set()
    for idx, s in enumerate(
        [x for x in strategy_results if x["recommendation_count"] > 0][:3], start=1
    ):
        chosen_expr = ""
        for exp in s["dominant_expressions"]:
            if exp not in used_trade_exprs:
                chosen_expr = exp
                used_trade_exprs.add(exp)
                break
        if not chosen_expr and s["dominant_expressions"]:
            chosen_expr = s["dominant_expressions"][0]

        top_trade_expressions.append(
            {
                "rank": idx,
                "strategy": f"{s['name_zh']} ({s['name_en']})",
                "expression": chosen_expr,
                "horizon": s["typical_horizon"],
                "confidence": s["heat_level"],
                "quote": "",
            }
        )

    market_takeaways = {
        "headline": headline,
        "zero_inference": overall_zero_inf,
        "broker_zero_inference": broker_zero_inference,
        "broker_reports_catalog": broker_reports_catalog,
        "top_macro_drivers": top_macro_drivers,
        "top_trade_expressions": top_trade_expressions,
    }

    # ─────────────────────────────────────────────────────────────────────────────
    # 跨券商觀點橫向對比 (Cross-Broker Comparison Matrix - 動態橫向對比生成器)
    # 100% 依據在庫真實研報與主題動態提煉，零靜態硬編碼
    # ─────────────────────────────────────────────────────────────────────────────
    active_reps_count = len([b for b in broker_views if b.get("report_count", 0) > 0])
    if active_reps_count < 2:
        cross_broker_comparison = []
    else:
        comparison_dimension_configs = [
            {
                "id": "dim_fed_policy",
                "dimension": "Fed 寬鬆節奏與政策利率路徑",
                "keywords": [
                    "fomc",
                    "fed",
                    "rate cut",
                    "policy rate",
                    "降息",
                    "寬鬆",
                    "央行",
                    "政策分歧",
                    "利率決策",
                    "terminal rate",
                    "hike",
                    "升息",
                    "貨幣政策",
                    "waller",
                    "powell",
                    "jackson hole",
                    "ecb",
                    "mpc",
                    "economic brief",
                    "money markets",
                ],
                "fallback_consensus": "降息週期確立，短中端 2Y-5Y 利率受央行寬鬆步調明確錨定，各行緊盯勞動與景氣指標。",
            },
            {
                "id": "dim_curve_duration",
                "dimension": "殖利率曲線形態與久期配置 (2s10s / 5s30s / Steepener)",
                "keywords": [
                    "steepener",
                    "steepening",
                    "2s10s",
                    "5s30s",
                    "term premium",
                    "牛陡",
                    "曲線陡峭",
                    "陡峭化",
                    "陡峭",
                    "期限溢價",
                    "flattener",
                    "倒掛",
                    "belly",
                    "腹部",
                    "長天期美債",
                    "bear steepener",
                    "curve",
                    "曲線",
                ],
                "fallback_consensus": "在庫研報聚焦短端下行配合發債溢價驅動陡峭化交易，長天期維持中性防守。",
            },
            {
                "id": "dim_inflation_energy",
                "dimension": "通膨走勢、能源衝擊與核心數據 (PCE / CPI / Energy)",
                "keywords": [
                    "inflation",
                    "cpi",
                    "pce",
                    "ppi",
                    "breakeven",
                    "通膨",
                    "物價",
                    "disinflation",
                    "brent",
                    "crude",
                    "能源衝擊",
                    "油價",
                    "energy impulse",
                    "oil",
                    "能源",
                ],
                "fallback_consensus": "地緣油價震盪與核心服務通膨黏性牽動二次通膨預期，實質殖利率走勢分歧。",
            },
            {
                "id": "dim_sovereign_spreads",
                "dimension": "歐洲/英國公債與主權跨國利差 (OAT / Bund / BTP / Gilt / MPC)",
                "keywords": [
                    "oat",
                    "bund",
                    "btp",
                    "gilt",
                    "bonos",
                    "法德利差",
                    "義德利差",
                    "dmo",
                    "英債",
                    "德債",
                    "法債",
                    "mpc vs ecb",
                    "sovereign spread",
                    "uk rates",
                    "rates strategy",
                ],
                "fallback_consensus": "歐債呈現核心防禦與邊陲息收分歧，跨國利差對沖與政局財政溢價成為交易焦點。",
            },
            {
                "id": "dim_apac_fx_rates",
                "dimension": "亞太央行政策分歧與外匯利差 (BoJ / RBA / RBNZ / AUD/NZD)",
                "keywords": [
                    "boj",
                    "bank of japan",
                    "tonar",
                    "jgb",
                    "rba",
                    "rbnz",
                    "aud/nzd",
                    "aud",
                    "nzd",
                    "日銀",
                    "日圓",
                    "澳紐",
                    "澳幣",
                    "紐元",
                    "植田",
                    "acgb",
                    "nzgb",
                    "apac rates",
                    "japan",
                    "australia",
                    "new zealand",
                ],
                "fallback_consensus": "亞太主要央行政策異步（日銀常態化升息 vs 澳紐寬鬆分化）帶動跨市場利差交易機會。",
            },
        ]

        def count_keyword_matches(text: str, keywords: list[str]) -> int:
            if not text:
                return 0
            text_lower = text.lower()
            cnt = 0
            for kw in keywords:
                kw_l = kw.lower()
                if re.search(r"[\u4e00-\u9fff]", kw_l):
                    if kw_l in text_lower:
                        cnt += 1
                else:
                    if re.search(r"\b" + re.escape(kw_l) + r"\b", text_lower):
                        cnt += 1
            return cnt

        def extract_broker_dim_view(b_key: str, kw_list: list) -> tuple[str, str]:
            b_th = [t for t in themes if get_theme_broker(t) == b_key]
            b_rep = [
                r
                for r in reports
                if (
                    report_broker_map.get(r["id"])
                    or identify_broker(f"{r.get('source_name','')} {r.get('title','')}")
                )
                == b_key
            ]
            valid_reps = [
                r
                for r in b_rep
                if rates_tier(r) >= 0 and score_report_for_rates(r) >= 15
            ]

            candidates = []

            # 1. 檢索主題庫：標題需命中關鍵詞，或驅動/表達式多重命中
            for t in b_th:
                t_title = t.get("title", "")
                t_driver = t.get("driver_zh") or t.get("driver") or ""
                t_rec = t.get("recommended_expression") or ""
                t_title_cnt = count_keyword_matches(t_title, kw_list)
                t_body_cnt = count_keyword_matches(
                    t_driver, kw_list
                ) + count_keyword_matches(t_rec, kw_list)
                if t_title_cnt >= 1 or t_body_cnt >= 2:
                    score = t_title_cnt * 6 + t_body_cnt * 2
                    detail = (t_driver or t_rec or t_title).strip()
                    short = format_clean_clause(t_rec or t_title or detail, 50)
                    if detail and is_clean_expression(detail):
                        candidates.append((score, detail, short))

            # 2. 檢索真實研報庫：標題需命中關鍵詞，或核心推論與要點多重命中
            for r in valid_reps:
                r_title = r.get("title", "")
                r_kp = r.get("zh_key_points", "")
                r_inf = r.get("zh_inference") or r.get("inference") or ""
                r_title_cnt = count_keyword_matches(r_title, kw_list)
                r_kp_cnt = count_keyword_matches(r_kp, kw_list)
                r_inf_cnt = count_keyword_matches(r_inf, kw_list)
                if r_title_cnt >= 1 or (r_kp_cnt >= 2 and r_inf_cnt >= 1):
                    score = r_title_cnt * 8 + r_kp_cnt * 3 + r_inf_cnt * 2
                    z_inf = extract_report_zero_inference(r, b_key)
                    if (
                        z_inf
                        and z_inf.get("core_conclusion")
                        and is_clean_expression(z_inf["core_conclusion"])
                    ):
                        detail = z_inf["core_conclusion"]
                        short = format_clean_clause(
                            z_inf.get("strategy_recommendations") or detail, 50
                        )
                        candidates.append((score, detail, short))
                    else:
                        detail = (
                            r.get("zh_inference") or r.get("zh_outcome") or r_title
                        ).strip()
                        short = format_clean_clause(r.get("zh_outcome") or r_title, 50)
                        if detail and is_clean_expression(detail):
                            candidates.append((score, detail, short))

            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                return candidates[0][1], candidates[0][2]

            # 零硬寫原則：該機構本期在庫研報若未專題論述該維度，嚴格返回 "—"，絕不拼接無關報告
            return "—", "—"

        cross_broker_comparison = []
        for dim_cfg in comparison_dimension_configs:
            dim_name = dim_cfg["dimension"]
            kws = dim_cfg["keywords"]

            b_views_map = {}
            detailed_views = {}
            for b_k in ["barclays", "hsbc", "jpm", "ms", "nomura", "anz"]:
                det, sht = extract_broker_dim_view(b_k, kws)
                detailed_views[b_k] = det
                b_views_map[b_k] = sht

            active_banks = [
                b
                for b in ["barclays", "hsbc", "jpm", "ms", "nomura", "anz"]
                if detailed_views[b] not in ("—", "-", "")
                and "未提及" not in detailed_views[b]
                and "尚未收錄" not in detailed_views[b]
                and "未專題論述" not in detailed_views[b]
                and "暫無在庫研報" not in detailed_views[b]
            ]

            if len(active_banks) >= 2:
                items_summary = "；".join(
                    [
                        f"{KNOWN_BROKER_PROFILES.get(b, {}).get('name_zh', b).split(' ')[0]}：{format_clean_clause(detailed_views[b], 65)}"
                        for b in active_banks[:3]
                    ]
                )
                consensus_text = (
                    f"在庫研報機構聚焦（{len(active_banks)} 家覆蓋）：{items_summary}"
                )
            elif len(active_banks) == 1:
                b_name = (
                    KNOWN_BROKER_PROFILES.get(active_banks[0], {})
                    .get("name_zh", active_banks[0])
                    .split(" ")[0]
                )
                view_text = format_clean_clause(detailed_views[active_banks[0]], 120)
                consensus_text = f"本期專題由 {b_name} 獨家深度論述：{view_text}（其他投行本期未專題論述此議題）"
            else:
                # A topic with no supporting report must not acquire a market view.
                continue

            cross_broker_comparison.append(
                {
                    "dimension": dim_name,
                    "barclays_view": detailed_views["barclays"],
                    "hsbc_view": detailed_views["hsbc"],
                    "jpm_view": detailed_views["jpm"],
                    "ms_view": detailed_views["ms"],
                    "nomura_view": detailed_views["nomura"],
                    "anz_view": detailed_views["anz"],
                    "consensus": consensus_text,
                    "broker_views": b_views_map,
                }
            )

    # ─────────────────────────────────────────────────────────────────────────────
    # 市場交易主題轉變時間軸 (Thematic Evolution Timeline)
    # 按利率交易員宏觀定價路徑 (7月抗通膨 ➔ 8月就業冷卻 ➔ 9月降息/牛陡/發債)
    # ─────────────────────────────────────────────────────────────────────────────

    # 組裝歷時交易主題時間軸卡片流（以全庫主題構建，支援完整跨期歷史演化）
    timeline_items = []

    # 動態依據各日研報與交易主題生成 daily_meta (零靜態硬編碼)
    daily_meta = {}
    daily_themes_map = {}
    for t in all_themes_db:
        t_dt = (
            t.get("published_date") or t.get("report_date") or t.get("created_at") or ""
        )[:10]
        if t_dt:
            daily_themes_map.setdefault(t_dt, []).append(t)

    for dt_k, th_list in daily_themes_map.items():
        points = []
        for th in th_list[:3]:
            txt = th.get("driver_zh") or th.get("driver") or th.get("title") or ""
            if txt and txt not in points:
                points.append(txt)
        if points:
            daily_meta[dt_k] = "；".join(points)

    # 動態依據每週交易主題生成 weekly_meta (零靜態硬編碼)
    weekly_meta = {}
    weekly_themes_map = {}
    for t in all_themes_db:
        t_dt = (
            t.get("published_date") or t.get("report_date") or t.get("created_at") or ""
        )[:10]
        if t_dt:
            try:
                d_obj_temp = datetime.strptime(t_dt, "%Y-%m-%d")
                w_num_temp = d_obj_temp.isocalendar()[1]
                w_id_temp = f"{d_obj_temp.year}-W{w_num_temp:02d}"
                weekly_themes_map.setdefault(w_id_temp, []).append((d_obj_temp, t))
            except Exception:
                pass

    for w_k, w_th_list in weekly_themes_map.items():
        w_th_list.sort(key=lambda x: x[0])
        first_d = w_th_list[0][0]
        w_start = first_d - timedelta(days=first_d.weekday())
        w_end = w_start + timedelta(days=6)

        w_drivers = []
        w_recs = []
        for _, th in w_th_list:
            d_txt = th.get("driver_zh") or th.get("driver") or th.get("title") or ""
            if d_txt and d_txt not in w_drivers:
                w_drivers.append(d_txt)
            r_txt = th.get("recommended_expression") or ""
            if r_txt and r_txt not in w_recs:
                w_recs.append(r_txt)

        narrative = (
            "；".join(w_drivers[:3])
            if w_drivers
            else "整週投行宏觀研報定調與主流策略表達式"
        )
        stance = "；".join(w_recs[:3]) if w_recs else "波段配置與利差對沖"

        w_text_all = " ".join(
            [f"{th.get('title','')} {th.get('driver','')}" for _, th in w_th_list]
        ).lower()
        if "steep" in w_text_all or "陡" in w_text_all:
            w_regime = "結構牛陡與曲線形態"
            w_curve = "曲線陡峭化 (Steepener)"
        elif "cut" in w_text_all or "降息" in w_text_all or "easing" in w_text_all:
            w_regime = "降息路徑定錨與寬鬆週期"
            w_curve = "短端寬鬆定錨"
        elif "inflation" in w_text_all or "通膨" in w_text_all:
            w_regime = "通膨黏性與期限溢價"
            w_curve = "長端抗通膨防禦"
        else:
            w_regime = "總體經濟動態觀察"
            w_curve = "曲線動態觀察"

        weekly_meta[w_k] = {
            "week_label": f"{first_d.year}年{first_d.month}月第{(first_d.day - 1)//7 + 1}週 ({w_start.strftime('%m/%d')} ~ {w_end.strftime('%m/%d')})",
            "regime_label": w_regime,
            "curve_state": w_curve,
            "macro_narrative": narrative,
            "trader_stance": stance,
        }

    # ─────────────────────────────────────────────────────────────────────────────
    # 券商宏觀反應函數計算器 (Broker Reaction Function Generator)
    # 5 大維度：就業防禦 (employment)、財政溢價 (fiscal_supply)、通膨黏性 (inflation)、實質成長 (growth)、政策降息 (policy_rates)
    # ─────────────────────────────────────────────────────────────────────────────
    def compute_theme_reaction_function(
        t: dict, b_key: str, dt: str, phase_id: str
    ) -> dict:
        text_full = f"{t.get('title','')} {t.get('driver','')} {t.get('driver_zh','')} {t.get('recommended_expression','')} {t.get('risk_catalyst','')}".lower()
        country = (t.get("country") or "US").upper()

        w_employment = 20
        w_fiscal_supply = 20
        w_inflation = 20
        w_growth = 20
        w_policy_rates = 20

        if any(
            k in text_full
            for k in [
                "就業",
                "非農",
                "失業",
                "labor",
                "unemployment",
                "payrolls",
                "sahm",
                "jackson hole",
            ]
        ):
            w_employment = 40
            w_policy_rates = 25
            w_growth = 15
            w_inflation = 10
            w_fiscal_supply = 10
        elif any(
            k in text_full
            for k in [
                "赤字",
                "發債",
                "供給",
                "supply",
                "gilt",
                "拍賣",
                "期限溢價",
                "term premium",
                "steepener",
                "牛陡",
                "陡峭",
            ]
        ):
            w_fiscal_supply = 40
            w_policy_rates = 25
            w_growth = 15
            w_employment = 10
            w_inflation = 10
        elif any(
            k in text_full
            for k in [
                "通膨",
                "cpi",
                "pce",
                "打平率",
                "breakeven",
                "tips",
                "能源",
                "energy",
            ]
        ):
            w_inflation = 45
            w_policy_rates = 20
            w_growth = 15
            w_employment = 10
            w_fiscal_supply = 10
        elif any(
            k in text_full
            for k in [
                "消費",
                "spend",
                "gdp",
                "pmi",
                "衰退",
                "recession",
                "零售",
                "credit card",
                "槓桿貸款",
            ]
        ):
            w_growth = 45
            w_inflation = 20
            w_employment = 15
            w_policy_rates = 10
            w_fiscal_supply = 10
        elif any(
            k in text_full
            for k in [
                "降息",
                "升息",
                "cut",
                "hike",
                "ecb",
                "fed",
                "boj",
                "rbnz",
                "rba",
                "sofr",
                "€str",
                "tonar",
                "ois",
            ]
        ):
            w_policy_rates = 40
            w_employment = 20
            w_fiscal_supply = 15
            w_growth = 15
            w_inflation = 10

        weights = {
            "employment": w_employment,
            "fiscal_supply": w_fiscal_supply,
            "inflation": w_inflation,
            "growth": w_growth,
            "policy_rates": w_policy_rates,
        }

        dominant_dim = max(weights.items(), key=lambda x: x[1])[0]
        dim_labels = {
            "employment": "勞動市場防禦",
            "fiscal_supply": "財政供給溢價",
            "inflation": "通膨黏性定價",
            "growth": "實質成長動能",
            "policy_rates": "政策降息定錨",
        }
        dominant_label = dim_labels.get(dominant_dim, "政策降息定錨")

        if any(k in text_full for k in ["牛陡", "steepener", "5s30s", "2s10s", "陡峭"]):
            stance = "steepener"
            stance_label = "牛市陡峭 (+0.80)"
            stance_score = 0.80
        elif any(
            k in text_full for k in ["降息", "做多 2y", "long 2y", "寬鬆", "dovish"]
        ):
            stance = "dovish"
            stance_label = "鴿派降息 (-0.65)"
            stance_score = -0.65
        elif any(k in text_full for k in ["利差", "spread", "btp", "bonos", "aud/nzd"]):
            stance = "spread"
            stance_label = "跨國利差 (+0.45)"
            stance_score = 0.45
        elif any(
            k in text_full
            for k in ["pay", "支付", "升息", "放空", "short", "防守", "hawkish"]
        ):
            stance = "hawkish"
            stance_label = "鷹派防守 (+0.70)"
            stance_score = 0.70
        elif any(k in text_full for k in ["flattener", "平坦", "倒掛"]):
            stance = "flattener"
            stance_label = "熊平防禦 (-0.30)"
            stance_score = -0.30
        else:
            stance = "neutral"
            stance_label = "中性配置 (0.00)"
            stance_score = 0.0

        if "steepener" in stance or "陡" in text_full:
            turn_label = "牛市陡峭化確立"
        elif "employment" in dominant_dim or "就業" in text_full:
            turn_label = "轉向勞動市場防禦"
        elif "fiscal" in dominant_dim or "赤字" in text_full or "發債" in text_full:
            turn_label = "期限溢價強勢抬頭"
        elif "inflation" in dominant_dim:
            turn_label = "通膨黏性定價重啟"
        elif "dovish" in stance:
            turn_label = "全面進入降息週期"
        elif "spread" in stance:
            turn_label = "跨國政策異步利差"
        else:
            turn_label = "政策路徑校正"

        trigger_reason = (
            t.get("risk_catalyst")
            or t.get("driver_zh")
            or t.get("driver")
            or t.get("title")
            or "全球央行高頻經濟數據與利率決策會議開跑"
        ).strip()

        macro_context = []
        rep_id = t.get("report_id")
        matched_rep = next(
            (r for r in reports if str(r.get("id")) == str(rep_id)), None
        )
        if matched_rep:
            z_inf = extract_report_zero_inference(
                matched_rep, identify_broker(matched_rep.get("source_name", ""))
            )
            if z_inf and z_inf.get("key_arguments_and_data"):
                for arg in z_inf["key_arguments_and_data"][:3]:
                    macro_context.append(
                        {
                            "label": "研報量化論據",
                            "value": arg,
                            "period": dt,
                        }
                    )

        if not macro_context:
            macro_context = [
                {
                    "label": "交易天期/品種",
                    "value": t.get("horizon", "核心配置"),
                    "period": dt,
                },
                {"label": "政策主題維度", "value": dominant_label, "period": dt},
                {"label": "涵蓋市場代碼", "value": country, "period": dt},
            ]

        return {
            "reaction_weights": weights,
            "dominant_dimension": dominant_dim,
            "dominant_label": dominant_label,
            "stance": stance,
            "stance_label": stance_label,
            "stance_score": stance_score,
            "turn_label": turn_label,
            "trigger_reason": trigger_reason,
            "macro_context": macro_context,
        }

    def compute_group_reaction_summary(items: list) -> dict:
        if not items:
            default_w = {
                "employment": 20,
                "fiscal_supply": 20,
                "inflation": 20,
                "growth": 20,
                "policy_rates": 20,
            }
            return {
                "reaction_weights": default_w,
                "dominant_dimension": "policy_rates",
                "dominant_label": "政策降息定錨",
            }
        sum_w = {
            "employment": 0,
            "fiscal_supply": 0,
            "inflation": 0,
            "growth": 0,
            "policy_rates": 0,
        }
        for item in items:
            iw = item.get("reaction_weights", {})
            for k in sum_w:
                sum_w[k] += iw.get(k, 20)
        n = len(items)
        avg_w = {k: int(round(v / n)) for k, v in sum_w.items()}
        diff = 100 - sum(avg_w.values())
        if diff != 0:
            max_k = max(avg_w.items(), key=lambda x: x[1])[0]
            avg_w[max_k] += diff
        dominant_dim = max(avg_w.items(), key=lambda x: x[1])[0]
        dim_labels = {
            "employment": "勞動市場防禦",
            "fiscal_supply": "財政供給溢價",
            "inflation": "通膨黏性定價",
            "growth": "實質成長動能",
            "policy_rates": "政策降息定錨",
        }
        return {
            "reaction_weights": avg_w,
            "dominant_dimension": dominant_dim,
            "dominant_label": dim_labels.get(dominant_dim, "政策降息定錨"),
        }

    daily_groups_map = {}
    weekly_groups_map = {}
    monthly_groups_map = {}

    for t in all_themes_db:
        dt = (
            t.get("published_date") or t.get("report_date") or t.get("created_at") or ""
        )[:10]
        if not dt:
            dt = "2026-08-28"
        d_obj = datetime.strptime(dt, "%Y-%m-%d")
        week_num = d_obj.isocalendar()[1]
        week_id = f"{d_obj.year}-W{week_num:02d}"
        month_id = dt[:7]
        is_pw = dt >= start_date_str

        if dt < "2026-08-16":
            phase_id = "tightening_lag"
        elif dt <= "2026-08-31":
            phase_id = "growth_scare"
        else:
            phase_id = "bull_steepening"

        b_key = get_theme_broker(t)
        b_prof = KNOWN_BROKER_PROFILES.get(b_key, {})
        b_name = b_prof.get("name_zh") or t.get("source") or b_key.upper()
        b_badge = b_prof.get("badge_class") or "bg-slate-100 text-slate-700"

        weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
        date_label = f"{dt} ({weekday_names[d_obj.weekday()]})"
        w_meta = weekly_meta.get(week_id, {})
        w_label = w_meta.get("week_label") or f"{d_obj.year} 第{week_num}週"
        m_label = f"{d_obj.year}年{d_obj.month}月"

        rx_data = compute_theme_reaction_function(t, b_key, dt, phase_id)

        item_obj = {
            "id": t.get("id"),
            "date": dt,
            "date_label": date_label,
            "week_id": week_id,
            "week_label": w_label,
            "month_id": month_id,
            "month_label": m_label,
            "is_past_week": is_pw,
            "phase_id": phase_id,
            "broker_id": b_key,
            "broker_name": b_name,
            "broker_badge_class": b_badge,
            "country": t.get("country", "US"),
            "title": t.get("title", ""),
            "driver": t.get("driver", ""),
            "driver_zh": t.get("driver_zh", ""),
            "research_recommendation": t.get("research_recommendation", ""),
            "recommended_expression": t.get("recommended_expression", ""),
            "original_section": t.get("original_section", ""),
            "original_page": t.get("original_page", ""),
            "original_paragraph": t.get("original_paragraph", ""),
            "horizon": t.get("horizon", "核心配置"),
            "risk_catalyst": t.get("risk_catalyst", ""),
            "report_id": t.get("report_id", ""),
            "report_title": t.get("report_title", ""),
            "source_url": t.get("report_source_url") or t.get("source_url") or "",
            "pdf_filename": t.get("pdf_filename") or "",
            "pdf_size": t.get("pdf_size") or 0,
            # 券商反應函數專屬欄位
            "reaction_weights": rx_data["reaction_weights"],
            "dominant_dimension": rx_data["dominant_dimension"],
            "dominant_label": rx_data["dominant_label"],
            "stance": rx_data["stance"],
            "stance_label": rx_data["stance_label"],
            "stance_score": rx_data["stance_score"],
            "turn_label": rx_data["turn_label"],
            "trigger_reason": rx_data["trigger_reason"],
            "macro_context": rx_data["macro_context"],
        }
        timeline_items.append(item_obj)

        # 1. Daily
        if dt not in daily_groups_map:
            daily_groups_map[dt] = {
                "date": dt,
                "label": date_label,
                "date_label": date_label,
                "is_past_week": is_pw,
                "macro_summary": daily_meta.get(
                    dt, "當日利率市場核心研報與交易台策略定調"
                ),
                "theme_count": 0,
                "items": [],
            }
        daily_groups_map[dt]["items"].append(item_obj)
        daily_groups_map[dt]["theme_count"] += 1

        # 2. Weekly
        if week_id not in weekly_groups_map:
            w_start = d_obj - timedelta(days=d_obj.weekday())
            w_end = w_start + timedelta(days=6)
            weekly_groups_map[week_id] = {
                "week_id": week_id,
                "week_label": w_label,
                "date_range": f"{w_start.strftime('%m/%d')} ~ {w_end.strftime('%m/%d')}",
                "full_date_range": f"{w_start.strftime('%Y-%m-%d')} ~ {w_end.strftime('%Y-%m-%d')}",
                "regime_label": w_meta.get("regime_label", "週度焦點"),
                "curve_state": w_meta.get("curve_state", "曲線動態觀察"),
                "macro_narrative": w_meta.get(
                    "macro_narrative", "整週投行宏觀研報定調與主流策略表達式"
                ),
                "trader_stance": w_meta.get("trader_stance", "波段配置與利差對沖"),
                "is_past_week": is_pw,
                "is_current_week": week_id == "2026-W35",
                "theme_count": 0,
                "items": [],
            }
        weekly_groups_map[week_id]["items"].append(item_obj)
        weekly_groups_map[week_id]["theme_count"] += 1

        # 3. Monthly
        if month_id not in monthly_groups_map:
            monthly_groups_map[month_id] = {
                "month_id": month_id,
                "month_label": f"{d_obj.year}年{d_obj.month}月 ({d_obj.strftime('%B %Y')})",
                "regime_label": (
                    "寬鬆週期確立與期限溢價重定價"
                    if month_id == "2026-08"
                    else "緊縮防禦"
                ),
                "curve_state": (
                    "由深度倒掛邁向結構牛陡"
                    if month_id == "2026-08"
                    else "曲線深度倒掛"
                ),
                "macro_narrative": (
                    "全月宏觀範式由月初「實質利率定錨與降息幅度校正」，經月中「就業放緩與服務通膨分歧」，全面演化至月末「主要央行連續寬鬆確立、發債供給推升長端期限溢價與南歐主權利差走強」。"
                    if month_id == "2026-08"
                    else "美歐央行強調 Higher for Longer，長端受制於高利率壓制。"
                ),
                "trader_stance": (
                    "由單純防禦性現金配置，轉向積極布局曲線形態交易 (Steepeners)、主權利差壓縮 (Bonos/BTP vs OAT) 與跨市場政策分歧套利"
                    if month_id == "2026-08"
                    else "短天期現金防禦與按兵不動"
                ),
                "paradigm_summary": (
                    "全月研報共識確立全球主要央行進入降息週期，短端定錨下行，長端受制於財政發債排擠效應。"
                    if month_id == "2026-08"
                    else "緊縮政策滯後衝擊。"
                ),
                "theme_count": 0,
                "items": [],
            }
        monthly_groups_map[month_id]["items"].append(item_obj)
        monthly_groups_map[month_id]["theme_count"] += 1

    daily_groups = sorted(
        list(daily_groups_map.values()), key=lambda x: x["date"], reverse=False
    )
    weekly_groups = sorted(
        list(weekly_groups_map.values()), key=lambda x: x["week_id"], reverse=False
    )
    monthly_groups = sorted(
        list(monthly_groups_map.values()), key=lambda x: x["month_id"], reverse=False
    )
    timeline_items.sort(key=lambda x: (x.get("date", ""), x.get("id", "")))

    # 聚合各群組之反應函數統計
    for g in daily_groups:
        s = compute_group_reaction_summary(g["items"])
        g["reaction_weights"] = s["reaction_weights"]
        g["dominant_dimension"] = s["dominant_dimension"]
        g["dominant_label"] = s["dominant_label"]

    for g in weekly_groups:
        s = compute_group_reaction_summary(g["items"])
        g["reaction_weights"] = s["reaction_weights"]
        g["dominant_dimension"] = s["dominant_dimension"]
        g["dominant_label"] = s["dominant_label"]

    for g in monthly_groups:
        s = compute_group_reaction_summary(g["items"])
        g["reaction_weights"] = s["reaction_weights"]
        g["dominant_dimension"] = s["dominant_dimension"]
        g["dominant_label"] = s["dominant_label"]

    # 計算各階段主題數量
    phase_counts = {}
    for item in timeline_items:
        pid = item["phase_id"]
        phase_counts[pid] = phase_counts.get(pid, 0) + 1

    thematic_timeline = {
        "periods": [],
        "paradigm_shifts": [],
        "reaction_dimensions": [
            {
                "key": "employment",
                "label": "勞動市場防禦",
                "en": "Labor & Employment Defense",
                "color": "#3B82F6",
                "badge": "bg-blue-50 text-blue-700 border-blue-200",
                "description": "非農就業放緩、失業率觸發衰退規則、Fed 防禦性降息驅動",
            },
            {
                "key": "fiscal_supply",
                "label": "財政供給溢價",
                "en": "Fiscal Deficit & Term Premium",
                "color": "#F59E0B",
                "badge": "bg-amber-50 text-amber-800 border-amber-200",
                "description": "長端發債爆量、拍賣折價、期限溢價抬頭、曲線陡峭化配置",
            },
            {
                "key": "inflation",
                "label": "通膨黏性定價",
                "en": "Inflation & Breakeven",
                "color": "#EF4444",
                "badge": "bg-red-50 text-red-700 border-red-200",
                "description": "核心服務通膨黏性、能源上限上調、TIPS 通膨打平率走闊",
            },
            {
                "key": "growth",
                "label": "實質成長動能",
                "en": "Real Growth & Growth Scare",
                "color": "#10B981",
                "badge": "bg-emerald-50 text-emerald-800 border-emerald-200",
                "description": "實質 GDP 表現、PMI 分歧、信用卡高頻消費收縮、衰退避險",
            },
            {
                "key": "policy_rates",
                "label": "政策降息定錨",
                "en": "Policy Rates & Neutral Rate",
                "color": "#6366F1",
                "badge": "bg-indigo-50 text-indigo-700 border-indigo-200",
                "description": "終點利率定錨、中性利率重估、日銀升息、全球央行政策大分歧",
            },
        ],
        "daily_groups": daily_groups,
        "weekly_groups": weekly_groups,
        "monthly_groups": monthly_groups,
        "timeline_items": timeline_items,
        "summary": {
            "total_items": len(timeline_items),
            "daily_count": len(daily_groups),
            "weekly_count": len(weekly_groups),
            "monthly_count": len(monthly_groups),
            "phase_counts": phase_counts,
            "as_of": utc_now(),
        },
    }

    return {
        "reports": reports[:30],
        "trading_themes_summary": themes_summary,
        "macro_themes": macro_results,
        "strategy_themes": strategy_results,
        "broker_views": broker_views,
        "cross_broker_comparison": cross_broker_comparison,
        "country_focus_matrix": country_matrix,
        "market_takeaways": market_takeaways,
        "thematic_timeline": thematic_timeline,
        "summary": {
            "timeframe": timeframe,
            "timeframe_label": summary_label,
            "window_start": start_date_str,
            "window_end": max_date_str,
            "total_reports": len(reports),
            "total_themes": len(themes),
            "all_reports_cnt": all_reports_cnt,
            "all_themes_cnt": all_themes_cnt,
            "as_of": utc_now(),
        },
    }


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "RatesDesk/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[rates-api] {self.address_string()} {fmt % args}")

    def _origin(self) -> str:
        from backend.crawlers.edge_cookies import bridge_config

        if (
            bridge := bridge_config(
                urlparse(getattr(self, "path", "")).path.rstrip("/")
            )
        ) and self.headers.get("Origin") == bridge["origin"]:
            return bridge["origin"]
        return cors_origin(self.headers.get("Origin", ""))

    def _headers(
        self, status: int, content_type: str = "application/json; charset=utf-8"
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", self._origin())
        self.send_header(
            "Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS"
        )
        req_headers = self.headers.get("Access-Control-Request-Headers")
        if req_headers:
            self.send_header("Access-Control-Allow-Headers", req_headers)
        else:
            self.send_header(
                "Access-Control-Allow-Headers", "Content-Type,X-Idempotency-Key"
            )
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Vary", "Origin")
        self.end_headers()

    def _send(self, payload: Any, status: int = 200, *, persist: bool = True) -> None:
        if (
            persist
            and status < 400
            and getattr(self, "command", "GET") in {"POST", "PATCH", "DELETE"}
        ):
            try:
                persist_runtime_documents()
            except Exception as exc:
                # The SQLite action may already have committed. A same-key retry
                # replays that action's result and retries document durability.
                payload = {
                    "error": f"文件儲存失敗：{exc}；操作可能已保存，請以原操作重試以確認結果。",
                    "code": "storage_failed",
                    "retryable": True,
                }
                status = 500
        body = _json(payload).encode("utf-8")
        self._headers(status)
        self.wfile.write(body)

    def _send_text(self, text: str, content_type: str, filename: str) -> None:
        body = text.encode("utf-8-sig" if "csv" in content_type else "utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Access-Control-Allow-Origin", self._origin())
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self, body: bytes, content_type: str, filename: str, as_attachment: bool = False
    ) -> None:
        safe_name = (
            Path(filename).name.replace('"', "").replace("\n", "").replace("\r", "")
        )
        disposition = "attachment" if as_attachment else "inline"
        quoted_name = quote(safe_name)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Content-Disposition",
            f"{disposition}; filename=\"{safe_name}\"; filename*=UTF-8''{quoted_name}",
        )
        self.send_header("Access-Control-Allow-Origin", self._origin())
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def _idempotent(self, action, after_commit=None) -> None:
        key = self.headers.get("X-Idempotency-Key")
        if not key:
            response, status = action()
            if status < 400 and after_commit:
                after_commit(response)
            self._send(response, status)
            return
        fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "path": self.path,
                    "method": self.command,
                    "payload": getattr(self, "_request_payload", {}),
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        # The mutation and replay record commit together, including nested helpers.
        fresh = False
        with atomic_connection(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT response_json,request_hash FROM idempotency_keys WHERE key=?",
                (key,),
            ).fetchone()
            if row:
                if row["request_hash"] and row["request_hash"] != fingerprint:
                    response, status = {
                        "error": "此操作識別碼已用於不同內容，請建立新操作。"
                    }, 409
                else:
                    response, status = json.loads(row["response_json"]), 200
            else:
                response, status = action()
                fresh = status < 400
                if status < 400:
                    conn.execute(
                        "INSERT INTO idempotency_keys(key,response_json,created_at,request_hash) VALUES(?,?,?,?)",
                        (key, _json(response), utc_now(), fingerprint),
                    )
        if fresh and after_commit:
            after_commit(response)
        self._send(response, status)

    def _serve_static(self, rel_path: str) -> bool:
        if not rel_path or rel_path == "/":
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        try:
            target = (WEB_DIR / rel_path).resolve()
            if not target.is_relative_to(WEB_DIR.resolve()) or not target.is_file():
                return False
            content_type, _ = mimetypes.guess_type(str(target))
            if not content_type:
                content_type = "application/octet-stream"
            if target.suffix == ".css":
                content_type = "text/css; charset=utf-8"
            elif target.suffix == ".js":
                content_type = "application/javascript; charset=utf-8"
            elif target.suffix == ".html":
                content_type = "text/html; charset=utf-8"
            elif target.suffix == ".svg":
                content_type = "image/svg+xml"
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)
            return True
        except Exception:
            return False

    def do_OPTIONS(self) -> None:
        self._headers(HTTPStatus.NO_CONTENT)

    def _desk_indicator(self, path: str, payload=None) -> None:
        from backend.market.desk_indicators import SOURCES, snapshot

        source = path.removeprefix("/api/desk/indicators/")
        if source not in SOURCES:
            self._send({"error": "查無此資料來源"}, 404, persist=False)
        elif payload:
            self._send({"error": "僅可更新官方資料"}, 422, persist=False)
        else:
            result = snapshot(source, force=payload is not None)
            self._send(result, 202 if result["refreshing"] else 200, persist=False)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        try:
            if not path.startswith("/api"):
                if self._serve_static(parsed.path):
                    return
            if path == "/api/ready":
                self._send({"status": "ok", "service": "rates-desk"})
            elif path == "/api/health":
                self._send(
                    {
                        "status": "ok",
                        "service": "rates-desk",
                        "connection": connection_status(),
                        "time": utc_now(),
                    }
                )
            elif path == "/api/overview":
                self._send(build_overview())
            elif path == "/api/backtests/instruments":
                from backend.market.backtesting import catalog

                self._send({"items": catalog()})
            elif path == "/api/products":
                from backend.market.product_reactions import product_reactions

                self._send(product_reactions())
            elif path.startswith("/api/desk/indicators/"):
                self._desk_indicator(path)
            elif path == "/api/desk/curves":
                from backend.market.desk_curves import curve_nodes

                self._send(curve_nodes())
            elif path == "/api/desk/pricing":
                from backend.market.desk_inputs import records

                self._send(records("pricing"))
            elif path == "/api/desk/surprise":
                from backend.market.economic_surprise import snapshot

                self._send(snapshot())
            elif path.startswith("/api/market-brief/summaries/"):
                from backend.market.market_brief_digest import digest_status

                try:
                    result = digest_status(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    self._send({"error": str(exc)}, 404, persist=False)
                else:
                    self._send(result, persist=False)
            elif path == "/api/market-brief":
                from backend.market.market_brief import snapshot

                try:
                    result = snapshot(
                        query.get("as_of", [None])[0], query.get("days", ["7"])[0]
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422, persist=False)
                else:
                    self._send(result, persist=False)
            elif path == "/api/funding-dashboard":
                from backend.market.funding_dashboard import snapshot

                self._send(snapshot(), persist=False)
            elif path == "/api/fx-liquidity/monitor":
                from backend.market.fx_liquidity_monitor import snapshot

                self._send(snapshot())
            elif path == "/api/fx-liquidity/strategy-backtests":
                from backend.market.fx_swap_dashboard import snapshot

                try:
                    filters = parse_qs(parsed.query, keep_blank_values=True)
                    if any(len(values) != 1 for values in filters.values()):
                        raise ValueError("回測篩選欄位不得重複。")
                    self._send(
                        snapshot({key: values[0] for key, values in filters.items()})
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/fx-liquidity/aud-issuance-flow":
                from backend.market.aud_issuance_flow import snapshot

                try:
                    self._send(
                        snapshot({key: values[0] for key, values in query.items()})
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/fx-liquidity/aud-kangaroo-calendar":
                from backend.market.aud_kangaroo_calendar import snapshot

                try:
                    self._send(
                        snapshot({key: values[0] for key, values in query.items()})
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/data-quality/original-lineage":
                archive = ROOT / "data/audits/original_894_lineage_20260927.json"
                self._send(
                    (
                        json.loads(archive.read_text())
                        if archive.exists()
                        else {"error": "原始觀測修正對照尚未產生"}
                    ),
                    200 if archive.exists() else 404,
                )
            elif path == "/api/data-quality":
                self._send(build_data_quality_report())
            elif path == "/api/trader-workspace":
                from backend.workspace.workspace_projection import trader_workspace

                self._send(trader_workspace())
            elif path == "/api/position-groups":
                from backend.workspace.position_groups import overview

                try:
                    self._send(
                        overview(
                            query.get("as_of", [None])[0],
                            query.get("source", ["bloomberg"])[0],
                            query.get("trade_sheet_id", [None])[0],
                        )
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path.startswith("/api/positions/") and path.endswith("/explanation"):
                from backend.workspace.position_explanations import explain

                try:
                    self._send(
                        explain(
                            path.removeprefix("/api/positions/").removesuffix(
                                "/explanation"
                            ),
                            query.get("as_of", [None])[0],
                            query.get("period", ["week"])[0],
                            query.get("source", ["bloomberg"])[0],
                            query.get("currency", [None])[0],
                        )
                    )
                except LookupError as exc:
                    self._send({"error": str(exc)}, 404)
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/position-executions":
                from backend.workspace.position_executions import records

                position_id = query.get("position_id", [""])[0]
                if not get_position(position_id):
                    self._send({"error": "找不到部位或已刪除，請先復原"}, 404)
                    return
                with connect(SHARED_DB) as conn:
                    self._send(
                        {
                            "items": records(
                                conn,
                                query.get("position_id", [""])[0],
                                include_void=True,
                            )
                        }
                    )
            elif path == "/api/positions/pnl/bloomberg":
                from backend.workspace.position_bbg import summary
                from backend.workspace.position_pnl import CurrencyUnavailable

                try:
                    self._send(
                        summary(
                            query.get("as_of", [None])[0],
                            query.get("currency", [None])[0],
                            query.get("trade_sheet_id", [None])[0],
                        )
                    )
                except CurrencyUnavailable as exc:
                    self._send(
                        {"error": str(exc), "code": "pnl_currency_unavailable"}, 422
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/positions/pnl/folder":
                from backend.workspace.folder_pnl import summary as folder_pnl_summary

                try:
                    self._send(folder_pnl_summary(query.get("as_of", [None])[0]))
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/positions/pnl":
                from backend.workspace.position_pnl import (
                    CurrencyUnavailable,
                    pnl_summary,
                )

                try:
                    self._send(
                        pnl_summary(
                            query.get("as_of", [None])[0],
                            query.get("currency", [None])[0],
                            query.get("trade_sheet_id", [None])[0],
                        )
                    )
                except CurrencyUnavailable as exc:
                    self._send(
                        {"error": str(exc), "code": "pnl_currency_unavailable"}, 422
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
            elif path == "/api/positions":
                from backend.workspace.workspace_projection import manual_record

                status = query.get("status", ["active"])[0]
                self._send(
                    {
                        "items": [
                            manual_record("positions", r)
                            for r in list_positions(None if status == "all" else status)
                        ]
                    }
                )
            elif path == "/api/trade-sheets":
                from backend.workspace.workspace_projection import manual_record

                self._send(
                    {
                        "items": [
                            manual_record("trades", r)
                            for r in list_table("trade_sheets", "")
                        ]
                    }
                )
            elif path.startswith("/api/trade-sheets/"):
                trade_id = path.rsplit("/", 1)[-1]
                with connect(SHARED_DB) as conn:
                    row = conn.execute(
                        "SELECT * FROM trade_sheets WHERE id=?", (trade_id,)
                    ).fetchone()
                from backend.workspace.workspace_projection import manual_record

                self._send(
                    (
                        manual_record("trades", decode_row(dict(row)))
                        if row
                        else {"error": "trade not found"}
                    ),
                    200 if row else 404,
                )
            elif path == "/api/reports":
                tier = query.get("tier", [None])[0]
                asset_class = query.get("asset_class", [None])[0]
                parent_id = query.get("parent_id", [None])[0]
                with connect(SHARED_DB) as conn:
                    clauses = []
                    params = []
                    if tier and tier.lower() != "all":
                        clauses.append("LOWER(report_tier)=?")
                        params.append(tier.lower())
                    if asset_class and asset_class.lower() != "all":
                        clauses.append("LOWER(asset_class)=?")
                        params.append(asset_class.lower())
                    if parent_id:
                        clauses.append("parent_report_id=?")
                        params.append(parent_id)
                    where_str = f" WHERE {' AND '.join(clauses)}" if clauses else ""
                    rows = conn.execute(
                        f"SELECT * FROM reports{where_str} ORDER BY published_date DESC, report_date DESC",
                        params,
                    ).fetchall()
                    items = [{**dict(row), **decode_row(dict(row))} for row in rows]
                    for item in items:
                        filename = item.get("pdf_filename")
                        item["pdf_available"] = bool(
                            filename
                            and report_pdf_available(
                                REPORT_UPLOAD_DIR / Path(str(filename)).name,
                                str(filename),
                            )
                        )
                    safe_fields = (
                        "id",
                        "title",
                        "source_name",
                        "source_url",
                        "report_date",
                        "published_date",
                        "report_type",
                        "pdf_filename",
                        "pdf_available",
                        "original_format",
                        "source_asset_classes",
                        "source_publication_types",
                    )
                    library = query.get("mode", [""])[0] == "library"
                    self._send(
                        {
                            "items": (
                                items
                                if library
                                else [
                                    {key: item.get(key) for key in safe_fields}
                                    for item in items
                                ]
                            ),
                            "source_verified": False,
                        }
                    )
            elif path == "/api/reports/heatmap":
                timeframe = query.get("timeframe", ["1w"])[0]
                if timeframe not in ("1w", "all"):
                    self._send({"error": "timeframe must be 1w or all"}, 400)
                else:
                    payload = build_report_themes_heatmap(timeframe)
                    payload["source_verified"] = False
                    payload["verification_scope"] = (
                        "券商研報觀點整理；不視為官方數值或系統自行預測"
                    )
                    self._send(payload)
            elif path == "/api/reports/consensus":
                window = query.get("window", ["7"])[0]
                if window not in ("7", "30", "all"):
                    self._send({"error": "window must be 7, 30 or all"}, 400)
                else:
                    from backend.research.consensus_analysis import load_consensus

                    self._send(
                        load_consensus(
                            SHARED_DB,
                            REPORT_UPLOAD_DIR,
                            0 if window == "all" else int(window),
                        )
                    )
            elif path.startswith("/api/crawler/jobs/"):
                job = get_crawler_job(path.rsplit("/", 1)[-1])
                self._send(job or {"error": "Job not found"}, 200 if job else 404)
            elif path == "/api/crawler/status":
                self._send(get_crawler_status())
            elif path == "/api/trading-themes":
                country = query.get("country", [None])[0]
                asset_class = query.get("asset_class", [None])[0]
                self._send(
                    {
                        "items": list_trading_themes(country, asset_class),
                        "source_verified": False,
                        "verification_scope": "券商研報提煉內容；不視為官方數值或系統自行預測",
                    }
                )
            elif path.startswith("/api/reports/") and path.endswith("/summary"):
                from backend.research.pdf_summary import extractive_report_preview

                report_id = path.split("/")[-2]
                with connect(SHARED_DB) as conn:
                    row = conn.execute(
                        "SELECT id,source_url,pdf_filename FROM reports WHERE id=?",
                        (report_id,),
                    ).fetchone()
                if not row:
                    self._send({"error": "Report not found"}, 404)
                else:
                    filename = str(row["pdf_filename"] or "")
                    summary = (
                        extractive_report_preview(
                            REPORT_UPLOAD_DIR / Path(filename).name, filename
                        )
                        if filename
                        else {
                            "status": "unavailable",
                            "reason": "缺少原版 PDF",
                            "excerpts": [],
                        }
                    )
                    self._send(
                        {
                            "report_id": report_id,
                            "source_url": row["source_url"],
                            **summary,
                        }
                    )
            elif path.startswith("/api/reports/") and path.endswith("/pdf"):
                report_id = path.split("/")[-2]
                as_attachment = query.get("download", ["0"])[0] in ("1", "true", "yes")
                with connect(SHARED_DB) as conn:
                    row = conn.execute(
                        "SELECT * FROM reports WHERE id=?", (report_id,)
                    ).fetchone()
                if not row:
                    self._send({"error": "Report not found"}, 404)
                else:
                    rep_dict = dict(row)
                    if rep_dict.get("original_format") == "html":
                        self._send(
                            {"error": "此篇為已保存的網頁原文，沒有 PDF 附件。"}, 404
                        )
                        return
                    pdf_filename = Path(
                        rep_dict.get("pdf_filename") or f"{report_id}.pdf"
                    ).name
                    pdf_path = REPORT_UPLOAD_DIR / pdf_filename
                    if not pdf_path.exists():
                        legacy_path = REPORT_UPLOAD_DIR / f"{report_id}.pdf"
                        if legacy_path.exists():
                            pdf_path = legacy_path
                    is_barclays = (
                        "barclays"
                        in (
                            rep_dict.get("source_name", "") + rep_dict.get("id", "")
                        ).lower()
                    )
                    if not pdf_path.exists() or (
                        is_barclays and pdf_path.stat().st_size < 50000
                    ):
                        # Try syncing from Downloads
                        sync_single_barclays_pdf(report_id)
                        persist_runtime_documents()
                        if (REPORT_UPLOAD_DIR / pdf_filename).exists():
                            pdf_path = REPORT_UPLOAD_DIR / pdf_filename

                    valid_pdf = report_pdf_matches(pdf_path, pdf_filename)
                    if valid_pdf:
                        try:
                            from pypdf import PdfReader

                            valid_pdf = (
                                len(PdfReader(str(pdf_path), strict=False).pages) > 0
                            )
                        except Exception:
                            valid_pdf = False
                    if valid_pdf:
                        self._send_bytes(
                            pdf_path.read_bytes(),
                            "application/pdf",
                            pdf_filename,
                            as_attachment=as_attachment,
                        )
                    else:
                        self._send(
                            {
                                "error": "該篇原版 PDF 尚未取得，或本地檔案與報告不符。請使用線上報告連結查看來源。",
                                "source_url": rep_dict.get("source_url"),
                            },
                            404,
                        )

            elif path == "/api/daily-reviews":
                from backend.workspace.workspace_projection import manual_record

                self._send(
                    {
                        "items": [
                            manual_record("reviews", r)
                            for r in list_table("daily_reviews", "")
                        ]
                    }
                )
            elif path == "/api/refresh-jobs":
                self._send({"items": list_table("refresh_jobs", "", 30)})
            elif path.startswith("/api/refresh/"):
                job_id = path.rsplit("/", 1)[-1]
                with connect(SHARED_DB) as conn:
                    row = conn.execute(
                        "SELECT * FROM refresh_jobs WHERE id=?", (job_id,)
                    ).fetchone()
                job = decode_row(dict(row)) if row else {"error": "job not found"}
                from backend.market.daily_refresh import ensure_schema

                ensure_schema()
                with connect(SHARED_DB) as conn:
                    receipt = conn.execute(
                        "SELECT state,message FROM daily_refresh_runs WHERE job_id=?",
                        (job_id,),
                    ).fetchone()
                if receipt and receipt["state"] == "running":
                    stage = receipt["message"] or "正在刷新資料與建立更新紀錄"
                    if (
                        stage == "正在更新 Bloomberg 市場資料"
                        and job.get("status") == "running"
                        and job.get("message")
                    ):
                        stage += " · " + job["message"]
                    job.update(
                        status="running",
                        message=stage,
                    )
                self._send(job, 200 if row else 404)
            elif path == "/api/reports/export":
                output_format = query.get("format", ["markdown"])[0]
                with connect(SHARED_DB) as conn:
                    reports = [
                        dict(row)
                        for row in conn.execute(
                            "SELECT * FROM reports ORDER BY published_date DESC,report_date DESC"
                        )
                    ]
                if output_format == "csv":
                    buffer = io.StringIO()
                    writer = csv.writer(buffer)
                    fields = (
                        "id",
                        "title",
                        "source_name",
                        "source_url",
                        "published_date",
                        "report_cadence",
                        "source_asset_classes_json",
                        "source_publication_types_json",
                        "body",
                        "key_points",
                        "inference",
                        "outcome",
                    )
                    writer.writerow(fields)
                    for report in reports:
                        values = [str(report.get(field) or "") for field in fields]
                        writer.writerow(
                            [
                                (
                                    "'" + value
                                    if value.lstrip().startswith(("=", "+", "-", "@"))
                                    else value
                                )
                                for value in values
                            ]
                        )
                    self._send_text(
                        buffer.getvalue(),
                        "text/csv; charset=utf-8",
                        "rates-reports.csv",
                    )
                elif output_format == "markdown":
                    sections = [
                        "# 研報與 Commentary\n\n來源：已保存的券商原文及人工筆記；未逐條核對的主張不代表官方核實數值。"
                    ]
                    for report in reports:
                        sections.append(
                            f"## {report['title']}\n\n{report.get('source_name', '')} · {report.get('published_date', '')}\n\n來源：{report.get('source_url', '')}\n\n{report.get('body', '')}"
                        )
                        for field, label in (
                            ("key_points", "保存的重點"),
                            ("inference", "人工／歷史推論筆記"),
                            ("outcome", "驗證筆記"),
                        ):
                            if report.get(field):
                                sections.append(f"### {label}\n\n{report[field]}")
                    self._send_text(
                        "\n\n".join(sections),
                        "text/markdown; charset=utf-8",
                        "rates-reports.md",
                    )
                else:
                    self._send(
                        {"error": "此匯出格式尚未開放，請使用 Markdown 或 CSV"}, 400
                    )
            else:
                self._send({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            try:
                self._send({"error": str(exc)}, 500)
            except Exception:
                pass

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        try:
            from backend.crawlers.edge_cookies import bridge_config

            if bridge := bridge_config(path):
                # Keep authentication data out of idempotency/document payloads.
                import ipaddress

                if (
                    self.headers.get("Origin") != bridge["origin"]
                    or not ipaddress.ip_address(self.client_address[0]).is_loopback
                ):
                    self._send(
                        {"error": f"只接受本機 {bridge['label']} Edge 橋接擴充功能"},
                        403,
                        persist=False,
                    )
                    return
                if not 0 < int(self.headers.get("Content-Length", "0")) <= 512 * 1024:
                    self._send({"error": "Cookie 資料大小不正確"}, 413, persist=False)
                    return
                from backend.crawlers.crawler_jobs import (
                    receive_bnp_edge_session,
                    receive_bofa_edge_session,
                    receive_citi_edge_session,
                    receive_sc_edge_session,
                )

                try:
                    receive = {
                        "bofa": receive_bofa_edge_session,
                        "citi": receive_citi_edge_session,
                        "bnp": receive_bnp_edge_session,
                        "sc": receive_sc_edge_session,
                    }[bridge["broker"]]
                    result = receive(self._body())
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422, persist=False)
                    return
                except RuntimeError as exc:
                    self._send({"error": str(exc)}, 409, persist=False)
                    return
                self._send(result, persist=False)
                return
            payload = self._body()
            self._request_payload = json.loads(_json(payload))
            if not isinstance(payload, dict):
                self._send({"error": "JSON 內容必須是物件"}, 400)
                return
            if path in {"/api/trade-sheets", "/api/daily-reviews"}:
                from backend.workspace.workspace_projection import validate_references

                reference_errors = validate_references(payload)
                if reference_errors:
                    self._send({"errors": reference_errors}, 422)
                    return
            if path.startswith("/api/desk/indicators/"):
                self._desk_indicator(path, payload)
            elif path == "/api/desk/pricing":
                from backend.market.desk_inputs import change_records

                result, status = change_records("pricing", payload)
                self._send(result, status, persist=False)
            elif path in {
                "/api/desk/surprise",
                "/api/desk/surprise/refresh",
                "/api/desk/surprise/moves",
            }:
                self._send({"error": "經濟公布與分鐘行情由後台依公布時刻更新"}, 405)
            elif path == "/api/connection/reconnect":
                try:
                    result = request_reconnect(payload.get("source", "auto"))
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422, persist=False)
                else:
                    self._send({"connection": result}, 202, persist=False)
            elif path == "/api/market-brief/summaries":
                from backend.market.market_brief_digest import request_digest

                try:
                    result = request_digest(payload)
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422, persist=False)
                except RuntimeError as exc:
                    self._send({"error": str(exc)}, 409, persist=False)
                else:
                    self._send(
                        result,
                        202 if result["status"] in {"running", "waiting"} else 200,
                        persist=False,
                    )
            elif path == "/api/market-brief/refresh":
                from backend.market.market_brief import request_refresh

                self._send(
                    {"refresh": request_refresh(payload.get("force", False))},
                    202,
                    persist=False,
                )
            elif path == "/api/backtests/run":
                from backend.market.backtesting import run_backtest

                self._send(run_backtest(payload))
            elif path == "/api/market/daily-anomalies":
                from backend.market.daily_anomalies import scan

                self._send(scan(payload), persist=False)
            elif path == "/api/backtests/bp-defaults":
                from backend.market.backtesting import capital_bp_defaults

                self._send(capital_bp_defaults(payload))
            elif re.fullmatch(r"/api/positions/[^/]+/restore", path):
                from backend.workspace.position_deletion import set_deleted

                self._idempotent(lambda: set_deleted(path.split("/")[-2], False))
            elif path == "/api/position-groups":
                from backend.workspace.position_groups import create

                def create_group():
                    with connect(SHARED_DB) as conn:
                        return create(conn, payload), 201

                self._idempotent(create_group)
            elif path == "/api/position-executions":
                from backend.workspace.position_executions import save

                self._idempotent(lambda: (save(payload), 201))
            elif path.startswith("/api/position-executions/") and path.endswith(
                "/void"
            ):
                from backend.workspace.position_executions import void

                self._idempotent(lambda: (void(path.split("/")[-2]), 200))
            elif path == "/api/positions/pnl/bloomberg/refresh":
                from backend.workspace.position_bbg import (
                    run_refresh as run_position_refresh,
                )
                from backend.workspace.position_bbg import (
                    start_refresh,
                )

                def create_position_refresh():
                    return {"job_id": start_refresh(payload)}, 202

                def start_position_refresh(result):
                    threading.Thread(
                        target=run_position_refresh,
                        args=(result["job_id"], dict(payload)),
                        daemon=True,
                    ).start()

                self._idempotent(create_position_refresh, start_position_refresh)
            elif path in {"/api/positions/pnl", "/api/positions/pnl/import"}:
                from backend.workspace.position_pnl import import_pnl, record_pnl

                def pnl_action():
                    result = (
                        import_pnl(payload)
                        if path.endswith("/import")
                        else record_pnl(payload)
                    )
                    return result, (
                        201 if result.get("committed") or "item" in result else 200
                    )

                self._idempotent(pnl_action)
            elif path == "/api/positions":

                def action():
                    from backend.workspace.workspace_projection import manual_record

                    errors = validate_position(payload)
                    if errors:
                        return {"errors": errors}, 422
                    with connect(SHARED_DB) as conn:
                        return (
                            manual_record("positions", insert_position(conn, payload)),
                            201,
                        )

                self._idempotent(action)
            elif path == "/api/positions/import":
                from backend.workspace.workspace_projection import manual_record

                def import_action():
                    preview = parse_positions_csv(payload.get("csv_text", ""))
                    if payload.get("commit") and not preview["errors"]:
                        with connect(SHARED_DB) as conn:
                            preview["items"] = [
                                manual_record(
                                    "positions",
                                    insert_position(conn, row, source="csv"),
                                )
                                for row in preview["valid_rows"]
                            ]
                        preview["committed"] = True
                    else:
                        preview["committed"] = False
                    preview.pop("valid_rows", None)
                    return preview, 201 if preview["committed"] else 200

                self._idempotent(import_action)
            elif re.fullmatch(r"/api/trade-sheets/[^/]+/positions", path):
                from backend.workspace.workspace_projection import manual_record

                trade_id = path.split("/")[-2]
                with connect(SHARED_DB) as conn:
                    # Serialize the existence check and writes across browser tabs.
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT * FROM trade_sheets WHERE id=?", (trade_id,)
                    ).fetchone()
                    if not row:
                        self._send({"error": "trade not found"}, 404)
                        return
                    trade = manual_record("trades", decode_row(dict(row)))
                    legs = trade.get("manual_legs", [])
                    if not legs or len(legs) > 20:
                        self._send({"error": "請先保存1–20腿完整人工參數"}, 422)
                        return
                    executions = payload.get("execution_legs")
                    if (
                        "expected_plan_legs" in payload
                        and payload["expected_plan_legs"] != legs
                    ):
                        self._send(
                            {"error": "交易計畫已變更，請重新載入並核對成交資料"}, 409
                        )
                        return
                    linked = conn.execute(
                        "SELECT details_json,deleted_at FROM positions WHERE linked_trade_sheet_id=?",
                        (trade_id,),
                    ).fetchall()
                    if any(p["deleted_at"] for p in linked):
                        self._send(
                            {
                                "error": "此計畫含已刪除部位，請至績效表現的『已刪除』復原後更正；新交易請建立新計畫"
                            },
                            409,
                        )
                        return
                    confirmed = any(
                        isinstance(details, dict) and details.get("execution_confirmed")
                        for details in (
                            decode_row(dict(position)).get("details")
                            for position in linked
                        )
                    )
                    if confirmed:
                        self._send(
                            {"error": "此計畫已確認成交，請至績效表現編輯成交資料"}, 409
                        )
                        return
                    if "execution_legs" in payload:
                        if (
                            not isinstance(executions, list)
                            or len(executions) != len(legs)
                            or any(not isinstance(item, dict) for item in executions)
                        ):
                            self._send({"error": "成交資料須逐腿對應原交易計畫"}, 422)
                            return
                        if linked:
                            self._send(
                                {"error": "此計畫已建立部位，請至績效表現編輯成交資料"},
                                409,
                            )
                            return
                    entries = []
                    errors = []
                    for i, leg in enumerate(legs):
                        if not isinstance(leg, dict):
                            errors.append("交易腿必須是物件")
                            continue
                        p = {
                            **leg,
                            "external_position_id": f"trade-{trade_id}-leg-{i+1}",
                            "book": leg.get("book") or "Manual",
                            "tenor_bucket": leg.get("tenor") or trade["tenor"],
                            "linked_trade_sheet_id": trade_id,
                            "combo_leg": str(i + 1),
                            "combo_notes": trade["title"],
                        }
                        if executions is not None:
                            p["details"] = {"execution_confirmed": True}
                            execution = executions[i]
                            for key in (
                                "entry_price",
                                "quantity",
                                "notional",
                                "trade_date",
                                "book",
                            ):
                                # Actual fills are separate inputs; never silently reuse
                                # a planned price or size when an execution omits them.
                                p[key] = execution.get(key)
                            if p["entry_price"] in (None, ""):
                                errors.append(f"第{i+1}腿缺少實際成交價格／利率")
                            try:
                                sizes = [
                                    float(p[key] or 0)
                                    for key in ("quantity", "notional")
                                ]
                                if not all(
                                    math.isfinite(n) and n >= 0 for n in sizes
                                ) or not any(n > 0 for n in sizes):
                                    raise ValueError("invalid size")
                            except (TypeError, ValueError):
                                errors.append(f"第{i+1}腿實際數量／本金須至少一項大於0")
                            try:
                                if (
                                    date.fromisoformat(p["trade_date"]).isoformat()
                                    != p["trade_date"]
                                ):
                                    raise ValueError("invalid date")
                            except (TypeError, ValueError):
                                errors.append(f"第{i+1}腿交易日期須為有效YYYY-MM-DD")
                            p["book"] = str(p["book"] or "").strip()
                            if not p["book"]:
                                errors.append(f"第{i+1}腿缺少交易簿")
                        for k in ("country", "ticker", "asset_class", "entry_price"):
                            if p.get(k) in (None, ""):
                                errors.append(f"第{i+1}腿缺少{k}")
                        if p.get("notional") in (None, "") and p.get("quantity") in (
                            None,
                            "",
                        ):
                            errors.append(f"第{i+1}腿缺少本金或數量")
                        errors.extend(validate_position(p))
                        entries.append(p)
                    if errors:
                        self._send({"errors": errors}, 422)
                        return
                    if len(legs) > 1 and not linked:
                        from backend.workspace.position_groups import create

                        group_id = create(
                            conn,
                            {
                                "name": trade.get("title") or "Curve 組合",
                                "linked_trade_sheet_id": trade_id,
                            },
                        )["id"]
                        for p in entries:
                            p["group_id"] = group_id
                    saved = [
                        manual_record("positions", insert_position(conn, p))
                        for p in entries
                    ]
                self._send({"items": saved}, 201)
            elif path == "/api/trade-sheets":
                from backend.workspace.workspace_projection import manual_record

                if "manual_legs" in payload and (
                    not isinstance(payload["manual_legs"], list)
                    or len(payload["manual_legs"]) > 20
                    or any(not isinstance(r, dict) for r in payload["manual_legs"])
                ):
                    self._send({"error": "交易腿必須是最多20個人工參數物件"}, 422)
                elif payload.get("auto_analysis") or any(
                    payload.get(k) not in (None, "", 0)
                    for k in (
                        "win_rate",
                        "reward_risk_ratio",
                        "carry_bp",
                        "roll_down_bp",
                    )
                ):
                    self._send({"error": "未核實自動分析不能寫入交易紀錄"}, 409)
                else:
                    self._idempotent(
                        lambda: (
                            manual_record(
                                "trades",
                                self._save_trade(
                                    {**payload, "input_mode": "manual_record"}
                                ),
                            ),
                            201,
                        )
                    )
            elif path == "/api/reports/extract":
                _, pdf_bytes = decode_report_pdf(payload)
                self._send(extract_report_text(pdf_bytes))
            elif path == "/api/reports/download-barclays-pdf":
                report_id = payload.get("report_id")
                self._send(sync_single_barclays_pdf(report_id), 200)
            elif path in ("/api/brokers/sync", "/api/crawler/run"):
                broker_id = str(payload.get("broker_id", "all")).lower()
                job = start_crawler_job(
                    broker_id,
                    str(payload.get("mode", "live")),
                    str(payload.get("keyword", "")),
                    str(payload.get("target_date", "")),
                )
                self._send(
                    job,
                    (
                        202
                        if job.get("job_id")
                        else 409 if job.get("status") == "busy" else 400
                    ),
                )
            elif path == "/api/reports/clear":
                report_ids = payload.get("report_ids") or payload.get("ids") or []
                with connect(SHARED_DB) as conn:
                    if report_ids:
                        placeholders = ",".join("?" for _ in report_ids)
                        conn.execute(
                            f"DELETE FROM reports WHERE id IN ({placeholders})",
                            report_ids,
                        )
                        conn.execute(
                            f"DELETE FROM trading_themes WHERE report_id IN ({placeholders})",
                            report_ids,
                        )
                        self._send(
                            {
                                "status": "ok",
                                "cleared": True,
                                "deleted_count": len(report_ids),
                            },
                            200,
                        )
                    else:
                        conn.execute("DELETE FROM reports")
                        conn.execute("DELETE FROM trading_themes")
                        self._send(
                            {"status": "ok", "cleared": True, "deleted_count": "all"},
                            200,
                        )
            elif path == "/api/reports":
                self._idempotent(lambda: (self._save_report(payload), 201))
            elif path == "/api/daily-reviews":
                from backend.workspace.workspace_projection import manual_record

                self._idempotent(
                    lambda: (manual_record("reviews", self._save_review(payload)), 201)
                )
            elif path == "/api/fx-liquidity/aud-kangaroo-calendar/refresh-deals":
                if payload.get("confirm") is not True:
                    self._send(
                        {"error": "confirm=true is required before Bloomberg access"},
                        422,
                    )
                    return
                from backend.market.aud_kangaroo_calendar import start_deal_capture

                self._send({"capture": start_deal_capture()}, 202, persist=False)
            elif path == "/api/fx-liquidity/aud-kangaroo-calendar/deals":
                from backend.market.aud_kangaroo_calendar import import_deals

                text = payload.get("csv")
                if not isinstance(text, str) or not 0 < len(text) <= 2_000_000:
                    self._send({"error": "csv 必須是 2MB 以內的文字"}, 422)
                    return
                try:
                    result = import_deals(
                        text,
                        str(payload.get("filename") or "upload.csv"),
                        replace=payload.get("replace") is True,
                    )
                except ValueError as exc:
                    self._send({"error": str(exc)}, 422)
                    return
                self._send(result, persist=False)
            elif path == "/api/fx-liquidity/monitor/refresh":
                if payload.get("confirm") is not True:
                    self._send(
                        {"error": "confirm=true is required before Bloomberg access"},
                        422,
                    )
                    return
                from backend.market.fx_liquidity_monitor import start_capture

                self._send(
                    {
                        "capture": start_capture(
                            include_bloomberg=payload.get("bloomberg") is not False
                        )
                    },
                    202,
                    persist=False,
                )
            elif path == "/api/fx-liquidity/aud-issuance-flow/refresh":
                if payload.get("confirm") is not True:
                    self._send(
                        {"error": "confirm=true is required before Bloomberg access"},
                        422,
                    )
                    return
                from backend.market.aud_issuance_flow import start_capture

                self._send({"capture": start_capture()}, 202, persist=False)
            elif path == "/api/products/refresh":
                if payload.get("confirm") is not True:
                    self._send(
                        {"error": "confirm=true is required before Bloomberg access"},
                        422,
                    )
                    return
                if payload.get("asset_class") not in (None, "fx_swap"):
                    self._send({"error": "不支援的商品更新分類"}, 422)
                    return

                def start_products(response):
                    threading.Thread(
                        target=run_refresh,
                        args=(
                            response["job_id"],
                            {
                                "dataset": "products",
                                "retry_failed": True,
                                **(
                                    {"asset_class": "fx_swap"}
                                    if payload.get("asset_class") == "fx_swap"
                                    else {}
                                ),
                            },
                        ),
                        daemon=True,
                    ).start()

                self._idempotent(
                    lambda: ({"job_id": create_job("products")}, 202), start_products
                )
            elif path == "/api/refresh":
                if not payload.get("confirm"):
                    self._send(
                        {"error": "confirm=true is required before Bloomberg access"},
                        422,
                    )
                    return
                from backend.market.daily_refresh import (
                    LOCK,
                    begin_run,
                    execute_refresh,
                )

                acquired = False

                def create_refresh():
                    nonlocal acquired
                    if not LOCK.acquire(blocking=False):
                        with connect(SHARED_DB) as conn:
                            active = conn.execute(
                                "SELECT d.job_id,d.message FROM daily_refresh_runs d "
                                "JOIN refresh_jobs j ON j.id=d.job_id "
                                "WHERE d.state='running' ORDER BY d.started_at DESC LIMIT 1"
                            ).fetchone()
                        return {
                            "error": "每日刷新執行中，請等候完成。",
                            "code": "refresh_busy",
                            "job_id": active["job_id"] if active else None,
                            "message": active["message"]
                            if active
                            else "正在啟動刷新工作",
                        }, 409
                    acquired = True
                    job_id = create_job(payload.get("mode", "incremental"))
                    begin_run(job_id)
                    return {"job_id": job_id, "status": "queued"}, 202

                def start_refresh(response):
                    threading.Thread(
                        target=execute_refresh,
                        args=(
                            response["job_id"],
                            payload,
                            run_refresh,
                            build_data_quality_report,
                            lambda: run_daily_crawler_batch(response["job_id"]),
                        ),
                        daemon=True,
                    ).start()

                try:
                    self._idempotent(create_refresh, start_refresh)
                except Exception:
                    if acquired:
                        LOCK.release()
                    raise
            else:
                self._send({"error": "not found"}, 404)
        except json.JSONDecodeError:
            self._send({"error": "invalid JSON"}, 400)
        except ValueError as exc:
            self._send({"error": str(exc)}, 422)
        except Exception as exc:
            self._send({"error": str(exc)}, 500)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        try:
            payload = self._body()
            if path.startswith("/api/positions/"):
                position_id = path.rsplit("/", 1)[-1]
                current = get_position(position_id)
                if not current:
                    self._send({"error": "position not found"}, 404)
                    return
                merged = {
                    **current,
                    **payload,
                    "details": {
                        **(current.get("details") or {}),
                        **(payload.get("details") or {}),
                    },
                }
                errors = validate_position(merged)
                if errors:
                    self._send({"errors": errors}, 422)
                    return
                with connect(SHARED_DB) as conn:
                    from backend.workspace.workspace_projection import manual_record

                    self._send(
                        manual_record(
                            "positions",
                            insert_position(
                                conn, merged, source=current.get("source", "manual")
                            ),
                        )
                    )
            else:
                self._send({"error": "not found"}, 404)
        except ValueError as exc:
            self._send({"error": str(exc)}, 422)
        except Exception as exc:
            self._send({"error": str(exc)}, 500)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        try:
            self._request_payload = self._body()
            if re.fullmatch(r"/api/positions/[^/]+", path):
                from backend.workspace.position_deletion import set_deleted

                self._idempotent(lambda: set_deleted(path.rsplit("/", 1)[-1], True))
            elif path.startswith("/api/reports/"):
                report_id = path.rsplit("/", 1)[-1]
                with connect(SHARED_DB) as conn:
                    conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
                    conn.execute(
                        "DELETE FROM trading_themes WHERE report_id=?", (report_id,)
                    )
                self._send({"deleted": report_id}, 200)
            else:
                self._send({"error": "not found"}, 404)

        except json.JSONDecodeError:
            self._send({"error": "invalid JSON"}, 400)
        except Exception as exc:
            self._send({"error": str(exc)}, 500)

    def _save_trade(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if payload.get("input_mode") == "manual_record":
            existing = {}
            if payload.get("id"):
                with connect(SHARED_DB) as conn:
                    old = conn.execute(
                        "SELECT * FROM trade_sheets WHERE id=?", (payload["id"],)
                    ).fetchone()
                if old:
                    existing = decode_row(dict(old))
            scenarios = {
                **(existing.get("scenarios") or {}),
                "record_source": "user_input",
                "manual_legs": payload.get("manual_legs", []),
                "reference_ids": payload.get("reference_ids", []),
            }
            payload = {
                **existing,
                **payload,
                "scenarios": scenarios,
                "auto_analysis": existing.get("auto_analysis", {}),
            }
        now = utc_now()
        trade_id = payload.get("id") or new_id("trade")
        scenarios = payload.get("scenarios") or {
            "base": payload.get("base_scenario", ""),
            "bull": payload.get("bull_scenario", ""),
            "bear": payload.get("bear_scenario", ""),
        }
        with connect(SHARED_DB) as conn:
            conn.execute(
                """INSERT INTO trade_sheets(id,title,asset_class,country,tenor,status,market_pricing,view_difference,catalyst,rationale,
                   carry_roll_funding,funding_cost,carry_bp,roll_down_bp,auto_analysis_json,
                   scenarios_json,invalidation,max_loss,holding_period,liquidity_exit,linked_position_id,
                   product_group,decision,win_rate,reward_risk_ratio,decision_reason,target_profit,source_theme_id,source_theme_title,
                   source_theme_ids_json,source_theme_titles_json,
                   created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET title=excluded.title,status=excluded.status,asset_class=excluded.asset_class,country=excluded.country,tenor=excluded.tenor,market_pricing=excluded.market_pricing,
                   view_difference=excluded.view_difference,catalyst=excluded.catalyst,rationale=excluded.rationale,
                   carry_roll_funding=excluded.carry_roll_funding,funding_cost=excluded.funding_cost,
                   carry_bp=excluded.carry_bp,roll_down_bp=excluded.roll_down_bp,auto_analysis_json=excluded.auto_analysis_json,
                   scenarios_json=excluded.scenarios_json,invalidation=excluded.invalidation,
                   max_loss=excluded.max_loss,holding_period=excluded.holding_period,liquidity_exit=excluded.liquidity_exit,
                   linked_position_id=excluded.linked_position_id,product_group=excluded.product_group,
                   decision=excluded.decision,win_rate=excluded.win_rate,reward_risk_ratio=excluded.reward_risk_ratio,
                   decision_reason=excluded.decision_reason,target_profit=excluded.target_profit,
                   source_theme_id=excluded.source_theme_id,source_theme_title=excluded.source_theme_title,
                   source_theme_ids_json=excluded.source_theme_ids_json,source_theme_titles_json=excluded.source_theme_titles_json,
                   updated_at=excluded.updated_at""",
                (
                    trade_id,
                    payload.get("title", "Untitled trade"),
                    payload.get("asset_class", "cash"),
                    payload.get("country", "UK"),
                    payload.get("tenor", "10Y"),
                    payload.get("status", "draft"),
                    payload.get("market_pricing", ""),
                    payload.get("view_difference", ""),
                    payload.get("catalyst", ""),
                    payload.get("rationale", ""),
                    payload.get("carry_roll_funding", ""),
                    payload.get("funding_cost", ""),
                    (
                        float(payload["carry_bp"])
                        if payload.get("carry_bp") not in (None, "")
                        else None
                    ),
                    (
                        float(payload["roll_down_bp"])
                        if payload.get("roll_down_bp") not in (None, "")
                        else None
                    ),
                    _json(payload.get("auto_analysis", {})),
                    _json(scenarios),
                    payload.get("invalidation", ""),
                    float(payload.get("max_loss", 0) or 0),
                    payload.get("holding_period", ""),
                    payload.get("liquidity_exit", ""),
                    payload.get("linked_position_id"),
                    payload.get("product_group", ""),
                    payload.get("decision", "watch"),
                    float(payload.get("win_rate", 0) or 0),
                    float(payload.get("reward_risk_ratio", 0) or 0),
                    payload.get("decision_reason", ""),
                    float(payload.get("target_profit", 0) or 0),
                    payload.get("source_theme_id", ""),
                    payload.get("source_theme_title", ""),
                    _json(payload.get("source_theme_ids", [])),
                    _json(payload.get("source_theme_titles", [])),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM trade_sheets WHERE id=?", (trade_id,)
            ).fetchone()
        return decode_row(dict(row))

    def _save_report(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        report_id = payload.get("id") or new_id("report")
        if not all(character.isalnum() or character in "_-" for character in report_id):
            raise ValueError("invalid report id")
        pdf_filename = ""
        pdf_size = 0
        encoded_pdf = payload.get("pdf_base64")
        if encoded_pdf:
            pdf_filename, pdf_bytes = decode_report_pdf(payload)
            pdf_filename = (
                f"{report_id}-{hashlib.sha256(pdf_bytes).hexdigest()[:12]}.pdf"
            )
            REPORT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            (REPORT_UPLOAD_DIR / pdf_filename).write_bytes(pdf_bytes)
            pdf_size = len(pdf_bytes)
        with connect(SHARED_DB) as conn:
            conn.execute(
                """INSERT INTO reports(id,report_date,published_date,report_type,title,body,tags,key_points,inference,outcome,zh_key_points,zh_inference,zh_outcome,source_name,source_url,pdf_filename,pdf_size,linked_ids_json,version,econ_score,strategy_score,theme_score,asset_class,report_tier,parent_report_id,child_reports_json,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     report_date=excluded.report_date,report_type=excluded.report_type,title=excluded.title,
                     body=excluded.body,tags=excluded.tags,key_points=excluded.key_points,
                     inference=excluded.inference,outcome=excluded.outcome,
                     zh_key_points=excluded.zh_key_points,zh_inference=excluded.zh_inference,zh_outcome=excluded.zh_outcome,
                     source_name=excluded.source_name,source_url=excluded.source_url,
                     published_date=excluded.published_date,
                     pdf_filename=CASE WHEN excluded.pdf_size>0 THEN excluded.pdf_filename ELSE reports.pdf_filename END,
                     pdf_size=CASE WHEN excluded.pdf_size>0 THEN excluded.pdf_size ELSE reports.pdf_size END,
                     original_format=CASE WHEN excluded.pdf_size>0 THEN 'pdf' ELSE reports.original_format END,
                     econ_score=excluded.econ_score,strategy_score=excluded.strategy_score,theme_score=excluded.theme_score,
                     asset_class=excluded.asset_class,report_tier=excluded.report_tier,
                     parent_report_id=excluded.parent_report_id,child_reports_json=excluded.child_reports_json,
                     updated_at=excluded.updated_at""",
                (
                    report_id,
                    payload.get("report_date", date.today().isoformat()),
                    payload.get("published_date")
                    or payload.get("report_date", date.today().isoformat()),
                    payload.get("report_type", "Morning"),
                    payload.get("title", "Untitled report"),
                    payload.get("body", ""),
                    payload.get("tags", ""),
                    payload.get("key_points", ""),
                    payload.get("inference", ""),
                    payload.get("outcome", ""),
                    payload.get("zh_key_points", ""),
                    payload.get("zh_inference", ""),
                    payload.get("zh_outcome", ""),
                    payload.get("source_name", ""),
                    payload.get("source_url", ""),
                    pdf_filename,
                    pdf_size,
                    _json(payload.get("linked_ids", [])),
                    1,
                    payload.get("econ_score"),
                    payload.get("strategy_score"),
                    payload.get("theme_score"),
                    payload.get("asset_class", "bond"),
                    payload.get("report_tier", "weekly"),
                    payload.get("parent_report_id", ""),
                    _json(payload.get("child_reports", [])),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM reports WHERE id=?", (report_id,)
            ).fetchone()
        return decode_row(dict(row))

    def _save_review(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        review_date = payload.get("review_date", date.today().isoformat())
        review_id = payload.get("id") or new_id("review")
        # A diary save must not manufacture a quote-dependent risk snapshot.
        snapshot = {
            "record_source": "user_input",
            "user_reference_ids": payload.get("reference_ids", []),
        }
        action = payload.get("check_action", "")
        morning_checkin_at = (
            now if action == "morning" else payload.get("morning_checkin_at", "")
        )
        evening_checkout_at = (
            now if action == "evening" else payload.get("evening_checkout_at", "")
        )
        with connect(SHARED_DB) as conn:
            existing = conn.execute(
                "SELECT * FROM daily_reviews WHERE review_date=?", (review_date,)
            ).fetchone()
            if existing:
                old_snapshot = json.loads(existing["snapshot_json"] or "{}")
                snapshot = {**old_snapshot, **snapshot}
                if "reference_ids" not in payload:
                    snapshot["user_reference_ids"] = old_snapshot.get(
                        "user_reference_ids", []
                    )
            preserved = (
                dict(existing) if existing and action in {"morning", "evening"} else {}
            )
            conn.execute(
                """INSERT INTO daily_reviews(id,review_date,pnl_attribution,judgment,execution,learning,tomorrow_plan,morning_checkin_at,evening_checkout_at,snapshot_json,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(review_date) DO UPDATE SET pnl_attribution=excluded.pnl_attribution,
                   judgment=excluded.judgment,execution=excluded.execution,learning=excluded.learning,tomorrow_plan=excluded.tomorrow_plan,
                   morning_checkin_at=CASE WHEN excluded.morning_checkin_at<>'' THEN excluded.morning_checkin_at ELSE daily_reviews.morning_checkin_at END,
                   evening_checkout_at=CASE WHEN excluded.evening_checkout_at<>'' THEN excluded.evening_checkout_at ELSE daily_reviews.evening_checkout_at END,
                   snapshot_json=excluded.snapshot_json,updated_at=excluded.updated_at""",
                (
                    review_id,
                    review_date,
                    payload.get(
                        "pnl_attribution", preserved.get("pnl_attribution", "")
                    ),
                    payload.get("judgment", preserved.get("judgment", "")),
                    payload.get("execution", preserved.get("execution", "")),
                    payload.get("learning", preserved.get("learning", "")),
                    payload.get("tomorrow_plan", preserved.get("tomorrow_plan", "")),
                    morning_checkin_at,
                    evening_checkout_at,
                    _json(snapshot),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM daily_reviews WHERE review_date=?", (review_date,)
            ).fetchone()
        return decode_row(dict(row))


def backfill_report_extractions() -> None:
    """補萃取尚未萃取或萃取版本過舊的研報；在背景執行緒中呼叫。"""
    from backend.research.theme_analysis import backfill_pending_reports

    try:
        result = backfill_pending_reports()
    except Exception as exc:
        print(f"研報補萃取失敗：{type(exc).__name__}: {exc}")
        return
    if result["reports_enriched"]:
        print(
            f"研報補萃取完成：{result['reports_enriched']} 篇，"
            f"交易主題 {result['themes_added']} 筆"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Rates Desk local API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    init_databases()

    class DashboardHTTPServer(ThreadingHTTPServer):
        request_queue_size = (
            128  # Several open Dashboard tabs issue parallel section requests.
        )

    server = DashboardHTTPServer((args.host, args.port), ApiHandler)
    from backend.market.daily_refresh import recover_interrupted_runs
    from backend.market.economic_surprise import start_monitor

    recover_interrupted_runs()
    start_monitor()
    threading.Thread(target=backfill_report_extractions, daemon=True).start()
    print(f"Rates Desk API listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
