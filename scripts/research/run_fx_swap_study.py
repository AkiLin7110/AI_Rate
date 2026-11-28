"""Run the adopted five-currency FX swap research method and export evidence."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import importlib.metadata
import importlib.util
import json
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market import fx_swap_event_study as study
from backend.market import fx_swap_research_data as data
from backend.settings import DATABASE_DIR, ROOT, SOURCE_ROOT


def last_complete_ny_day() -> str:
    now = datetime.now(ZoneInfo("America/New_York"))
    day = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def export_csv(filename: Path, rows: list[dict]) -> None:
    if not rows:
        filename.write_text("", encoding="utf-8")
        return
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with filename.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(
            {
                k: (
                    json.dumps(v, ensure_ascii=False)
                    if isinstance(v, (list, dict))
                    else v
                )
                for k, v in row.items()
            }
            for row in rows
        )


def render_report(report: dict, output: Path) -> None:
    def table(rows, columns):
        if not rows:
            return "<p>無可估計結果；請查看資料缺口。</p>"

        def cell(value):
            if value is None:
                return "—"
            if isinstance(value, float):
                return f"{value:.4f}"
            if isinstance(value, (list, dict)):
                return html.escape(json.dumps(value, ensure_ascii=False))
            return html.escape(str(value))

        return (
            "<div class='scroll'><table><thead><tr>"
            + "".join(f"<th>{html.escape(k)}</th>" for k in columns)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>"
                + "".join(f"<td>{cell(r.get(k))}</td>" for k in columns)
                + "</tr>"
                for r in rows
            )
            + "</tbody></table></div>"
        )

    rows = report["study"]["results"]
    contrasts = report["study"]["currency_contrasts"]
    candidates = [
        r
        for r in contrasts
        if r["split"] == "oos_2024_onward"
        and r["fdr_q"] is not None
        and r["sufficient_episodes"]
    ]
    candidates = sorted(candidates, key=lambda r: r["fdr_q"])[:40]
    summary = report["summary"]
    text = """<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>五幣別 FX Swap 策略統計</title><style>
    body{font:15px/1.7 system-ui,sans-serif;color:#173149;background:#f2f5f8;max-width:1200px;margin:32px auto;padding:24px}h1,h2{line-height:1.3}section{background:white;padding:24px;border-radius:12px;margin:20px 0}.note{border-left:5px solid #c17b18;background:#fff7e9;padding:16px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:9px;text-align:left;border-bottom:1px solid #dae2e9;vertical-align:top}th{background:#e8eff5}a{color:#1261a0}code{overflow-wrap:anywhere}li{margin:6px 0}@media print{body{background:white;margin:0;padding:0}.scroll{overflow:visible}section{break-inside:avoid;padding:12px}table{font-size:9px}}
    </style><h1>五幣別 FX Swap 策略統計</h1>"""
    text += f"<p>執行時間 {html.escape(report['created_at_taipei'])}；請求期間 {report['requested_start']} 至 {report['requested_end']}。</p>"
    text += "<div class='note'><strong>本次為有資料限制的事件診斷，沒有已驗證的可成交淨損益。</strong> 真實行情與資料回條已保存；歷史 value dates 缺口以明示的日曆模型做指示性分析，不把模型日期當作 Bloomberg 歷史日期。</div>"
    text += (
        "<section><h2>執行摘要</h2><ul>"
        + "".join(f"<li>{html.escape(v)}</li>" for v in summary)
        + "</ul></section>"
    )
    text += (
        "<section><h2>五幣別樣本</h2>"
        + table(
            report["panel_coverage"],
            ["pair", "tenor", "first", "last", "rows", "bid_ask_rows", "vendor_dates"],
        )
        + "</section>"
    )
    text += (
        "<section><h2>前後兩段重現的候選差異</h2><p>兩段估計同向、兩段 FDR&lt;5%，且兩幣別皆至少8個事件群集。不同持有期的同一現象不是不同獨立策略。</p>"
        + table(
            report["replicated_candidates"],
            [
                "pair",
                "versus",
                "tenor",
                "event",
                "horizon",
                "train_effect_bp",
                "effect_bp",
                "train_fdr_q",
                "fdr_q",
            ],
        )
        + "</section>"
    )
    text += (
        "<section><h2>2024年後驗證樣本：跨幣別係數差異</h2><p>這是重新估計的後段樣本關聯檢驗，不是凍結訓練係數的預測回測。effect_bp 為條件 basis 反應差；不是交易損益或已證實因果。FDR 涵蓋所有可估計的幣別、天期、事件、持有期、樣本切分及係數差異。</p>"
        + table(
            candidates,
            [
                "pair",
                "versus",
                "tenor",
                "event",
                "horizon",
                "effect_bp",
                "ci95",
                "p",
                "fdr_q",
            ],
        )
        + "</section>"
    )
    oos = [
        r
        for r in rows
        if r["split"] == "oos_2024_onward" and r["tenor"] == "1M" and r["horizon"] == 5
    ]
    text += (
        "<section><h2>1M、5 個雙邊銀行營業日反應</h2>"
        + table(
            oos,
            [
                "pair",
                "event",
                "effect_bp",
                "mean_change_bp",
                "median_change_bp",
                "ci95",
                "fdr_q",
                "event_episodes",
                "years",
                "sufficient_episodes",
            ],
        )
        + "</section>"
    )
    text += (
        "<section><h2>尚未通過的交易與因果資料門檻</h2>"
        + table(report["gates"], ["item", "status", "reason"])
        + "</section>"
    )
    text += (
        "<section><h2>方法與限制</h2><ul>"
        + "".join(f"<li>{html.escape(v)}</li>" for v in report["methodology"])
        + "</ul></section>"
    )
    text += "<section><h2>完整輸出</h2><p><a href='report.json'>完整結果與回條摘要</a> · <a href='event_results.csv'>幣別事件係數</a> · <a href='currency_contrasts.csv'>跨幣別係數差異</a> · <a href='panel.csv'>逐日計算</a> · <a href='rolling.csv'>滾動診斷</a></p><p>沒有績效數值的欄位保持空值，不使用假設行情、同日未發布 fixing 或政策利率替代 OIS。</p></section></html>"
    output.write_text(text, encoding="utf-8")


def run_report(
    database: Path, output: Path, start: str, end: str, repetitions: int = 399
) -> dict:
    quotes = data.load_quotes(database)
    quotes = {
        k: {d: v for d, v in values.items() if start <= d <= end}
        for k, values in quotes.items()
    }
    with closing(data.connect(database)) as conn:
        dates = {
            (r["pair"], r["day"], r["tenor"]): (r["near_date"], r["far_date"])
            for r in conn.execute("SELECT * FROM value_dates")
        }
        events = [
            dict(r) for r in conn.execute("SELECT * FROM events ORDER BY event_id")
        ]
    panel, panel_audit = study.build_panel(quotes, dates, events)
    result = study.event_study(panel, repetitions)
    coverage = []
    for pair in study.PAIRS:
        for tenor in data.TENORS:
            selected = [r for r in panel if r["pair"] == pair and r["tenor"] == tenor]
            coverage.append(
                dict(
                    pair=pair,
                    tenor=tenor,
                    first=min((r["day"] for r in selected), default=None),
                    last=max((r["day"] for r in selected), default=None),
                    rows=len(selected),
                    bid_ask_rows=sum(r["spread_pips"] is not None for r in selected),
                    vendor_dates=sum(r["date_source"] == "vendor" for r in selected),
                )
            )
    audit = data.audit(database)
    receipt_path = SOURCE_ROOT / ".runtime/logs/fx-study-metadata.json"
    receipt_data = (
        json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt_path.exists()
        else {}
    )
    scale_receipts = {
        r["security"]: r["fields"]["FWD_SCALE"]
        for r in receipt_data.get("prior_transcript_results", [])
        if "FWD_SCALE" in r.get("fields", {})
    }
    count = sum(
        r["split"] == "oos_2024_onward"
        and r["fdr_q"] is not None
        and r["fdr_q"] < 0.05
        and r["sufficient_episodes"]
        for r in result["currency_contrasts"]
    )
    key_fields = ("pair", "versus", "tenor", "event", "horizon")
    training = {
        tuple(r[k] for k in key_fields): r
        for r in result["currency_contrasts"]
        if r["split"] == "train_2020_2023"
    }
    replicated = []
    for row in result["currency_contrasts"]:
        if row["split"] != "oos_2024_onward":
            continue
        previous = training.get(tuple(row[k] for k in key_fields))
        if (
            previous
            and all(
                r["sufficient_episodes"]
                and r["fdr_q"] is not None
                and r["fdr_q"] < 0.05
                for r in (row, previous)
            )
            and row["effect_bp"] * previous["effect_bp"] > 0
        ):
            replicated.append(
                dict(
                    row,
                    train_effect_bp=previous["effect_bp"],
                    train_fdr_q=previous["fdr_q"],
                    train_ci95=previous["ci95"],
                )
            )
    replicated.sort(key=lambda r: r["fdr_q"])
    gates = [
        dict(
            item="歷史 near/far value dates",
            status=(
                "blocked" if not panel or panel_audit["model_dates"] else "available"
            ),
            reason=f"{panel_audit['model_dates']} 筆仍為 QuantLib 雙邊假日、T+2／EOM 模型；目前 metadata 不會回填歷史。",
        ),
        dict(
            item="同到期 OIS／CSA 折現曲線",
            status="model_only",
            reason="指示性 basis 採短 OIS 單利近似及實際模型日數；尚無逐日、與 FX value dates 完全匹配的 CSA 折現曲線。",
        ),
        dict(
            item="Dealer 可成交 bid/ask 與時間戳",
            status="blocked",
            reason="Bloomberg 日資料即使有 bid/ask，也無 RFQ size、有效期或五幣別一致的可成交時間戳。",
        ),
        dict(
            item="NZD settlement cash／淨注入事件",
            status="blocked",
            reason="RBNZ D12 下載回應 403；總 FX swap 承作量為雙向總額，不能當作有方向淨注入。",
        ),
        dict(
            item="AUD 發債事件可得時間",
            status="blocked",
            reason="現有 Kangaroo 名單有存續與增額發行偏誤，缺歷史 known-at；BIS 季資料公布延遲不能冒充逐日事件。",
        ),
        dict(
            item="GBP／SGD 本地操作事件",
            status="blocked",
            reason="尚無經核實的 BoE QT／MAS 操作逐日事件歷史與可得時間戳。",
        ),
        dict(
            item="實際資金、roll、資本成本及淨 PnL",
            status="blocked_missing_inputs",
            reason="缺原合約殘餘期限曲線、已融資 near-leg 現金帳、成本與避險成交紀錄；不把 basis 變動當作美元損益。",
        ),
    ]
    methods = [
        f"EUR／GBP／AUD／NZD 使用 S/F；USD/SGD 使用 F/S。本次附 {len(scale_receipts)} 個當前 FWD_SCALE 回條：{scale_receipts}。計算以4位點數為模型慣例；非回條涵蓋的天期仍待逐筆核對。",
        "新擷取一律 trading_days_only=True、不補值，保存原請求、時間、雜湊與錯誤；既有歷史另標記原請求未保存。",
        "使用 QuantLib 1.44 的本幣與 USD Settlement 聯合假日日曆，T+2、Modified Following 與 EOM；屬重建模型，非 vendor-confirmed 歷史日期。",
        "每個 1／3／5／10 日目標按該幣別聯合銀行日曆精確前推；若目標報價缺失就剔除，不取下一筆代替。",
        "事件是合約跨月底、季底、年底、6月底、3月底的 premium window，另測美元指數的前60筆樣本標準化正向衝擊（>1σ）。每個 window 只算一次獨立事件。",
        "控制雙邊 OIS 當日變動、美元指數當日變動、VIX、上一已發布日的 SOFR−EFFR 現金利差與其他可識別 turn 控制。SOFR−EFFR 是可得資金代理，不等同 SOFR−IORB。",
        "回歸採幣別截距與事件×幣別交互作用；直接檢驗幣別係數差異。按日期聚合 score，再做 Newey-West（lag≥10）以處理同日跨幣別依賴與重疊持有期。",
        f"配對時間區塊 bootstrap（區塊≥20共同觀測日，{repetitions} 次，固定 seed）；bootstrap 區間為原始事件條件均值，與控制後係數區間分開。",
        "FDR 對全部可估計假說共同調整。<8獨立事件標示樣本不足；不能因連續20個跨年報價就宣稱有20次獨立跨年事件。",
        "2020–2023 為前段樣本，2024起為獨立時間驗證樣本，關聯係數在各段重新估計；這不等於用凍結訓練係數預測。另列滾動年度的原始條件均值方向診斷，只用測試年前資料決定方向，並剔除跨切分邊界的持有期。",
        "外部事件按 event_date 與 available_date 兩者較晚日之後的報價對齊，保留 value 正負與幅度；係數單位為每一輸入單位的 bp。相鄰非零 pulse 合併成保守的事件群集數，不把多個ID當成完全獨立事件。",
        "Daily Bloomberg close 時區未完全核實；本分析為收盤條件關聯，不能當作同時可執行套利或因果衝擊估計。",
        "不合併 LIBOR 與 SOFR 的 CCS 序列；ASKB 的 *BS1 不能作為3M通用代碼。這次研究直接由 FX swap／OIS 建立比較指標。",
    ]
    report = dict(
        created_at=datetime.now(timezone.utc).isoformat(),
        created_at_taipei=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        requested_start=start,
        requested_end=end,
        status=(
            "executed_with_data_limitations" if panel else "blocked_no_complete_panel"
        ),
        net_pnl_status="blocked_missing_inputs",
        summary=[
            f"逐日 panel 共 {len(panel):,} 筆；完成 {len(result['results']):,} 個幣別事件估計及 {len(result['currency_contrasts']):,} 個直接幣別對比。",
            f"2024年後驗證樣本 FDR<5%、且兩幣別皆至少8個事件群集的係數對比：{count} 項；仍須通過日期／曲線及執行成本門檻。",
            f"前後兩段同向、兩段 FDR<5% 且群集數足夠的對比：{len(replicated)} 項。不同持有期的相同現象不可視為不同獨立策略。",
            "未宣稱任何已驗證的淨獲利策略；勝率、Sharpe、最大回撤、淨損益及損益兩平成本保持未計算。",
        ],
        panel_coverage=coverage,
        panel_audit=panel_audit,
        data_audit=audit,
        gates=gates,
        methodology=methods,
        study=result,
        replicated_candidates=replicated,
        performance=dict(
            trades=None,
            mean_net_pnl=None,
            median_net_pnl=None,
            win_rate=None,
            sharpe=None,
            max_drawdown=None,
            break_even_cost=None,
            concurrent_principal=None,
        ),
        packages={
            name: importlib.metadata.version(name)
            for name in ("numpy", "scipy", "QuantLib")
        },
        code_sha256={
            str(p.relative_to(SOURCE_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                SOURCE_ROOT / "backend/market/fx_swap_event_study.py",
                SOURCE_ROOT / "backend/market/fx_swap_research_data.py",
                SOURCE_ROOT / "scripts/research/run_fx_swap_study.py",
            )
        },
        input_sha256=hashlib.sha256(
            json.dumps(
                {
                    "quotes": sorted(
                        (ticker, field, day, value)
                        for (ticker, field), values in quotes.items()
                        for day, value in values.items()
                    ),
                    "value_dates": sorted(
                        (*key, *value) for key, value in dates.items()
                    ),
                    "events": events,
                },
                sort_keys=True,
                allow_nan=False,
            ).encode()
        ).hexdigest(),
    )
    if receipt_data:
        report["current_reference_receipt"] = receipt_data
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    export_csv(output / "panel.csv", panel)
    export_csv(output / "event_results.csv", result["results"])
    export_csv(output / "currency_contrasts.csv", result["currency_contrasts"])
    export_csv(output / "rolling.csv", result["rolling_diagnostics"])
    export_csv(output / "replicated_candidates.csv", replicated)
    render_report(report, output / "report.html")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("capture", "audit", "run", "import-dates", "import-events")
    )
    parser.add_argument("--database", type=Path, default=data.DEFAULT_DATABASE)
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default=last_complete_ny_day())
    parser.add_argument(
        "--output", type=Path, default=ROOT / "docs/research/fx-swap-five-pairs"
    )
    parser.add_argument("--file", type=Path)
    parser.add_argument("--seed-saved", action="store_true")
    parser.add_argument("--bootstrap", type=int, default=399)
    args = parser.parse_args(argv)
    try:
        first, last = date.fromisoformat(args.start), date.fromisoformat(args.end)
        if first > last:
            raise ValueError("start is after end")
    except ValueError as exc:
        parser.error(f"Invalid study dates: {exc}")
    if args.command == "run":
        missing = [
            module
            for module in ("numpy", "scipy", "QuantLib")
            if importlib.util.find_spec(module) is None
        ]
        if missing:
            parser.error(
                "Install requirements-research.txt before running analysis: "
                + ", ".join(missing)
            )
    if not 99 <= args.bootstrap <= 9999:
        parser.error("--bootstrap must be 99..9999")
    if args.output.resolve().is_relative_to(
        SOURCE_ROOT.resolve()
    ) and not args.output.resolve().is_relative_to(
        (SOURCE_ROOT / ".runtime").resolve()
    ):
        parser.error(
            "Licensed outputs must be under .runtime or outside the repository"
        )
    if args.command.startswith("import-"):
        if not args.file:
            parser.error("--file is required")
        result = dict(
            imported=data.import_csv(
                args.database, args.file, args.command.removeprefix("import-")
            )
        )
    elif args.command == "capture":
        result = data.capture(
            args.database,
            args.start,
            args.end,
            progress=lambda r: print(json.dumps(r, ensure_ascii=False), flush=True),
        )
    elif args.command == "audit":
        result = data.audit(args.database)
    else:
        if args.seed_saved:
            data.seed_saved(
                args.database,
                [
                    DATABASE_DIR / "fx_liquidity_monitor.sqlite3",
                    DATABASE_DIR / "aud_issuance_flow.sqlite3",
                ],
            )
        report = run_report(
            args.database, args.output, args.start, args.end, args.bootstrap
        )
        result = dict(
            status=report["status"],
            summary=report["summary"],
            output=str(args.output / "report.html"),
            net_pnl_status=report["net_pnl_status"],
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
