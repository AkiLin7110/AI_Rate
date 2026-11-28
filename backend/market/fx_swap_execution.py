"""User-authorized hypothetical fills; never real orders or execution evidence."""

from __future__ import annotations

import math
from datetime import date, datetime

from backend.market.fx_liquidity_monitor import PAIRS

SCENARIO_ID = "ASSUMED_FULL_FILL_AT_REPORTED_BID_ASK"
DIRECTIONS = ("buy_base_near_sell_base_far", "sell_base_near_buy_base_far")


def execution_policy(receipt: dict | None) -> dict:
    """Activate only an explicit local user-request receipt, not missing evidence."""
    if not receipt or receipt.get("enabled") is False:
        return dict(enabled=False, status="not_assumed")
    if (
        receipt.get("enabled") is not True
        or receipt.get("source") != "user_request"
        or receipt.get("assumption") != "full_fill_at_quoted_bid_ask"
        or datetime.fromisoformat(receipt.get("confirmed_at", "")).tzinfo is None
    ):
        raise ValueError("Explicit timestamped user execution assumption required")
    return dict(
        enabled=True,
        scenario_id=SCENARIO_ID,
        status="assumed_pass_not_verified_execution",
        source="user_request",
        confirmed_at=receipt["confirmed_at"],
        fill_probability=1.0,
        rejection_rate=0.0,
        extra_slippage_pips=0.0,
        size_capacity="assumed_full_fill_not_measured",
        snapshot_alignment="assumed_common_daily_snapshot_not_verified_timestamp",
        spread_multipliers=[1.0, 2.0, 3.0],
        reference_notional_base=1_000_000.0,
        quantity_scope="normalization_not_actual_order_or_risk_limit",
        funding_roll_capital="still_require_inputs_not_assumed_zero",
        execution_verified=False,
        sends_orders=False,
    )


def assumed_fill(
    pair: str,
    day: str,
    near: str,
    far: str,
    direction: str,
    spot_reference: float,
    points_bid: float,
    points_ask: float,
    *,
    notional_base: float = 1_000_000.0,
    spread_multiplier: float = 1.0,
) -> dict:
    """Matched-base swap with a common near FX reference on both legs.

    Selling base on far receives bid points; buying base on far pays ask points.
    Spread is embedded in far cash flow. Do not subtract it again as a fee.
    Quote amounts are in USD except USD/SGD, whose quote currency is SGD.
    """
    if pair not in PAIRS or direction not in DIRECTIONS:
        raise ValueError("Unsupported pair or cash-flow direction")
    if (
        not date.fromisoformat(day)
        <= date.fromisoformat(near)
        < date.fromisoformat(far)
    ):
        raise ValueError("Invalid quote/near/far dates")
    if (
        not all(
            math.isfinite(v)
            for v in (
                spot_reference,
                points_bid,
                points_ask,
                notional_base,
                spread_multiplier,
            )
        )
        or spot_reference <= 0
        or notional_base <= 0
        or spread_multiplier < 1
        or points_bid > points_ask
    ):
        raise ValueError("Invalid or crossed quote, size or spread scenario")
    mid = (points_bid + points_ask) / 2
    half = (points_ask - points_bid) * spread_multiplier / 2
    buy_near = direction == DIRECTIONS[0]
    selected = mid - half if buy_near else mid + half
    far_fx = spot_reference + selected * 1e-4
    if far_fx <= 0 or not math.isfinite(far_fx):
        raise ValueError("Invalid far FX rate")
    sign = 1 if buy_near else -1
    return dict(
        pair=pair,
        day=day,
        near=near,
        far=far,
        direction=direction,
        scenario_id=SCENARIO_ID,
        fill_status="assumed_filled",
        execution_verified=False,
        notional_base=notional_base,
        base_currency=pair.split("/")[0],
        quote_currency=pair.split("/")[1],
        spread_multiplier=spread_multiplier,
        points_bid=points_bid,
        points_ask=points_ask,
        selected_points=selected,
        selected_side="bid" if buy_near else "ask",
        near_fx=spot_reference,
        far_fx=far_fx,
        near_base=sign * notional_base,
        near_quote=-sign * notional_base * spot_reference,
        far_base=-sign * notional_base,
        far_quote=sign * notional_base * far_fx,
        spread_shortfall_quote=notional_base * half * 1e-4,
        spread_already_in_cashflows=True,
        spread_shortfall_is_pv=False,
        net_pnl=None,
    )


def execution_samples(policy: dict, dates: list[dict], quotes: dict) -> dict:
    if not policy.get("enabled"):
        return dict(
            enabled=False, attempted=0, eligible=0, baseline_fills=0, rows=[], gaps=[]
        )
    quotes = {
        (ticker.upper(), field): values for (ticker, field), values in quotes.items()
    }
    rows, gaps = [], []
    eligible = 0
    for event in dates:
        pair, day, tenor = event["pair"], event["day"], event["tenor"]
        local, ticker, _, _ = PAIRS[pair]

        def get(security, field):
            return quotes.get((security.upper(), field), {}).get(day)

        sbid, sask = get(ticker, "PX_BID"), get(ticker, "PX_ASK")
        bid, ask = get(f"{local}{tenor} Curncy", "PX_BID"), get(
            f"{local}{tenor} Curncy", "PX_ASK"
        )
        key = {k: event[k] for k in ("pair", "day", "tenor", "near", "far")}
        if any(v is None for v in (sbid, sask, bid, ask)):
            gaps.append(dict(**key, reason="missing_same_day_bid_ask_no_fill"))
            continue
        if (
            any(not math.isfinite(v) for v in (sbid, sask, bid, ask))
            or sbid <= 0
            or sbid > sask
            or bid > ask
        ):
            gaps.append(dict(**key, reason="invalid_or_crossed_quote"))
            continue
        sample = []
        try:
            for multiplier in policy["spread_multipliers"]:
                for direction in DIRECTIONS:
                    sample.append(
                        dict(
                            **assumed_fill(
                                pair,
                                day,
                                event["near"],
                                event["far"],
                                direction,
                                (sbid + sask) / 2,
                                bid,
                                ask,
                                notional_base=policy["reference_notional_base"],
                                spread_multiplier=multiplier,
                            ),
                            tenor=tenor,
                            spot_ticker=ticker,
                            points_ticker=f"{local}{tenor} Curncy",
                            date_source=event.get("source_type", "unspecified"),
                            quote_source="daily_PX_BID_PX_ASK_assumed_common_snapshot",
                        )
                    )
        except ValueError as exc:
            gaps.append(dict(**key, reason="invalid_swap_input", detail=str(exc)))
            continue
        eligible += 1
        rows.extend(sample)
    return dict(
        enabled=True,
        attempted=len(dates),
        eligible=eligible,
        baseline_fills=sum(r["spread_multiplier"] == 1 for r in rows),
        scenario_fills=len(rows),
        rows=rows,
        gaps=gaps,
        execution_verified=False,
        net_pnl=None,
        scope="two_opposite_quote_examples_not_strategy_trades_or_performance",
    )
