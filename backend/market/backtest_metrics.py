"""Unit-aware moves: DV01 bp for rates, fixed-entry-notional bp for prices."""


def is_return(item):
    return item.get("unit", "pct") not in ("pct", "bp")


def level_factor(item):
    return 1 if item.get("unit", "pct") == "bp" else 100


def signal_move(base, current, item):
    return (
        (current / base - 1) * 10000
        if is_return(item)
        else (current - base) * level_factor(item)
    )


def pnl_move(entry, mark, item):
    return (
        (mark / entry - 1) * 10000
        if is_return(item)
        else (entry - mark) * level_factor(item)
    )
