"""Morning FX funding curves from same-day Bloomberg product observations."""

from __future__ import annotations

from backend.market.fx_liquidity_monitor import (
    LOCAL_OIS,
    OIS_TENORS,
    PAIRS,
    USD_OIS,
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
