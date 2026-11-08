"""Daily-move volatility available before a user-confirmed scenario date."""

import math
import statistics
from datetime import date

from backend.market.backtest_metrics import is_return, signal_move


def bp_defaults(points, item, as_of):
    cutoff = date.fromisoformat(as_of)
    # Twenty daily changes require twenty-one quotes; never use the anchor day.
    rows = [x for x in points if x["observation_date"] < as_of][-21:]
    moves = []
    for a, b in zip(rows, rows[1:]):
        gap = (
            date.fromisoformat(b["observation_date"])
            - date.fromisoformat(a["observation_date"])
        ).days
        if not 0 < gap <= 7 or (
            is_return(item) and (a["value"] <= 0 or b["value"] <= 0)
        ):
            continue
        move = signal_move(a["value"], b["value"], item)
        if math.isfinite(move):
            moves.append(move)
    profile = dict(
        status="insufficient_data",
        as_of=as_of,
        required_count=20,
        sample_count=len(moves),
        first_date=rows[0]["observation_date"] if rows else None,
        last_date=rows[-1]["observation_date"] if rows else None,
        unit="return_bp" if is_return(item) else "market_bp",
        std_bp=None,
        suggested_bp=None,
    )
    if len(moves) != 20:
        return profile
    if (cutoff - date.fromisoformat(rows[-1]["observation_date"])).days > 7:
        return {**profile, "status": "stale_data"}
    std = statistics.stdev(moves)
    profile["std_bp"] = std
    if math.isclose(std, 0, abs_tol=1e-8):
        return {**profile, "status": "zero_volatility"}
    if not math.isfinite(std) or std > 100000:
        return {**profile, "status": "out_of_range"}
    # Round up to the editable input precision, including very small volatility.
    suggested = max(0.01, math.ceil(std * 100 - 1e-10) / 100)
    if not math.isfinite(suggested) or suggested > 100000:
        return {**profile, "status": "out_of_range"}
    return {**profile, "status": "ok", "suggested_bp": suggested}
