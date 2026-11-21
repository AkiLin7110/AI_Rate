"""Portable crawler progress and safe, machine-readable failure details."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.settings import SHARED_DB


def safe_url(value):
    try:
        parsed = urlsplit(str(value))
        from backend.crawlers.sc_sources import public_url as sc_url

        if url := sc_url(value):
            return url
        from backend.crawlers.bnp_sources import public_url as bnp_url

        if url := bnp_url(value):
            return url
        from backend.crawlers.citi_sources import public_url as citi_url

        if url := citi_url(value):
            return url
        from backend.crawlers.bofa_series import public_report_url

        if bofa_url := public_report_url(value):
            return bofa_url
        allowed = {"doc", "pubid", "contentpubid", "docid", "page", "pagesize"}
        query = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() in allowed]
        host = parsed.hostname or ""
        if parsed.port:
            host += f":{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, urlencode(query), ""))
    except ValueError:
        return ""


def safe_text(value):
    value = re.sub(
        r"\beyJ[A-Za-z0-9_-]{12,}(?:[.+][A-Za-z0-9_-]{12,})+",
        "[SIGNED_REFERENCE]",
        str(value),
    )
    value = re.sub(
        r"(?im)\b(authorization|proxy-authorization|cookie|set-cookie)\s*[:=][^\r\n]*",
        r"\1=[REDACTED]",
        str(value),
    )
    value = re.sub(r"https?://[^\s<>\"']+", lambda m: safe_url(m[0]), str(value))
    return re.sub(
        r"(?i)(password|cookie|authorization|token|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        value,
    )[:2000]


def ensure_schema(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS crawler_sync_state (
        broker_id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
        covered_until TEXT, latest_job_id TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL, result_json TEXT NOT NULL DEFAULT '{}')""")


def read_state(broker, database=None):
    with sqlite3.connect(str(database or SHARED_DB), timeout=30) as conn:
        ensure_schema(conn)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM crawler_sync_state WHERE broker_id=?", (broker,)
        ).fetchone()
        return dict(row) if row else {}


def window_for(
    broker, scope, started_at=None, target_date="", keyword="", database=None
):
    end = (
        datetime.fromisoformat(started_at) if started_at else datetime.now(timezone.utc)
    )
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    state = read_state(broker, database)
    covered = state.get("covered_until") if state.get("scope_key") == scope else None
    start = (
        datetime.fromisoformat(covered) - timedelta(days=2)
        if covered
        else end - timedelta(days=30)
    )
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "scope_key": scope,
        "scope_resolved": True,
        "start_date": start.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
        "end_date": end.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
        "target_date": target_date,
        "filtered": bool(target_date or keyword),
        "date_basis": "publication",
        "last_success": covered,
    }


def save_result(broker, result, job_id="", database=None):
    now = datetime.now(timezone.utc).isoformat()
    window = result.get("window", {})
    previous = read_state(broker, database)
    scope = window.get("scope_key", previous.get("scope_key", ""))
    covered = (
        previous.get("covered_until") if previous.get("scope_key") == scope else None
    )
    resolved = window.get("scope_resolved", True) and not window.get("filtered")
    if (
        result.get("coverage_complete")
        and result.get("status") in {"success", "no_results"}
        and resolved
        and window.get("cursor_safe", True)
    ):
        covered = window.get("end")
    # Authentication/navigation failures have not established a new source view.
    # Neither those nor filtered scans may erase the regular update cursor/cache.
    result = dict(result)
    if not resolved:
        scope = previous.get("scope_key", scope)
        covered = previous.get("covered_until")
        saved = json.loads(previous.get("result_json") or "{}")
        resume = saved.get("resume_state", saved)
        result["resume_state"] = {
            key: resume[key]
            for key in ("window", "coverage_complete", "source_records")
            if key in resume
        }
    with sqlite3.connect(str(database or SHARED_DB), timeout=30) as conn:
        ensure_schema(conn)
        conn.execute(
            """INSERT INTO crawler_sync_state VALUES(?,?,?,?,?,?)
            ON CONFLICT(broker_id) DO UPDATE SET scope_key=excluded.scope_key,
            covered_until=excluded.covered_until,latest_job_id=excluded.latest_job_id,
            updated_at=excluded.updated_at,result_json=excluded.result_json""",
            (
                broker,
                scope,
                covered,
                job_id,
                now,
                json.dumps(result, ensure_ascii=False),
            ),
        )


MESSAGES = {
    "auth_required": (
        "券商登入已失效或尚未完成",
        "請按「登入券商」，在爬蟲視窗完成登入後重試。",
    ),
    "access_denied": ("帳戶沒有這份報告的下載權限", "可在官方頁面確認帳戶權限。"),
    "rate_limited": ("券商網站限制請求頻率", "稍後按「重試」。"),
    "network_error": ("無法連接券商網站", "確認網路或公司連線後重試。"),
    "certificate_error": ("券商網站的憑證驗證失敗", "請檢查連線與憑證設定。"),
    "page_changed": ("研究列表結構與預期不符", "請查看官方頁面並回報此錯誤。"),
    "response_changed": ("券商接口回傳格式與預期不符", "請查看明細並回報此錯誤。"),
    "pdf_missing": (
        "研究文章未找到可下載的原始 PDF",
        "請開啟來源頁確認是否提供 PDF，再重試。",
    ),
    "no_pdf": ("官方文章明確標示沒有 PDF 版本，已略過", "可在來源頁閱讀網頁版本。"),
    "pdf_invalid": ("下載檔未通過原始研究 PDF 驗證", "請查看該報告的錯誤明細。"),
    "browser_error": ("爬蟲瀏覽器無法啟動或連線已中斷", "關閉重複的爬蟲視窗後重試。"),
    "timeout": ("券商更新逾時，已保留完成下載的報告", "按「重試」接續補抓。"),
    "interrupted": ("服務重啟，前次更新已中斷", "按「重試」接續補抓。"),
    "coverage_incomplete": (
        "網站列表尚無法確認已回查到要求日期",
        "已保留取得的報告；請查看涵蓋範圍後重試。",
    ),
    "dependency_missing": ("缺少爬蟲執行環境或套件", "請檢查專案執行環境後重試。"),
    "internal_error": ("爬蟲處理失敗", "請查看錯誤階段並重試。"),
}


def issue(
    broker, stage, code, *, title="", url="", http_status=None, detail="", skipped=False
):
    message, action = MESSAGES.get(code, MESSAGES["internal_error"])
    if broker == "bofa" and code == "auth_required":
        action = "請確認 Edge 的 BofA 登入橋接已啟用；如網站要求密碼或 MFA，完成後按重試，系統會自動同步登入。"
    if broker == "bnp" and code == "auth_required":
        action = (
            "請在 Edge 登入 BNP Markets360，按 BNP 登入橋接保存 Cookie，再重試更新。"
        )
    if broker == "sc" and code == "auth_required":
        action = "請在 Edge 登入渣打 Research，按渣打登入橋接保存 Cookie，再重試更新。"
    if broker == "citi" and code == "auth_required":
        action = (
            "請在 Edge 登入 Citi Velocity，按 Citi 登入橋接保存 Cookie，再重試更新。"
        )
    return {
        "broker_id": broker,
        "stage": stage,
        "code": code,
        "message": message,
        "action": action,
        "title": safe_text(title),
        "url": safe_url(url),
        "http_status": http_status,
        "detail": safe_text(detail),
        "skipped": skipped,
        "retryable": code not in {"access_denied", "pdf_invalid", "no_pdf"},
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }


class CrawlFailure(Exception):
    def __init__(self, code, http_status=None):
        super().__init__(code)
        self.code = code
        self.http_status = http_status


def exception_code(exc):
    if isinstance(exc, CrawlFailure):
        return exc.code
    name, text = type(exc).__name__.lower(), str(exc).lower()
    if "certificate" in text or "cert_" in text or "ssl" in text:
        return "certificate_error"
    if "timeout" in name or "etimedout" in text:
        return "timeout"
    if any(
        s in name + text
        for s in [
            "targetclosed",
            "invalidsession",
            "sessionnotcreated",
            "executable doesn't exist",
            "browser has been closed",
            # Another Chromium, e.g. a crawler left over from an API restart,
            # still holds this broker's profile lock.
            "processsingleton",
        ]
    ):
        return "browser_error"
    if isinstance(exc, ModuleNotFoundError):
        return "dependency_missing"
    if any(s in text for s in ["net::", "connection", "dns", "resolve host"]):
        return "network_error"
    return "internal_error"


def exception_detail(exc):
    """Class name plus the first message line; Playwright raises a bare ``Error``."""
    lines = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {lines[0]}" if lines else type(exc).__name__
