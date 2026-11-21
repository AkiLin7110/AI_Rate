from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict

from backend.research.pdf_validation import report_pdf_matches
from backend.settings import DATA_DIR, SHARED_DB

REPORTS_JSON = DATA_DIR / "barclays_reports.json"
REPORT_UPLOAD_DIR = DATA_DIR / "uploads" / "reports"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─────────────────────────────────────────────────────────────────────────────
# 券商結構化中繼設定 (Broker Metadata & Manifest Configuration)
# ─────────────────────────────────────────────────────────────────────────────

BROKERS = {
    "sc": {
        "id": "sc",
        "name": "Standard Chartered Global Research",
        "source_name": "Standard Chartered",
        "short_name": "渣打",
        "brand_color": "#008738",
        "brand_dark": "#0072AA",
        "badge_bg": "bg-emerald-50 text-emerald-700 border-emerald-200",
        "schedule": "手動更新",
        "platform": "Standard Chartered Research",
        "sync_mode": "FX / Rates",
        "expected_daily": 0,
    },
    "bnp": {
        "id": "bnp",
        "name": "BNP Markets360",
        "source_name": "BNP",
        "short_name": "BNP",
        "brand_color": "#00965E",
        "brand_dark": "#005B3A",
        "badge_bg": "bg-emerald-50 text-emerald-700 border-emerald-200",
        "schedule": "手動更新",
        "platform": "BNP Markets360",
        "sync_mode": "官方 Asset Class / Publication Type",
        "expected_daily": 0,
    },
    "citi": {
        "id": "citi",
        "name": "Citi Velocity",
        "source_name": "Citi",
        "short_name": "Citi",
        "brand_color": "#056DAE",
        "brand_dark": "#002D72",
        "badge_bg": "bg-blue-50 text-blue-700 border-blue-200",
        "schedule": "手動更新",
        "platform": "Citi Velocity",
        "sync_mode": "FX Wire / Quants、Global Desk Strategy、Rates Weekly",
        "expected_daily": 0,
    },
    "bofa": {
        "id": "bofa",
        "name": "BofA Global Research",
        "source_name": "BofA",
        "short_name": "BofA",
        "brand_color": "#E31837",
        "brand_dark": "#012169",
        "badge_bg": "bg-red-50 text-red-700 border-red-200",
        "schedule": "手動更新",
        "platform": "BofA Mercury",
        "sync_mode": "Liquid Insight / Global FX Weekly",
        "expected_daily": 0,
    },
    "barclays": {
        "id": "barclays",
        "name": "Barclays Live Research",
        "source_name": "Barclays Live - Research",
        "short_name": "Barclays",
        "brand_color": "#00AEEF",
        "brand_dark": "#00395D",
        "badge_bg": "bg-sky-50 text-sky-700 border-sky-200",
        "schedule": "07:30 / 17:00",
        "platform": "Barclays Live Portal",
        "sync_mode": "Web Scraper / JSON Feed",
        "expected_daily": 1,
    },
    "hsbc": {
        "id": "hsbc",
        "name": "HSBC Global Investment Research",
        "source_name": "HSBC Global Investment Research",
        "short_name": "HSBC",
        "brand_color": "#DB0011",
        "brand_dark": "#990000",
        "badge_bg": "bg-rose-50 text-rose-700 border-rose-200",
        "schedule": "08:15",
        "platform": "HSBC Reach (P38 Series)",
        "sync_mode": "Reach Portal Direct (P38)",
        "expected_daily": 1,
    },
    "jpm": {
        "id": "jpm",
        "name": "J.P. Morgan Research",
        "source_name": "J.P. Morgan Research",
        "short_name": "J.P. Morgan",
        "brand_color": "#1E3A8A",
        "brand_dark": "#172554",
        "badge_bg": "bg-blue-50 text-blue-800 border-blue-200",
        "schedule": "07:57",
        "platform": "J.P. Morgan Markets",
        "sync_mode": "Headless Browser / Playwright",
        "expected_daily": 1,
    },
    "ms": {
        "id": "ms",
        "name": "Morgan Stanley Research",
        "source_name": "Morgan Stanley Research",
        "short_name": "Morgan Stanley",
        "brand_color": "#002B49",
        "brand_dark": "#0A192F",
        "badge_bg": "bg-slate-100 text-slate-800 border-slate-300",
        "schedule": "07:30 / 08:30",
        "platform": "Morgan Stanley Matrix",
        "sync_mode": "Playwright Dual Windows",
        "expected_daily": 1,
    },
    "nomura": {
        "id": "nomura",
        "name": "Nomura Global Markets Research",
        "source_name": "Nomura Global Markets Research",
        "short_name": "Nomura",
        "brand_color": "#C41230",
        "brand_dark": "#800000",
        "badge_bg": "bg-red-50 text-red-700 border-red-200",
        "schedule": "07:30 / 08:27",
        "platform": "NomuraNow",
        "sync_mode": "Playwright Americas Portal",
        "expected_daily": 1,
    },
    "anz": {
        "id": "anz",
        "name": "ANZ Research",
        "source_name": "ANZ Research",
        "short_name": "ANZ",
        "brand_color": "#004B87",
        "brand_dark": "#002855",
        "badge_bg": "bg-cyan-50 text-cyan-800 border-cyan-200",
        "schedule": "07:56 / 08:25",
        "platform": "ANZ Research",
        "sync_mode": "Session Storage Auto-Fetch",
        "expected_daily": 2,
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# 核心管線引擎 (Broker Pipeline Engine)

# ─────────────────────────────────────────────────────────────────────────────


def get_pipeline_status() -> Dict[str, Any]:
    """
    掃描資料庫、實體檔案庫與各大券商下載目錄，彙整各券商之即時管線運行狀況。
    """
    REPORT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    status_list = []

    conn = sqlite3.connect(str(SHARED_DB))
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    # 查閱資料庫內所有報告與主題
    all_reports = c.execute("SELECT * FROM reports").fetchall()
    all_themes = c.execute("SELECT * FROM trading_themes").fetchall()

    today_str = datetime.now().strftime("%Y-%m-%d")

    for broker_key, meta in BROKERS.items():
        source_name = meta["source_name"]
        short_name = meta["short_name"]

        # 匹配該券商的報告
        broker_reps = [
            r
            for r in all_reports
            if (
                source_name.lower() in (r["source_name"] or "").lower()
                or short_name.lower() in (r["title"] or "").lower()
                or short_name.lower() in (r["tags"] or "").lower()
            )
        ]

        # 匹配該券商的主題
        rep_ids = {r["id"] for r in broker_reps}
        broker_themes = [
            t
            for t in all_themes
            if t["report_id"] in rep_ids
            or short_name.lower() in (t["source"] or "").lower()
        ]

        # 計算今日報告與實體 PDF 數量
        today_reps = [
            r
            for r in broker_reps
            if (r["published_date"] or r["report_date"] or "").startswith(today_str)
        ]

        pdf_count = 0
        total_pdf_size = 0
        for r in broker_reps:
            pdf_fname = r["pdf_filename"] or f"{r['id']}.pdf"
            p = REPORT_UPLOAD_DIR / pdf_fname
            if report_pdf_matches(p, pdf_fname):
                pdf_count += 1
                total_pdf_size += p.stat().st_size

        # 檢查本地排程與 Manifest 狀態
        manifest_p = DATA_DIR / "crawlers" / broker_key / "inventory.json"
        manifest_exists = manifest_p.exists()
        manifest_size = manifest_p.stat().st_size if manifest_exists else 0

        # 最新一篇報告資訊
        sorted_reps = sorted(
            broker_reps,
            key=lambda x: str(x["published_date"] or x["report_date"] or ""),
            reverse=True,
        )
        latest_rep = sorted_reps[0] if sorted_reps else None

        last_path = DATA_DIR / "crawlers" / broker_key / "last_run.json"
        last_run = json.loads(last_path.read_text()) if last_path.exists() else {}
        pipeline_health = "online" if last_run.get("status") == "success" else "pending"
        status_label = last_run.get("message") or "尚未驗證登入與下載"

        status_list.append(
            {
                "broker_id": broker_key,
                "name": meta["name"],
                "short_name": short_name,
                "source_name": source_name,
                "brand_color": meta["brand_color"],
                "brand_dark": meta["brand_dark"],
                "badge_bg": meta["badge_bg"],
                "schedule": "手動執行（未設定自動排程）",
                "platform": meta["platform"],
                "sync_mode": meta["sync_mode"],
                "manifest_file": "data/" + manifest_p.relative_to(DATA_DIR).as_posix(),
                "manifest_ready": manifest_exists,
                "manifest_size": manifest_size,
                "reports_count": len(broker_reps),
                "themes_count": len(broker_themes),
                "today_count": len(today_reps),
                "pdf_count": pdf_count,
                "total_pdf_size_mb": round(total_pdf_size / (1024 * 1024), 2),
                "status": pipeline_health,
                "status_label": status_label,
                "latest_report_title": (
                    latest_rep["title"] if latest_rep else "尚無報告"
                ),
                "latest_report_date": (
                    (latest_rep["published_date"] or latest_rep["report_date"])
                    if latest_rep
                    else "—"
                ),
                "latest_report_id": latest_rep["id"] if latest_rep else None,
                "last_synced_at": latest_rep["updated_at"] if latest_rep else "—",
            }
        )

    conn.close()

    return {
        "as_of": utc_now(),
        "total_brokers": len(BROKERS),
        "active_pipelines": len([s for s in status_list if s["status"] == "online"]),
        "total_reports": len(all_reports),
        "total_themes": len(all_themes),
        "today_str": today_str,
        "items": status_list,
    }


def sync_all_brokers(force: bool = False) -> Dict[str, Any]:
    from backend.crawlers.crawler_jobs import run_all_crawlers

    return run_all_crawlers()


def _sync_reports_json() -> None:
    """保持 data/barclays_reports.json 與資料庫最新 reports 資料完全同步"""
    try:
        conn = sqlite3.connect(str(SHARED_DB))
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        rows = c.execute(
            "SELECT * FROM reports ORDER BY published_date DESC, report_date DESC"
        ).fetchall()
        themes_rows = c.execute("SELECT * FROM trading_themes").fetchall()
        conn.close()

        items = []
        for r in rows:
            d = dict(r)
            r_id = d["id"]
            d["trading_themes"] = [
                dict(t) for t in themes_rows if t["report_id"] == r_id
            ]
            try:
                d["child_reports"] = json.loads(d.get("child_reports_json") or "[]")
            except Exception:
                d["child_reports"] = []
            items.append(d)

        REPORTS_JSON.parent.mkdir(parents=True, exist_ok=True)
        REPORTS_JSON.write_text(
            json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        print(f"[broker_pipeline] _sync_reports_json warning: {e}")


if __name__ == "__main__":
    print("=== Testing Broker Pipeline Engine ===")
    status = get_pipeline_status()
    print(
        f"Total brokers: {status['total_brokers']}, Active: {status['active_pipelines']}"
    )
    print("Syncing all brokers...")
    sync_res = sync_all_brokers()
    print(
        f"Sync complete. Total added: {sync_res['total_added']}, updated: {sync_res['total_updated']}, pdfs: {sync_res['total_pdf_generated']}"
    )
    new_status = get_pipeline_status()
    for item in new_status["items"]:
        print(
            f" - [{item['short_name']}] Status: {item['status_label']}, Reports: {item['reports_count']}, PDFs: {item['pdf_count']}"
        )
