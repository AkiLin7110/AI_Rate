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


def gate_snapshot(report_path: Path) -> tuple[dict | None, str]:
    """Use later evidence only when it belongs to this exact calculation report."""
    path = report_path.with_name("verification.json")
    if not path.is_file():
        return None, "尚未載入後續核實回條；以下保留原研究的資料限制。"
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        source_hash = hashlib.sha256(report_path.read_bytes()).hexdigest()
        if snapshot.get("source_report_sha256") != source_hash:
            return (
                None,
                "核實回條與本次研究版本不一致，未套用舊核實狀態；請重新產生核實報告。",
            )
        stamp = snapshot.get("created_at")
        if stamp:
            timestamp = datetime.fromisoformat(stamp)
            if timestamp.tzinfo is None:
                raise ValueError("Verification timestamp requires a timezone")
            stamp = timestamp.astimezone(ZoneInfo("Asia/Taipei")).strftime(
                "%Y/%m/%d %H:%M（台北）"
            )
        return snapshot, "核實更新時間：" + str(stamp or "未記錄")
    except (OSError, ValueError, TypeError, AttributeError):
        return None, "核實回條無法核對，未套用其狀態；請重新產生核實報告。"


def backtest_snapshot(report_path: Path) -> tuple[dict | None, str]:
    path = report_path.with_name("backtest.json")
    if not path.is_file():
        return None, "尚無逐筆貨幣模型回測輸出。"

    def digest(filename):
        checksum = hashlib.sha256()
        with filename.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        return checksum.hexdigest()

    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        expected = {
            "backend/market/fx_swap_backtest.py",
            "scripts/research/backtest_fx_swap.py",
            "backend/market/fx_swap_execution.py",
            "backend/market/fx_swap_event_study.py",
            "backend/market/fx_liquidity_monitor.py",
            "backend/market/fx_swap_costs.py",
        }
        if (
            snapshot.get("schema_version") != 1
            or snapshot.get("source_report_sha256") != digest(report_path)
            or set(snapshot.get("code_sha256", {})) != expected
            or snapshot.get("packages", {}).get("QuantLib")
            != importlib.metadata.version("QuantLib")
            or any(
                digest(SOURCE_ROOT / name) != value
                for name, value in snapshot["code_sha256"].items()
            )
        ):
            return None, "模型回測與原統計或程式版本不一致，未套用績效；請重跑回測。"
        for row in snapshot["files"]:
            name = row["file"]
            if (
                Path(name).name != name
                or not name.startswith("backtest-")
                or digest(path.parent / name) != row["sha256"]
            ):
                return None, "模型回測明細雜湊不符，未套用績效。"
        return snapshot, "已載入逐筆貨幣模型回測；成交與CSA仍為研究假設。"
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None, "模型回測回條無法核對，未套用績效。"


def render_model_backtest(snapshot: dict | None, note: str) -> str:
    if not snapshot:
        return (
            "<section id='monetary-backtest'><h2>逐筆貨幣損益回測</h2><p>"
            + html.escape(note)
            + "</p></section>"
        )
    assumptions = snapshot["assumptions"]
    baseline = [
        r
        for r in snapshot["summary"]
        if r["spread_multiplier"] == 1 and r["stub_shift_bp"] == 0
    ]
    baseline.sort(
        key=lambda r: (
            r["role"] != "post_selection_exploratory_RV",
            r["strategy"],
            r["horizon"],
        )
    )

    def number(value, digits=2):
        return "—" if value is None else f"{value:,.{digits}f}"

    def table(headers, rows):
        return (
            "<div class='scroll'><table><tr>"
            + "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
            + "</tr>"
            + "".join(
                "<tr>"
                + "".join(f"<td>{html.escape(str(c))}</td>" for c in row)
                + "</tr>"
                for row in rows
            )
            + "</table></div>"
        )

    text = f"""<section id='monetary-backtest'><h2>已執行：逐筆貨幣損益模型回測</h2>
    <p>模型回測更新時間：{html.escape(snapshot['created_at_taipei'])}。交易期間{assumptions['start']}至{assumptions['end']}，方向訓練截至{assumptions['training_end']}。每腿入場USD等值本金{number(assumptions['notional_usd_per_leg'])}，每個策略／情境各用{number(assumptions['initial_research_capital_usd'])} USD正研究資本，並非把所有情境合成一個投資組合。</p>
    <p><strong>本次已產生交易明細、原合約現金流、逐日NAV及扣價差美元PnL。</strong>這是有明示假設的探索性模型回測，未核實CSA、獨立估值或真實成交。原研究的真實淨交易／因果判定不因模型有數字而升級。</p>
    <p>包括五幣別固定方向月底參考交易（買本幣Near／賣本幣Far）及三組EUR相對價值候選，皆測1／3／5／10個共同銀行營業日；{len(baseline)}個基準策略／持有期組合，再列1／2／3倍價差及本幣cash→spot短端basis ±25bp模型敏感度。情境重複交易不是新增獨立事件，GBP／SGD參考交易也不是已通過統計篩選的策略。</p>
    <p><strong>避免前視：</strong>入場為日曆上首次進入跨月底／季底視窗的收盤，事件先由日曆決定，採已授權共同報價快照假設；不先看出場是否缺價。RV方向只用2020–2023係數符號，不使用混入後段檢驗的全域FDR。但這三組候選本身曾用後段資料挑選，因此不能宣稱乾淨樣本外績效。</p>
    <p><strong>估值與融資：</strong>原Near／Far固定，同日forward points按實際目標日期插值；超出已報價遠端覆蓋就列缺口。ON／TN補抓失敗，cash→spot採OIS/CIP模型，未冒充歷史短端成交價。短OIS par報價當短端零息／現金融資代理，同日缺1W時才用1M／3M並標記（SGD使用SORA 1M）；沒有跨日期補值。兩幣現金帳依實際日曆天數計息，USD/SGD反向換算後統一為USD。</p>
    <p><strong>成本與續作：</strong>入場／續作價差已嵌入Far金額；退出依原剩餘日期作假設現金closeout，按同日淨額後的外幣風險計退出價差，不重扣費用。10日持有以新1W的Near接原Far，原合約到期現金流只入帳一次。只估swap points價差；spot額外價差、其他費用及內部資本計價排除。融資代理計息及roll現金流屬毛損益組成，沒有再另扣同名費用。</p>
    <p>USD現金／SOFR理想化VM假設下，抵押利息與同基準融資視為抵銷；未另建VM／IM保證金容量帳，也未對OIS與殘餘利息FX風險做額外避險。RV是入場USD等名目額配對，並非DV01中性。這些模型限制須與真實交易回測分開。</p>
    <h3>基準價差、短端basis位移0：完整結果</h3><p>總淨PnL包含期末未平倉的假設清算MTM；平均／勝率／信賴區間僅用已平倉交易。Sharpe由含空倉日及同策略重疊部位的逐日NAV報酬計算，年化252、比較基準為0，並非扣除無風險利率的基金Sharpe；空置研究資本不計息，不能與其他資本設定直接比較。缺估值或NAV非正時不輸出正常Sharpe／回撤。</p>"""
    rows = []
    for r in baseline:
        ci = r["mean_closed_net_ci95_usd"]
        rows.append(
            [
                r["strategy"],
                r["horizon"],
                f"{r['closed_trades']}／{r['open_trades']}",
                f"{r['rejected_entries']}／{r['blocked_after_entry']}",
                number(r["total_net_pnl_usd"]),
                number(r["mean_closed_net_pnl_usd"]),
                "—" if ci is None else f"[{number(ci[0])}, {number(ci[1])}]",
                number(
                    (
                        None
                        if r["closed_win_rate"] is None
                        else r["closed_win_rate"] * 100
                    ),
                    1,
                ),
                number(r["daily_nav_sharpe_252"], 3),
                number(r["max_drawdown_pct"], 5),
                number(r["max_concurrent_reference_notional_usd"], 0),
                number(r["closed_break_even_cost_budget_per_trade_usd"]),
            ]
        )
    text += table(
        [
            "策略",
            "持有日",
            "已平／未平",
            "入場拒絕／入場後缺口",
            "總淨PnL USD",
            "平均已平淨PnL USD",
            "平均95%區間 USD",
            "已平勝率%",
            "逐日Sharpe",
            "最大回撤%",
            "最大同時參考本金 USD",
            "每筆損益兩平成本預算 USD",
        ],
        rows,
    )
    text += "<p>均值95%區間使用399次、連續3事件區塊重抽樣，樣本少於8筆不估計。這是探索性區間，未對本次大量績效比較另作FDR。損益兩平成本預算是已平毛利可承受的總美元價差成本／筆數，毛利不正則留空，不是精確可成交價差倍數。</p><h3>EUR候選：價差及短端模型敏感度</h3>"
    indexed = {
        (r["strategy"], r["horizon"], r["spread_multiplier"], r["stub_shift_bp"]): r
        for r in snapshot["summary"]
    }
    rv_baseline = [r for r in baseline if r["role"] == "post_selection_exploratory_RV"]
    positive = sum(
        r["total_net_pnl_usd"] is not None and r["total_net_pnl_usd"] > 0
        for r in rv_baseline
    )
    all_positive = 0
    for r in rv_baseline:
        scenarios = [
            s
            for s in snapshot["summary"]
            if s["strategy"] == r["strategy"] and s["horizon"] == r["horizon"]
        ]
        all_positive += bool(scenarios) and all(
            s["complete_nav"]
            and s["total_net_pnl_usd"] is not None
            and s["total_net_pnl_usd"] > 0
            for s in scenarios
        )
    text += f"<p><strong>本輪結果：</strong>{len(rv_baseline)}個EUR相對價值候選／持有期基準組合中，{positive}個總淨PnL為正；在本輪全部價差與短端情境均為正的有{all_positive}個。這是描述性比較，組合彼此相關，不代表新增獨立證據或已通過績效多重檢定。</p>"
    sensitivity = []
    for r in baseline:
        if r["role"] != "post_selection_exploratory_RV":
            continue
        vals = [
            indexed.get((r["strategy"], r["horizon"], m, s), {}).get(
                "total_net_pnl_usd"
            )
            for m, s in ((1, 0), (2, 0), (3, 0), (1, -25), (1, 25))
        ]
        sensitivity.append([r["strategy"], r["horizon"], *[number(v) for v in vals]])
    text += table(
        [
            "策略",
            "持有日",
            "基準淨PnL USD",
            "2倍價差",
            "3倍價差",
            "短端basis−25bp",
            "短端basis+25bp",
        ],
        sensitivity,
    )
    annual = [
        r
        for r in snapshot.get("annual", [])
        if r["spread_multiplier"] == 1
        and r["stub_shift_bp"] == 0
        and r["strategy"].startswith("rv_")
    ]
    if annual:
        text += "<details><summary><strong>EUR候選逐年PnL（固定2023年底方向，沒有逐年重新挑選）</strong></summary><p>各年以前年末NAV接續，包含跨年未平倉MTM；2026為截至研究截止日的部分年度。</p>"
        text += table(
            ["策略", "持有日", "年度", "淨PnL USD"],
            [
                [r["strategy"], r["horizon"], r["year"], number(r["net_pnl_usd"])]
                for r in annual
            ],
        )
        text += "</details>"
    text += "<p><a href='backtest.json'>模型假設與版本回條</a> · <a href='backtest-summary.csv'>全部情境績效</a> · <a href='backtest-annual.csv'>逐年NAV損益</a> · <a href='backtest-trades.csv'>逐筆交易</a> · <a href='backtest-daily.csv'>逐日NAV及本金</a> · <a href='backtest-contracts.csv'>原合約與續作合約</a> · <a href='backtest-ledger.csv'>現金流、融資與估值拆解</a> · <a href='backtest-gaps.csv'>拒絕及缺口</a> · <a href='backtest-input-quotes.csv'>定版輸入行情</a> · <a href='backtest-date-overrides.csv'>日期核實樣本</a></p></section>"
    return text


def present_gates(report: dict, snapshot: dict | None) -> list[dict]:
    gates = [dict(row) for row in report["gates"]]
    if not snapshot:
        return gates
    dates = snapshot.get("date_comparison", {})
    date_rows = dates.get("rows", [])
    curves = snapshot.get("curve_samples", {}).get("rows", [])
    matched = snapshot.get("matched_curves", {})
    contracts = snapshot.get("contract_status", {})
    execution_assumption = snapshot.get("execution_assumption", {})
    nzd_research = snapshot.get("nzd_research", {})
    cost_assumption = snapshot.get("cost_assumption", {})
    aud_research = snapshot.get("aud_research", {})
    local_ops = snapshot.get("local_operations", {})
    for row in gates:
        if row["item"] == "歷史 near/far value dates" and date_rows:
            mismatches = sum(not r["matches_model"] for r in date_rows)
            row.update(
                status="部分核實（回溯日期樣本）",
                reason=(
                    f"已核對{len(date_rows)}組Bloomberg回溯near／far，模型差異{mismatches}組、缺失{len(dates.get('errors',[]))}組。"
                    f"原研究仍有{report['panel_audit']['model_dates']:,}筆使用日曆模型；抽樣未替代全期間日期，也不是當年成交存檔。"
                ),
            )
        elif row["item"] == "同到期 OIS／CSA 折現曲線" and curves:
            row.update(
                status=(
                    "部分核實（日期配對／CSA情境試算）"
                    if matched.get("matched")
                    else "部分核實（歷史OIS樣本）"
                ),
                reason=(
                    f"已取得EUR／USD合計{len(curves):,}筆歷史獨立OIS曲線節點；"
                    + (
                        f"{matched['matched']}組已配對near→far折現比率，另{matched['blocked']}組缺資料；USD現金／SOFR為試算假設。"
                        if matched.get("matched")
                        else ""
                    )
                    + "尚缺全期間覆蓋、同步報價、實際CSA條款及獨立估值對帳。"
                ),
            )
        elif row[
            "item"
        ] == "Dealer 可成交 bid/ask 與時間戳" and execution_assumption.get("enabled"):
            row.update(
                status="研究假設通過（按bid／ask全額成交）",
                reason="依使用者指示，基準情境預設全額成交、拒單率0、額外滑價0，日報價視為共同快照。RFQ規模、有效期及接受紀錄不再作本輪研究阻擋；缺價或倒掛報價仍不填造。真實成交保持未核實，另列1／2／3倍價差敏感度。",
            )
        elif row["item"] == "NZD settlement cash／淨注入事件" and nzd_research:
            row.update(
                status="部分核實（日／月歷史檔已取得）",
                reason=f"已經官方瀏覽器下載取得D12日資料{nzd_research['daily_rows']:,}筆及D10月資料{nzd_research['monthly_rows']}筆，保留雜湊及來源位置。D12總FX swaps仍為雙向總額；D10有淨方向但屬月頻。歷史發布時刻、日頻FX淨交割方向及跨來源差異仍待核實。",
            )
        elif row["item"] == "實際資金、roll、資本成本及淨 PnL" and cost_assumption.get(
            "enabled"
        ):
            samples = snapshot.get("spread_costs", {})
            row.update(
                status="已採買賣價差估算；原合約貨幣PnL仍待輸入",
                reason=f"依使用者指示，只估進出場買賣價差，已有{samples.get('baseline_samples', 0)}組基準成本及2／3倍價差情境，其他費率不納入初步成本估算。原Far／估值日期、兩幣現金帳、期初帳面值及避免重複扣費的程式檢查已建立，內部資本另列；仍缺實際原合約與完整曲線對帳，經核實淨PnL留空。逐筆模型回測另列，不自動提升真實交易判定。",
            )
        elif row["item"] == "AUD 發債事件可得時間" and aud_research:
            row.update(
                status="可得時間採發債日收盤假設；部分宇宙事件已整理",
                reason=f"依使用者指示，發債日收盤視為已知，從嚴使用日期晚於發債日的第一筆AUD報價。名單{aud_research['source_rows']}筆中{aud_research['aligned_securities']}筆對齊為{aud_research['binary_events']}個二元事件，不回填當前金額。已到期／離開指數與逐次增額仍未補齊，實際換匯方向未核實。",
            )
        elif row["item"] == "GBP／SGD 本地操作事件" and local_ops:
            row.update(
                status="官方逐筆日期已取得；階段與限定工具現金流已拆分",
                reason=f"BoE {local_ops['boe_operations']}次銷售操作分交易結果／交割；MAS {local_ops['mas_bills']}筆票券分拍賣／發行／到期，另合併同日票券現金流代理。逐筆公告及精確發布時刻未齊備，未把票券淨額當作MAS FX swap或全系統淨注入；GBP repo／LDI仍待識別。",
            )
    if contracts:
        signed = (
            contracts.get("isda_signed") is True and contracts.get("csa_signed") is True
        )
        gates.insert(
            2,
            dict(
                item="ISDA／CSA簽署與估值條款",
                status="已簽署；估值條款待核實" if signed else "簽署與條款待核實",
                reason=(
                    "已確認簽署ISDA及CSA；抵押幣別／資產、抵押利息、補繳規則、門檻及適用交易範圍待查。"
                    if signed
                    else "尚未取得完整簽署狀態及估值條款。"
                )
                + "簽署確認不會自動升級為已驗證淨交易收益。",
            ),
        )
    return gates


def research_overview(report: dict, snapshot: dict | None) -> dict:
    """Summarize stored estimates and matching evidence without changing either."""
    contrasts = report["study"]["currency_contrasts"]
    qualified = [
        row
        for row in contrasts
        if row["split"] == "oos_2024_onward"
        and row["fdr_q"] is not None
        and row["fdr_q"] < 0.05
        and row["sufficient_episodes"]
    ]
    grouped = {}
    for row in report["replicated_candidates"]:
        key = tuple(row[k] for k in ("pair", "versus", "tenor", "event"))
        grouped.setdefault(key, []).append(row)
    families = []
    for key, rows in sorted(grouped.items()):
        representative = min(
            rows, key=lambda row: (row["horizon"] != 5, row["horizon"])
        )
        families.append(
            dict(
                比較=f"{key[0]} 相對 {key[1]}",
                天期=key[2],
                事件={"month_turn": "跨月底視窗", "quarter_turn": "跨季底視窗"}.get(
                    key[3], key[3]
                ),
                重現反應日數="／".join(
                    str(h) for h in sorted({r["horizon"] for r in rows})
                ),
                示範反應日數=representative["horizon"],
                後段係數差bp=representative["effect_bp"],
                後段95信賴區間bp="["
                + ", ".join(f"{x:.2f}" for x in representative["ci95"])
                + "]",
                後段FDRq=f"{representative['fdr_q']:.3g}",
                後段事件群集="／".join(
                    str(representative[k])
                    for k in ("pair_event_episodes", "versus_event_episodes")
                ),
            )
        )
    evidence = snapshot or {}
    stages = [
        dict(
            判定="資料已核實",
            狀態=(
                "已核實（限回條範圍）"
                if evidence.get("data_verified") is True
                else "部分核實，全範圍尚未通過" if snapshot else "無匹配核實回條"
            ),
            依據="日期／曲線抽樣與官方事件來源分項核對；抽樣不代表全歷史，研究假設不代表實證。",
        ),
        dict(
            判定="扣成本交易成立",
            狀態=(
                "成立（限回條範圍）"
                if evidence.get("net_trade_established") is True
                else "尚未成立"
            ),
            依據="成交／成本情境與原合約毛損益分別核對；basis係數不是報酬率，仍須剩餘期限估值。",
        ),
        dict(
            判定="因果解釋成立",
            狀態=(
                "成立（限回條範圍）"
                if evidence.get("causal_explanation_established") is True
                else "尚未成立"
            ),
            依據="統計關聯未隔離外生衝擊；尚不能歸因央行淨操作、LDI或發債後實際換匯。",
        ),
    ]
    return dict(
        event_estimates=len(report["study"]["results"]),
        currency_contrasts=len(contrasts),
        qualified_later_contrasts=len(qualified),
        replicated_contrasts=len(report["replicated_candidates"]),
        phenomenon_groups=len(families),
        families=families,
        stages=stages,
        imported_events_used=report.get("panel_audit", {}).get("imported_events_used"),
    )


def render_local_operations(snapshot: dict | None) -> str:
    ops = (snapshot or {}).get("local_operations", {})
    if not ops:
        return ""
    text = f"""<details open id='local-operations'><summary><strong>GBP／SGD：公告、交易及交割分開</strong></summary>
    <p>已取得BoE官方銷售原檔{ops['boe_bond_rows']}列債券，彙整{ops['boe_operations']}次操作（{ops['boe_first']}至{ops['boe_last']}）；MAS官方下載{ops['mas_bills']}筆票券（發行日{ops['mas_first']}至{ops['mas_last']}）。共整理{ops['phase_events']}個階段事件及{ops['cashflow_legs']}筆現金流。原檔與來源雜湊保留，不把下載失敗的HTML當作工作簿。</p>
    <p><strong>GBP：</strong>公告可能先影響預期；交易／拍賣結果帶來成交資訊；交割才交換資金。原檔直接列Operation date及Settlement date，逐日合計各債券sales proceeds，交割日對市場為負。Nominal及APF存量的initial purchase proceeds另有定義，不能拿存量差額當作同日實付現金。<a href='https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data'>BoE資料說明</a>。</p>
    <p>另列2026-09-17官方暫停拍賣公告作獨立事件，沒有把舊拍賣頻率延伸到現在；其餘逐次日程公告仍列缺口。此資料只涵蓋APF銷售，不代表全系統準備金變化，也未識別gilt repo、SONIA、共同美元因素或LDI保證金／避險流。<a href='https://www.bankofengland.co.uk/markets/market-notices/2026/asset-purchase-facility-gilt-sales-market-notice-17-september-2026'>BoE暫停公告</a>。</p>
    <p><strong>SGD：</strong>逐筆保留Auction／Issue／Maturity date，按檔內實際日期，不用固定T+3重建歷史。發行現金代理＝Auction Amount×Cut-off Price／100，對市場為負；到期本金代理為正，按同日合併。Auction Amount尚非獨立核實的實際配售／付款紀錄，因此這是限定MAS bills的現金流代理；缺價格則相關淨額留空，不把已知部分冒充完整淨額。MAS bills為無票息、統一價格拍賣；其他SGS、MAS FRN、政府收支、repo及FX swap未包含，system net injection維持空值。<a href='https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx'>MAS原始欄位</a> · <a href='https://www.mas.gov.sg/bonds-and-bills/mas-bills-information-for-institutions'>產品與拍賣說明</a>。</p>
    <p>CSV的term欄不直接當週數，實際期間由發行與到期日相減。逐筆公告日期沒有以當前公告提前一日規則回填。歷史精確發布時刻仍缺，候選對齊只用階段日與最早資訊日之後的spot報價日期代理，verified trade signal維持false；未自動匯入原研究或宣稱央行操作因果。</p>"""
    for label, rows in (
        ("GBP銷售交割", ops["recent_gbp"]),
        ("SGD票券發行／到期代理", ops["recent_sgd"]),
    ):
        text += f"<p>{label}，截至{ops['as_of']}（百萬本幣）：</p><div class='scroll'><table><tr><th>交割日</th><th>流入</th><th>流出</th><th>涵蓋工具淨額</th><th>範圍</th></tr>"
        for row in rows:
            values = [
                row["cash_date"],
                row["gross_injection_m"],
                row["gross_drain_m"],
                row["net_covered_cashflow_m"],
                row["scope"],
            ]
            text += (
                "<tr>"
                + "".join(
                    f"<td>{html.escape('—' if v is None else str(v))}</td>"
                    for v in values
                )
                + "</tr>"
            )
        text += "</table></div>"
    text += """<p><a href='local-operation-events.csv'>分階段事件</a> · <a href='local-operation-cashflows.csv'>交割與到期現金流</a> · <a href='local-operation-daily.csv'>同日合併</a> · <a href='local-operation-gaps.csv'>公告／時點缺口</a> · <a href='boe-sales-operations.csv'>BoE操作彙整</a> · <a href='mas-bills.csv'>MAS逐票券資料</a> · <a href='evidence/local-operations-evidence.json'>來源與核實回條</a></p></details>"""
    return text


def render_pnl_method(snapshot: dict | None) -> str:
    example = (snapshot or {}).get("pnl_method", {})
    if not example:
        return ""
    interest = example["interest"]["interest_scale_amount"]
    return f"""<details open id='ledger-pnl'><summary><strong>Basis到貨幣PnL：原合約、現金帳與費用分開</strong></summary>
    <p>Basis是年化利率，不是本金報酬率。年化10bp計7天的量級：100萬USD×0.001×7／360＝約{interest:.2f} USD，只是利息量級示意，不是FX swap的PV、方向或實際收益；沒有把此數字填入EUR候選淨PnL。</p>
    <p><strong>原合約日期固定：</strong>模型例：{example['original_trade_date']}建立1M，Near＝{example['original_near']}、Far＝{example['original_far']}。第5個聯合銀行日{example['mark_date']}估值時，原Far仍不變；當日新1M的Near＝{example['new_1m_near']}、Far＝{example['new_1m_far']}。兩個1M報價不能直接相減作原合約損益。這些是日曆模型示例，非實際成交確認。</p>
    <p><strong>程式已加檢查：</strong>折現因子的curve_maturity_date必須等於原Far；不同就拒絕，缺欄則留空。trade_pnl另比對原合約pair、Near／Far及遠端兩幣金額，避免換成新合約。貨幣估值＝兩幣已融資現金帳換算＋原Far兩腿PV−未嵌入的費用；研究會計PnL再扣明確提供的期初帳面價值，不把一筆PV直接改名為損益。</p>
    <p>現金帳須包括適用的融資／投資、抵押品利息、已實現避險與已支付費用；本金融資帳是估值的一部分。依使用者指示，初步費用仍以進出場買賣價差估算，其他費率排除；不表示可以省略本金現金帳。已嵌入成交價或現金帳的費用不得再扣一次，程式會拒絕明示重複扣費。</p>
    <p><strong>資本另列：</strong>accounting_pnl_quote與capital_adjusted_pnl_quote分開，後者只在有明確內部資本計價時輸出；沒有資本費率不阻擋前者。已含資本的費用不再加扣同一筆。<a href='https://www.bis.org/publ/qtrpdf/r_qt1609e.htm'>BIS：跨幣別basis與資產負債表限制</a>。</p>
    <p><strong>目前判定：</strong>完成算術、單位、原日期及缺資料處理驗證。尚無EUR真實逐筆帳、原合約剩餘期限曲線與對帳資料，淨PnL維持空值，交易成立與因果成立未升級。<a href='eur-ledger.csv'>EUR候選缺口</a></p></details>"""


def render_aud_method(snapshot: dict | None) -> str:
    aud = (snapshot or {}).get("aud_research", {})
    if not aud:
        return ""
    text = f"""<details open id='aud-issuance'><summary><strong>AUD發債：採發債日收盤可得假設</strong></summary>
    <p><strong>可得時間已按指示處理：</strong>發債日當天收盤視為已知，日級研究從日期嚴格晚於發債日的第一筆可用AUD報價才使用訊號，不在當日收盤成交。這是使用者指定的研究假設，不再要求歷史發布回條才整理事件。時區記為Australia/Sydney，沒有捏造精確收盤時刻；實際歷史known-at仍未獨立核實。</p>
    <p><strong>發債日定義：</strong>本輪使用現有FIRST_SETTLE_DT對應的首次交割日作發債日代理。原採集器把ANNOUNCE_DT存入pricing_date，現在另列公告日期，pricing本身保持未核實。公告、pricing、發行／交割的事件不能混用；沒有首次交割日的列列為缺口，不把公告日自動改成發債日。</p>
    <p><strong>已整理：</strong>保存{aud['source_rows']}筆原始名單及來源雜湊，首次交割日範圍{aud['issue_first']}至{aud['issue_last']}；{aud['aligned_securities']}筆對齊為{aud['binary_events']}個二元事件。同一個可用報價日即使有多筆債券，value也只為1，代表有發債日事件，單位不是AUD金額，也不是FX swap流量。報價樣本為{aud['quote_first']}至{aud['quote_last']}；樣本前發債不推遲成樣本第一天的假事件。缺口共{aud['gaps']}列。此處按AUD spot PX_LAST日曆整理候選日，各tenor仍須配對swap／OIS，並非成交日確認。</p>
    <p><strong>增額金額不回填：</strong>原檔當前AMT_ISSUED未核實是否為每次原發／增額的獨立金額，因此不作歷史金額加權，historical tranche amount保持空值。同security同日期的重複快照合併；同security出現不同日期則隔離待查，不能只因金額改變就製造新增額事件。真正增額仍須逐次日期、獨立金額及來源，不能拿當前總額倒推。</p>
    <p><strong>存續偏誤仍保留：</strong>這份名單來自當前指數成分，沒有完整補回已到期或退出的債券。二元事件避免把未核實金額帶回歷史，不能修復缺失的歷史發行宇宙；結果只適用這份部分名單。BIS季資料也不展開成逐日事件。</p>
    <p><strong>換匯與因果：</strong>未假設每筆發行都換匯，不假設換匯比例、方向或時間；signed FX flow保持空值。可以研究發債日與basis的關聯，現有事件表尚未自動匯入原研究或宣稱交易／因果成立。</p>"""
    text += "<div class='scroll'><table><tr><th>發債日</th><th>可使用報價日</th><th>名單內債券數</th><th>事件值</th></tr>"
    for row in aud["latest_events"]:
        values = [
            ", ".join(row["constituent_issue_dates"]),
            row["entry_quote_date"],
            str(row["securities"]),
            str(row["value"]),
        ]
        text += "<tr>" + "".join(f"<td>{html.escape(v)}</td>" for v in values) + "</tr>"
    text += """</table></div><p><a href='aud-events.csv'>可匯入的二元事件</a> · <a href='aud-security-events.csv'>逐債日期與來源</a> · <a href='aud-event-gaps.csv'>日期與涵蓋缺口</a> · <a href='evidence/aud-evidence.json'>完整核實回條</a> · <a href='evidence/aud-assumption.json'>收盤可得假設</a></p></details>"""
    return text


def render_nzd_method(snapshot: dict | None) -> str:
    nzd = (snapshot or {}).get("nzd_research", {})
    if not nzd:
        return ""
    text = f"""<details open id='nzd-liquidity'><summary><strong>NZD settlement cash／淨注入：取得資料與訊號解讀修正</strong></summary>
    <p><strong>下載途徑已修復：</strong>直接HTTP仍有403／逾時，已透過一般瀏覽器下載官方D12及D10 XLSX，檔案結構與欄位檢查通過，原檔及SHA256保留。取得D12日資料{nzd['daily_rows']:,}筆（{nzd['daily_first']}至{nzd['daily_last']}）、D10月資料{nzd['monthly_rows']}筆（{nzd['monthly_first']}至{nzd['monthly_last']}）；原研究2020年起分別有{nzd['research_daily_rows']:,}筆及{nzd['research_monthly_rows']}個月。沒有把網頁錯誤頁當成XLSX。</p>
    <p><strong>三種量分開：</strong>D12 settlement cash是日終餘額，cash change只代表相鄰觀測間餘額變化；Total FX swaps是買／賣NZD的雙向總額，日頻net FX injection保持空值。日餘額筆數不等於總額欄可用筆數：總FX swaps欄有{nzd['daily_rows'] - nzd['gross_fx_missing_rows']:,}筆數值、{nzd['gross_fx_missing_rows']:,}筆缺值，沒有把早期缺列補成0。D10的Net FX swaps and basis swaps有正負方向，但只表示月度現金影響，包含basis swaps及到期等效果，不能拆成當月逐日新交易或回填到交易當日。<a href='https://www.rbnz.govt.nz/statistics/series/reserve-bank/standing-facilities'>D12定義</a> · <a href='https://www.rbnz.govt.nz/statistics/series/reserve-bank/influences-on-settlement-cash'>D10定義</a>。</p>
    <p><strong>交割現金方向：</strong>應按實際交割日計算「央行支付的NZD減去收到的NZD」，近端及遠端、各自實際金額均須列入，不能只按交易日加總。現有D12的FX swaps欄缺這些拆分，故不推定日頻淨方向。另從Standing Repurchase Facility逐筆交易／交割／到期日建立{nzd['srf_principal_legs']}腿本金現金流代理：RBNZ收到NZD的交割日為負、到期歸還NZD為正。只涵蓋原檔所列正分配歷史，近期缺列不能視作0。不含利息，且此設施不是FX swap，這些腿也不是全系統淨注入。<a href='https://www.rbnz.govt.nz/financial-markets/domestic-markets/our-monetary-policy-implementation-framework/key-facilities'>設施方向說明</a>。</p>
    <p><strong>發布時間與交易時間分開：</strong>D12依官方次一銀行日規則，D10依次月最後工作日規則。歷史精確時刻未取得，因此目前以QuantLib Wellington日曆推算發布日，再延到其後一個銀行日00:00（Pacific/Auckland）作保守可得時間代理，包含夏令時間；該欄不是歷史發布證據。只有超過此代理時點的候選才可作探索性分析，verified trade signal維持false。原始下載是當前vintage，D10修訂亦不能當作當年已知資料。</p>
    <p>例如月度資料要檢驗「公布後市場反應」，事件日應是公布日，不能使用所屬月份的日期進場；若研究實際注入對當月basis的影響，則是另一種事後關聯研究，須取得有方向的操作交割資料及額外識別。</p>
    <p><strong>資料核對：</strong>全歷史有{nzd['calendar_differences']}組官方相鄰觀測日與當前日曆不同，未直接判成資料缺日。D12月末餘額對D10月末餘額核對{nzd['reconciliations']}個月，{nzd['rounding_exceptions']}個月差異超過NZD 100萬元的檢查容差；2020年後有{len(nzd['research_rounding_exceptions'])}個月。差異月份均加註待查，原值不修改。0、空白、-、..分別保留，未全部填成0。</p>"""

    def table(rows, columns):
        return (
            "<div class='scroll'><table><tr>"
            + "".join(f"<th>{label}</th>" for _, label in columns)
            + "</tr>"
            + "".join(
                "<tr>"
                + "".join(
                    "<td>"
                    + html.escape("—" if r.get(key) is None else str(r[key]))
                    + "</td>"
                    for key, _ in columns
                )
                + "</tr>"
                for r in rows
            )
            + "</table></div>"
        )

    text += "<p>最近日資料（單位：NZD百萬元）：</p>" + table(
        nzd["latest_daily"],
        [
            ("observation_date", "觀測日"),
            ("settlement_cash_m", "日終現金"),
            ("cash_change_m", "相鄰餘額變化"),
            ("total_fx_swaps_gross_m", "雙向FX總額"),
            ("net_fx_injection_m", "日頻FX淨注入"),
            ("conservative_available_at", "保守可得時間代理"),
        ],
    )
    text += "<p>最近月度淨額（單位：NZD百萬元）：</p>" + table(
        nzd["latest_monthly"],
        [
            ("period", "所屬月份"),
            ("net_fx_and_basis_swaps_m", "FX及basis swap淨影響"),
            ("publication_day_rule", "推算發布日"),
            ("conservative_available_at", "保守可得時間代理"),
        ],
    )
    if nzd["research_rounding_exceptions"]:
        text += "<p>2020年後仍待解釋的跨來源差異：</p>" + table(
            nzd["research_rounding_exceptions"],
            [
                ("period", "月份"),
                ("d12_date", "D12月末觀測日"),
                ("difference_nzd_m", "D12減D10（NZD百萬元）"),
            ],
        )
    text += """<p><strong>因果判定：</strong>餘額變化可能受政府收支、債券與票券交割、其他央行工具等共同影響；央行操作也可能是在回應市場壓力。後續需分開公告／交割／到期，控制美元共同因子、OIS與日曆，並做前趨勢、placebo及直接跨幣別差異檢驗。資料取得與時序整理完成，不代表扣成本交易或央行操作因果成立。</p>
    <p><a href='nzd-daily.csv'>D12日資料</a> · <a href='nzd-monthly.csv'>D10月度淨額</a> · <a href='nzd-srf-principal.csv'>SRF本金流代理</a> · <a href='nzd-reconciliation.csv'>跨來源核對</a> · <a href='nzd-calendar-differences.csv'>日曆差異</a> · <a href='evidence/nzd-evidence.json'>完整來源與時序</a></p></details>"""
    return text


def render_execution_method(snapshot: dict | None) -> str:
    policy = (snapshot or {}).get("execution_assumption", {})
    if not policy.get("enabled"):
        return ""
    samples = (snapshot or {}).get("assumed_fills", {})
    text = """<details open id='execution-assumption'><summary><strong>Dealer bid／ask：依使用者指示先假設可成交</strong></summary>
    <p><strong>本研究採假設通過：</strong>有有效bid／ask就預設全額成交，拒單率0、額外滑價0，不再要求RFQ規模、報價有效期及接受紀錄。每日資料視為共同報價快照，此時點一致性也是試算假設。缺價、非有限或倒掛價格仍列缺口，不用mid或前值補成成交價；這個流程不會向券商送出訂單。</p>
    <p>原先要求確認，是因報價可能只有指示性，尚未包含指定金額、有效時段及對手接受；部分電子交易有last look，報價後仍可接受或拒絕交易。<a href='https://www.globalfxc.org/uploads/fx_global.pdf'>FX Global Code原則17</a>。本輪依授權直接假設成交，真實接受紀錄不再阻擋情境計算。</p>
    <p><strong>方向以兩腿現金流定義：</strong>近端買入基準幣、遠端賣出基準幣，用swap points的bid；近端賣出、遠端買入基準幣，用ask。EUR/USD的基準幣是EUR，USD/SGD則是USD；後者現金流及價差成本以SGD報告，不直接當成USD損益。</p>
    <p>本次採同基準幣本金的matched swap，near與far共用near匯率reference；spot bid／ask中點只用作共同reference，遠端按reference加上買賣方swap points，沒有用points mid成交。價差已包含在遠端現金流，不再重複扣一次。若策略另有現貨避險、不同本金或額外交易，仍須另計其買賣價與成本。</p>
    <p><strong>成本敏感度：</strong>以報價points中點為中心，買賣價差分別放大1／2／3倍；1倍為基準，2／3倍為壓力情境，並非估計出的實際成本。示範本金為每筆100萬基準幣，僅作金額標準化，沒有證明市場容量，也未設定實際下單額度。</p>"""
    if samples:
        text += f"<p>已檢查{samples['attempted']}組指定日期，其中{samples.get('eligible',0)}組有有效同日買賣價，產生{samples['baseline_fills']}筆基準兩方向假設成交；含三種價差情境共{samples.get('scenario_fills',0)}筆。缺口{len(samples['gaps'])}組。這些是報價與現金流示例，不是策略進出場或勝率樣本。</p>"
        text += "<div class='scroll'><table><tr><th>幣對／報價日</th><th>方向（近／遠）</th><th>價差倍數</th><th>Points側別</th><th>選用points</th><th>相對mid價差成本（報價幣）</th></tr>"
        for row in samples.get("rows", [])[:6]:
            direction = (
                "買／賣基準幣" if row["selected_side"] == "bid" else "賣／買基準幣"
            )
            values = [
                f"{row['pair']} {row['day']}",
                direction,
                str(row["spread_multiplier"]),
                row["selected_side"],
                f"{row['selected_points']:.6f}",
                f"{row['spread_shortfall_quote']:.6f} {row['quote_currency']}",
            ]
            text += (
                "<tr>" + "".join(f"<td>{html.escape(v)}</td>" for v in values) + "</tr>"
            )
        text += "</table></div>"
    if (snapshot or {}).get("cost_assumption", {}).get("enabled"):
        text += "<p><strong>成本處理已更新：</strong>依使用者指示，初步研究只扣買賣價差，其他費用不納入估算；詳見下方成本區塊。若已使用bid／ask現金流計算損益，不再扣同一份價差。</p>"
    else:
        text += "<p>融資、roll、避險與資本成本沒有一併假設為0，完整成本仍待補齊。</p>"
    text += """<p><strong>目前判定：</strong>成交可行性在研究情境中假設通過；真實成交證據仍未核實。使用既有F再反向交易的價差核對亦非跨日策略PnL；後續策略訊號須早於可用成交報價，平倉須匹配原合約剩餘日期。</p>
    <p><a href='execution-assumption.json'>成交假設</a> · <a href='assumed-fills.csv'>兩方向與價差情境現金流</a> · <a href='execution-gaps.csv'>報價缺口</a></p></details>"""
    return text


def render_spread_cost_method(snapshot: dict | None) -> str:
    policy = (snapshot or {}).get("cost_assumption", {})
    if not policy.get("enabled"):
        return ""
    samples = (snapshot or {}).get("spread_costs", {})
    text = """<details open id='spread-costs'><summary><strong>扣成本交易：以買賣價差估算</strong></summary>
    <p>依使用者指示，成本採進出場買賣價差估算。價差成本＝基準幣本金×0.0001×（進場ask−bid＋出場ask−bid）／2；扣價差後估計損益＝原合約mid毛損益−價差成本。這是進出場相對mid各半個價差，不是每次各扣一個完整價差；若直接使用bid／ask估值現金流，價差已含在其中，不能再扣一次。</p>
    <p>每筆以100萬基準幣標準化。EUR／GBP／AUD／NZD成本以USD表示；USD/SGD則以SGD表示，不能把兩種幣別直接相加。例：進場價差2點、出場4點，來回成本3點＝300報價幣；若原合約mid毛利500，扣價差估計為200。此例是算術說明。</p>
    <p>只納入swap points進出場價差。融資、roll、資本、抵押、額外避險及費用在本輪估算中排除，相當於估算式中設0，沒有證明實際費用為0。價差分別測1／2／3倍，並保留缺價與倒掛缺口。</p>"""
    text += f"<p>已檢查{samples.get('attempted', 0)}組日期／持有期，取得{samples.get('baseline_samples', 0)}組基準來回成本；含三種價差情境{len(samples.get('rows', []))}筆，缺口{len(samples.get('gaps', []))}組。此為指定日期的成本抽樣，沒有選取策略進出場或把筆數當成獨立交易。</p>"
    text += "<p><strong>出場價差是估計代理：</strong>按聯合銀行日曆前推1／3／5／10日，使用目標當日同tenor的價差估算平倉成本；不補前值，也不把同tenor的新遠匯價格當成原合約價格。若模型出場spot日期已達原far，標記需roll或另用broken-date處理，相關額外價差仍不納入。目標日價差為事後成本預算，不能當作進場時已知資訊。</p>"
    columns = [
        ("pair", "幣對"),
        ("tenor", "期限"),
        ("horizon", "持有營業日"),
        ("samples", "成本樣本"),
        ("median_cost_pips", "中位來回成本（點）"),
        ("median_cost_quote", "中位來回成本（報價幣）"),
        ("quote_currency", "幣別"),
        ("requires_roll_samples", "需roll／另訂日期樣本"),
    ]
    text += (
        "<div class='scroll'><table><tr>"
        + "".join(f"<th>{label}</th>" for _, label in columns)
        + "</tr>"
    )
    for row in samples.get("summary", []):
        values = [
            f"{row[k]:.4f}" if isinstance(row[k], float) else str(row[k])
            for k, _ in columns
        ]
        text += "<tr>" + "".join(f"<td>{html.escape(v)}</td>" for v in values) + "</tr>"
    text += """</table></div><p><strong>判定：</strong>成本方法已採用價差估算，不再因缺實際費用紀錄阻擋初步研究。現有候選只有basis變動係數，缺原合約mid毛損益時，扣價差後估計損益保持空值；取得毛損益後才扣上述成本。成本門檻採估算，不會自動使交易獲利或因果解釋成立。</p>
    <p><a href='cost-assumption.json'>成本假設</a> · <a href='spread-costs.csv'>來回價差成本</a> · <a href='spread-cost-summary.csv'>成本摘要</a> · <a href='spread-cost-gaps.csv'>成本缺口</a></p></details>"""
    return text


def render_curve_method(snapshot: dict | None) -> str:
    """Explain the actual date join and assumed CSA without promoting evidence."""
    matched = (snapshot or {}).get("matched_curves", {})
    text = """<details open id='curve-matching'><summary><strong>同到期OIS／CSA曲線：為什麼取得利率仍不夠，現在如何處理</strong></summary>
    <p>1M通常是工具的期限標籤，OIS報價可能是整段隔夜複利的平價交換利率，不是任意日期都可直接套用的零息利率。FX swap先確定Near／Far，再從同估值日的完整曲線取兩個日期的折現因子。已取得的Bloomberg折現節點可直接作日期插值；若只有par quotes，必須按各工具起訖日、固定／浮動腿日曆與計息慣例建立曲線，不能把一個1M報價複製成整條曲線。</p>
    <p><strong>配對方式：</strong>每個估值日t，先取D(t,Near)及D(t,Far)，再算期間折現比率R＝D(t,Far)／D(t,Near)。等價單利率＝(1/R−1)／τ；τ按該利率慣例取實際日曆天數／360或365。這是折現因子的等價區間利率，並非重建每日隔夜fixing。</p>
    <p>現在採log-linear DF插值，保留實際near／far日期；沒有節點覆蓋就列缺口，不外插、不補前值。同日期且DF完全一致的不同期限標籤合併運算，原始回條保留；同日期DF衝突則拒絕。負利率可產生大於1的DF，不強迫曲線遞減。每次日後重估仍須取當日曲線上的原合約剩餘日期，不能換成新的1M合約。</p>
    <p><strong>CSA基準試算：</strong>USD現金抵押、抵押利息SOFR、每日雙向VM、零門檻；MTA＝0、補繳延遲＝0及現金haircut＝0為理想化模型設定，IM／IA尚未建模，不表示實際沒有。單一抵押幣別、不含抵押品選擇權。這是使用者授權的研究情境，並非已簽CSA的實際條款，也不能斷言是最多合約採用的完整組合。已簽署狀態保留，實際適用範圍及條款仍待核實。</p>
    <p>ISDA於2026/4/29公布的調查顯示，現金占2025年底樣本已收取VM的67.6%；這是金額占比，沒有證明USD／SOFR的CSA合約數或FX swap市場占比。<a href='https://www.isda.org/2026/04/29/isda-margin-survey-shows-leading-derivatives-firms-collected-record-1-6-trillion-of-margin-in-2025/'>ISDA原文</a>。若實際USD抵押利息為EFFR，應改用相應曲線；多幣別／非現金抵押、MTA與補繳延遲須另估敏感度，不能一律沿用SOFR。歷史期間也不能假設所有CSA已同步轉換。</p>
    <p><strong>跨幣別處理：</strong>獨立EUR OIS不是USD抵押下的EUR折現曲線。若S是交割於Near的EUR/USD匯率、F是同Near／Far的遠匯，USD抵押情境的EUR期間DF比率＝USD期間DF比率×F/S；USD/SGD方向則為USD期間DF比率×S/F。以此和本幣獨立OIS的同日期區間利率比較，才分離出指示性funding basis。此期間比率仍缺估值日到Near的跨幣別錨點，不能冒充整條CSA曲線。<a href='https://arxiv.org/abs/1508.06339'>抵押與跨幣別曲線研究</a>。</p>"""
    if matched:
        text += (
            f"<p><strong>本次執行：</strong>檢查{matched['attempted']}組日期，"
            f"{matched['matched']}組取得兩幣同日期區間DF，"
            f"其中{matched['fx_matched']}組有同日FX報價可試算，"
            f"{matched['blocked']}組缺曲線或日期覆蓋。"
            "每日PX_LAST尚未核實同步時點，故結果為指示性診斷。</p>"
        )
        columns = [
            ("day", "曲線／交易日"),
            ("tenor", "天期"),
            ("near", "Near"),
            ("far", "Far"),
            ("days", "日曆天數"),
            ("local_ois_rate_pct", "本幣OIS區間利率%"),
            ("usd_ois_rate_pct", "USD OIS區間利率%"),
            ("local_funding_basis_bp", "情境basis bp"),
        ]
        text += (
            "<div class='scroll'><table><tr>"
            + "".join(f"<th>{label}</th>" for _, label in columns)
            + "</tr>"
        )
        for row in matched.get("rows", [])[:12]:
            cells = []
            for key, _ in columns:
                value = row.get(key)
                cells.append(
                    "—"
                    if value is None
                    else f"{value:.6f}" if isinstance(value, float) else str(value)
                )
            text += (
                "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in cells) + "</tr>"
            )
        text += "</table></div><p><a href='matched-curves.csv'>完整日期配對、near／far DF與來源</a> · <a href='curve-gaps.csv'>尚缺曲線清單</a> · <a href='csa-scenario.json'>CSA試算假設</a></p>"
        example = next(
            (r for r in reversed(matched.get("rows", [])) if r["tenor"] == "1M"), None
        )
        if example:
            usd, local = example["usd_ois"], example["local_ois"]
            text += (
                f"<p>實際樣本例：{html.escape(example['day'])}的{html.escape(example['pair'])} 1M，"
                f"Near＝{html.escape(example['near'])}、Far＝{html.escape(example['far'])}，共{example['days']}天。"
                f"USD的D(t,Near)＝{usd['near']['df']:.8f}、D(t,Far)＝{usd['far']['df']:.8f}，"
                f"相除為{usd['interval_df']:.10f}，對應區間等價單利率{usd['simple_rate'] * 100:.6f}%。"
                f"EUR同樣配對後為{local['simple_rate'] * 100:.6f}%。這避免把從t起算的1M利率直接套到near→far。</p>"
            )
    text += """<p><strong>驗收界線：</strong>日期配對與數學核對可以完成；使用輸入F校準後再還原同一F只屬自我核對，不是獨立估值驗證。仍須同步行情、實際CSA、ON／TN錨點、足夠期限節點與另一估值來源，並核對交易及成本。曲線試算不代表扣成本交易或因果解釋成立。</p></details>"""
    return text


def render_report(
    report: dict, output: Path, *, calculation_recomputed: bool = False
) -> None:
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
            + "".join(
                f"<th>{html.escape({'item':'項目','status':'目前狀態','reason':'原因／最新進展'}.get(k,k))}</th>"
                for k in columns
            )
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
    source_path = output.with_suffix(".json")
    snapshot, note = gate_snapshot(source_path)
    model_backtest, model_note = backtest_snapshot(source_path)
    overview = research_overview(report, snapshot)
    method_links = [
        ("date-method", "交割日／計息天數"),
        ("curve-matching", "OIS／CSA日期配對"),
    ]
    for key, anchor, label in (
        ("execution_assumption", "execution-assumption", "成交假設"),
        ("spread_costs", "spread-costs", "買賣價差成本"),
        ("nzd_research", "nzd-liquidity", "NZD現金資料"),
        ("aud_research", "aud-issuance", "AUD發債事件"),
        ("local_operations", "local-operations", "GBP／SGD操作"),
        ("pnl_method", "ledger-pnl", "原合約貨幣PnL"),
    ):
        if (snapshot or {}).get(key):
            method_links.append((anchor, label))
    text = """<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>五幣別 FX Swap 策略統計</title><style>
    body{font:15px/1.7 system-ui,sans-serif;color:#173149;background:#f2f5f8;max-width:1200px;margin:32px auto;padding:24px}h1,h2{line-height:1.3}section{background:white;padding:24px;border-radius:12px;margin:20px 0}.note{border-left:5px solid #c17b18;background:#fff7e9;padding:16px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:9px;text-align:left;border-bottom:1px solid #dae2e9;vertical-align:top}th{background:#e8eff5}a{color:#1261a0}code{overflow-wrap:anywhere}li{margin:6px 0}@media print{body{background:white;margin:0;padding:0}.scroll{overflow:visible}section{break-inside:avoid;padding:12px}table{font-size:9px}}
    #verification-gates table{min-width:960px}
    </style><h1>五幣別 FX Swap 策略統計</h1>"""
    text += f"<p>原統計計算時間 {html.escape(report['created_at_taipei'])}；請求期間 {report['requested_start']} 至 {report['requested_end']}。{html.escape(note)}。</p>"
    text += (
        "<div class='note'><strong>已加入逐筆貨幣模型回測；真實成交及CSA估值仍未完成核實。</strong>事件統計與模型交易績效分開呈現，模型日期及估值不冒充歷史成交存檔。</div>"
        if model_backtest
        else "<div class='note'><strong>本次為有資料限制的事件診斷，沒有已驗證的可成交淨損益。</strong> 真實行情與資料回條已保存；歷史 value dates 缺口以明示的日曆模型做指示性分析，不把模型日期當作 Bloomberg 歷史日期。</div>"
    )
    text += (
        "<section id='current-results'><h2>目前研究結果與修復總覽</h2>"
        f"<p>原計算完成{overview['event_estimates']:,}個幣別事件估計及{overview['currency_contrasts']:,}個直接幣別對比。"
        f"2024年後樣本有{overview['qualified_later_contrasts']}項對比通過FDR&lt;5%與事件群集門檻；"
        f"其中{overview['replicated_contrasts']}項在2020–2023及2024年後兩段皆同向並通過門檻，整理為{overview['phenomenon_groups']}組幣對／天期／事件比較。"
        "同一現象的不同反應日數不可算成獨立策略，組與組之間也可能相關。</p>"
        + "<h3>實際核實判定（與有假設的模型回測分開）</h3>"
        + table(overview["stages"], ["判定", "狀態", "依據"])
        + "<h3>哪些差異值得繼續核實</h3><p>下表優先列5日反應作說明；沒有5日時列最短反應日數，並非再以最大係數挑選。"
        "正值表示前一幣對的條件basis變化係數比後一幣對高，不代表前者basis必然上升，也不是年化策略報酬。"
        "兩段係數各自重新估計，屬時間樣本重現，尚非凍結規則的樣本外交易回測。</p>"
        + table(
            overview["families"],
            [
                "比較",
                "天期",
                "事件",
                "重現反應日數",
                "示範反應日數",
                "後段係數差bp",
                "後段95信賴區間bp",
                "後段FDRq",
                "後段事件群集",
            ],
        )
        + "<p>1W、1M等為每日指示性basis序列的天期；反應日數是觀察期。"
        "例如觀察1W序列10日，並不代表一筆1W合約可以不roll持有10日；交易測試須另按原合約到期與續作記帳。</p>"
        + f"<p>這批係數使用的外部匯入事件數：{overview['imported_events_used'] if overview['imported_events_used'] is not None else '未記錄'}。"
        "新增NZD現金、AUD發債及GBP／SGD操作表目前屬核實資料；尚未因整理完成就自動納入原係數或新增績效。"
        "未列入前後段重現表的幣別／事件，不能據此宣稱不存在效果。</p>"
        + "<h3>問題修復與核實方法從這裡查看</h3><p>"
        + " · ".join(
            f"<a href='#{anchor}'>{label}</a>" for anchor, label in method_links
        )
        + "。</p><p>修復狀態逐項列於<a href='#verification-gates'>問題修復進度表</a>；原合約與曲線輸入尚未齊備，"
        "經核實的交易績效尚未成立。<a href='#monetary-backtest'>逐筆模型回測</a>另列有假設的貨幣PnL、勝率、Sharpe與回撤，"
        "不以模型數值或程式測試通過取代真實交易證據。</p></section>"
    )
    text += render_model_backtest(model_backtest, model_note)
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
    text += "<section id='verification-gates'><h2>問題修復進度與交易／因果門檻</h2>"
    text += (
        "<p>"
        + html.escape(note)
        + "。部分核實僅限所列樣本；扣成本交易與因果效果仍待驗證。</p>"
    )
    text += table(present_gates(report, snapshot), ["item", "status", "reason"])
    text += """<details open id='date-method'><summary><strong>如何確認交換日與中間計息天數</strong></summary>
    <p>已成交交易以雙方成交確認書或後台紀錄的 Near value date／Far value date 為準；非標準天期或另約日期不可直接套用標準1W／1M。</p>
    <p>研究標準spot-starting合約時，對spot security查SETTLE_DT取得near，對對應forward security查SETTLE_DT取得far；歷史交易日必須帶REFERENCE_DATE。此途徑是vendor規則回算，並非當年成交存檔。</p>
    <p>例如查2026/11/27的EUR/USD 1M，Bloomberg Excel查詢可寫為：</p>
    <pre style='overflow:auto'><code>=BDP("EUR Curncy","SETTLE_DT","REFERENCE_DATE","20261127")
=BDP("EUR1M Curncy","SETTLE_DT","REFERENCE_DATE","20261127")</code></pre>"""
    examples = []
    for row in (snapshot or {}).get("date_comparison", {}).get("rows", []):
        if row["pair"] == "EUR/USD" and (row["day"], row["tenor"]) in {
            ("2026-06-26", "1W"),
            ("2026-11-27", "1M"),
        }:
            examples.append(
                {
                    "交易日": row["day"],
                    "幣對": row["pair"],
                    "天期": row["tenor"],
                    "Near": row["near"],
                    "Far": row["far"],
                    "日曆天數": (
                        date.fromisoformat(row["far"]) - date.fromisoformat(row["near"])
                    ).days,
                }
            )
    if examples:
        text += "<p>已取得回條的標準天期日期範例：</p>" + table(
            examples, ["交易日", "幣對", "天期", "Near", "Far", "日曆天數"]
        )
    text += """<p><strong>計息期間的日曆天數＝Far date－Near date。</strong>中間週末與假日包含在內。Excel若B2是near、C2是far，用<code>=C2-B2</code>；不用NETWORKDAYS計算期間。</p>
    <p>若相減為34天，ACT/360年化期間為34/360，ACT/365F為34/365。360／365是年化分母，與兩次交換之間的天數分開；實際依利率／融資工具的計息慣例。FX swap的日期、金額及近遠端匯率仍依合約條件。</p>
    <p>日期核實使用交割日曆；年化與利息使用日曆天數。全期間回算及真實合約逐筆確認仍待補齊。</p></details>"""
    text += render_curve_method(snapshot)
    text += render_execution_method(snapshot)
    text += render_spread_cost_method(snapshot)
    text += render_nzd_method(snapshot)
    text += render_aud_method(snapshot)
    text += render_local_operations(snapshot)
    text += render_pnl_method(snapshot)
    text += "<p><a href='verification.html'>逐項核實證據與原始回條</a> · <a href='date-comparison.csv'>已核對日期明細</a></p></section>"
    text += (
        "<section><h2>方法與限制</h2><ul>"
        + "".join(f"<li>{html.escape(v)}</li>" for v in report["methodology"])
        + "</ul></section>"
    )
    text += "<section><h2>完整輸出</h2><p><a href='report.json'>原始計算結果與回條摘要</a> · <a href='report.view.json'>本頁核實狀態與版本</a> · <a href='event_results.csv'>幣別事件係數</a> · <a href='currency_contrasts.csv'>跨幣別係數差異</a> · <a href='panel.csv'>逐日計算</a> · <a href='rolling.csv'>滾動診斷</a></p><p>沒有績效數值的欄位保持空值，不使用假設行情、同日未發布 fixing 或政策利率替代 OIS。</p></section></html>"
    output.write_text(text, encoding="utf-8")
    receipt = dict(
        refreshed_at=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        calculation_recomputed=calculation_recomputed,
        source_report_sha256=(
            hashlib.sha256(source_path.read_bytes()).hexdigest()
            if source_path.exists()
            else None
        ),
        verification_sha256=(
            hashlib.sha256(
                output.with_name("verification.json").read_bytes()
            ).hexdigest()
            if snapshot
            else None
        ),
        renderer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        rendered_html_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
        gates=present_gates(report, snapshot),
        current_research=overview,
        model_backtest=(
            dict(
                created_at_taipei=model_backtest["created_at_taipei"],
                scenarios=len(model_backtest["summary"]),
                model_backtest_completed=True,
                verified_net_trade_established=False,
            )
            if model_backtest
            else None
        ),
        model_backtest_note=model_note,
        model_backtest_sha256=(
            hashlib.sha256(output.with_name("backtest.json").read_bytes()).hexdigest()
            if model_backtest
            else None
        ),
        verification_note=note,
    )
    output.with_suffix(".view.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )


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
    render_report(report, output / "report.html", calculation_recomputed=True)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            "capture",
            "audit",
            "run",
            "refresh-report",
            "import-dates",
            "import-events",
        ),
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
    elif args.command == "refresh-report":
        source = args.output / "report.json"
        if not source.is_file():
            parser.error("No existing report.json; run the event study first")
        render_report(
            json.loads(source.read_text(encoding="utf-8")), args.output / "report.html"
        )
        result = dict(
            output=str(args.output / "report.html"), calculation_recomputed=False
        )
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
