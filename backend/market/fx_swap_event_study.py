"""Five-currency research, with explicit separation of evidence and execution.

Calendar reconstruction and short-OIS simple accrual are modelling assumptions,
not vendor historical value dates or a full CSA curve bootstrap. Such observations
can support indicative event diagnostics, but cannot pass the monetary-PnL gate.
Scientific packages are optional and imported only by the research functions.
"""

from __future__ import annotations

import calendar
import math
from collections import defaultdict
from datetime import date
from typing import Callable

from backend.market.fx_liquidity_monitor import LOCAL_OIS, PAIRS, USD_OIS

HORIZONS = (1, 3, 5, 10)
EVENTS = (
    "month_turn",
    "quarter_turn",
    "year_turn",
    "june_turn",
    "march_turn",
    "usd_up",
)


def _ql_date(day: str):
    import QuantLib as ql

    d = date.fromisoformat(day)
    return ql.Date(d.day, d.month, d.year)


def joint_calendar(pair: str):
    import QuantLib as ql

    local = PAIRS[pair][0]
    calendars = {
        "EUR": ql.TARGET(),
        "GBP": ql.UnitedKingdom(ql.UnitedKingdom.Settlement),
        "AUD": ql.Australia(ql.Australia.Settlement),
        "NZD": ql.NewZealand(ql.NewZealand.Wellington),
        "SGD": ql.Singapore(),
    }
    return ql.JointCalendar(
        calendars[local], ql.UnitedStates(ql.UnitedStates.Settlement), ql.JoinHolidays
    )


def model_value_dates(pair: str, day: str, tenor: str) -> tuple[str, str]:
    """Joint-calendar T+2 / modified-following EOM *model*, never vendor dates."""
    import QuantLib as ql

    cal = joint_calendar(pair)
    near = cal.advance(_ql_date(day), 2, ql.Days)
    far = cal.advance(near, ql.Period(tenor), ql.ModifiedFollowing, True)
    return near.ISO(), far.ISO()


def local_basis_bp(
    pair: str,
    spot: float,
    points: float,
    usd_pct: float,
    local_pct: float,
    near: str,
    far: str,
    scale: int = 4,
) -> float:
    """Matched dates and correct quote direction; rates in percent, result bp."""
    days = (date.fromisoformat(far) - date.fromisoformat(near)).days
    forward = spot + points * 10**-scale
    _, _, dc, front = PAIRS[pair]
    if days <= 0 or spot <= 0 or forward <= 0:
        raise ValueError("Invalid FX levels or value dates")
    if not all(math.isfinite(v) for v in (spot, points, usd_pct, local_pct)):
        raise ValueError("Non-finite rate/quote")
    ratio = spot / forward if front else forward / spot
    implied = (ratio * (1 + usd_pct / 100 * days / 360) - 1) / (days / dc) * 100
    return (implied - local_pct) * 100


def bh_adjust(values: list[float | None]) -> list[float | None]:
    """Benjamini-Hochberg over the complete estimable hypothesis family."""
    valid = sorted(
        (v, i) for i, v in enumerate(values) if v is not None and math.isfinite(v)
    )
    out, bound = [None] * len(values), 1.0
    for rank in range(len(valid), 0, -1):
        p, index = valid[rank - 1]
        bound = min(bound, p * len(valid) / rank)
        out[index] = bound
    return out


def date_hac_fit(x, y, dates: list[str], lag: int) -> dict:
    """OLS with date-aggregated Newey-West scores, preserving pair dependence."""
    import numpy as np

    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n, k = x.shape
    if n <= k + 5 or np.linalg.matrix_rank(x) != k:
        raise ValueError("Insufficient observations or rank-deficient design")
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    grouped = defaultdict(lambda: np.zeros(k))
    for day, row, error in zip(dates, x, residual, strict=True):
        grouped[day] += row * error
    ordered = sorted(grouped)
    if len(ordered) <= max(k + 2, lag + 2):
        raise ValueError("Insufficient independent dates for HAC")
    scores = np.asarray([grouped[d] for d in ordered])
    meat = scores.T @ scores
    for ell in range(1, min(lag, len(scores) - 1) + 1):
        cross = scores[ell:].T @ scores[:-ell]
        meat += (1 - ell / (lag + 1)) * (cross + cross.T)
    bread = np.linalg.inv(x.T @ x)
    covariance = bread @ meat @ bread * n / (n - k)
    return dict(
        beta=beta, covariance=covariance, n=n, dates=len(ordered), df=len(ordered) - k
    )


def estimate_contrast(fit: dict, weights: list[float]) -> dict:
    import numpy as np
    from scipy.stats import t

    c = np.asarray(weights)
    effect = float(c @ fit["beta"])
    variance = float(c @ fit["covariance"] @ c)
    if variance <= 0:
        return dict(effect_bp=effect, se_bp=None, p=None, ci95=None)
    se = math.sqrt(variance)
    cutoff = float(t.ppf(0.975, fit["df"]))
    return dict(
        effect_bp=effect,
        se_bp=se,
        p=float(2 * t.sf(abs(effect / se), fit["df"])),
        ci95=[effect - cutoff * se, effect + cutoff * se],
    )


def block_bootstrap_means(
    rows: list[dict], block: int, repetitions: int = 399, seed: int = 7110
) -> dict:
    """Resample common calendar-time blocks, never individual currency rows."""
    import numpy as np

    dates = sorted({r["day"] for r in rows})
    pairs = sorted({r["pair"] for r in rows})
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["day"]].append(row)
    if len(dates) < 2 * block:
        return {}
    rng, draws = np.random.default_rng(seed), defaultdict(list)
    sums, counts = np.zeros((len(dates), len(pairs))), np.zeros(
        (len(dates), len(pairs))
    )
    for i, day in enumerate(dates):
        for row in grouped[day]:
            if row["event"]:
                j = pairs.index(row["pair"])
                sums[i, j] += row["outcome"]
                counts[i, j] += 1
    for _ in range(repetitions):
        sample = []
        while len(sample) < len(dates):
            start = int(rng.integers(0, len(dates) - block + 1))
            sample.extend(range(start, start + block))
        sampled = sample[: len(dates)]
        total, count = sums[sampled].sum(axis=0), counts[sampled].sum(axis=0)
        for j, pair in enumerate(pairs):
            if count[j]:
                draws[pair].append(float(total[j] / count[j]))
    return {
        pair: [float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975))]
        for pair, v in draws.items()
        if len(v) >= repetitions * 0.9
    }


def _turn_flags(near: str, far: str) -> dict[str, int]:
    """Premium windows follow the contract's value dates, not trade-date labels."""
    a, b = date.fromisoformat(near), date.fromisoformat(far)
    ends = []
    for year in range(a.year, b.year + 1):
        for month in range(1, 13):
            end = date(year, month, calendar.monthrange(year, month)[1])
            if a <= end < b:
                ends.append(end)
    return dict(
        month_turn=int(bool(ends)),
        quarter_turn=int(any(d.month in (3, 6, 9, 12) for d in ends)),
        year_turn=int(any(d.month == 12 for d in ends)),
        june_turn=int(any(d.month == 6 for d in ends)),
        march_turn=int(any(d.month == 3 for d in ends)),
    )


def build_panel(
    quotes: dict, vendor_dates: dict | None = None, events: list[dict] | None = None
) -> tuple[list[dict], dict]:
    """No asof/forward filling of quotes or curves; missing joins are counted."""
    import numpy as np

    vendor_dates = vendor_dates or {}
    panel, audit = [], dict(
        crossed_quotes=0, vendor_dates=0, model_dates=0, missing_joins={}
    )
    get = lambda ticker, field="PX_LAST": quotes.get(
        (ticker.upper(), field), {}
    )  # noqa: E731
    for pair, (local, spot_ticker, _, _) in PAIRS.items():
        spot = get(spot_ticker)
        for index, tenor in enumerate(("1W", "1M", "3M")):
            ois_ticker = LOCAL_OIS[local][index]
            if ois_ticker is None:
                audit["missing_joins"][
                    f"{pair} {tenor}"
                ] = "No verified 1W local OIS node"
                continue
            points_ticker = f"{local}{tenor} Curncy"
            points, usd, loc = get(points_ticker), get(USD_OIS[index]), get(ois_ticker)
            common = sorted(set(spot) & set(points) & set(usd) & set(loc))
            audit["missing_joins"][f"{pair} {tenor}"] = len(set(spot) - set(common))
            for d in common:
                dates = vendor_dates.get((pair, d, tenor))
                near, far = dates if dates else model_value_dates(pair, d, tenor)
                audit["vendor_dates" if dates else "model_dates"] += 1
                bid = get(points_ticker, "PX_BID").get(d)
                ask = get(points_ticker, "PX_ASK").get(d)
                sbid = get(spot_ticker, "PX_BID").get(d)
                sask = get(spot_ticker, "PX_ASK").get(d)
                crossed = (bid is not None and ask is not None and bid > ask) or (
                    sbid is not None and sask is not None and sbid > sask
                )
                if crossed:
                    audit["crossed_quotes"] += 1
                    continue
                s = (
                    (sbid + sask) / 2
                    if sbid is not None and sask is not None
                    else spot[d]
                )
                p = (
                    (bid + ask) / 2
                    if bid is not None and ask is not None
                    else points[d]
                )
                row = dict(
                    pair=pair,
                    day=d,
                    tenor=tenor,
                    near=near,
                    far=far,
                    date_source="vendor" if dates else "QuantLib_joint_T2_model",
                    spot=s,
                    points=p,
                    usd_ois=usd[d],
                    local_ois=loc[d],
                    basis=local_basis_bp(pair, s, p, usd[d], loc[d], near, far),
                    spread_pips=None if bid is None or ask is None else ask - bid,
                    executable=False,
                    **_turn_flags(near, far),
                )
                panel.append(row)
    # Controls refer only to observations at t or earlier, never future returns.
    by_key = defaultdict(list)
    for row in panel:
        by_key[row["pair"], row["tenor"]].append(row)
    dxy, vix = get("DXY Curncy"), get("VIX Index")
    sofr, effr = get("SOFRRATE Index"), get("FEDL01 Index")
    cash_dates = sorted(set(sofr) & set(effr))
    dxy_days = sorted(dxy)
    dollar_returns = {
        dxy_days[i]: math.log(dxy[dxy_days[i]] / dxy[dxy_days[i - 1]]) * 100
        for i in range(1, len(dxy_days))
        if dxy[dxy_days[i]] > 0 and dxy[dxy_days[i - 1]] > 0
    }
    dollar_history = []
    dollar_z = {}
    for d, value in sorted(dollar_returns.items()):
        if len(dollar_history) >= 60:
            prior = dollar_history[-60:]
            sd = float(np.std(prior, ddof=1))
            if sd:
                dollar_z[d] = (value - float(np.mean(prior))) / sd
        dollar_history.append(value)
    for series in by_key.values():
        for i, row in enumerate(series):
            prev = series[i - 1] if i else row
            d, prior_day = row["day"], prev["day"]
            # SOFR/EFFR effective-day fixings are released the next business
            # day. Same-effective-day values would be future information.
            known_cash = [day for day in cash_dates if day < d]
            cash_day = known_cash[-1] if known_cash else None
            row.update(
                d_local_ois=row["local_ois"] - prev["local_ois"],
                d_usd_ois=row["usd_ois"] - prev["usd_ois"],
                usd_up=int(dollar_z[d] > 1) if d in dollar_z else None,
                dollar_return=dollar_returns.get(d),
                vix=vix.get(d),
                usd_cash_spread=(
                    (sofr[cash_day] - effr[cash_day]) * 100
                    if cash_day
                    and (date.fromisoformat(d) - date.fromisoformat(cash_day)).days <= 5
                    else None
                ),
                control_gap_days=(
                    date.fromisoformat(d) - date.fromisoformat(prior_day)
                ).days,
            )
    event_columns = sorted(
        {f"external:{event['pair']}:{event['event_type']}" for event in (events or [])}
    )
    for row in panel:
        for column in event_columns:
            row[column] = 0
    audit["imported_events_used"] = 0
    for event in events or []:
        # Date-only availability is conservatively actionable on a later quote,
        # never on the historical effective date or the same closing mark.
        candidates = sorted(
            {
                r["day"]
                for r in panel
                if r["pair"] == event["pair"]
                and r["day"] > max(event["available_date"], event["event_date"])
            }
        )
        if not candidates:
            continue
        entry = candidates[0]
        column = f"external:{event['pair']}:{event['event_type']}"
        for row in panel:
            if row["day"] == entry:
                row[column] += event["value"]
        audit["imported_events_used"] += 1
    return panel, audit


def event_study(panel: list[dict], repetitions: int = 399) -> dict:
    """Predeclared pair interactions; pooled contrasts; whole-family FDR.

    This measures conditional forward basis responses during premium windows.
    It is neither a causal surprise design nor a trading-return backtest.
    """
    import numpy as np
    import QuantLib as ql

    results, contrasts, blocked, rolling = [], [], [], []
    pairs = list(PAIRS)
    for tenor in ("1W", "1M", "3M"):
        by_pair = {
            p: sorted(
                (r for r in panel if r["pair"] == p and r["tenor"] == tenor),
                key=lambda r: r["day"],
            )
            for p in pairs
        }
        # Each horizon advances the pair's joint banking calendar. If the exact
        # target date is absent, omit it; do not count the next quote as day 1.
        eligible = [p for p in pairs if by_pair[p]]
        if len(eligible) < 2:
            blocked.append(
                dict(
                    tenor=tenor, reason="Fewer than two currencies with matching curves"
                )
            )
            continue
        mappings = {p: {r["day"]: r for r in by_pair[p]} for p in eligible}
        for horizon in HORIZONS:
            observations = []
            for p in eligible:
                cal = joint_calendar(p)
                for d in sorted(mappings[p]):
                    if not cal.isBusinessDay(_ql_date(d)):
                        continue
                    end_day = cal.advance(_ql_date(d), horizon, ql.Days).ISO()
                    if end_day not in mappings[p]:
                        continue
                    row = mappings[p][d]
                    observations.append(
                        dict(
                            row,
                            outcome=mappings[p][end_day]["basis"] - row["basis"],
                            end_day=end_day,
                        )
                    )
            observations.sort(key=lambda r: (r["day"], r["pair"]))
            external = sorted(
                {key for r in observations for key in r if key.startswith("external:")}
            )
            for event in (*EVENTS, *external):
                for split in ("all", "train_2020_2023", "oos_2024_onward"):
                    selected = [
                        r
                        for r in observations
                        if split == "all"
                        or (
                            r["end_day"] <= "2023-12-31"
                            if split.startswith("train")
                            else r["day"] >= "2024-01-01"
                        )
                    ]
                    selected = [
                        dict(r, event=r[event])
                        for r in selected
                        if r[event] is not None
                        and all(
                            r[k] is not None
                            for k in ("dollar_return", "vix", "usd_cash_spread")
                        )
                    ]
                    if len(selected) < 100:
                        blocked.append(
                            dict(
                                tenor=tenor,
                                horizon=horizon,
                                event=event,
                                split=split,
                                reason="Too few complete contemporaneous controls",
                                rows=len(selected),
                            )
                        )
                        continue
                    if any(
                        len({r["event"] for r in selected if r["pair"] == p}) < 2
                        for p in eligible
                    ):
                        blocked.append(
                            dict(
                                tenor=tenor,
                                horizon=horizon,
                                event=event,
                                split=split,
                                reason="Event constant within at least one currency; interaction not identifiable",
                            )
                        )
                        continue
                    names = [f"intercept:{p}" for p in eligible] + [
                        f"event:{p}" for p in eligible
                    ]
                    x = [
                        [int(r["pair"] == p) for p in eligible]
                        + [int(r["pair"] == p) * r["event"] for p in eligible]
                        for r in selected
                    ]
                    controls = (
                        "d_local_ois",
                        "d_usd_ois",
                        "dollar_return",
                        "vix",
                        "usd_cash_spread",
                        "month_turn",
                        "quarter_turn",
                        "year_turn",
                    )
                    # Add a control only if it raises rank. Explicitly report the
                    # selected columns; never use a pseudoinverse for events.
                    for control in controls:
                        if control == event:
                            continue
                        column = np.asarray([r[control] for r in selected])
                        sd = float(column.std())
                        if sd < 1e-10:
                            continue
                        column = (column - column.mean()) / sd
                        candidate = np.column_stack((x, column))
                        if np.linalg.matrix_rank(candidate) == len(names) + 1:
                            x = candidate
                            names.append(control)
                    try:
                        union_dates = sorted(
                            {r[k] for r in selected for k in ("day", "end_day")}
                        )
                        date_index = {d: i for i, d in enumerate(union_dates)}
                        overlap_lag = max(
                            10,
                            max(
                                date_index[r["end_day"]] - date_index[r["day"]]
                                for r in selected
                            ),
                        )
                        fit = date_hac_fit(
                            x,
                            [r["outcome"] for r in selected],
                            [r["day"] for r in selected],
                            overlap_lag,
                        )
                    except ValueError as exc:
                        blocked.append(
                            dict(
                                tenor=tenor,
                                horizon=horizon,
                                event=event,
                                split=split,
                                reason=str(exc),
                            )
                        )
                        continue
                    bootstrap = (
                        block_bootstrap_means(
                            selected, max(20, 2 * overlap_lag), repetitions
                        )
                        if split == "all"
                        else {}
                    )
                    episode_counts = {}
                    for p in eligible:
                        weights = [float(n == f"event:{p}") for n in names]
                        estimate = estimate_contrast(fit, weights)
                        erows = [r for r in selected if r["pair"] == p and r["event"]]
                        # Count contiguous premium-window episodes, not all rows
                        # inside the same turn as independent events.
                        timeline = [r for r in selected if r["pair"] == p]
                        episodes = sum(
                            bool(r["event"])
                            and (i == 0 or not timeline[i - 1]["event"])
                            for i, r in enumerate(timeline)
                        )
                        episode_counts[p] = episodes
                        results.append(
                            dict(
                                pair=p,
                                tenor=tenor,
                                horizon=horizon,
                                event=event,
                                split=split,
                                **estimate,
                                rows=fit["n"],
                                independent_dates=fit["dates"],
                                hac_lag=overlap_lag,
                                event_rows=len(erows),
                                event_episodes=episodes,
                                years=len({r["day"][:4] for r in erows}),
                                mean_change_bp=(
                                    float(np.mean([r["outcome"] for r in erows]))
                                    if erows
                                    else None
                                ),
                                median_change_bp=(
                                    float(np.median([r["outcome"] for r in erows]))
                                    if erows
                                    else None
                                ),
                                block_bootstrap_mean_ci95=bootstrap.get(p),
                                controls=names,
                                sufficient_episodes=episodes >= 8,
                            )
                        )
                    for i, p in enumerate(eligible):
                        for q in eligible[i + 1 :]:
                            weights = [
                                float(n == f"event:{p}") - float(n == f"event:{q}")
                                for n in names
                            ]
                            contrasts.append(
                                dict(
                                    pair=p,
                                    versus=q,
                                    tenor=tenor,
                                    horizon=horizon,
                                    event=event,
                                    split=split,
                                    pair_event_episodes=episode_counts[p],
                                    versus_event_episodes=episode_counts[q],
                                    sufficient_episodes=min(
                                        episode_counts[p], episode_counts[q]
                                    )
                                    >= 8,
                                    **estimate_contrast(fit, weights),
                                )
                            )
                # Frozen specification, yearly re-estimation; no threshold or
                # strategy selection from the held-out year's outcomes.
                for year in sorted(
                    {
                        int(r["day"][:4])
                        for r in observations
                        if r["day"] >= "2024-01-01"
                    }
                ):
                    for p in eligible:
                        train = [
                            r
                            for r in observations
                            if r["pair"] == p
                            and r[event]
                            and int(r["end_day"][:4]) < year
                        ]
                        test = [
                            r
                            for r in observations
                            if r["pair"] == p
                            and r[event]
                            and int(r["day"][:4]) == year
                            and int(r["end_day"][:4]) == year
                        ]
                        if len(train) >= 20 and test:
                            prior_timeline = [
                                r
                                for r in observations
                                if r["pair"] == p and int(r["end_day"][:4]) < year
                            ]
                            train_episodes = sum(
                                bool(r[event])
                                and (i == 0 or not prior_timeline[i - 1][event])
                                for i, r in enumerate(prior_timeline)
                            )
                            test_timeline = [
                                r
                                for r in observations
                                if r["pair"] == p
                                and int(r["day"][:4]) == year
                                and int(r["end_day"][:4]) == year
                            ]
                            test_episodes = sum(
                                bool(r[event])
                                and (i == 0 or not test_timeline[i - 1][event])
                                for i, r in enumerate(test_timeline)
                            )
                            direction = (
                                1
                                if sum(r["outcome"] * r[event] for r in train) > 0
                                else -1
                            )
                            rolling.append(
                                dict(
                                    pair=p,
                                    tenor=tenor,
                                    horizon=horizon,
                                    event=event,
                                    test_year=year,
                                    train_rows=len(train),
                                    test_rows=len(test),
                                    train_event_episodes=train_episodes,
                                    test_event_episodes=test_episodes,
                                    train_event_years=len(
                                        {r["day"][:4] for r in train}
                                    ),
                                    sufficient_training_episodes=train_episodes >= 8,
                                    sufficient_test_episodes=test_episodes >= 8,
                                    frozen_direction=direction,
                                    mean_signed_basis_change_bp=float(
                                        np.mean(
                                            [
                                                direction
                                                * (1 if r[event] > 0 else -1)
                                                * r["outcome"]
                                                for r in test
                                            ]
                                        )
                                    ),
                                    tradable_pnl=False,
                                )
                            )
    family = results + contrasts
    for row, qvalue in zip(family, bh_adjust([r["p"] for r in family]), strict=True):
        row["fdr_q"] = qvalue
    return dict(
        results=results,
        currency_contrasts=contrasts,
        rolling_diagnostics=rolling,
        blocked=blocked,
        inference="date-score Newey-West, Student-t approximation; exploratory conditional association",
    )


def contract_pv_quote(
    cashflows: list[dict],
    valuation_date: str,
    spot: float,
    base_discount: Callable[[str], float],
    quote_discount: Callable[[str], float],
    *,
    base_cash: float,
    quote_cash: float,
    costs_quote: float,
) -> float:
    """Remaining actual-date cash flows plus funded near-leg cash accounts.

    The caller must supply accrued cash accounts and verified residual-date
    collateral-consistent discount curves, including FX basis. It is an error to
    pass rolling-tenor price changes or omit the financed near cash balances.
    """
    if spot <= 0 or costs_quote < 0:
        raise ValueError("Invalid spot or cost")
    pv = base_cash * spot + quote_cash - costs_quote
    for flow in cashflows:
        if flow["date"] <= valuation_date:
            raise ValueError("Settled flows belong in the funded cash accounts")
        db, dq = base_discount(flow["date"]), quote_discount(flow["date"])
        if db <= 0 or dq <= 0 or not all(math.isfinite(v) for v in (db, dq)):
            raise ValueError("Invalid discount factor")
        pv += flow["base"] * spot * db + flow["quote"] * dq
    if not math.isfinite(pv):
        raise ValueError("Invalid portfolio value")
    return pv
