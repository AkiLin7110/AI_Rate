"""Exploratory funded FX-swap simulation, not verified execution/CSA PnL.

Trades have fixed cash-flow dates; long holds explicitly roll. Only observed
same-day inputs are used. OIS par quotes are disclosed flat short-rate proxies,
including a cash-to-spot anchor where ON/TN data are absent. All failures remain
in the signal/portfolio record. No market-data or operational DB is modified.
"""

from __future__ import annotations

import math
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
