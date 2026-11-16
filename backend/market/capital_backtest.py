"""User-confirmed capital scenarios; no position writes or order submission."""

import math
from datetime import date
from urllib.parse import urlparse

from backend.market.backtest_metrics import (
    is_points,
    is_return,
    move_unit,
    pnl_move,
    strategy_cost,
)
from backend.market.bp_defaults import bp_defaults


def capital_parameters(raw, p):
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("confirmed") is not True:
        raise ValueError("本金模擬需手動確認原因、方向與有效期間")
    if "add_profit_pct" in raw or "stop_loss_pct" in raw:
        raise ValueError("加碼與停損已改用 bp，請重新載入工作台並設定 bp 門檻")

    def number(key, default, low, high):
        value = raw.get(key, default)
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必須是有效數值") from None
        if (
            isinstance(value, bool)
            or not math.isfinite(parsed)
            or not low <= parsed <= high
        ):
            raise ValueError(f"{key} 必須介於 {low} 與 {high} 之間")
        return parsed

    try:
        confirmed_on = date.fromisoformat(raw.get("confirmed_on", ""))
        valid_until = date.fromisoformat(raw.get("valid_until", ""))
        evidence_date = date.fromisoformat(raw.get("evidence_date", ""))
    except (ValueError, TypeError):
        raise ValueError("請填寫原因確認日、資料日期與判斷有效日") from None
    if evidence_date > confirmed_on or valid_until < confirmed_on:
        raise ValueError("資料日期不可晚於原因確認日，有效日不可早於確認日")
    expected = "continuing" if p["strategy"] == "momentum" else "fading"
    if raw.get("persistence") != expected:
        raise ValueError("動能模擬需確認原因持續；均值回歸模擬需確認原因消退")
    rationale = str(raw.get("rationale", "")).strip()
    source_url = str(raw.get("source_url", "")).strip()
    invalidation = str(raw.get("invalidation", "")).strip()
    if not invalidation or len(invalidation) > 2000:
        raise ValueError("請填寫不超過 2,000 字的原因失效條件")
    if not rationale or len(rationale) > 2000:
        raise ValueError("請填寫不超過 2,000 字的原因、持續性與失效條件")
    if (
        urlparse(source_url).scheme not in ("http", "https")
        or not urlparse(source_url).netloc
    ):
        raise ValueError("請提供可核對的 http／https 資料來源")
    return dict(
        initial_capital=number("initial_capital", 1000000, 1, 1e12),
        dv01_per_million=number("dv01_per_million", 0, 0, 1e7),
        point_value_per_million=number("point_value_per_million", 0, 0, 1e7),
        add_fraction=number("add_fraction", 1, 0.01, 5),
        max_multiple=number("max_multiple", 2, 1, 5),
        add_profit_bp=(
            number("add_profit_bp", None, 0.01, 100000)
            if "add_profit_bp" in raw
            else None
        ),
        stop_loss_bp=(
            number("stop_loss_bp", None, 0.01, 100000)
            if "stop_loss_bp" in raw
            else None
        ),
        confirmed_on=confirmed_on.isoformat(),
        valid_until=valid_until.isoformat(),
        evidence_date=evidence_date.isoformat(),
        persistence=expected,
        rationale=rationale,
        invalidation=invalidation,
        source_url=source_url,
        confirmed=True,
    )


def simulate_capital(points, p, item, c, signal_at):
    c = dict(c)
    c["move_unit"] = move_unit(item)
    if c["add_profit_bp"] is None or c["stop_loss_bp"] is None:
        profile = bp_defaults(points, item, c["confirmed_on"])
        if profile["suggested_bp"] is None:
            raise ValueError(
                "原因確認日前的 20 天正常變動不足以預填，請手動設定加碼與停損 bp"
            )
        for key in ("add_profit_bp", "stop_loss_bp"):
            if c[key] is None:
                c[key] = profile["suggested_bp"]
    price_based = is_return(item)
    sensitivity = (
        c.get("point_value_per_million", 0)
        if is_points(item)
        else c["dv01_per_million"]
    )
    if not price_based and sensitivity <= 0:
        return dict(
            status="needs_sensitivity",
            message=(
                "FX Swap 需填寫每 100 萬投入本金的每點損益敏感度"
                if is_points(item)
                else "利率／利差商品需填寫每 100 萬整組投入本金的每 bp 損益敏感度"
            ),
            parameters=c,
        )
    rows = [
        x for x in points if p["start_date"] <= x["observation_date"] <= p["end_date"]
    ]
    all_points = [x for x in points if x["observation_date"] <= p["end_date"]]
    by_date = {x["observation_date"]: i for i, x in enumerate(all_points)}
    costs = strategy_cost(item, p)
    base = c["initial_capital"]
    cap = base * c["max_multiple"]

    def exposure(amount):
        return amount / 10000 if price_based else sensitivity * amount / 1000000

    def alive(day):
        return c["confirmed_on"] <= day <= c["valid_until"]

    def fresh(a, b):
        return (date.fromisoformat(b) - date.fromisoformat(a)).days <= 7

    def can_add(move_bp):
        return move_bp >= c["add_profit_bp"] or math.isclose(
            move_bp, c["add_profit_bp"], rel_tol=1e-10, abs_tol=1e-8
        )

    trades, equity = [], []
    position = None
    pending = None
    realized = peak = drawdown = 0.0
    recommendation = None
    for row in rows:
        day, value = row["observation_date"], row["value"]
        index = by_date[day]
        closed_today = False
        if position is None and pending and pending["action"] == "entry":
            if alive(day) and fresh(pending["signal_date"], day):
                position = dict(
                    signal_date=pending["signal_date"],
                    entry_date=day,
                    direction=pending["direction"],
                    target=index + p["holding_period"],
                    tranches=[],
                    entry_cost=0.0,
                )
                position["tranches"].append(
                    dict(
                        date=day,
                        signal_date=pending["signal_date"],
                        value=value,
                        capital=base,
                    )
                )
                position["entry_cost"] = costs / 2 * exposure(base)
            pending = None
        net = 0.0
        if position:
            tranches = position["tranches"]
            invested = sum(t["capital"] for t in tranches)

            def gross_at_mark():
                return sum(
                    position["direction"]
                    * pnl_move(t["value"], value, item)
                    * exposure(t["capital"])
                    for t in tranches
                )

            gross = gross_at_mark()
            # Gross P&L / aggregate money-per-bp gives the weighted favorable move.
            # Costs affect monetary P&L, not the observed market move in bp.
            move_bp = gross / exposure(invested)
            exit_cost = costs / 2 * exposure(invested)
            liquidation = gross - position["entry_cost"] - exit_cost
            reason = (
                "stop_loss"
                if move_bp <= -c["stop_loss_bp"]
                or math.isclose(
                    move_bp, -c["stop_loss_bp"], rel_tol=1e-10, abs_tol=1e-8
                )
                else (
                    "thesis_expired"
                    if not alive(day)
                    else "holding_period" if index >= position["target"] else None
                )
            )
            # Check the existing position before an add changes the weighted basis.
            if reason is None and pending and pending["action"] == "add":
                amount = min(base * c["add_fraction"], cap - invested)
                direction, _ = signal_at(index)
                if (
                    amount > 1e-8
                    and can_add(move_bp)
                    and direction == position["direction"]
                    and fresh(pending["signal_date"], day)
                ):
                    tranches.append(
                        dict(
                            date=day,
                            signal_date=pending["signal_date"],
                            value=value,
                            capital=amount,
                        )
                    )
                    position["entry_cost"] += costs / 2 * exposure(amount)
                    invested += amount
                    move_bp = gross / exposure(invested)
                    exit_cost = costs / 2 * exposure(invested)
                    liquidation = gross - position["entry_cost"] - exit_cost
                pending = None
            net = gross - position["entry_cost"]
            if reason:
                net = liquidation
                trades.append(
                    dict(
                        **{
                            k: position[k]
                            for k in (
                                "signal_date",
                                "entry_date",
                                "direction",
                                "tranches",
                            )
                        },
                        mark_date=day,
                        status="closed",
                        exit_reason=reason,
                        invested_capital=invested,
                        net_pnl=net,
                        return_pct=net / invested * 100,
                        move_bp=move_bp,
                        cost=position["entry_cost"] + exit_cost,
                        stop_budget=c["stop_loss_bp"] * exposure(invested),
                    )
                )
                realized += net
                net = 0.0
                position = pending = None
                closed_today = True
            else:
                direction, _ = signal_at(index)
                if (
                    alive(day)
                    and index + 1 < position["target"]
                    and invested < cap - 1e-8
                    and direction == position["direction"]
                    and can_add(move_bp)
                ):
                    pending = dict(action="add", direction=direction, signal_date=day)
            if row is rows[-1] and position:
                trades.append(
                    dict(
                        **{
                            k: position[k]
                            for k in (
                                "signal_date",
                                "entry_date",
                                "direction",
                                "tranches",
                            )
                        },
                        mark_date=day,
                        status="open",
                        exit_reason="end_of_data",
                        invested_capital=invested,
                        net_pnl=net,
                        return_pct=net / invested * 100,
                        move_bp=move_bp,
                        cost=position["entry_cost"],
                        stop_budget=c["stop_loss_bp"] * exposure(invested),
                    )
                )
                if (
                    pending
                    and pending["action"] == "add"
                    and day < c["valid_until"]
                    and alive(p["end_date"])
                    and fresh(day, p["end_date"])
                ):
                    recommendation = dict(
                        action="add",
                        signal_date=day,
                        capital=min(base * c["add_fraction"], cap - invested),
                        total_after=min(cap, invested + base * c["add_fraction"]),
                        status="manual_confirmation_required",
                    )
        total = realized + net
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
        equity.append(dict(date=day, net_pnl=total, value=value))
        if position is None and alive(day):
            direction, _ = signal_at(index)
            if direction and not (
                closed_today and trades[-1]["exit_reason"] == "stop_loss"
            ):
                pending = dict(action="entry", direction=direction, signal_date=day)
    return dict(
        status="ok",
        parameters=c,
        trades=trades,
        equity=equity,
        net_pnl=equity[-1]["net_pnl"] if equity else 0,
        realized_pnl=realized,
        max_drawdown=drawdown,
        stop_count=sum(t["exit_reason"] == "stop_loss" for t in trades),
        add_count=sum(len(t["tranches"]) - 1 for t in trades),
        recommendation=recommendation,
    )
