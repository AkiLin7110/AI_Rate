"""Exploratory funded FX-swap simulation, not verified execution/CSA PnL.

Trades have fixed cash-flow dates; long holds explicitly roll. Only observed
same-day inputs are used. OIS par quotes are disclosed flat short-rate proxies,
including a cash-to-spot anchor where ON/TN data are absent. All failures remain
in the signal/portfolio record. No market-data or operational DB is modified.
"""

from __future__ import annotations

import math
import random
import statistics
from datetime import date, timedelta

from backend.market import fx_swap_event_study as study
from backend.market.fx_liquidity_monitor import LOCAL_OIS, PAIRS, USD_OIS
from backend.market.fx_swap_execution import DIRECTIONS, assumed_fill

HORIZONS = (1, 3, 5, 10)
TRAIN_END = "2023-12-31"


class MarketGap(ValueError):
    """Missing input, never a zero price or an assumed fill."""


def calendar_for(pairs):
    import QuantLib as ql

    calendars = [study.joint_calendar(p) for p in pairs]
    return (
        calendars[0]
        if len(calendars) == 1
        else ql.JointCalendar(calendars[0], calendars[1], ql.JoinHolidays)
    )


def advance(cal, day, count):
    import QuantLib as ql

    return cal.advance(study._ql_date(day), count, ql.Days).ISO()


def banking_days(cal, start, end):
    day, last = date.fromisoformat(start), date.fromisoformat(end)
    result = []
    while day <= last:
        if cal.isBusinessDay(study._ql_date(day.isoformat())):
            result.append(day.isoformat())
        day += timedelta(days=1)
    return result


class ModelMarket:
    def __init__(self, quotes, date_overrides=None):
        self.quotes = {(t.upper(), f): v for (t, f), v in quotes.items()}
        self.date_overrides = date_overrides or {}
        self._contexts = {}
        self._dates = {}

    def value(self, ticker, field, day):
        value = self.quotes.get((ticker.upper(), field), {}).get(day)
        if value is None or not math.isfinite(value):
            raise MarketGap(f"missing_same_day_input:{ticker}:{field}:{day}")
        return value

    def rate(self, currency, day):
        tickers = USD_OIS if currency == "USD" else LOCAL_OIS[currency]
        for index, ticker in enumerate(tickers):
            if ticker:
                value = self.quotes.get((ticker.upper(), "PX_LAST"), {}).get(day)
                if value is not None and math.isfinite(value):
                    return value / 100, ticker, ("1W", "1M", "3M")[index]
        raise MarketGap(f"missing_same_day_OIS_proxy:{currency}:{day}")

    def dates(self, pair, day, tenor="1W"):
        key = pair, day, tenor
        if key in self._dates:
            return self._dates[key]
        values = self.date_overrides.get((pair, day, tenor))
        if values:
            result = values[0], values[1], "vendor_reference_date_recalculation"
        else:
            near, far = study.model_value_dates(pair, day, tenor)
            result = near, far, "joint_calendar_model"
        self._dates[key] = result
        return result

    def context(self, pair, day):
        key = pair, day
        if key in self._contexts:
            return self._contexts[key]
        local, spot, denominator, front = PAIRS[pair]
        sb, sa = (self.value(spot, f, day) for f in ("PX_BID", "PX_ASK"))
        pb, pa = (self.value(f"{local}1W Curncy", f, day) for f in ("PX_BID", "PX_ASK"))
        if sb <= 0 or sb > sa or pb > pa:
            raise MarketGap(f"invalid_or_crossed_quotes:{pair}:{day}")
        local_rate, local_ticker, rate_tenor = self.rate(local, day)
        usd_rate, usd_ticker, usd_tenor = self.rate("USD", day)
        near, far, date_source = self.dates(pair, day)
        result = dict(
            pair=pair,
            day=day,
            spot=(sb + sa) / 2,
            points_bid=pb,
            points_ask=pa,
            near=near,
            far=far,
            date_source=date_source,
            local_rate=local_rate,
            usd_rate=usd_rate,
            local_rate_ticker=local_ticker,
            local_rate_tenor=rate_tenor,
            usd_rate_ticker=usd_ticker,
            usd_rate_tenor=usd_tenor,
            local_denominator=denominator,
            front=front,
        )
        self._contexts[key] = result
        return result

    @staticmethod
    def df(rate, start, end, denominator):
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
        factor = 1 + rate * days / denominator
        if days < 0 or factor <= 0 or not math.isfinite(factor):
            raise MarketGap("invalid_short_OIS_proxy_discount")
        return 1 / factor

    def usd_df(self, ctx, target):
        return self.df(ctx["usd_rate"], ctx["day"], target, 360)

    def cash_fx(self, ctx, stub_shift_bp=0):
        dl = self.df(
            ctx["local_rate"] + stub_shift_bp / 10000,
            ctx["day"],
            ctx["near"],
            ctx["local_denominator"],
        )
        du = self.usd_df(ctx, ctx["near"])
        return ctx["spot"] * (du / dl if ctx["front"] else dl / du)

    def forward(self, pair, day, target, multiplier=1, stub_shift_bp=0):
        """Cash/OIS stub then actual-date points interpolation; no far extrapolation.

        Half-spreads concern swap points only, not spot spreads. Stub spreads are
        proportional 1W proxies, not observed ON/TN quotes or executable RFQs.
        """
        ctx = self.context(pair, day)
        if target < day:
            raise MarketGap("cannot_value_a_past_cashflow")
        cash = self.cash_fx(ctx, stub_shift_bp)
        half_week = (ctx["points_ask"] - ctx["points_bid"]) * 0.5e-4
        if target < ctx["near"]:
            dl = self.df(
                ctx["local_rate"] + stub_shift_bp / 10000,
                day,
                target,
                ctx["local_denominator"],
            )
            du = self.usd_df(ctx, target)
            forward = cash * (dl / du if ctx["front"] else du / dl)
            width = half_week * (
                (date.fromisoformat(ctx["near"]) - date.fromisoformat(target)).days
                / (
                    date.fromisoformat(ctx["far"]) - date.fromisoformat(ctx["near"])
                ).days
            )
            if target == day:
                width = 0.0
            return forward, width * multiplier, "OIS_cash_spot_stub_model"
        nodes = [(ctx["near"], 0.0, 0.0)]
        local = PAIRS[pair][0]
        for tenor in ("1W", "1M", "3M"):
            near, far, _ = self.dates(pair, day, tenor)
            if near != ctx["near"]:
                raise MarketGap("inconsistent_forward_curve_near_dates")
            try:
                bid, ask = (
                    self.value(f"{local}{tenor} Curncy", f, day)
                    for f in ("PX_BID", "PX_ASK")
                )
            except MarketGap:
                continue
            if bid > ask:
                raise MarketGap("crossed_forward_curve_node")
            nodes.append((far, (bid + ask) * 0.5e-4, (ask - bid) * 0.5e-4))
        nodes.sort()
        for index, (right, points, width) in enumerate(nodes):
            if target == right:
                result = ctx["spot"] + points
                if result <= 0:
                    raise MarketGap("nonpositive_forward")
                return result, width * multiplier, "observed_tenor_or_spot_node"
            if target < right and index:
                left, lp, lw = nodes[index - 1]
                weight = (
                    date.fromisoformat(target) - date.fromisoformat(left)
                ).days / (date.fromisoformat(right) - date.fromisoformat(left)).days
                result = ctx["spot"] + lp * (1 - weight) + points * weight
                if result <= 0:
                    raise MarketGap("nonpositive_interpolated_forward")
                return (
                    result,
                    multiplier * (lw * (1 - weight) + width * weight),
                    "calendar_day_points_interpolation",
                )
        raise MarketGap("uncovered_original_maturity_no_extrapolation")


class LegBook:
    """Two-currency funded cash accounts and once-only dated settlements."""

    def __init__(
        self,
        market,
        pair,
        entry,
        exit_day,
        usd_notional,
        direction,
        multiplier=1,
        stub_shift_bp=0,
    ):
        self.market, self.pair = market, pair
        self.entry, self.exit_day, self.current = entry, exit_day, entry
        self.direction, self.multiplier, self.stub_shift_bp = (
            direction,
            multiplier,
            stub_shift_bp,
        )
        self.cal = study.joint_calendar(pair)
        ctx = market.context(pair, entry)
        self.notional = usd_notional / ctx["spot"] if ctx["front"] else usd_notional
        self.reference_usd = usd_notional
        self.cash = {mode: [0.0, 0.0] for mode in ("gross", "net")}
        self.contracts, self.ledger = [], []
        self.open_swap(entry, is_roll=False)

    def open_swap(self, day, *, is_roll):
        ctx = self.market.context(self.pair, day)
        try:
            fill = assumed_fill(
                self.pair,
                day,
                ctx["near"],
                ctx["far"],
                DIRECTIONS[0 if self.direction == 1 else 1],
                ctx["spot"],
                ctx["points_bid"],
                ctx["points_ask"],
                notional_base=self.notional,
                spread_multiplier=self.multiplier,
            )
        except ValueError as exc:
            raise MarketGap(f"invalid_swap_fill:{exc}") from exc
        if is_roll and ctx["near"] != self.contracts[-1]["far"]:
            raise MarketGap("roll_near_does_not_match_expiring_far")
        fill.update(
            contract_index=len(self.contracts),
            is_roll=is_roll,
            date_source=ctx["date_source"],
            near_settled=False,
            far_settled=False,
            far_quote_gross=self.direction
            * self.notional
            * (ctx["spot"] + (ctx["points_bid"] + ctx["points_ask"]) * 0.5e-4),
        )
        self.contracts.append(fill)

    def advance(self, day):
        if day < self.current:
            raise ValueError("Cannot move a funded ledger backwards")
        for next_day in banking_days(self.cal, advance(self.cal, self.current, 1), day):
            previous = self.current
            days = (date.fromisoformat(next_day) - date.fromisoformat(previous)).days
            if any(any(value != 0 for value in cash) for cash in self.cash.values()):
                ctx = self.market.context(self.pair, previous)
                rates = (
                    (ctx["local_rate"], ctx["usd_rate"])
                    if ctx["front"]
                    else (ctx["usd_rate"], ctx["local_rate"])
                )
                denominators = (
                    (ctx["local_denominator"], 360)
                    if ctx["front"]
                    else (360, ctx["local_denominator"])
                )
                for mode, cash in self.cash.items():
                    interest = [
                        cash[i] * rates[i] * days / denominators[i] for i in (0, 1)
                    ]
                    if any(1 + rates[i] * days / denominators[i] <= 0 for i in (0, 1)):
                        raise MarketGap("invalid_funding_accrual")
                    for i in (0, 1):
                        cash[i] += interest[i]
                    self.ledger.append(
                        dict(
                            day=next_day,
                            kind="funding_proxy_accrual",
                            mode=mode,
                            from_day=previous,
                            calendar_days=days,
                            base_flow=interest[0],
                            quote_flow=interest[1],
                            local_rate_ticker=ctx["local_rate_ticker"],
                            local_rate_tenor=ctx["local_rate_tenor"],
                            usd_rate_ticker=ctx["usd_rate_ticker"],
                        )
                    )
            self.current = next_day
            for contract in self.contracts:
                for leg in ("near", "far"):
                    if contract[leg] == next_day and not contract[f"{leg}_settled"]:
                        for mode, cash in self.cash.items():
                            base = contract[f"{leg}_base"]
                            quote = (
                                contract.get(
                                    f"{leg}_quote_gross", contract[f"{leg}_quote"]
                                )
                                if mode == "gross"
                                else contract[f"{leg}_quote"]
                            )
                            cash[0] += base
                            cash[1] += quote
                            self.ledger.append(
                                dict(
                                    day=next_day,
                                    kind=f"{leg}_settlement",
                                    mode=mode,
                                    contract_index=contract["contract_index"],
                                    base_flow=base,
                                    quote_flow=quote,
                                )
                            )
                        contract[f"{leg}_settled"] = True
            last = self.contracts[-1]
            if last["far"] < self.exit_day and next_day == advance(
                self.cal, last["far"], -2
            ):
                self.open_swap(next_day, is_roll=True)

    def mark(self, day, *, liquidation=True):
        if day != self.current:
            raise ValueError("Mark requires the correctly advanced cash ledger")
        ctx = self.market.context(self.pair, day)
        cash_fx = self.market.cash_fx(ctx, self.stub_shift_bp)
        result = {}
        methods = set()
        components = []
        for mode, cash in self.cash.items():
            total = (
                cash[0] * cash_fx + cash[1]
                if ctx["front"]
                else cash[0] + cash[1] / cash_fx
            )
            grouped = {}
            for contract in self.contracts:
                for leg in ("near", "far"):
                    if contract[f"{leg}_settled"]:
                        continue
                    target = contract[leg]
                    base = contract[f"{leg}_base"]
                    quote = (
                        contract.get(f"{leg}_quote_gross", contract[f"{leg}_quote"])
                        if mode == "gross"
                        else contract[f"{leg}_quote"]
                    )
                    group = grouped.setdefault(target, [0.0, 0.0])
                    group[0] += base
                    group[1] += quote
            for target, (base, quote) in sorted(grouped.items()):
                forward, half, method = self.market.forward(
                    self.pair, day, target, self.multiplier, self.stub_shift_bp
                )
                methods.add(method)
                mid_forward = forward
                df = self.market.usd_df(ctx, target)
                if mode == "net" and liquidation:
                    signed = -1 if (base if ctx["front"] else -quote) > 0 else 1
                    forward += signed * half
                if forward <= 0:
                    raise MarketGap("invalid_execution_scenario_forward")
                pv = df * (
                    base * forward + quote if ctx["front"] else base + quote / forward
                )
                total += pv
                components.append(
                    dict(
                        mode=mode,
                        date=target,
                        base=base,
                        quote=quote,
                        mid_forward=mid_forward,
                        closeout_forward=forward,
                        usd_df=df,
                        pv_usd=pv,
                        method=method,
                    )
                )
            if not math.isfinite(total):
                raise MarketGap("nonfinite_portfolio_value")
            result[mode] = total
        net_cash = self.cash["net"]
        funded_debt = (
            max(-net_cash[0], 0) * cash_fx + max(-net_cash[1], 0)
            if ctx["front"]
            else max(-net_cash[0], 0) + max(-net_cash[1], 0) / cash_fx
        )
        return dict(
            gross_pnl_usd=result["gross"],
            net_pnl_usd=result["net"],
            funded_debt_usd=funded_debt,
            cash_fx=cash_fx,
            base_cash_net=net_cash[0],
            quote_cash_net=net_cash[1],
            base_cash_gross=self.cash["gross"][0],
            quote_cash_gross=self.cash["gross"][1],
            local_rate_tenor=ctx["local_rate_tenor"],
            methods=sorted(methods),
            remaining_cashflow_groups=components,
        )


def strategy_specs(source, horizon):
    """Fixed five-currency references plus three previously discovered RV families.

    RV direction uses TRAIN coefficients only, never stored global-FDR q values.
    Family discovery itself used later data, so all performance is exploratory.
    """
    specs = [
        dict(
            strategy=f"reference_{pair.replace('/', '_')}_month",
            driver=pair,
            event="month_turn",
            role="fixed_direction_currency_reference",
            legs=[(pair, 1 if PAIRS[pair][3] else -1)],
            direction_source="fixed_buy_local_near_sell_local_far_not_fitted",
        )
        for pair in PAIRS
    ]
    for versus, event in (
        ("AUD/USD", "month_turn"),
        ("NZD/USD", "month_turn"),
        ("NZD/USD", "quarter_turn"),
    ):
        training = next(
            (
                r
                for r in source["study"]["currency_contrasts"]
                if r["pair"] == "EUR/USD"
                and r["versus"] == versus
                and r["event"] == event
                and r["horizon"] == horizon
                and r["tenor"] == "1W"
                and r["split"] == "train_2020_2023"
            ),
            None,
        )
        sign = None
        if training and training["sufficient_episodes"] and training["effect_bp"]:
            sign = 1 if training["effect_bp"] > 0 else -1
        specs.append(
            dict(
                strategy=f"rv_EUR_{versus[:3]}_{event}",
                driver="EUR/USD",
                event=event,
                role="post_selection_exploratory_RV",
                legs=[("EUR/USD", sign), (versus, -sign if sign else None)],
                direction_source="2020_2023_coefficient_sign_only_no_global_FDR_selection",
                training_effect_bp=training["effect_bp"] if training else None,
            )
        )
    return specs


def signals(market, spec, start, end):
    cal = calendar_for([pair for pair, _ in spec["legs"]])
    days = banking_days(cal, start, end)
    output = []
    for day in days:
        previous = advance(cal, day, -1)
        near, far, _ = market.dates(spec["driver"], day)
        pn, pf, _ = market.dates(spec["driver"], previous)
        if (
            study._turn_flags(near, far)[spec["event"]]
            and not study._turn_flags(pn, pf)[spec["event"]]
        ):
            output.append(day)
    return days, output


def simulate_trade(
    market, spec, entry, exit_day, days, notional, multiplier, shift, trade_id
):
    row = dict(
        trade_id=trade_id,
        strategy=spec["strategy"],
        entry=entry,
        planned_exit=exit_day,
        legs=len(spec["legs"]),
        reference_notional_usd=notional * len(spec["legs"]),
        status="rejected_at_entry",
        gross_pnl_usd=None,
        net_pnl_usd=None,
        spread_drag_usd=None,
        realized_exit=None,
        last_mark_usd=None,
        direction_source=spec["direction_source"],
        role=spec["role"],
    )
    paths, books, gaps = {}, [], []
    if any(direction is None for _, direction in spec["legs"]):
        row["reason"] = "insufficient_training_direction"
        return row, paths, books, gaps
    try:
        # Validate both legs before the assumed atomic RV fill; no future inputs.
        for pair, _ in spec["legs"]:
            market.context(pair, entry)
        books = [
            LegBook(
                market, pair, entry, exit_day, notional, direction, multiplier, shift
            )
            for pair, direction in spec["legs"]
        ]
    except MarketGap as exc:
        row["reason"] = str(exc)
        gaps.append(dict(trade_id=trade_id, day=entry, stage="entry", reason=str(exc)))
        return row, paths, books, gaps
    row["status"] = "open_at_cutoff"
    for day in (d for d in days if entry <= d <= exit_day):
        try:
            marks = []
            for book in books:
                book.advance(day)
                mark = book.mark(day, liquidation=True)
                marks.append(mark)
                book.ledger.append(
                    dict(day=day, kind="liquidation_mark", mode="both", **mark)
                )
            paths[day] = dict(
                gross_pnl_usd=sum(m["gross_pnl_usd"] for m in marks),
                net_pnl_usd=sum(m["net_pnl_usd"] for m in marks),
                funded_debt_usd=sum(m["funded_debt_usd"] for m in marks),
            )
            row["last_mark_usd"] = paths[day]["net_pnl_usd"]
            if day == exit_day:
                row.update(
                    status="closed_model_closeout",
                    realized_exit=day,
                    gross_pnl_usd=paths[day]["gross_pnl_usd"],
                    net_pnl_usd=paths[day]["net_pnl_usd"],
                    spread_drag_usd=paths[day]["gross_pnl_usd"]
                    - paths[day]["net_pnl_usd"],
                )
        except MarketGap as exc:
            row.update(
                status="blocked_after_entry", reason=str(exc), last_mark_usd=None
            )
            gaps.append(
                dict(trade_id=trade_id, day=day, stage="after_entry", reason=str(exc))
            )
            for later in (d for d in days if day <= d):
                paths[later] = None
            break
    row["rolls"] = sum(len(b.contracts) - 1 for b in books)
    return row, paths, books, gaps


def mean_ci(values, repetitions=399):
    """Exploratory moving-three-event-block percentile CI, not causal inference."""
    if len(values) < 8:
        return None
    rng = random.Random(7110)
    means = []
    for _ in range(repetitions):
        sample = []
        while len(sample) < len(values):
            start = rng.randrange(len(values))
            sample.extend(values[(start + k) % len(values)] for k in range(3))
        means.append(statistics.mean(sample[: len(values)]))
    means.sort()
    return [
        means[int(0.025 * (repetitions - 1))],
        means[int(0.975 * (repetitions - 1))],
    ]


def portfolio_metrics(daily, trades, capital):
    closed = [r for r in trades if r["status"] == "closed_model_closeout"]
    complete = all(r["net_nav_usd"] is not None for r in daily)
    valid_nav = complete and all(r["net_nav_usd"] > 0 for r in daily)
    values = [r["net_pnl_usd"] for r in closed]
    returns, previous, peak, drawdown = [], capital, capital, 0.0
    if valid_nav:
        for row in daily:
            nav = row["net_nav_usd"]
            returns.append(nav / previous - 1)
            peak = max(peak, nav)
            drawdown = min(drawdown, nav / peak - 1)
            previous = nav
    sd = statistics.stdev(returns) if len(returns) > 1 else 0
    gross = sum(r["gross_pnl_usd"] for r in closed)
    drag = sum(r["spread_drag_usd"] for r in closed)
    return dict(
        signals=len(trades),
        closed_trades=len(closed),
        rejected_entries=sum(r["status"] == "rejected_at_entry" for r in trades),
        blocked_after_entry=sum(r["status"] == "blocked_after_entry" for r in trades),
        open_trades=sum(r["status"] == "open_at_cutoff" for r in trades),
        complete_nav=complete,
        total_net_pnl_usd=(
            daily[-1]["net_nav_usd"] - capital
            if daily and daily[-1]["net_nav_usd"] is not None
            else None
        ),
        closed_net_pnl_usd=sum(values),
        closed_gross_pnl_usd=gross,
        closed_spread_drag_usd=drag,
        mean_closed_net_pnl_usd=statistics.mean(values) if values else None,
        median_closed_net_pnl_usd=statistics.median(values) if values else None,
        mean_closed_net_ci95_usd=mean_ci(values),
        closed_win_rate=sum(v > 0 for v in values) / len(values) if values else None,
        daily_nav_sharpe_252=(
            statistics.mean(returns) / sd * math.sqrt(252)
            if valid_nav and sd > 0
            else None
        ),
        max_drawdown_pct=drawdown * 100 if valid_nav else None,
        capital_return_pct=(
            (daily[-1]["net_nav_usd"] / capital - 1) * 100
            if valid_nav and daily
            else None
        ),
        max_concurrent_reference_notional_usd=max(
            (r["reference_notional_usd"] for r in daily), default=0
        ),
        max_funded_debt_usd=max(
            (r["funded_debt_usd"] for r in daily if r["funded_debt_usd"] is not None),
            default=None,
        ),
        closed_break_even_total_cost_budget_usd=gross if gross > 1e-8 else None,
        closed_break_even_cost_budget_per_trade_usd=(
            gross / len(closed) if closed and gross > 1e-8 else None
        ),
        closed_gross_to_current_spread_drag_ratio=(
            gross / drag if drag > 0 and gross > 0 else None
        ),
        cost_budget_scope="gross_USD_profit_budget_not_an_exact_executable_spread_multiplier;SGD_costs_nonlinear",
        metrics_scope="full_daily_model_NAV_includes_idle_and_open_positions;closed_stats_exclude_open_and_blocked",
    )


def annual_nav_results(daily, capital):
    """Yearly attribution carries prior-year NAV and open trades across year-end."""
    output, previous = [], capital
    for year in sorted({row["day"][:4] for row in daily}):
        rows = [row for row in daily if row["day"].startswith(year)]
        complete = previous is not None and all(
            row["net_nav_usd"] is not None for row in rows
        )
        ending = rows[-1]["net_nav_usd"]
        output.append(
            dict(
                year=year,
                first=rows[0]["day"],
                last=rows[-1]["day"],
                starting_nav_usd=previous,
                ending_nav_usd=ending,
                net_pnl_usd=ending - previous if complete else None,
                return_pct=(
                    (ending / previous - 1) * 100
                    if complete and previous > 0 and ending > 0
                    else None
                ),
                complete_nav=complete,
            )
        )
        previous = ending
    return output


def run_scenario(
    market, spec, horizon, start, end, notional, capital, multiplier, shift
):
    cal = calendar_for([pair for pair, _ in spec["legs"]])
    days, entries = signals(market, spec, start, end)
    scenario = dict(
        strategy=spec["strategy"],
        horizon=horizon,
        spread_multiplier=multiplier,
        stub_shift_bp=shift,
    )
    key = f"{spec['strategy']}_h{horizon}_s{multiplier}_b{shift}"
    trades, paths, ledger, contracts, gaps = [], {}, [], [], []
    for index, entry in enumerate(entries):
        exit_day = advance(cal, entry, horizon)
        row, path, books, failures = simulate_trade(
            market,
            spec,
            entry,
            exit_day,
            days,
            notional,
            multiplier,
            shift,
            f"{key}_{index:03d}",
        )
        row.update(scenario)
        trades.append(row)
        paths[row["trade_id"]] = path
        gaps.extend(failures)
        for book in books:
            ledger.extend(
                dict(trade_id=row["trade_id"], pair=book.pair, **r) for r in book.ledger
            )
            contracts.extend(
                dict(
                    trade_id=row["trade_id"],
                    pair=book.pair,
                    **{k: v for k, v in r.items() if k != "pair"},
                )
                for r in book.contracts
            )
    daily = []
    realized_net = realized_gross = 0.0
    for day in days:
        active = [
            r
            for r in trades
            if r["status"] != "rejected_at_entry"
            and r["entry"] <= day
            and (
                r["status"] == "blocked_after_entry"
                or day <= (r["realized_exit"] or end)
            )
        ]
        marks = [paths[r["trade_id"]].get(day) for r in active]
        valid = all(m is not None for m in marks)
        daily.append(
            dict(
                **scenario,
                day=day,
                active_trades=len(active),
                reference_notional_usd=sum(r["reference_notional_usd"] for r in active),
                funded_debt_usd=(
                    sum(m["funded_debt_usd"] for m in marks) if valid else None
                ),
                gross_nav_usd=(
                    capital + realized_gross + sum(m["gross_pnl_usd"] for m in marks)
                    if valid
                    else None
                ),
                net_nav_usd=(
                    capital + realized_net + sum(m["net_pnl_usd"] for m in marks)
                    if valid
                    else None
                ),
                realized_net_pnl_before_today_usd=realized_net,
            )
        )
        for row in active:
            if row["status"] == "closed_model_closeout" and row["realized_exit"] == day:
                realized_net += row["net_pnl_usd"]
                realized_gross += row["gross_pnl_usd"]
    metrics = dict(
        **scenario,
        role=spec["role"],
        direction_source=spec["direction_source"],
        **portfolio_metrics(daily, trades, capital),
    )
    return dict(
        summary=metrics,
        annual=[dict(**scenario, **row) for row in annual_nav_results(daily, capital)],
        trades=trades,
        daily=daily,
        ledger=ledger,
        contracts=contracts,
        gaps=gaps,
    )


def run_backtest(
    market,
    source,
    *,
    start="2024-01-01",
    end="2026-11-26",
    notional=1_000_000,
    capital=10_000_000,
    horizons=HORIZONS,
    multipliers=(1, 2, 3),
    shifts=(0, -25, 25),
    progress=None,
):
    if (
        start <= TRAIN_END
        or start > end
        or any(not math.isfinite(v) or v <= 0 for v in (notional, capital))
    ):
        raise ValueError(
            "Need positive capital/notional and trading dates strictly after training"
        )
    if (
        any(h <= 0 or not isinstance(h, int) for h in horizons)
        or any(not math.isfinite(m) or m < 1 for m in multipliers)
        or any(not math.isfinite(s) for s in shifts)
    ):
        raise ValueError("Invalid holding periods or spread multipliers")
    output = {
        k: []
        for k in ("summary", "annual", "trades", "daily", "ledger", "contracts", "gaps")
    }
    for horizon in horizons:
        for spec in strategy_specs(source, horizon):
            for multiplier in multipliers:
                for shift in shifts:
                    result = run_scenario(
                        market,
                        spec,
                        horizon,
                        start,
                        end,
                        notional,
                        capital,
                        multiplier,
                        shift,
                    )
                    for key in output:
                        output[key].extend(
                            [result[key]] if key == "summary" else result[key]
                        )
                    if progress:
                        progress(result["summary"])
    output["assumptions"] = dict(
        start=start,
        end=end,
        training_end=TRAIN_END,
        notional_usd_per_leg=notional,
        initial_research_capital_usd=capital,
        idle_capital_interest=0,
        sharpe_benchmark_daily=0,
        scope="exploratory_model_simulation_not_verified_execution_CSA_or_pristine_OOS",
        execution="user_assumed_full_fill_daily_bid_ask_snapshot;no_orders",
        costs="swap_points_bid_ask_only_embedded_once;spot_spreads_extra_fees_capital_charges_excluded",
        discount="USD_1W_OIS_par_quote_as_flat_short_zero_proxy_same_day_1M_3M_fallback",
        funding="two_currency_cash_accrual_at_previous_joint_bank_day_same_day_short_OIS_proxy;ACT_actual_days",
        stub="OIS_CIP_cash_to_Tplus2_spot_anchor;no_observed_ON_TN;proportional_1W_spread_proxy",
        forwards="same_day_actual_date_points_interpolation_no_far_extrapolation",
        dates="vendor_reference_date_samples_else_QuantLib_joint_calendar_model",
        roll="new_1W_swap_near_equals_old_far;old_contract_flows_settle_once",
        exit="hypothetical_cash_closeout_at_USD_PV_on_planned_trade_day;future_legs_cancelled",
        NAV="independent_strategy_capital_plus_realized_and_liquidation_MTM_all_common_bank_days_including_idle",
        margin="idealized_USD_SOFR_VM_funding_remuneration_offset;no_separate_VM_cash_or_IM_capacity_model",
        hedges="equal_entry_USD_notional_RV_not_DV01_hedge;OIS_and_residual_interest_FX_risk_unhedged",
        CI="399_draw_circular_moving_3_event_blocks_percentile;exploratory_small_sample",
        selection="RV_families_discovered_using_later_data;directions_training_sign_only;global_BH_q_not_used",
        sensitivities=dict(
            spread_multipliers=list(multipliers),
            local_cash_spot_stub_basis_shift_bp=list(shifts),
        ),
    )
    output["model_backtest_completed"] = True
    output["verified_net_trade_established"] = False
    return output
