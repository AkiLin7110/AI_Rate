"""Capture bounded date probes and publish the three-level evidence matrix."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market import fx_swap_aud_events as aud
from backend.market import fx_swap_local_operations as local_ops
from backend.market import fx_swap_nzd as nzd
from backend.market import fx_swap_research_data as data
from backend.market import fx_swap_verification as verification
from backend.settings import DATABASE_DIR, ROOT, SOURCE_ROOT
from scripts.research.run_fx_swap_study import (
    export_csv,
    render_aud_method,
    render_curve_method,
    render_execution_method,
    render_local_operations,
    render_nzd_method,
    render_pnl_method,
    render_spread_cost_method,
)
from scripts.research.run_fx_swap_study import (
    render_report as render_study_report,
)


def render_report(report: dict, path: Path):
    labels = dict(
        item="核實項目",
        data_status="資料已核實",
        trade_status="扣成本交易成立",
        causal_status="因果解釋成立",
        evidence="本輪證據",
        missing="尚缺證據",
        finding="核實發現",
        scope="適用範圍",
        evidence_files="原始回條",
    )

    def cell(row, key):
        value = row.get(key, "")
        if key == "evidence_files":
            return "<br>".join(
                f"<a href='evidence/{html.escape(name, quote=True)}'>{html.escape(name)}</a>"
                for name in value
            )
        return html.escape(str(value))

    def table(rows, columns):
        return (
            "<div class='scroll'><table><tr>"
            + "".join(f"<th>{html.escape(labels.get(k,k))}</th>" for k in columns)
            + "</tr>"
            + "".join(
                "<tr>" + "".join(f"<td>{cell(r,k)}</td>" for k in columns) + "</tr>"
                for r in rows
            )
            + "</table></div>"
        )

    text = """<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>FX Swap 核實證據</title><style>body{font:16px/1.7 system-ui;background:#f3f6f9;color:#183249;max-width:1200px;margin:24px auto;padding:20px}section{background:white;padding:22px;margin:20px 0;border-radius:12px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;min-width:1100px;font-size:13px}td,th{padding:10px;text-align:left;border-bottom:1px solid #dbe2e8;vertical-align:top}th{background:#e9f0f6}.note{border-left:5px solid #b97a1b;padding:16px;background:#fff8e8}code{overflow-wrap:anywhere}</style><h1>FX Swap 核實證據</h1>"""
    warning = (
        "成交與成本依使用者指示作情境估算；原合約毛損益、日期及曲線仍有缺口，沒有已證實的淨獲利或因果效果。"
        if report.get("cost_assumption", {}).get("enabled")
        else "歷史存檔日期、CSA曲線及真實成交成本尚未齊備。扣成本交易與因果解釋皆未成立；沒有計算可成交淨收益。"
    )
    text += (
        "<p>"
        + html.escape(report["created_at"])
        + "</p><div class='note'>"
        + warning
        + "</div>"
    )
    text += (
        "<section><h2>逐項證據與三層狀態</h2>"
        + "<p>本頁保留實際資料／交易／因果核實狀態；有明示假設的逐筆美元PnL與績效另見<a href='report.html#monetary-backtest'>原頁模型回測</a>，不以模型數字取代實際成交及CSA對帳。</p>"
        + table(
            report["matrix"],
            [
                "item",
                "data_status",
                "trade_status",
                "causal_status",
                "evidence",
                "missing",
                "evidence_files",
            ],
        )
        + "</section>"
    )
    text += (
        "<section><h2>已核實的發現及適用範圍</h2>"
        + table(report["verified_findings"], ["finding", "scope", "evidence_files"])
        + "</section>"
    )
    text += "<section>" + render_curve_method(report) + "</section>"
    text += "<section>" + render_execution_method(report) + "</section>"
    text += "<section>" + render_spread_cost_method(report) + "</section>"
    text += "<section>" + render_nzd_method(report) + "</section>"
    text += "<section>" + render_aud_method(report) + "</section>"
    text += "<section>" + render_local_operations(report) + "</section>"
    text += "<section>" + render_pnl_method(report) + "</section>"
    rows = report["date_comparison"]["rows"]
    text += f"<section><h2>Bloomberg回溯日期計算</h2><p>共{len(rows)}筆。這些是指定reference date的回算結果，並非當年存檔。模型不一致{sum(not r['matches_model'] for r in rows)}筆。</p>"
    text += (
        table(
            rows,
            [
                "pair",
                "day",
                "tenor",
                "near",
                "far",
                "model_near",
                "model_far",
                "matches_model",
            ],
        )
        + "</section>"
    )
    text += "<section><h2>EUR候選交易帳</h2><p>比較係數不是交易。"
    text += (
        "成交採使用者授權假設；候選尚缺抵押、曲線及原合約毛損益。成本已改採價差估算，net PnL保持空值。"
        if report.get("cost_assumption", {}).get("enabled")
        else (
            "成交採使用者授權假設；候選尚缺抵押、曲線、融資及成本輸入，net PnL保持空值。"
            if report.get("execution_assumption", {}).get("enabled")
            else "候選尚缺執行、抵押、曲線、融資及成本證據，net PnL保持空值。"
        )
    )
    text += "</p>"
    text += (
        table(
            report["eur_candidates"],
            [
                "candidate_id",
                "versus",
                "tenor",
                "event",
                "horizon",
                "effect_bp",
                "ledger_status",
            ],
        )
        + "</section>"
    )
    text += (
        "<section><h2>待完成的因果檢查</h2><ul>"
        + "".join("<li>" + html.escape(t) + "</li>" for t in report["causal_checks"])
        + "</ul></section>"
    )
    text += (
        "<section><h2>官方定義來源</h2><ul>"
        + "".join(
            f"<li><a href='{html.escape(r['source_url'],quote=True)}'>{html.escape(r['id'])}</a>：{html.escape('; '.join(r['facts']))}</li>"
            for r in report["definition_sources"]
        )
        + "</ul></section>"
    )
    text += "<p><a href='verification.json'>完整回條索引與雜湊</a> · <a href='date-comparison.csv'>日期比對</a> · <a href='eur-ledger.csv'>EUR候選與缺口</a> · <a href='report.html'>原事件研究</a></p></html>"
    path.write_text(text, encoding="utf-8")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "command",
        choices=("dates", "curves", "nzd", "aud", "operations", "costs", "report"),
    )
    p.add_argument("--boe-file", type=Path)
    p.add_argument("--mas-file", type=Path)
    p.add_argument(
        "--as-of", default=datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    )
    p.add_argument(
        "--aud-database", type=Path, default=DATABASE_DIR / "aud_issuance_flow.sqlite3"
    )
    p.add_argument("--d12-file", type=Path)
    p.add_argument("--d10-file", type=Path)
    p.add_argument("--database", type=Path, default=data.DEFAULT_DATABASE)
    p.add_argument(
        "--receipts", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-verification"
    )
    p.add_argument(
        "--output", type=Path, default=ROOT / "docs/research/fx-swap-five-pairs"
    )
    args = p.parse_args(argv)
    for path in (args.output, args.receipts):
        if path.resolve().is_relative_to(
            SOURCE_ROOT
        ) and not path.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
            p.error("Evidence outputs must be under .runtime or outside the repository")
    if args.command == "operations":
        if args.boe_file is None or args.mas_file is None:
            p.error(
                "operations requires --boe-file and --mas-file from official downloads"
            )
        result = local_ops.import_sources(
            args.receipts,
            args.boe_file,
            args.mas_file,
            data.load_quotes(args.database),
            args.as_of,
        )
        print(
            json.dumps(local_ops.summary(result), ensure_ascii=False, allow_nan=False)
        )
    elif args.command == "aud":
        result = aud.capture(
            args.receipts, args.aud_database, data.load_quotes(args.database)
        )
        print(json.dumps(aud.summary(result), ensure_ascii=False, allow_nan=False))
    elif args.command == "costs":
        args.receipts.mkdir(parents=True, exist_ok=True)
        receipt = dict(
            enabled=True,
            source="user_request",
            assumption="round_trip_bid_ask_spread_only",
            confirmed_at=datetime.now(timezone.utc).isoformat(),
        )
        (args.receipts / "cost-assumption.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(receipt))
    elif args.command == "dates":
        result = verification.capture_dates(
            args.receipts, progress=lambda r: print(json.dumps(r), flush=True)
        )
        print(
            json.dumps(
                dict(
                    rows=len(result["rows"]),
                    errors=len(result["errors"]),
                    model_mismatches=result["model_mismatches"],
                )
            )
        )
    elif args.command == "curves":
        result = verification.capture_curves(
            args.receipts, progress=lambda r: print(json.dumps(r), flush=True)
        )
        print(
            json.dumps(
                dict(nodes=len(result["rows"]), failures=len(result["failures"]))
            )
        )
    elif args.command == "nzd":
        if args.d12_file is None or args.d10_file is None:
            p.error(
                "nzd requires --d12-file and --d10-file from official RBNZ downloads"
            )
        result = nzd.import_workbooks(args.receipts, args.d12_file, args.d10_file)
        print(json.dumps(nzd.summary(result), ensure_ascii=False, allow_nan=False))
    else:
        source = args.output / "report.json"
        if not source.is_file():
            p.error("Run the event study first; no source report exists")
        result = verification.build_verification(
            args.database, args.receipts, json.loads(source.read_text())
        )
        result["source_report_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
        result["code_sha256"] = {
            str(path.relative_to(SOURCE_ROOT)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in [
                SOURCE_ROOT / "backend/market/fx_swap_verification.py",
                SOURCE_ROOT / "backend/market/fx_swap_curves.py",
                SOURCE_ROOT / "backend/market/fx_swap_costs.py",
                SOURCE_ROOT / "backend/market/fx_swap_aud_events.py",
                SOURCE_ROOT / "backend/market/fx_swap_local_operations.py",
                SOURCE_ROOT / "backend/market/fx_swap_pnl.py",
                SOURCE_ROOT / "backend/market/fx_swap_execution.py",
                SOURCE_ROOT / "backend/market/fx_swap_nzd.py",
                SOURCE_ROOT / "backend/market/bloomberg_verification_worker.ps1",
                SOURCE_ROOT / "backend/market/bloomberg_parallels.py",
                SOURCE_ROOT / "scripts/research/verify_fx_swap.py",
                SOURCE_ROOT / "scripts/research/run_fx_swap_study.py",
            ]
        }
        evidence_output = args.output / "evidence"
        evidence_output.mkdir(exist_ok=True)
        for artifact in result["evidence_artifacts"]:
            (evidence_output / artifact["file"]).parent.mkdir(
                parents=True, exist_ok=True
            )
            shutil.copy2(
                args.receipts / artifact["file"], evidence_output / artifact["file"]
            )
        (args.output / "verification.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        export_csv(
            args.output / "date-comparison.csv", result["date_comparison"]["rows"]
        )
        export_csv(args.output / "eur-ledger.csv", result["eur_candidates"])
        export_csv(
            args.output / "curve-samples.csv", result["curve_samples"].get("rows", [])
        )
        export_csv(args.output / "matched-curves.csv", result["matched_curves"]["rows"])
        export_csv(args.output / "curve-gaps.csv", result["matched_curves"]["gaps"])
        export_csv(args.output / "assumed-fills.csv", result["assumed_fills"]["rows"])
        export_csv(args.output / "execution-gaps.csv", result["assumed_fills"]["gaps"])
        export_csv(args.output / "spread-costs.csv", result["spread_costs"]["rows"])
        export_csv(
            args.output / "spread-cost-summary.csv", result["spread_costs"]["summary"]
        )
        export_csv(args.output / "spread-cost-gaps.csv", result["spread_costs"]["gaps"])
        (args.output / "cost-assumption.json").write_text(
            json.dumps(result["cost_assumption"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        aud_data = aud.load_evidence(args.receipts)
        local_data = local_ops.load_evidence(args.receipts)
        for name, key in (
            ("local-operation-events.csv", "events"),
            ("local-operation-cashflows.csv", "cashflows"),
            ("local-operation-daily.csv", "daily_cashflows"),
            ("local-operation-gaps.csv", "gaps"),
            ("boe-sales-operations.csv", "boe_operations"),
            ("mas-bills.csv", "mas_bills"),
        ):
            export_csv(args.output / name, local_data.get(key, []))
        for name, key in (
            ("aud-events.csv", "events"),
            ("aud-security-events.csv", "security_events"),
            ("aud-event-gaps.csv", "gaps"),
        ):
            export_csv(args.output / name, aud_data.get(key, []))
        nzd_data = nzd.load_evidence(args.receipts)
        for name, rows in (
            ("nzd-daily.csv", nzd_data.get("daily", [])),
            ("nzd-monthly.csv", nzd_data.get("monthly", [])),
            ("nzd-srf-principal.csv", nzd_data.get("srf_principal_flows", [])),
            (
                "nzd-reconciliation.csv",
                nzd_data.get("audit", {}).get("monthly_cash_reconciliation", []),
            ),
            (
                "nzd-calendar-differences.csv",
                nzd_data.get("audit", {}).get("daily_calendar_differences", []),
            ),
        ):
            export_csv(args.output / name, rows)
        (args.output / "execution-assumption.json").write_text(
            json.dumps(result["execution_assumption"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (args.output / "csa-scenario.json").write_text(
            json.dumps(result["csa_scenario"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        render_report(result, args.output / "verification.html")
        render_study_report(json.loads(source.read_text()), args.output / "report.html")
        print(
            json.dumps(
                dict(
                    output=str(args.output / "verification.html"),
                    data_verified=result["data_verified"],
                    net_trade_established=result["net_trade_established"],
                    causal_explanation_established=result[
                        "causal_explanation_established"
                    ],
                )
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
