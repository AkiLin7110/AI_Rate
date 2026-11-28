"""Monetary ledger PnL, original-date checks and a separate interest illustration."""

from __future__ import annotations

import math
from datetime import date


def interest_scale(
    notional: float, basis_bp: float, days: int, denominator: int = 360
) -> dict:
    if (
        not all(math.isfinite(v) for v in (notional, basis_bp, days))
        or notional <= 0
        or days < 0
        or denominator not in (360, 365)
    ):
        raise ValueError("Invalid interest illustration inputs")
    value = notional * basis_bp / 10000 * days / denominator
    if not math.isfinite(value):
        raise ValueError("Non-finite interest illustration")
    return dict(
        notional=notional,
        annual_basis_bp=basis_bp,
        days=days,
        day_count=f"ACT/{denominator}",
        interest_scale_amount=value,
        scope="interest_scale_only_not_FX_swap_PnL",
    )


def trade_pnl(
    record: dict,
    contract: dict,
    *,
    opening_book_value_quote: float | None,
    capital_charge_quote: float | None = None,
    execution_assumption: dict | None = None,
) -> dict:
    from backend.market.fx_swap_verification import ledger_mark

    keys = ("pair", "near_date", "far_date", "far_base", "far_quote")
    missing = [f"original_contract.{k}" for k in keys if contract.get(k) is None]
    if opening_book_value_quote is None:
        missing.append("opening_book_value_quote")
    if missing:
        return dict(
            status="blocked_missing_inputs",
            missing=missing,
            accounting_pnl_quote=None,
            capital_adjusted_pnl_quote=None,
        )
    if not math.isfinite(opening_book_value_quote) or (
        capital_charge_quote is not None
        and (not math.isfinite(capital_charge_quote) or capital_charge_quote < 0)
    ):
        raise ValueError("Invalid opening value or capital charge")
    for key in keys:
        if record.get(key) is not None and record[key] != contract[key]:
            raise ValueError(
                "Original contract dates, currencies and cashflows must remain fixed"
            )
    if record.get("capital_embedded_in_costs") is True:
        raise ValueError(
            "Separate embedded internal capital from accounting costs; do not charge it twice"
        )
    mark = ledger_mark(record, execution_assumption=execution_assumption)
    if mark["net_pv_quote"] is None:
        return dict(**mark, accounting_pnl_quote=None, capital_adjusted_pnl_quote=None)
    value = mark["net_pv_quote"] - opening_book_value_quote
    if not math.isfinite(value) or (
        capital_charge_quote is not None
        and not math.isfinite(value - capital_charge_quote)
    ):
        raise ValueError("Non-finite monetary PnL")
    return dict(
        **mark,
        opening_book_value_quote=opening_book_value_quote,
        accounting_pnl_quote=value,
        capital_charge_quote=capital_charge_quote,
        capital_adjusted_pnl_quote=(
            None if capital_charge_quote is None else value - capital_charge_quote
        ),
        measure="funded_portfolio_value_minus_explicit_opening_value_not_basis_change",
        actual_trade_reconciled=False,
    )


def method_example() -> dict:
    import QuantLib as ql

    from backend.market.fx_swap_event_study import joint_calendar, model_value_dates

    day = "2026-06-26"
    near, far = model_value_dates("EUR/USD", day, "1M")
    mark = joint_calendar("EUR/USD").advance(ql.Date(26, 6, 2026), 5, ql.Days).ISO()
    new_near, new_far = model_value_dates("EUR/USD", mark, "1M")
    return dict(
        interest=interest_scale(1_000_000, 10, 7),
        original_trade_date=day,
        original_near=near,
        original_far=far,
        mark_date=mark,
        new_1m_near=new_near,
        new_1m_far=new_far,
        remaining_calendar_days=(
            date.fromisoformat(far) - date.fromisoformat(mark)
        ).days,
        dates_are_model_examples_not_trade_confirmations=True,
    )
