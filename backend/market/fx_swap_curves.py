"""Date-matched OIS diagnostics under an explicit, unverified CSA scenario.

These helpers use discount factors, not tenor-labelled par rates. Reconstructing
the input FX forward is a calibration identity, never an independent PV check.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from datetime import date

from backend.market.fx_liquidity_monitor import PAIRS

CURVE_IDS = {"EUR": "YCSW0514 Index", "USD": "YCSW0490 Index"}


def research_csa() -> dict:
    """A valuation benchmark; does not amend or establish anyone's signed CSA."""
    return dict(
        scenario_id="USD_CASH_SOFR_DAILY_VM_IDEALIZED",
        status="research_assumption_not_contract_terms",
        collateral_currency="USD",
        collateral_asset="cash_only",
        collateral_interest="SOFR",
        variation_margin="daily_bilateral",
        threshold_usd=0,
        minimum_transfer_amount_usd=0,
        margin_lag_days=0,
        haircut=0,
        collateral_currency_option=False,
        initial_margin="not_modelled_not_verified_zero",
        actual_terms_verified=False,
        idealizations=["zero_MTA", "zero_margin_lag", "perfect_VM"],
        alternative_requiring_own_curve="USD cash remunerated at EFFR",
        market_evidence=dict(
            fact="Cash was 67.6% of VM received by survey respondents at year-end 2025",
            date="2026-04-29",
            source_url="https://www.isda.org/2026/04/29/isda-margin-survey-shows-leading-derivatives-firms-collected-record-1-6-trillion-of-margin-in-2025/",
            limit="Not a share of CSA agreements, USD collateral, SOFR terms or FX swaps",
        ),
    )


def dated_discount(nodes: list[dict], curve_day: str, target: str) -> dict:
    """Interpolate log DF in calendar days, preserving negative-rate curves.

    No extrapolation, mixed curve dates/identities, or conflicting duplicate nodes.
    The valuation-date anchor has DF=1; near/far holiday adjustment is upstream.
    """
    anchor, maturity = date.fromisoformat(curve_day), date.fromisoformat(target)
    if maturity < anchor or not nodes:
        raise ValueError("Missing curve or maturity before curve date")
    if {r["curve_date"] for r in nodes} != {curve_day} or len(
        {r["security"] for r in nodes}
    ) != 1:
        raise ValueError("Mixed curve dates or identities")
    points = {anchor: 1.0}
    aliases = 0
    for row in nodes:
        day = date.fromisoformat(row["date"])
        df = float(row["discount_factor"])
        if day <= anchor or not math.isfinite(df) or df <= 0:
            raise ValueError("Invalid or duplicate discount node")
        if day in points:
            if points[day] != df:
                raise ValueError("Conflicting same-date discount factors")
            aliases += 1
        points[day] = df
    days = sorted(points)
    if maturity > days[-1]:
        raise ValueError("Curve extrapolation is disabled")
    i = bisect_left(days, maturity)
    left = right = days[i]
    if right != maturity:
        left = days[i - 1]
        weight = (maturity - left).days / (right - left).days
        df = math.exp(
            (1 - weight) * math.log(points[left]) + weight * math.log(points[right])
        )
    else:
        df = points[right]
    return dict(
        df=df,
        target=target,
        left=left.isoformat(),
        right=right.isoformat(),
        interpolated=left != right,
        identical_alias_rows=aliases,
        method="log_linear_df_calendar_days",
    )


def matched_interval(
    nodes: list[dict], curve_day: str, near: str, far: str, denominator: int = 360
) -> dict:
    """Return D(t,far)/D(t,near) and its equivalent simple interval rate."""
    days = (date.fromisoformat(far) - date.fromisoformat(near)).days
    if days <= 0 or denominator not in (360, 365):
        raise ValueError("Invalid interval or day count")
    n = dated_discount(nodes, curve_day, near)
    f = dated_discount(nodes, curve_day, far)
    ratio = f["df"] / n["df"]
    tau = days / denominator
    return dict(
        near=n,
        far=f,
        days=days,
        year_fraction=tau,
        day_count=f"ACT/{denominator}",
        interval_df=ratio,
        simple_rate=(1 / ratio - 1) / tau,
    )


def local_usd_interval(
    pair: str, near_fx: float, far_fx: float, usd_df: float
) -> float:
    """Conditional local DF ratio under USD collateral, for matching FX dates.

    near_fx is a quote settling on the interval near date, not a cash-today spot.
    Local/USD: R_local = R_USD * F/S; USD/SGD: R_local = R_USD * S/F.
    This ratio alone is not a complete curve from the valuation date.
    """
    if pair not in PAIRS:
        raise ValueError("Unsupported pair")
    if any(not math.isfinite(v) or v <= 0 for v in (near_fx, far_fx, usd_df)):
        raise ValueError("Positive finite FX and DF required")
    return usd_df * (far_fx / near_fx if PAIRS[pair][3] else near_fx / far_fx)


def match_samples(dates: list[dict], curves: list[dict], quotes: dict) -> dict:
    """Join available curve dates and no-fill FX daily quotes; fail closed.

    Daily observations have no synchronized executable timestamp. Consequently
    even successfully matched samples remain indicative and cannot feed a ledger
    as verified CSA curves. Untested currencies/dates remain explicit gaps.
    """
    quotes = {
        (ticker.upper(), field): values for (ticker, field), values in quotes.items()
    }
    groups = {}
    for node in curves:
        groups.setdefault((node["curve_date"], node["security"]), []).append(node)
    rows, gaps = [], []
    for event in dates:
        pair, day, tenor = event["pair"], event["day"], event["tenor"]
        local, spot_ticker, denominator, _ = PAIRS[pair]
        key = {k: event[k] for k in ("pair", "day", "tenor", "near", "far")}
        missing = [c for c in (local, "USD") if not groups.get((day, CURVE_IDS.get(c)))]
        if missing:
            gaps.append(dict(**key, reason="missing_dated_curve", currencies=missing))
            continue
        try:
            local_curve = matched_interval(
                groups[day, CURVE_IDS[local]],
                day,
                event["near"],
                event["far"],
                denominator,
            )
            usd_curve = matched_interval(
                groups[day, CURVE_IDS["USD"]], day, event["near"], event["far"]
            )
        except (ValueError, KeyError, TypeError) as exc:
            gaps.append(dict(**key, reason="invalid_curve", detail=str(exc)))
            continue
        row = dict(
            **key,
            days=local_curve["days"],
            local_day_count=local_curve["day_count"],
            usd_day_count=usd_curve["day_count"],
            local_curve_security=CURVE_IDS[local],
            usd_curve_security=CURVE_IDS["USD"],
            spot_ticker=spot_ticker,
            points_ticker=f"{local}{tenor} Curncy",
            quote_field="PX_LAST",
            forward_scale=4,
            local_ois=local_curve,
            usd_ois=usd_curve,
            local_ois_rate_pct=local_curve["simple_rate"] * 100,
            usd_ois_rate_pct=usd_curve["simple_rate"] * 100,
            fx_status="missing_no_fill",
            assumed_local_usd_interval_df=None,
            local_funding_basis_bp=None,
            independent_pv_reconciled=False,
            synchronized_timestamps_verified=False,
            csa_terms_verified=False,
            net_pnl=None,
            scope="date_matched_indicative_sample_not_verified_CSA_valuation",
        )
        spot = quotes.get((spot_ticker.upper(), "PX_LAST"), {}).get(day)
        points = quotes.get((f"{local}{tenor} CURNCY", "PX_LAST"), {}).get(day)
        if spot is not None and points is not None:
            forward = spot + points * 1e-4  # verified 4dp scale in study metadata
            try:
                ratio = local_usd_interval(
                    pair, spot, forward, usd_curve["interval_df"]
                )
            except (TypeError, ValueError) as exc:
                row.update(fx_status="invalid_quote", fx_error=str(exc))
            else:
                implied = (1 / ratio - 1) / local_curve["year_fraction"]
                row.update(
                    fx_status="same_day_unsynchronized_PX_LAST",
                    near_fx=spot,
                    far_fx=forward,
                    swap_points=points,
                    assumed_local_usd_interval_df=ratio,
                    local_fx_implied_rate_pct=implied * 100,
                    local_funding_basis_bp=(implied - local_curve["simple_rate"]) * 1e4,
                    calibration_reprice_is_independent=False,
                )
        rows.append(row)
    return dict(
        attempted=len(dates),
        matched=len(rows),
        fx_matched=sum(r["assumed_local_usd_interval_df"] is not None for r in rows),
        blocked=len(gaps),
        rows=rows,
        gaps=gaps,
        interpolation="log_linear_df_no_extrapolation",
        full_csa_curve_verified=False,
        net_trade_established=False,
        causal_explanation_established=False,
    )
