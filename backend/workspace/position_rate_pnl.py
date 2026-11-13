"""Explicit closed-trade yield difference estimate, separate from dated P&L."""

import math


def estimate(position):
    if position.get("deleted_at"):
        return None
    details = position.get("details")
    if not isinstance(details, dict) or position.get("status") != "closed":
        return None
    if details.get("execution_ledger"):
        return None
    cfg = details.get("bbg_valuation")
    if not isinstance(cfg, dict) or cfg.get("model") != "yield_dv01":
        return None
    try:
        entry = float(position["entry_price"])
        exit_rate = float(details["exit_rate"])
        dv01 = float(cfg["dv01"])
        direction = float(position["direction"])
        if (
            not all(math.isfinite(v) for v in (entry, exit_rate, dv01, direction))
            or dv01 <= 0
            or direction not in (-1, 1)
        ):
            return None
        move_bp = (exit_rate - entry) * 100
        gross_pnl = -direction * move_bp * dv01
        if not math.isfinite(gross_pnl):
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return {
        "move_bp": round(move_bp, 8),
        "dv01": dv01,
        "gross_pnl": round(gross_pnl, 2),
        "currency": position.get("currency"),
    }
