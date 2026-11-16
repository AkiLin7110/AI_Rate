"""Unit-aware moves: DV01 bp for rates, fixed-entry-notional bp for prices."""


def is_points(item):
    return item.get("unit") == "points"


def is_return(item):
    return item.get("unit", "pct") not in ("pct", "bp", "points")


def level_factor(item):
    return 1 if item.get("unit", "pct") in ("bp", "points") else 100


def move_unit(item):
    return (
        "points" if is_points(item) else "return_bp" if is_return(item) else "market_bp"
    )


def strategy_cost(item, parameters):
    return (
        parameters.get("point_cost", 1)
        if is_points(item)
        else (
            parameters.get("return_cost_bp", 5)
            if is_return(item)
            else parameters["cost_bp"]
        )
    )


def signal_move(base, current, item):
    return (
        (current / base - 1) * 10000
        if is_return(item)
        else (current - base) * level_factor(item)
    )


def pnl_move(entry, mark, item):
    if is_points(item):
        return mark - entry
    return (
        (mark / entry - 1) * 10000
        if is_return(item)
        else (entry - mark) * level_factor(item)
    )
