"""User-authorized spread-only cost budgets, separate from contract gross PnL."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import defaultdict
from datetime import date, datetime

from backend.market import fx_swap_event_study as study
from backend.market.fx_liquidity_monitor import PAIRS


def cost_policy(receipt: dict | None) -> dict:
    if not receipt or receipt.get("enabled") is False:
        return dict(enabled=False, status="not_assumed")
    if (
        receipt.get("enabled") is not True
        or receipt.get("source") != "user_request"
        or receipt.get("assumption") != "round_trip_bid_ask_spread_only"
        or datetime.fromisoformat(receipt.get("confirmed_at", "")).tzinfo is None
    ):
        raise ValueError("Explicit timestamped user spread-cost assumption required")
    return dict(
        enabled=True,
        source="user_request",
        confirmed_at=receipt["confirmed_at"],
        status="spread_only_research_estimate_not_all_in_cost",
        formula="N_base * 0.0001 * multiplier * (entry_spread_pips + exit_spread_pips) / 2",
        spread_multipliers=[1.0, 2.0, 3.0],
        reference_notional_base=1_000_000.0,
        quantity_scope="normalization_not_actual_order_or_capacity",
        included_costs=[
            "entry_half_swap_points_spread",
            "exit_half_swap_points_spread",
        ],
        excluded_costs=[
            "funding",
            "roll",
            "capital",
            "collateral",
            "additional_hedges",
            "fees",
        ],
        excluded_costs_assumed_zero_for_estimate=True,
        excluded_costs_verified_zero=False,
        execution_verified=False,
        sends_orders=False,
    )


def spread_estimate(
    pair: str,
    entry_bid: float,
    entry_ask: float,
    exit_bid: float,
    exit_ask: float,
    *,
    notional_base: float = 1_000_000.0,
    multiplier: float = 1.0,
    gross_mid_pnl_quote: float | None = None,
) -> dict:
    """Cost relative to mid fills on both trades, in the pair's quote currency.

    Gross, when supplied, must be before spreads, for the original contract and
    matching notional/currency. Bid/ask-valued cashflows already embed this cost:
    do not pass their PnL as mid gross and subtract the same spread twice.
    """
    if pair not in PAIRS:
        raise ValueError("Unsupported FX pair")
    values = (entry_bid, entry_ask, exit_bid, exit_ask, notional_base, multiplier)
    if (
        not all(math.isfinite(v) for v in values)
        or entry_bid > entry_ask
        or exit_bid > exit_ask
        or notional_base <= 0
        or multiplier < 1
        or (gross_mid_pnl_quote is not None and not math.isfinite(gross_mid_pnl_quote))
    ):
        raise ValueError("Invalid bid/ask, notional, multiplier or gross PnL")
    entry_half = (entry_ask - entry_bid) * multiplier / 2
    exit_half = (exit_ask - exit_bid) * multiplier / 2
    cost = notional_base * 1e-4 * (entry_half + exit_half)
    net = None if gross_mid_pnl_quote is None else gross_mid_pnl_quote - cost
    if not all(math.isfinite(v) for v in (entry_half, exit_half, cost)) or (
        net is not None and not math.isfinite(net)
    ):
        raise ValueError("Non-finite computed spread cost or PnL")
    return dict(
        pair=pair,
        base_currency=pair.split("/")[0],
        quote_currency=pair.split("/")[1],
        notional_base=notional_base,
        spread_multiplier=multiplier,
        entry_bid=entry_bid,
        entry_ask=entry_ask,
        exit_bid=exit_bid,
        exit_ask=exit_ask,
        entry_spread_pips=entry_ask - entry_bid,
        exit_spread_pips=exit_ask - exit_bid,
        entry_half_spread_cost_quote=notional_base * 1e-4 * entry_half,
        exit_half_spread_cost_quote=notional_base * 1e-4 * exit_half,
        round_trip_cost_pips=entry_half + exit_half,
        round_trip_cost_quote=cost,
        break_even_mid_gross_quote=cost,
        gross_mid_pnl_quote=gross_mid_pnl_quote,
        spread_adjusted_estimated_pnl_quote=net,
        cost_is_pv=False,
        scope="spread_only_estimate_excluding_other_costs",
    )


def cost_samples(
    policy: dict, execution_policy: dict, dates: list[dict], quotes: dict
) -> dict:
    """Sample future spreads as ex-post budgets, never entry-time information.

    Exit uses the same tenor as an explicitly labelled spread proxy, not the
    original contract's residual-date price. No rolling-mid change becomes PnL.
    No exit forward filling; quote/target-date gaps remain visible.
    """
    enabled = bool(policy.get("enabled"))
    result = dict(
        enabled=enabled,
        execution_assumed=bool(execution_policy.get("enabled")),
        attempted=0,
        baseline_samples=0,
        rows=[],
        gaps=[],
        summary=[],
        net_pnl=None,
        net_trade_established=False,
    )
    if not enabled or not execution_policy.get("enabled"):
        return result
    import QuantLib as ql

    quotes = {
        (ticker.upper(), field): values for (ticker, field), values in quotes.items()
    }
    inputs = []
    for event in dates:
        pair, day, tenor = event["pair"], event["day"], event["tenor"]
        ticker = f"{PAIRS[pair][0]}{tenor} CURNCY"
        start = date.fromisoformat(day)
        anchor = ql.Date(start.day, start.month, start.year)
        for horizon in study.HORIZONS:
            end = study.joint_calendar(pair).advance(anchor, horizon, ql.Days).ISO()
            key = dict(pair=pair, day=day, tenor=tenor, horizon=horizon, exit_day=end)
            result["attempted"] += 1
            prices = [
                quotes.get((ticker, field), {}).get(d)
                for d in (day, end)
                for field in ("PX_BID", "PX_ASK")
            ]
            audited_prices = [
                (
                    v
                    if v is None or (isinstance(v, (int, float)) and math.isfinite(v))
                    else str(v)
                )
                for v in prices
            ]
            inputs.append(
                dict(
                    **key,
                    near=event["near"],
                    far=event["far"],
                    quoted_points=audited_prices,
                )
            )
            if any(v is None for v in prices):
                result["gaps"].append(
                    dict(
                        **key,
                        reason="missing_exact_entry_or_exit_bid_ask",
                        quoted_points=audited_prices,
                    )
                )
                continue
            try:
                exit_near, _ = study.model_value_dates(pair, end, tenor)
                rows = []
                for m in policy["spread_multipliers"]:
                    row = spread_estimate(
                        pair,
                        *prices,
                        notional_base=policy["reference_notional_base"],
                        multiplier=m,
                    )
                    row.update(
                        **key,
                        near=event["near"],
                        far=event["far"],
                        points_ticker=ticker,
                        date_source=event.get("source_type", "unspecified"),
                        exit_spread_source="same_tenor_spread_proxy_not_residual_date_quote",
                        exit_near_model=exit_near,
                        requires_roll=exit_near >= event["far"],
                        roll_cost_included=False,
                        prices_are_ex_post_budget_not_entry_signal=True,
                        gross_status="missing_original_contract_mid_gross_not_basis_coefficient",
                    )
                    rows.append(row)
            except (ValueError, TypeError) as exc:
                result["gaps"].append(
                    dict(
                        **key,
                        reason="invalid_or_crossed_quote",
                        detail=str(exc),
                        quoted_points=audited_prices,
                    )
                )
                continue
            result["rows"].extend(rows)
    groups = defaultdict(list)
    baseline = [r for r in result["rows"] if r["spread_multiplier"] == 1]
    result["baseline_samples"] = len(baseline)
    for row in baseline:
        groups[row["pair"], row["tenor"], row["horizon"]].append(row)
    for (pair, tenor, horizon), rows in sorted(groups.items()):
        result["summary"].append(
            dict(
                pair=pair,
                tenor=tenor,
                horizon=horizon,
                samples=len(rows),
                notional_base=policy["reference_notional_base"],
                quote_currency=pair.split("/")[1],
                median_cost_pips=statistics.median(
                    r["round_trip_cost_pips"] for r in rows
                ),
                median_cost_quote=statistics.median(
                    r["round_trip_cost_quote"] for r in rows
                ),
                min_cost_quote=min(r["round_trip_cost_quote"] for r in rows),
                max_cost_quote=max(r["round_trip_cost_quote"] for r in rows),
                requires_roll_samples=sum(r["requires_roll"] for r in rows),
            )
        )
    result["input_sha256"] = hashlib.sha256(
        json.dumps(
            dict(policy=policy, inputs=inputs), sort_keys=True, allow_nan=False
        ).encode()
    ).hexdigest()
    return result
