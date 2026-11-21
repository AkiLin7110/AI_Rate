from __future__ import annotations

from backend.processes import process_group_options, terminate_process_tree
from backend.storage.document_library import persist_documents_after

"""
backend/crawlers/crawler_jobs.py
真實券商研報爬蟲執行服務（Zero-Generator Architecture）
嚴格依據真實爬蟲腳本（Playwright / Selenium / CDP / StorageState）、中繼 Manifest 與本機下載目錄進行採集，
完全不使用任何 PDF generator 或 mock 產生器。
"""


import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from backend.crawlers.sync_state import (
    exception_code,
    exception_detail,
    issue,
    read_state,
    safe_text,
    save_result,
)
from backend.research.pdf_validation import report_pdf_matches
from backend.runtime import PYTHON_EXECUTABLE
from backend.settings import DATA_DIR, ROOT, SHARED_DB

REPORTS_DIR = DATA_DIR / "uploads" / "reports"

# 爬蟲引擎註冊清單 (支援各大外資券商)
CRAWLER_REGISTRY: Dict[str, Dict[str, Any]] = {
    "sc": {
        "id": "sc",
        "name": "Standard Chartered",
        "name_zh": "渣打銀行 (Global Research)",
        "engine": "Microsoft Edge / Standard Chartered Cookie Bridge",
        "platform": "Standard Chartered Global Research",
    },
    "bnp": {
        "id": "bnp",
        "name": "BNP",
        "name_zh": "法國巴黎銀行 (Markets360)",
        "engine": "Microsoft Edge / BNP Cookie Bridge",
        "platform": "BNP Markets360",
    },
    "citi": {
        "id": "citi",
        "name": "Citi",
        "name_zh": "花旗 (Citi Velocity)",
        "engine": "Microsoft Edge / Citi Cookie Bridge",
        "platform": "Citi Velocity",
    },
    "bofa": {
        "id": "bofa",
        "name": "BofA",
        "name_zh": "美國銀行 (BofA Global Research)",
        "engine": "Microsoft Edge / BofA Cookie Bridge",
        "platform": "BofA Mercury Research",
    },
    "barclays": {
        "id": "barclays",
        "name": "Barclays Live Research",
        "name_zh": "巴克萊證券 (Barclays Live)",
        "engine": "Playwright / CDP Headless Browser",
        "platform": "Barclays Live Research Portal",
    },
    "jpm": {
        "id": "jpm",
        "name": "J.P. Morgan Research",
        "name_zh": "摩根大通 (J.P. Morgan Markets)",
        "engine": "Selenium / Chrome User Profile",
        "platform": "J.P. Morgan Markets (J.P. Morgan Markets)",
    },
    "ms": {
        "id": "ms",
        "name": "Morgan Stanley Research",
        "name_zh": "摩根士丹利 (Morgan Stanley Matrix)",
        "engine": "Playwright Keyword Search & Downloader",
        "platform": "Morgan Stanley Research (Matrix)",
    },
    "nomura": {
        "id": "nomura",
        "name": "Nomura Global Markets",
        "name_zh": "野村證券 (Nomura Markets)",
        "engine": "Playwright Persistent Session Scraper",
        "platform": "Nomura Global Markets (Nomura Research)",
    },
    "anz": {
        "id": "anz",
        "name": "ANZ Research",
        "name_zh": "澳盛銀行 (ANZ Research)",
        "engine": "Playwright Storage State & Session Token",
        "platform": "ANZ Research (Research Portal)",
    },
    "hsbc": {
        "id": "hsbc",
        "name": "HSBC Global Investment Research",
        "name_zh": "滙豐全球研究 (HSBC Reach)",
        "engine": "Reach Portal Connector",
        "platform": "HSBC Reach Research",
    },
}

# All dashboard entries invoke the isolated adapter, never the legacy seed importer.
for _broker, _meta in CRAWLER_REGISTRY.items():
    _meta.update(
        script="backend/crawlers/portal_worker.py",
        manifest=f"data/crawlers/{_broker}/inventory.json",
        default_command=f"{PYTHON_EXECUTABLE} -B -X utf8 -m backend.crawlers.portal_worker --broker {_broker}",
        schedule="手動執行（未設定自動排程）",
        cadences=["daily", "weekly", "research"],
        lookback_days=30,
        report_scope="home_all_research",
    )
CRAWLER_REGISTRY["bofa"].update(
    report_scope="bofa_selected_series",
    series=["Liquid Insight", "Global FX Weekly"],
    cadences=["weekly", "research"],
)
CRAWLER_REGISTRY["citi"].update(
    report_scope="citi_selected_feeds",
    series=["FX Wire / Quants", "Global Desk Strategy", "Rates Weekly"],
)

CRAWLER_REGISTRY["bnp"].update(
    report_scope="bnp_official_taxonomy", languages=["English"]
)
CRAWLER_REGISTRY["sc"].update(
    report_scope="sc_selected_feeds",
    series=["FX", "Rates"],
    languages=["ENG", "TRAD_CHN"],
)

# 內存保留最近 25 次爬蟲執行紀錄
CRAWLER_HISTORY: List[Dict[str, Any]] = []


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_crawler_status() -> Dict[str, Any]:
    """獲取爬蟲引擎狀態、可用腳本與歷史紀錄"""
    conn = sqlite3.connect(str(SHARED_DB))
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    rep_count = c.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    theme_count = c.execute("SELECT COUNT(*) FROM trading_themes").fetchone()[0]
    conn.close()

    crawlers_info = []
    for b_id, meta in CRAWLER_REGISTRY.items():
        script_path = ROOT / meta["script"]
        manifest_path = ROOT / meta["manifest"]
        crawlers_info.append(
            {
                **meta,
                "script_exists": script_path.exists(),
                "manifest_exists": manifest_path.exists(),
                "last_run": (
                    json.loads(
                        (DATA_DIR / "crawlers" / b_id / "last_run.json").read_text()
                    )
                    if (DATA_DIR / "crawlers" / b_id / "last_run.json").exists()
                    else None
                ),
            }
        )

    jobs = list(_JOBS.values())
    active = next((j for j in jobs if j.get("state") == "running"), None)
    persisted = (
        sorted(
            (p for p in RUN_DIR.glob("*.json") if p.name.count(".") == 1),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if RUN_DIR.exists()
        else []
    )
    latest = active or (get_crawler_job(persisted[0].stem) if persisted else None)
    for entry in crawlers_info:
        saved = read_state(entry["id"], database=SHARED_DB)
        if saved.get("result_json"):
            entry["last_run"] = json.loads(saved["result_json"])
        entry["last_success"] = saved.get("covered_until")
    return {
        "engine_status": "running" if active else "idle",
        "mode": "real_crawler_only",
        "generator_used": False,
        "database_reports_count": rep_count,
        "database_themes_count": theme_count,
        "crawlers": crawlers_info,
        "recent_runs": CRAWLER_HISTORY[:10],
        "last_job": latest,
        "system_time": _now_str(),
    }


def _upsert_verified_reports(
    reports: List[Dict[str, Any]], preserve_existing=False
) -> tuple[int, int, List[str]]:
    """
    將研報存入 SQLite 資料庫，嚴格不使用任何 generator 生成假檔。
    若本地存在對應原版實體 PDF 則計算其真實大小；若未下載則保留為 0。
    """
    conn = sqlite3.connect(str(SHARED_DB), timeout=30.0)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    added = 0
    updated = 0
    written: List[str] = []

    try:
        c = conn.cursor()
        report_columns = {
            row[1] for row in c.execute("PRAGMA table_info(reports)").fetchall()
        }
        if "report_tier" not in report_columns:
            c.execute(
                "ALTER TABLE reports ADD COLUMN report_tier TEXT NOT NULL DEFAULT 'weekly'"
            )
        if "report_cadence" not in report_columns:
            c.execute(
                "ALTER TABLE reports ADD COLUMN report_cadence TEXT NOT NULL DEFAULT ''"
            )
        if "asset_class" not in report_columns:
            c.execute(
                "ALTER TABLE reports ADD COLUMN asset_class TEXT NOT NULL DEFAULT 'bond'"
            )
        if "original_format" not in report_columns:
            c.execute(
                "ALTER TABLE reports ADD COLUMN original_format TEXT NOT NULL DEFAULT ''"
            )
        for name in ("source_asset_classes_json", "source_publication_types_json"):
            if name not in report_columns:
                c.execute(
                    f"ALTER TABLE reports ADD COLUMN {name} TEXT NOT NULL DEFAULT '[]'"
                )
        for item in reports:
            rep_id = item.get("id")
            if not rep_id:
                continue
            classification = None
            metadata_changed = False
            if rep_id.startswith(("download-bnp-", "download-sc-")):
                if rep_id.startswith("download-sc-"):
                    from backend.crawlers.sc_sources import classify
                else:
                    from backend.crawlers.bnp_sources import classify

                classification = classify(item)
                item.update(classification)
                # Update official metadata even when the original PDF is unchanged.
                prior = c.execute(
                    "SELECT source_asset_classes_json,source_publication_types_json,asset_class,published_date FROM reports WHERE id=?",
                    (rep_id,),
                ).fetchone()
                published = item.get("published_date") or (prior[3] if prior else "")
                values = (
                    json.dumps(item["source_asset_classes"], ensure_ascii=False),
                    json.dumps(item["source_publication_types"], ensure_ascii=False),
                    item["asset_class"],
                    published,
                )
                metadata_changed = prior is not None and tuple(prior) != values
                if metadata_changed:
                    c.execute(
                        "UPDATE trading_themes SET asset_class=? WHERE report_id=?",
                        (item["asset_class"], rep_id),
                    )
                c.execute(
                    "UPDATE reports SET source_asset_classes_json=?,source_publication_types_json=?,asset_class=?,published_date=? WHERE id=?",
                    (*values, rep_id),
                )

            # 檢查實體 PDF 檔案大小 (只看真實磁碟檔案，不使用 generator)
            web_original = item.get("original_format") == "html"
            pdf_fname = (
                "" if web_original else item.get("pdf_filename") or f"{rep_id}.pdf"
            )
            real_pdf_path = REPORTS_DIR / pdf_fname
            pdf_sz = 0
            if pdf_fname and report_pdf_matches(real_pdf_path, pdf_fname):
                pdf_sz = real_pdf_path.stat().st_size
            elif not web_original:
                # 檢查本機下載目錄
                for alt in [
                    DATA_DIR
                    / "crawlers"
                    / str(item.get("broker_id") or "unknown")
                    / "downloads"
                    / Path(pdf_fname).name,
                    Path.home() / "Downloads" / pdf_fname,
                ]:
                    if report_pdf_matches(alt, pdf_fname) and alt.stat().st_size > 0:
                        shutil.copy2(alt, real_pdf_path)
                        pdf_sz = real_pdf_path.stat().st_size
                        break

            item["pdf_size"] = pdf_sz

            # 檢查既有記錄
            c.execute("SELECT id,body,title FROM reports WHERE id=?", (rep_id,))
            previous = c.fetchone()
            exists = previous is not None
            if exists and preserve_existing:
                if metadata_changed:
                    updated += 1
                    c.execute(
                        "UPDATE reports SET updated_at=? WHERE id=?",
                        (_iso_now(), rep_id),
                    )
                # A web article keeps its source identity when its original is
                # revised; annotations remain untouched, and old hashed files
                # remain available in the crawler's downloads directory.
                if (
                    rep_id.startswith("download-citi-")
                    and item.get("original_format") == "html"
                    and previous[1] != item.get("body", "")
                ):
                    version = (
                        ",version=COALESCE(version,1)+1"
                        if "version" in report_columns
                        else ""
                    )
                    c.execute(
                        "UPDATE reports SET body=?,updated_at=?"
                        + version
                        + " WHERE id=?",
                        (item.get("body", ""), _iso_now(), rep_id),
                    )
                    updated += 1
                    written.append(rep_id)
                if rep_id.startswith("download-sc-"):
                    from backend.crawlers.sc_sources import content_fingerprint

                    if content_fingerprint(previous[1]) != content_fingerprint(
                        item.get("body", "")
                    ) or previous[2] != item.get("title", ""):
                        version = (
                            ",version=COALESCE(version,1)+1"
                            if "version" in report_columns
                            else ""
                        )
                        c.execute(
                            "UPDATE reports SET body=?,title=?,updated_at=?"
                            + version
                            + " WHERE id=?",
                            (
                                item.get("body", ""),
                                item.get("title", ""),
                                _iso_now(),
                                rep_id,
                            ),
                        )
                        if not metadata_changed:
                            updated += 1
                        written.append(rep_id)
                # Identical content is not a new report or a rewritten summary.
                c.execute(
                    "UPDATE reports SET pdf_filename=?,pdf_size=? WHERE id=?",
                    (pdf_fname, pdf_sz, rep_id),
                )
                if item.get("original_format"):
                    c.execute(
                        "UPDATE reports SET original_format=? WHERE id=?",
                        (item["original_format"], rep_id),
                    )
                continue

            zero_inf = item.get("zero_inference")
            zero_inf_json = (
                json.dumps(zero_inf, ensure_ascii=False)
                if zero_inf
                else (item.get("zero_inference_json") or "{}")
            )

            themes = item.get("trading_themes") or []
            themes_json = (
                json.dumps(themes, ensure_ascii=False)
                if themes
                else (item.get("trading_themes_json") or "[]")
            )

            tags = item.get("tags") or "Macro, Rates"
            report_type = item.get("report_type") or "Strategy"
            report_tier = item.get("report_tier") or "weekly"
            asset_class = item.get("asset_class") or "bond"
            title = item.get("title") or "Untitled"
            pub_date = (
                item.get("published_date") or item.get("report_date") or _iso_now()[:10]
            )
            rep_date = item.get("report_date") or _iso_now()[:10]
            src_name = item.get("source_name") or ""
            src_url = item.get("source_url") or ""
            body = item.get("body") or ""
            kp = item.get("key_points") or ""
            inf = item.get("inference") or ""
            out = item.get("outcome") or ""
            zh_kp = item.get("zh_key_points") or ""
            zh_inf = item.get("zh_inference") or ""
            zh_out = item.get("zh_outcome") or ""

            if exists:
                c.execute(
                    """
                    UPDATE reports SET
                        title = ?, published_date = ?, source_name = ?, source_url = ?,
                        body = ?, key_points = ?, inference = ?, outcome = ?,
                        zh_key_points = ?, zh_inference = ?, zh_outcome = ?,
                        pdf_filename = ?, pdf_size = ?, zero_inference_json = ?,
                        trading_themes_json = ?, tags = ?, report_type = ?,
                        report_tier = ?, asset_class = ?, updated_at = ?
                    WHERE id = ?
                """,
                    (
                        title,
                        pub_date,
                        src_name,
                        src_url,
                        body,
                        kp,
                        inf,
                        out,
                        zh_kp,
                        zh_inf,
                        zh_out,
                        pdf_fname,
                        pdf_sz,
                        zero_inf_json,
                        themes_json,
                        tags,
                        report_type,
                        report_tier,
                        asset_class,
                        _iso_now(),
                        rep_id,
                    ),
                )
                updated += 1
            else:
                c.execute(
                    """
                    INSERT INTO reports (
                        id, title, published_date, report_date, source_name, source_url,
                        body, key_points, inference, outcome, zh_key_points, zh_inference, zh_outcome,
                        pdf_filename, pdf_size, zero_inference_json, trading_themes_json,
                        tags, report_type, report_tier, asset_class, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        rep_id,
                        title,
                        pub_date,
                        rep_date,
                        src_name,
                        src_url,
                        body,
                        kp,
                        inf,
                        out,
                        zh_kp,
                        zh_inf,
                        zh_out,
                        pdf_fname,
                        pdf_sz,
                        zero_inf_json,
                        themes_json,
                        tags,
                        report_type,
                        report_tier,
                        asset_class,
                        _iso_now(),
                        _iso_now(),
                    ),
                )
                added += 1
            written.append(rep_id)
            if classification is not None:
                c.execute(
                    "UPDATE reports SET source_asset_classes_json=?,source_publication_types_json=? WHERE id=?",
                    (
                        json.dumps(item["source_asset_classes"], ensure_ascii=False),
                        json.dumps(
                            item["source_publication_types"], ensure_ascii=False
                        ),
                        rep_id,
                    ),
                )
            if item.get("original_format"):
                c.execute(
                    "UPDATE reports SET original_format=? WHERE id=?",
                    (item["original_format"], rep_id),
                )

            if item.get("report_cadence"):
                c.execute(
                    "UPDATE reports SET report_cadence=? WHERE id=?",
                    (item["report_cadence"], rep_id),
                )

            # 同步交易策略主題至 trading_themes
            if themes:
                for t in themes:
                    t_id = t.get("id") or f"{rep_id}-{t.get('country', 'US').lower()}"
                    c.execute("SELECT id FROM trading_themes WHERE id=?", (t_id,))
                    t_exists = c.fetchone() is not None
                    if t_exists:
                        c.execute(
                            """
                            UPDATE trading_themes SET
                                title = ?, driver = ?, recommended_expression = ?,
                                horizon = ?, risk_catalyst = ?, country = ?, report_id = ?
                            WHERE id = ?
                        """,
                            (
                                t.get("title") or "",
                                t.get("driver") or "",
                                t.get("recommended_expression") or "",
                                t.get("horizon") or "核心配置",
                                t.get("risk_catalyst") or "",
                                t.get("country", "US"),
                                rep_id,
                                t_id,
                            ),
                        )
                    else:
                        c.execute(
                            """
                            INSERT INTO trading_themes (
                                id, report_id, title, driver, recommended_expression,
                                horizon, risk_catalyst, country, source, created_at, updated_at,
                                asset_class, driver_zh
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                            (
                                t_id,
                                rep_id,
                                t.get("title") or "",
                                t.get("driver") or "",
                                t.get("recommended_expression") or "",
                                t.get("horizon", "核心配置"),
                                t.get("risk_catalyst", ""),
                                t.get("country", "US"),
                                src_name or "Broker",
                                _iso_now(),
                                _iso_now(),
                                t.get("asset_class", "bond"),
                                t.get("driver_zh", ""),
                            ),
                        )

        conn.commit()
    finally:
        conn.close()
    return added, updated, written


RUN_DIR = (
    SHARED_DB.parent / "crawler-runs"
    if os.environ.get("RATES_TESTING") == "1"
    else DATA_DIR / "crawlers" / "runs"
)
_LOCK = threading.Lock()
_BUSY = set()
_JOBS = {}


def receive_bofa_edge_session(payload):
    from backend.crawlers.bofa_edge import receive_edge_cookies
    from backend.crawlers.portal_worker import paths

    with _LOCK:
        return receive_edge_cookies(
            paths("bofa"),
            payload,
            busy="bofa" in _BUSY
            or any(j.get("state") == "running" for j in _JOBS.values()),
        )


_PROGRESS = {}


def receive_citi_edge_session(payload):
    from backend.crawlers.citi_session import save_edge_cookies
    from backend.crawlers.portal_worker import paths

    with _LOCK:
        if "citi" in _BUSY or any(j.get("state") == "running" for j in _JOBS.values()):
            raise RuntimeError("研報更新執行中，請完成後再匯入 Citi 登入狀態")
        return save_edge_cookies(paths("citi"), payload)


def receive_bnp_edge_session(payload):
    from backend.crawlers.bnp_session import save_edge_cookies
    from backend.crawlers.portal_worker import paths

    with _LOCK:
        if "bnp" in _BUSY or any(j.get("state") == "running" for j in _JOBS.values()):
            raise RuntimeError("研報更新執行中，請完成後再匯入 BNP 登入狀態")
        return save_edge_cookies(paths("bnp"), payload)


def receive_sc_edge_session(payload):
    from backend.crawlers.portal_worker import paths
    from backend.crawlers.sc_session import save_edge_cookies

    with _LOCK:
        if "sc" in _BUSY or any(j.get("state") == "running" for j in _JOBS.values()):
            raise RuntimeError("研報更新執行中，請完成後再匯入渣打登入狀態")
        return save_edge_cookies(paths("sc"), payload)


WORKER_PYTHON = PYTHON_EXECUTABLE


def _read_worker_result(path, broker, interrupted=True):
    """Final worker result, else its checkpoint marked incomplete.

    A worker stopped for exceeding its time limit passes interrupted=False: the
    caller reports the timeout, which is not a service restart.
    """
    for candidate in [path, path.with_suffix(".checkpoint.json")]:
        try:
            result = json.loads(candidate.read_text())
            if not isinstance(result, dict) or not isinstance(
                result.get("items", []), list
            ):
                continue
            if candidate != path:
                result.update(
                    status="partial" if result.get("items") else "error",
                    coverage_complete=False,
                    message="下載器中斷，已取回完成下載的報告",
                    issues=result.get("issues", [])
                    + ([issue(broker, "worker", "interrupted")] if interrupted else []),
                )
            return result
        except (OSError, ValueError):
            continue
    return dict(
        status="error",
        message="下載器未回傳有效結果",
        items=[],
        coverage_complete=False,
        issues=[issue(broker, "worker", "internal_error")],
    )


def _extract_pdf_text(path: Path, max_pages: int = 3) -> Dict[str, Any]:
    """Extract PDF text with the crawler runtime that owns the PDF dependency.

    The dashboard API can run under the system Python, while all crawler
    dependencies are intentionally isolated in ``.runtime/python``.  Calling the
    extractor through that interpreter keeps validation available without
    weakening or duplicating the PDF checks in the API environment.
    """
    extractor = ROOT / "backend" / "research" / "pdf_text_extraction.py"
    if not WORKER_PYTHON.exists():
        raise RuntimeError(f"PDF 驗證環境不存在：{WORKER_PYTHON}")
    if not extractor.exists():
        raise RuntimeError(f"PDF 文字擷取器不存在：{extractor}")
    completed = subprocess.run(
        [
            str(WORKER_PYTHON),
            "-B",
            "-X",
            "utf8",
            str(extractor),
            str(path),
            str(max_pages),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )
    if completed.returncode != 0:
        reason = (
            completed.stderr or completed.stdout or "unknown extractor error"
        ).strip()
        raise RuntimeError(f"PDF 文字擷取失敗：{reason[-500:]}")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("PDF 文字擷取器回傳格式錯誤") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("PDF 文字擷取器未回傳物件")
    return payload


def _atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def validate_artifact(broker, item):
    """Require a parseable document with broker identity and title evidence."""
    import math
    import re

    path = Path(item.get("path", "")).resolve()
    allowed = (DATA_DIR / "crawlers" / broker / "downloads").resolve()
    if not path.is_relative_to(allowed) or not path.is_file():
        raise ValueError("檔案不在下載目錄或不存在")
    if broker == "citi" and item.get("original_format") == "html":
        from backend.crawlers.citi_originals import validate_web_artifact

        return validate_web_artifact(item)
    if not report_pdf_matches(path, path.name):
        raise ValueError("檔案不在下載目錄或屬於已知錯檔")
    pdf_payload = _extract_pdf_text(path, max_pages=3)
    if not pdf_payload.get("page_count"):
        raise ValueError("PDF 沒有頁面")
    pdf_date = pdf_payload.get("publication_date")
    if pdf_date and item.get("published_date") and pdf_date != item["published_date"]:
        raise ValueError(
            f"PDF 出版日期 {pdf_date} 與紀錄 {item['published_date']} 不符"
        )
    text = str(pdf_payload.get("text") or "")
    normalized = re.sub(r"[^a-z0-9]", "", text.lower())
    identities = {
        "barclays": ["barclays"],
        "jpm": ["jpmorgan"],
        "ms": ["morganstanley"],
        "nomura": ["nomura"],
        "anz": ["anzresearch"],
        "hsbc": ["hsbc"],
        "bofa": ["bofaglobalresearch", "bofasecurities", "bankofamerica"],
        "citi": ["citigroup", "citifx", "citiresearch", "citivelocity"],
        "bnp": ["bnpparibas"],
        "sc": ["standardchartered"],
    }
    if not any(identity in normalized for identity in identities.get(broker, [])):
        raise ValueError("PDF 內容未找到對應券商身分")
    if broker == "bofa":
        from backend.crawlers.bofa_series import series_name

        name = series_name(item.get("title"))
        # Require the original's title metadata, not a series name mentioned in
        # references embedded in a report from another publication.
        original_series = series_name(pdf_payload.get("document_title", ""))
        if not name or original_series != name:
            raise ValueError("PDF 與指定 BofA 報告系列不符")
    title = item.get("title", "").strip()
    tokens = [
        t
        for t in re.findall(r"[a-z]{4,}", title.lower())
        if t
        not in (
            "barclays",
            "morgan",
            "stanley",
            "nomura",
            "research",
            "report",
            "global",
            "daily",
        )
    ]
    matched_title_tokens = sum(t in text.lower() for t in set(tokens))
    title_matches = bool(title) and (
        not tokens or matched_title_tokens >= max(1, math.ceil(len(set(tokens)) * 0.6))
    )
    regulatory_noise = [
        "investor charter",
        "compliance officer",
        "regd. off",
        "mahatma gandhi road",
        "title of reportdate",
        "play video with",
    ]
    # Research from any asset class can contain compliance appendices. Reject
    # standalone boilerplate only when the claimed research title is absent.
    if any(v in text.lower() for v in regulatory_noise) and not title_matches:
        raise ValueError("監管合規揭露、投資人憲章或草稿範本，非有效投資研究文件")
    if any(
        v in text.lower()
        for v in [
            "access restricted",
            "access to this document is restricted",
            "official portal:",
            "research digest",
        ]
    ):
        raise ValueError("權限頁面或本地摘要，不是原始研究文件")
    if not title_matches:
        raise ValueError("報告標題與 PDF 內容不符")
    content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    return path, content_hash, text


def import_artifacts(
    broker, items, keyword="", target_date="", preserve_existing=False
):
    from backend.crawlers.portal_worker import keyword_matches

    accepted, rejected = [], []
    web_ids = {}
    sc_ids = {}
    if broker == "sc":
        from backend.crawlers.sc_sources import article_identity as sc_identity

        with sqlite3.connect(str(SHARED_DB)) as conn:
            for rep_id, url in conn.execute(
                "SELECT id,source_url FROM reports WHERE id LIKE 'download-sc-%' ORDER BY created_at,id"
            ):
                if identity := sc_identity(url):
                    sc_ids.setdefault(identity, rep_id)
    if broker == "citi":
        from backend.crawlers.citi_sources import article_identity

        with sqlite3.connect(str(SHARED_DB)) as conn:
            columns = {r[1] for r in conn.execute("PRAGMA table_info(reports)")}
            if "original_format" in columns:
                for rep_id, url, published in conn.execute(
                    "SELECT id,source_url,published_date FROM reports WHERE id LIKE 'download-citi-%' AND original_format='html' ORDER BY created_at,id"
                ):
                    if identity := article_identity(url):
                        web_ids.setdefault((identity, published), rep_id)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    for item in items:
        if not keyword_matches(item.get("title", ""), keyword):
            continue
        if target_date and item.get("published_date") != target_date:
            continue
        try:
            from backend.crawlers.portal_worker import normalize_date

            if broker in {"bofa", "citi", "bnp", "sc"}:
                from backend.crawlers.portal_worker import prepare_item
                from backend.crawlers.sync_state import safe_url

                item = prepare_item(broker, item)
                item["source_url"] = safe_url(item.get("source_url", ""))

            published = normalize_date(item.get("published_date"))
            if not published or published > datetime.now().date().isoformat():
                raise ValueError("缺少有效出版日期或日期在未來")
            path, digest, body = validate_artifact(broker, item)
            rep_id = "download-" + broker + "-" + digest[:24]
            if broker == "sc":
                identity = sc_identity(item.get("source_url", ""))
                if not identity:
                    raise ValueError("渣打報告缺少官方文章編號")
                # Rendered PDFs contain a changing download watermark. Keep one
                # library row per official article while retaining hashed files.
                rep_id = sc_ids.setdefault(identity, rep_id)
            original_format = item.get("original_format") or "pdf"
            if broker == "citi" and original_format == "html":
                source_key = (article_identity(item["source_url"]), published)
                rep_id = web_ids.setdefault(source_key, rep_id)
            filename = rep_id + (".web.json" if original_format == "html" else ".pdf")
            shutil.copy2(path, REPORTS_DIR / filename)
            accepted.append(
                dict(
                    id=rep_id,
                    title=item["title"],
                    published_date=item.get("published_date") or "",
                    report_date=_iso_now()[:10],
                    source_name=CRAWLER_REGISTRY[broker]["name"],
                    source_url=item.get("source_url", ""),
                    body=body,
                    pdf_filename="" if original_format == "html" else filename,
                    original_format=original_format,
                    key_points="",
                    inference="",
                    outcome="",
                    zh_key_points="",
                    zh_inference="",
                    zh_outcome="",
                    tags=item.get("tags") or broker,
                    report_type=(
                        item.get("report_type", "Research")
                        if broker in {"bnp", "sc"}
                        else (
                            "Commentary"
                            if broker == "citi"
                            and item.get("source_section") == "global_desk_strategy"
                            else "Research"
                        )
                    ),
                    report_tier=item.get("report_tier")
                    or ("weekly" if item.get("cadence") == "weekly" else "regular"),
                    report_cadence=item.get("cadence", ""),
                    asset_class=item.get("asset_class") or "bond",
                    pdf_size=0 if original_format == "html" else path.stat().st_size,
                    **(
                        {
                            field: item.get(field, [])
                            for field in (
                                "source_asset_classes",
                                "source_publication_types",
                            )
                        }
                        if broker in {"bnp", "sc"}
                        else {}
                    ),
                )
            )
        except Exception as exc:
            detail = str(exc).strip()
            rejected.append(
                f"{item.get('title','未命名報告')}: {type(exc).__name__}"
                + (f" / {detail}" if detail else "")
            )
    # PDF hashes and Citi web source identities make repeated runs idempotent.
    if broker in {"bnp", "sc"}:
        if broker == "sc":
            from backend.crawlers.sc_sources import (
                merge_classification as merge_taxonomy,
            )
        else:
            from backend.crawlers.bnp_sources import merge_taxonomy

        merged = {}
        for report in accepted:
            old = merged.get(report["id"])
            merged[report["id"]] = merge_taxonomy(old, report) if old else report
        accepted = list(merged.values())
    else:
        accepted = list({r["id"]: r for r in accepted}.values())
    added, updated, written = _upsert_verified_reports(
        accepted, preserve_existing=preserve_existing
    )
    if written:
        # 新寫入的研報自動萃取零推論摘要與交易主題；人工摘要不覆寫。
        # 萃取失敗不影響入庫，可再執行 research:extract 補萃取。
        from backend.research import theme_analysis

        try:
            options = (
                {"preserve_summaries": True} if broker in {"citi", "bnp", "sc"} else {}
            )
            theme_analysis.sync_all_existing_reports(
                db_path=SHARED_DB, report_ids=written, **options
            )
        except Exception:
            pass
    return accepted, rejected, added, updated


@persist_documents_after
def execute_single_crawler(
    broker_id, mode="live", keyword="", target_date="", job_id=""
):
    broker = broker_id.lower()
    if broker not in CRAWLER_REGISTRY or mode not in ("live", "scan", "login"):
        return dict(
            status="error",
            message="券商或執行模式不正確",
            broker_id=broker,
            items=[],
            logs=[],
        )
    if target_date:
        datetime.strptime(target_date, "%Y-%m-%d")
    start = time.monotonic()
    with _LOCK:
        if broker in _BUSY:
            return dict(
                status="busy",
                message="此券商已有任務執行中",
                broker_id=broker,
                items=[],
                logs=[],
            )
        _BUSY.add(broker)
    record = dict(
        status="error",
        broker_id=broker,
        broker_name=CRAWLER_REGISTRY[broker]["name_zh"],
        mode=mode,
        items=[],
        logs=[],
        added=0,
        updated=0,
        generator_used=False,
    )
    streamed_added, streamed_updated, streamed_paths = 0, 0, set()
    try:
        root = DATA_DIR / "crawlers" / broker
        inventory = root / "inventory.json"
        if mode == "scan":
            result = (
                json.loads(inventory.read_text())
                if inventory.exists()
                else dict(status="no_results", items=[], message="尚無實際下載紀錄")
            )
        else:
            RUN_DIR.mkdir(parents=True, exist_ok=True)
            result_path = RUN_DIR / (uuid.uuid4().hex + ".worker.json")
            if job_id:
                with _LOCK:
                    _PROGRESS[job_id] = result_path
                    _JOBS[job_id].update(active_broker=broker, stage="browser")
                    _JOBS[job_id].setdefault("workers", {})[broker] = result_path.name
                    persisted_job = dict(_JOBS[job_id])
                _atomic_json(RUN_DIR / (job_id + ".json"), persisted_job)
            cmd = [
                str(WORKER_PYTHON),
                "-B",
                "-X",
                "utf8",
                "-m",
                "backend.crawlers.portal_worker",
                "--broker",
                broker,
                "--mode",
                mode,
                "--keyword",
                keyword,
                "--target-date",
                target_date,
                "--result",
                str(result_path),
                "--exit-with-parent",
            ]
            if not WORKER_PYTHON.exists():
                result = dict(
                    status="needs_dependency",
                    message="尚未安裝專案下載器環境",
                    items=[],
                )
            else:
                # New process group permits timeout cleanup of browser children.
                worker_log = result_path.with_suffix(".log").open("w", encoding="utf-8")
                # The worker exits when this pipe closes, so an API restart
                # cannot leave it holding the broker's browser profile.
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(ROOT),
                    stdin=subprocess.PIPE,
                    stdout=worker_log,
                    stderr=subprocess.STDOUT,
                    **process_group_options(),
                )
                try:
                    deadline = time.monotonic() + (900 if mode == "live" else 210)
                    started = time.time()
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(
                                cmd, 900 if mode == "live" else 210
                            )
                        try:
                            proc.wait(timeout=min(5, remaining))
                            break
                        except subprocess.TimeoutExpired:
                            checkpoint = result_path.with_suffix(".checkpoint.json")
                            if mode == "live" and checkpoint.exists():
                                progress = json.loads(
                                    checkpoint.read_text(encoding="utf-8")
                                )
                                pending = [
                                    i
                                    for i in progress.get("items", [])
                                    if i.get("path") not in streamed_paths
                                ]
                                if pending:
                                    _, _, new, changed = import_artifacts(
                                        broker,
                                        pending,
                                        keyword,
                                        target_date,
                                        preserve_existing=True,
                                    )
                                    streamed_added += new
                                    streamed_updated += changed
                                    streamed_paths.update(
                                        i.get("path") for i in pending
                                    )
                            last_progress = (
                                checkpoint.stat().st_mtime
                                if checkpoint.exists()
                                else started
                            )
                            # A Node/browser operation with no native deadline must
                            # not monopolize the entire batch indefinitely.
                            if mode == "live" and time.time() - last_progress > 180:
                                raise subprocess.TimeoutExpired(cmd, 180) from None
                    result = _read_worker_result(result_path, broker)
                    if proc.returncode and result.get("status") in {
                        "success",
                        "no_results",
                        "partial",
                    }:
                        result.update(
                            status="partial" if result.get("items") else "error",
                            coverage_complete=False,
                            message="下載程序非正常結束",
                            issues=result.get("issues", [])
                            + [issue(broker, "worker", "interrupted")],
                        )
                except subprocess.TimeoutExpired:
                    terminate_process_tree(proc)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        terminate_process_tree(proc, force=True)
                        proc.wait()
                    saved_result = _read_worker_result(
                        result_path, broker, interrupted=False
                    )
                    saved = saved_result.get("items", [])
                    result = dict(
                        saved_result,
                        status="partial" if saved else "timeout",
                        message="下載逾時；已保存完成下載的報告",
                        items=saved,
                        coverage_complete=False,
                        issues=saved_result.get("issues", [])
                        + [
                            issue(
                                broker, saved_result.get("stage", "download"), "timeout"
                            )
                        ],
                    )
                finally:
                    if proc.poll() is None:
                        terminate_process_tree(proc)
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            terminate_process_tree(proc, force=True)
                            proc.wait()
                    if proc.stdin:
                        proc.stdin.close()
                    worker_log.close()
        items = result.get("items", [])
        if mode == "scan":
            from backend.crawlers.portal_worker import is_relevant_report, prepare_item

            items = [
                prepare_item(broker, item)
                for item in items
                if is_relevant_report(broker, item.get("title", ""), keyword)
            ]
        accepted, rejected, added, updated = (
            import_artifacts(
                broker, items, keyword, target_date, preserve_existing=True
            )
            if mode != "login"
            else ([], [], 0, 0)
        )
        added += streamed_added
        updated += streamed_updated
        status = result.get("status", "error")
        if rejected:
            status = "partial" if accepted else "error"
        elif mode != "login" and status == "success" and not accepted:
            status = "no_results"
        if mode == "live" and items:
            # Only validated artifacts enter the scan inventory; keep earlier ones.
            valid_ids = {r["id"] for r in accepted}
            sc_sources = set()
            if broker == "sc":
                from backend.crawlers.sc_sources import article_identity as sc_identity

                sc_sources = {sc_identity(r.get("source_url", "")) for r in accepted}
            valid_items = []
            for item in items:
                try:
                    _, digest, _ = validate_artifact(broker, item)
                    if (
                        broker == "sc"
                        and sc_identity(item.get("source_url", "")) in sc_sources
                    ) or "download-" + broker + "-" + digest[:24] in valid_ids:
                        valid_items.append(item)
                except Exception:
                    pass
            from backend.crawlers.portal_worker import is_relevant_report, prepare_item

            prior_raw = (
                json.loads(inventory.read_text()).get("items", [])
                if inventory.exists()
                else []
            )
            prior = prior_raw
            merged = {r["path"]: r for r in prior + valid_items}
            _atomic_json(
                inventory,
                dict(
                    status="success",
                    message="掃描已驗證下載紀錄",
                    items=list(merged.values()),
                ),
            )
        message = result.get("message", "")
        issues = result.get("issues", [])
        for rejected_message in rejected:
            issues.append(
                issue(broker, "validation", "pdf_invalid", detail=rejected_message)
            )
        if mode == "login" and status == "needs_login" and not issues:
            issues.append(issue(broker, "login", "auth_required"))
        if status in {"error", "timeout", "needs_dependency"} and not issues:
            code = {"timeout": "timeout", "needs_dependency": "dependency_missing"}.get(
                status, "internal_error"
            )
            issues.append(issue(broker, "worker", code))
        counts = result.get("counts", {})
        counts.update(
            added=added,
            updated=updated,
            duplicates=max(0, len(accepted) - added - updated),
            failed=max(
                counts.get("failed", 0),
                len([i for i in issues if not i.get("skipped")]),
            ),
        )
        complete = bool(result.get("coverage_complete")) and not rejected
        if mode == "live" and status in {"success", "no_results"} and not complete:
            status = "partial" if accepted else "error"
        if complete and accepted and not added and not updated:
            message = "檢查完成，全部已下載；沒有新報告"
        record.update(
            status=status,
            message=safe_text(message),
            items=accepted,
            added=added,
            updated=updated,
            crawled_count=len(accepted),
            rejected_count=len(rejected),
            coverage={
                c: sum(r.get("report_cadence") == c for r in accepted)
                for c in ("daily", "weekly")
            },
            issues=issues,
            counts=counts,
            coverage_complete=complete,
            window=result.get("window", {}),
            source_view=result.get("source_view", ""),
            live_validation=result.get("live_validation", "pending"),
            source_records=result.get("source_records", []),
            documents=result.get("documents", []),
            logs=[
                f"[{status}] {safe_text(message)}",
                f"已入庫 {len(accepted)} 篇；新增 {added}、更新 {updated}；拒收 {len(rejected)} 份。",
            ]
            + [safe_text(r) for r in rejected],
        )
    except Exception as exc:
        failure = issue(
            broker, "worker", exception_code(exc), detail=exception_detail(exc)
        )
        record.update(
            status="error",
            message=failure["message"],
            issues=[failure],
            coverage_complete=False,
            logs=[failure["message"]],
        )
    finally:
        record.update(
            executed_at=_now_str(),
            execution_time_sec=round(time.monotonic() - start, 2),
        )
        with _LOCK:
            _BUSY.discard(broker)
            CRAWLER_HISTORY.insert(0, record)
            del CRAWLER_HISTORY[25:]
        _atomic_json(DATA_DIR / "crawlers" / broker / "last_run.json", record)
        if mode != "login":
            save_result(broker, record, job_id=job_id, database=SHARED_DB)
    return record


def run_all_crawlers(mode="live", keyword="", target_date="", job_id=""):
    results = []
    for broker in CRAWLER_REGISTRY:
        try:
            result = execute_single_crawler(
                broker, mode, keyword, target_date, job_id=job_id
            )
        except Exception as exc:
            failure = issue(
                broker, "worker", exception_code(exc), detail=exception_detail(exc)
            )
            result = dict(
                status="error",
                broker_id=broker,
                items=[],
                logs=[failure["message"]],
                issues=[failure],
                message=failure["message"],
                coverage_complete=False,
            )
        results.append(result)
        if job_id:
            with _LOCK:
                _JOBS[job_id]["results"] = list(results)
                progress = dict(_JOBS[job_id])
            _atomic_json(RUN_DIR / (job_id + ".json"), progress)
    good = sum(r["status"] in ("success", "no_results") for r in results)
    has_progress = good or any(r.get("items") for r in results)
    return dict(
        status=(
            "success"
            if good == len(results)
            else "partial" if has_progress else "error"
        ),
        broker_id="all",
        results=results,
        issues=[i for r in results for i in r.get("issues", [])],
        coverage_complete=all(r.get("coverage_complete", False) for r in results),
        items=[i for r in results for i in r["items"]],
        added=sum(r.get("added", 0) for r in results),
        updated=sum(r.get("updated", 0) for r in results),
        total_added=sum(r.get("added", 0) for r in results),
        total_updated=sum(r.get("updated", 0) for r in results),
        message="；".join(f"{r['broker_id']}: {r['status']}" for r in results),
        logs=[
            line for r in results for line in [f"--- {r['broker_id']} ---"] + r["logs"]
        ],
    )


def start_crawler_job(broker_id="all", mode="live", keyword="", target_date=""):
    if broker_id not in (*CRAWLER_REGISTRY, "all") or mode not in (
        "live",
        "scan",
        "login",
    ):
        return dict(status="error", message="券商或執行模式不正確")
    if mode == "login" and broker_id == "all":
        return dict(status="error", message="請一次選擇一家券商登入")
    if target_date:
        try:
            datetime.strptime(target_date, "%Y-%m-%d")
        except ValueError:
            return dict(status="error", message="日期格式須為 YYYY-MM-DD")
    with _LOCK:
        if any(j.get("state") == "running" for j in _JOBS.values()):
            return dict(status="busy", message="已有下載任務執行中，請等候完成。")
        job_id = uuid.uuid4().hex
        job = dict(
            job_id=job_id,
            state="running",
            status="running",
            broker_id=broker_id,
            logs=["任務已啟動。"],
            items=[],
        )
        _JOBS[job_id] = job
    _atomic_json(RUN_DIR / (job_id + ".json"), job)

    def run():
        try:
            result = (
                run_all_crawlers(mode, keyword, target_date, job_id=job_id)
                if broker_id == "all"
                else execute_single_crawler(
                    broker_id, mode, keyword, target_date, job_id=job_id
                )
            )
        except Exception as exc:
            failure = issue(
                broker_id, "worker", exception_code(exc), detail=exception_detail(exc)
            )
            result = dict(
                status="error",
                message=failure["message"],
                issues=[failure],
                coverage_complete=False,
                logs=[],
                items=[],
            )
        final = dict(result, job_id=job_id, state="completed")
        with _LOCK:
            _JOBS[job_id] = final
            _PROGRESS.pop(job_id, None)
        _atomic_json(RUN_DIR / (job_id + ".json"), final)

    threading.Thread(target=run, daemon=True).start()
    return job


def get_crawler_job(job_id):
    if len(job_id) != 32 or any(c not in "0123456789abcdef" for c in job_id):
        return None
    if job_id in _JOBS:
        job = dict(_JOBS[job_id])
        if job["state"] == "running":
            path = _PROGRESS.get(job_id)
            checkpoint = path.with_suffix(".checkpoint.json") if path else None
            if checkpoint and checkpoint.exists():
                try:
                    progress = json.loads(checkpoint.read_text())
                    current = dict(
                        progress, broker_id=job.get("active_broker"), status="running"
                    )
                    job["results"] = [
                        r
                        for r in job.get("results", [])
                        if r.get("broker_id") != job.get("active_broker")
                    ] + [current]
                    job["stage"] = progress.get("stage")
                except (OSError, ValueError):
                    pass
            job["logs"] = [
                "下載任務執行中；登入模式請在開啟的瀏覽器完成驗證。",
                "目前處理：" + ", ".join(sorted(_BUSY)),
            ]
        return job
    path = RUN_DIR / (job_id + ".json")
    if path.exists():
        job = json.loads(path.read_text())
        if job["state"] == "running":
            recovered = list(job.get("results", []))
            completed_brokers = {r.get("broker_id") for r in recovered}
            for broker, filename in job.get("workers", {}).items():
                if broker not in CRAWLER_REGISTRY or broker in completed_brokers:
                    continue
                # Persist only a basename and accept only our generated worker names.
                if (
                    len(filename) != 44
                    or not filename.endswith(".worker.json")
                    or any(c not in "0123456789abcdef" for c in filename[:32])
                ):
                    continue
                saved = _read_worker_result(RUN_DIR / filename, broker)
                accepted, rejected, added, updated = import_artifacts(
                    broker, saved.get("items", []), preserve_existing=True
                )
                failure = issue(broker, "worker", "interrupted")
                record = dict(
                    saved,
                    broker_id=broker,
                    status="interrupted",
                    items=accepted,
                    added=added,
                    updated=updated,
                    coverage_complete=False,
                    message=failure["message"],
                    issues=saved.get("issues", [])
                    + [failure]
                    + [
                        issue(broker, "validation", "pdf_invalid", detail=r)
                        for r in rejected
                    ],
                )
                save_result(broker, record, job_id=job_id, database=SHARED_DB)
                recovered.append(record)
            if job.get("broker_id") == "all":
                for broker in CRAWLER_REGISTRY:
                    if not any(r.get("broker_id") == broker for r in recovered):
                        recovered.append(
                            dict(
                                broker_id=broker,
                                status="interrupted",
                                message="服務重啟，本輪尚未完成檢查",
                                coverage_complete=False,
                                issues=[issue(broker, "worker", "interrupted")],
                            )
                        )
                job["results"] = recovered
            elif recovered:
                job.update(recovered[-1])
            job.update(
                state="completed",
                status="interrupted",
                message="服務重啟，前次任務已中斷。",
                coverage_complete=False,
                issues=[issue(job.get("broker_id", "all"), "worker", "interrupted")],
            )
            _atomic_json(path, job)
            from backend.storage.document_library import persist_runtime_documents

            persist_runtime_documents()
        return job
    return None


def run_daily_crawler_batch(refresh_job_id=None):
    """Run the registered brokers as one tracked job for the morning refresh."""
    started = start_crawler_job("all", "live")
    if not started.get("job_id"):
        return dict(
            status=started.get("status", "error"),
            message=started.get("message", ""),
            added=0,
            updated=0,
            results=[],
        )
    last_message = None
    while True:
        job = get_crawler_job(started["job_id"])
        if not job:
            return dict(
                status="error",
                message="券商更新工作紀錄遺失",
                added=0,
                updated=0,
                results=[],
            )
        if job.get("state") != "running":
            return job
        if refresh_job_id:
            with _LOCK:
                active = ", ".join(sorted(_BUSY))
            message = "正在更新券商報告" + (f"：{active.upper()}" if active else "")
            if message != last_message:
                try:
                    with sqlite3.connect(str(SHARED_DB), timeout=5) as conn:
                        conn.execute(
                            "UPDATE daily_refresh_runs SET message=? WHERE job_id=? AND state='running'",
                            (message, refresh_job_id),
                        )
                except sqlite3.Error:
                    pass
                last_message = message
        time.sleep(2)
