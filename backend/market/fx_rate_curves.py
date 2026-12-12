"""Morning FX funding curves from same-day Bloomberg product observations."""

from __future__ import annotations

import math
from datetime import date

from backend.market.fx_liquidity_monitor import (
    LOCAL_OIS,
    OIS_TENORS,
    PAIRS,
    PIP,
    USD_OIS,
    implied_local_funding_pct,
)

# Keep the frozen research/backtest universe at its original three short tenors.
DAYS = dict((*OIS_TENORS, ("6M", 180), ("1Y", 365)))
OIS = {
    currency: dict(zip(DAYS, (*short, f"{prefix}F Curncy", f"{prefix}1 Curncy")))
    for currency, short, prefix in (
        ("USD", USD_OIS, "USOSFR"),
        ("EUR", LOCAL_OIS["EUR"], "EESWE"),
        ("GBP", LOCAL_OIS["GBP"], "BPSWS"),
        ("AUD", LOCAL_OIS["AUD"], "ADSO"),
        ("NZD", LOCAL_OIS["NZD"], "NDSO"),
        ("SGD", LOCAL_OIS["SGD"], "SDSOA"),
    )
}
EXISTING_SPOTS = {"EUR": "EURUSD Curncy", "GBP": "GBPUSD Curncy"}


def fx_rate_instruments():
    """Extra inputs for the product refresh, separate from tradable product rows."""
    items = []

    def add(currency, tenor, ticker):
        spot = tenor == "SPOT"
        items.append(
            dict(
                series_id=f"PRODUCT_FXRATE_{currency}_{tenor}",
                country={"EUR": "EA", "GBP": "UK"}.get(currency, "US"),
                asset_class="fx_rate",
                name=f"{currency} Spot" if spot else f"{currency} OIS {tenor}",
                ticker=ticker,
                field="PX_LAST",
                tenor=tenor,
                unit="fx" if spot else "pct",
                transform="identity",
                active=True,
            )
        )

    for currency, quotes in OIS.items():
        for tenor, ticker in quotes.items():
            # The USD 1Y SOFR quote already exists as PRODUCT_USD_IRS_1Y.
            if ticker and ticker != "USOSFR1 Curncy":
                add(currency, tenor, ticker)
    for currency, ticker, _, _ in PAIRS.values():
        if currency not in EXISTING_SPOTS:
            add(currency, "SPOT", ticker)
    return items


def _node(spot, pips, usd, local, days, denominator, front):
    node = dict(implied=None, ois=local, usd_implied=None, usd_ois=usd)
    if spot is None or spot <= 0 or pips is None:
        return node
    forward = spot + pips * PIP
    if forward <= 0:
        return node
    if usd is not None:
        node["implied"] = implied_local_funding_pct(
            spot, pips, usd, days, denominator, front
        )
    if local is not None:
        # Invert the same CIP equation using the local OIS as the known leg.
        ratio = forward / spot if front else spot / forward
        growth = ratio * (1 + local / 100 * days / denominator)
        node["usd_implied"] = (growth - 1) * 360 / days * 100
    return node


def build_curves(history, forwards):
    """One date for all tenors and both legs. Never carry quotes across dates."""
    instruments = {(row["fx_pair"], row["tenor"]): row for row in forwards}
    dates = sorted(
        {
            day
            for quotes in OIS.values()
            for ticker in quotes.values()
            for day in history.get(ticker, {})
        },
        reverse=True,
    )
    frames = []
    for day in dates[:2]:
        # Match the product table's Daily baseline tolerance (target day minus 7).
        if (date.fromisoformat(dates[0]) - date.fromisoformat(day)).days > 8:
            break

        def quote(ticker):
            value = history.get(ticker, {}).get(day)
            return value if value is not None and math.isfinite(value) else None

        pairs = {}
        for pair, (local, ticker, denominator, front) in PAIRS.items():
            spot = quote(EXISTING_SPOTS.get(local, ticker))
            nodes = {}
            for tenor, days in DAYS.items():
                instrument = instruments[pair, tenor]
                points = quote(instrument["ticker"])
                nodes[tenor] = _node(
                    spot,
                    (
                        None
                        if points is None
                        else points / 10 ** instrument["forward_scale"] / PIP
                    ),
                    quote(OIS["USD"][tenor]),
                    quote(OIS[local][tenor]),
                    days,
                    denominator,
                    front,
                )
            pairs[pair] = nodes
        frames.append(dict(date=day, pairs=pairs))
    return frames
