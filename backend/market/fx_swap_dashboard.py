"""Read-only dashboard projection of frozen, hash-checked FX monetary backtests.

No capture, simulation, order or database writes. Daily and monthly PnL derive
from the same NAV, including idle days, cross-year carry and open-position MTM.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import math
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import RLock

from backend.market.fx_swap_backtest import strategy_specs
from backend.settings import ROOT, SOURCE_ROOT
from scripts.research.run_fx_swap_study import backtest_snapshot

DEFAULT_DIRECTORY = ROOT / "docs/research/fx-swap-five-pairs"
LABELS = {
    "rv_EUR_AUD_month_turn": "EUR／AUD · 月底相對價值",
    "rv_EUR_NZD_month_turn": "EUR／NZD · 月底相對價值",
    "rv_EUR_NZD_quarter_turn": "EUR／NZD · 季底相對價值",
    "reference_EUR_USD_month": "EUR · 月底單幣參考",
    "reference_GBP_USD_month": "GBP · 月底單幣參考",
    "reference_AUD_USD_month": "AUD · 月底單幣參考",
    "reference_NZD_USD_month": "NZD · 月底單幣參考",
    "reference_USD_SGD_month": "SGD · 月底單幣參考",
}
CSV_FILES = tuple(
    f"backtest-{kind}.csv"
    for kind in (
        "input-quotes",
        "date-overrides",
        "summary",
        "annual",
        "trades",
        "daily",
        "ledger",
        "contracts",
        "gaps",
    )
)
CODE_FILES = (
    "backend/market/fx_swap_backtest.py",
    "scripts/research/backtest_fx_swap.py",
    "backend/market/fx_swap_execution.py",
    "backend/market/fx_swap_event_study.py",
    "backend/market/fx_liquidity_monitor.py",
    "backend/market/fx_swap_costs.py",
)
OPTIONS = dict(
    horizons=[1, 3, 5, 10], spread_multipliers=[1, 2, 3], stub_shifts_bp=[0, -25, 25]
)
_lock = RLock()


def _number(value):
    if value is None or value == "":
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("回測明細包含非有限數值。")
    return number


def _key(row):
    return (
        row["strategy"],
        int(row["horizon"]),
        float(row["spread_multiplier"]),
        float(row["stub_shift_bp"]),
    )


def _selection(params):
    params = params or {}
    if set(params) - {"strategy", "horizon", "spread_multiplier", "stub_shift_bp"}:
        raise ValueError("不支援的回測篩選欄位。")
    selection = dict(strategy=params.get("strategy", "rv_EUR_AUD_month_turn"))
    if selection["strategy"] not in LABELS:
        raise ValueError("找不到此回測策略。")
    for name, default, allowed in (
        ("horizon", 5, OPTIONS["horizons"]),
        ("spread_multiplier", 1, OPTIONS["spread_multipliers"]),
        ("stub_shift_bp", 0, OPTIONS["stub_shifts_bp"]),
    ):
        try:
            value = int(str(params.get(name, default)))
        except (TypeError, ValueError) as exc:
            raise ValueError("持有日、價差及短端情境必須使用提供的選項。") from exc
        if value not in allowed:
            raise ValueError("持有日、價差及短端情境超出回測範圍。")
        selection[name] = value
    return selection


def _fingerprint(directory):
    paths = [
        directory / "backtest.json",
        directory / "report.json",
        *(directory / name for name in CSV_FILES),
        *(SOURCE_ROOT / name for name in CODE_FILES),
    ]
    return tuple(
        (
            str(path),
            path.stat().st_mtime_ns,
            path.stat().st_ctime_ns,
            path.stat().st_size,
            path.stat().st_ino,
        )
        for path in paths
    ) + (("QuantLib", importlib.metadata.version("QuantLib")),)


@lru_cache(maxsize=2)
def _validated(directory, fingerprint):
    path = Path(directory)
    payload, reason = backtest_snapshot(path / "report.json")
    if payload is None:
        return None, None, reason
    if not set(CSV_FILES).issubset({row["file"] for row in payload["files"]}):
        return None, None, "回測產物清單不完整，請重新產生結果。"
    source = json.loads((path / "report.json").read_text(encoding="utf-8"))
    return payload, source, None


def nav_series(rows, capital):
    """No forward filling. Unknown NAV breaks returns and any peak certainty."""
    if not math.isfinite(capital) or capital <= 0:
        raise ValueError("研究資本必須為正數。")
    daily, monthly = [], []
    previous_net = previous_gross = peak = capital
    peak_known = True
    current_month, anchor_net, anchor_gross, period_rows = None, None, None, []

    def close_month():
        if not period_rows:
            return
        last = period_rows[-1]
        net_complete = anchor_net is not None and all(
            r["daily_pnl_usd"] is not None for r in period_rows
        )
        gross_complete = anchor_gross is not None and all(
            r["gross_daily_pnl_usd"] is not None for r in period_rows
        )
        monthly.append(
            dict(
                month=current_month,
                first=period_rows[0]["day"],
                last=last["day"],
                net_pnl_usd=last["net_nav_usd"] - anchor_net if net_complete else None,
                gross_pnl_usd=(
                    last["gross_nav_usd"] - anchor_gross if gross_complete else None
                ),
                starting_net_nav_usd=anchor_net,
                ending_net_nav_usd=last["net_nav_usd"],
                complete=net_complete,
                observations=len(period_rows),
            )
        )

    last_day = None
    for row in rows:
        day = date.fromisoformat(row["day"]).isoformat()
        if last_day is not None and day <= last_day:
            raise ValueError("回測日期必須唯一並依時間排序。")
        month = day[:7]
        if month != current_month:
            close_month()
            current_month, anchor_net, anchor_gross, period_rows = (
                month,
                previous_net,
                previous_gross,
                [],
            )
        net, gross = _number(row.get("net_nav_usd")), _number(row.get("gross_nav_usd"))
        if net is None:
            peak_known = False
        elif peak_known:
            peak = max(peak, net)
        item = dict(
            day=day,
            net_nav_usd=net,
            gross_nav_usd=gross,
            cumulative_net_pnl_usd=None if net is None else net - capital,
            cumulative_gross_pnl_usd=None if gross is None else gross - capital,
            daily_pnl_usd=(
                net - previous_net
                if net is not None and previous_net is not None
                else None
            ),
            gross_daily_pnl_usd=(
                gross - previous_gross
                if gross is not None and previous_gross is not None
                else None
            ),
            drawdown_pct=(
                (net / peak - 1) * 100
                if peak_known and net is not None and net > 0
                else None
            ),
            drawdown_usd=net - peak if peak_known and net is not None else None,
            active_trades=int(row.get("active_trades", 0)),
            reference_notional_usd=_number(row.get("reference_notional_usd")),
            funded_debt_usd=_number(row.get("funded_debt_usd")),
        )
        daily.append(item)
        period_rows.append(item)
        previous_net, previous_gross, last_day = net, gross, day
    close_month()
    if any(row["net_nav_usd"] is None or row["net_nav_usd"] <= 0 for row in daily):
        for row in daily:
            row["drawdown_pct"] = None
    return daily, monthly


def _filtered(directory, filename, key):
    with (Path(directory) / filename).open(encoding="utf-8-sig", newline="") as stream:
        return [row for row in csv.DictReader(stream) if _key(row) == key]


@lru_cache(maxsize=32)
def _detail(directory, fingerprint, key, capital):
    rows = _filtered(directory, "backtest-daily.csv", key)
    daily, monthly = nav_series(rows, capital)
    trades = _filtered(directory, "backtest-trades.csv", key)
    ids = {row["trade_id"] for row in trades}
    contracts = defaultdict(list)
    with (Path(directory) / "backtest-contracts.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        for row in csv.DictReader(stream):
            if row["trade_id"] in ids:
                contracts[row["trade_id"]].append(
                    dict(
                        pair=row["pair"],
                        day=row["day"],
                        near=row["near"],
                        far=row["far"],
                        direction=row["direction"],
                        is_roll=row["is_roll"] == "True",
                        near_base=_number(row["near_base"]),
                        near_quote=_number(row["near_quote"]),
                        far_base=_number(row["far_base"]),
                        far_quote=_number(row["far_quote"]),
                    )
                )
    entry_counts, close_counts = defaultdict(int), defaultdict(int)
    for trade in trades:
        for name in (
            "gross_pnl_usd",
            "net_pnl_usd",
            "last_mark_usd",
            "spread_drag_usd",
            "reference_notional_usd",
        ):
            trade[name] = _number(trade.get(name))
        trade["rolls"] = int(trade.get("rolls") or 0)
        trade["contracts"] = contracts[trade["trade_id"]]
        if trade["status"] != "rejected_at_entry":
            entry_counts[trade["entry"][:7]] += 1
        if trade["realized_exit"]:
            close_counts[trade["realized_exit"][:7]] += 1
    monthly = [
        dict(row, entries=entry_counts[row["month"]], closed=close_counts[row["month"]])
        for row in monthly
    ]
    return daily, monthly, trades


def _catalog(source, horizon):
    catalog = []
    for spec in strategy_specs(source, horizon):
        legs = []
        for pair, direction in spec["legs"]:
            base, quote = pair.split("/")
            legs.append(
                dict(
                    pair=pair,
                    direction=direction,
                    near_receive=(
                        base if direction == 1 else quote if direction == -1 else None
                    ),
                    near_pay=(
                        quote if direction == 1 else base if direction == -1 else None
                    ),
                    far_receive=(
                        quote if direction == 1 else base if direction == -1 else None
                    ),
                    far_pay=(
                        base if direction == 1 else quote if direction == -1 else None
                    ),
                )
            )
        catalog.append(
            dict(
                id=spec["strategy"],
                label=LABELS[spec["strategy"]],
                role=spec["role"],
                legs=legs,
                event=spec["event"],
                event_label=(
                    "跨季底視窗" if spec["event"] == "quarter_turn" else "跨月底視窗"
                ),
                direction_source=spec["direction_source"],
            )
        )
    catalog.sort(
        key=lambda row: (
            row["role"] != "post_selection_exploratory_RV",
            list(LABELS).index(row["id"]),
        )
    )
    return catalog


def snapshot(params=None, directory=None):
    selection = _selection(params)
    directory = Path(directory or DEFAULT_DIRECTORY).resolve()
    unavailable = dict(
        status="unavailable",
        selection=selection,
        options=OPTIONS,
        strategies=[],
        comparison=[],
        detail=None,
    )
    try:
        fingerprint = _fingerprint(directory)
        with _lock:
            payload, source, reason = _validated(str(directory), fingerprint)
            if payload is None:
                return dict(unavailable, reason=reason)
            key = _key(selection)
            summary = next(
                (row for row in payload["summary"] if _key(row) == key), None
            )
            if summary is None:
                return dict(unavailable, reason="這組情境尚無已保存的回測結果。")
            capital = payload["assumptions"]["initial_research_capital_usd"]
            daily, monthly, trades = _detail(str(directory), fingerprint, key, capital)
            if _fingerprint(directory) != fingerprint:
                return dict(unavailable, reason="回測結果正在更新，請重新讀取。")
        final_pnl = daily[-1]["cumulative_net_pnl_usd"] if daily else None
        expected = summary["total_net_pnl_usd"]
        if (final_pnl is None) != (expected is None) or (
            expected is not None and not math.isclose(final_pnl, expected, abs_tol=1e-6)
        ):
            return dict(unavailable, reason="每日NAV與績效摘要未能對帳，未顯示績效。")
        catalog = _catalog(source, selection["horizon"])
        comparison = [row for row in payload["summary"] if _key(row)[1:] == key[1:]]
        complete = bool(daily) and all(
            row["daily_pnl_usd"] is not None for row in daily
        )
        return dict(
            status="ready",
            selection=selection,
            options=OPTIONS,
            strategies=catalog,
            comparison=comparison,
            created_at_taipei=payload["created_at_taipei"],
            version=hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()[:12],
            assumptions=payload["assumptions"],
            period=dict(
                training_start=source["requested_start"],
                training_end=payload["assumptions"]["training_end"],
                requested_start=payload["assumptions"]["start"],
                requested_end=payload["assumptions"]["end"],
                first=daily[0]["day"] if daily else None,
                last=daily[-1]["day"] if daily else None,
            ),
            detail=dict(
                summary=summary,
                daily=daily,
                monthly=monthly,
                trades=trades,
                reconciliation=dict(
                    complete=complete,
                    sum_daily_pnl_usd=(
                        sum(row["daily_pnl_usd"] for row in daily) if complete else None
                    ),
                    sum_monthly_pnl_usd=(
                        sum(row["net_pnl_usd"] for row in monthly) if complete else None
                    ),
                    total_net_pnl_usd=final_pnl,
                ),
                max_drawdown_usd=(
                    min(
                        (
                            row["drawdown_usd"]
                            for row in daily
                            if row["drawdown_usd"] is not None
                        ),
                        default=None,
                    )
                    if complete
                    else None
                ),
            ),
            scope=dict(
                artifact_hashes_checked=True,
                exploratory_model=True,
                actual_execution_verified=False,
                actual_csa_verified=False,
                causal_established=False,
                recomputed_or_sent_orders=False,
            ),
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        importlib.metadata.PackageNotFoundError,
    ):
        return dict(
            unavailable,
            reason="尚無完整且版本一致的回測資料；請完成本機回測後重新讀取。",
        )
