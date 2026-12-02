"""Dated macro factors for exploratory FX swaps; no orders or database writes.

Available dates are conservative public-release RULE proxies unless an archived
timestamp says otherwise. Today's vintage never becomes a historical vintage.
"""

from __future__ import annotations

import bisect
import calendar
import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from backend.market.fx_swap_backtest import advance, banking_days, calendar_for
from backend.market.fx_swap_event_study import _turn_flags, model_value_dates
from scripts.research.analyze_fx_swap_triggers import sgd_calendar_features


@dataclass(frozen=True)
class Observation:
    series: str
    observation_date: str
    available_date: str
    value: float
    source: str
    unit: str
    timing: str = "conservative_rule_proxy_current_vintage"

    def __post_init__(self):
        date.fromisoformat(self.observation_date)
        date.fromisoformat(self.available_date)
        if self.observation_date > self.available_date or not math.isfinite(self.value):
            raise ValueError("Invalid factor value/publication order")


class FactorBook:
    def __init__(self, observations):
        self.rows = defaultdict(list)
        for row in observations:
            self.rows[row.series].append(row)
        self.keys = {}
        for series, values in self.rows.items():
            values.sort(key=lambda r: (r.available_date, r.observation_date))
            self.keys[series] = [(r.available_date, r.observation_date) for r in values]

    def asof(self, series, day, max_age=10):
        index = bisect.bisect_right(self.keys.get(series, []), (day, day)) - 1
        if index < 0:
            return None
        row = self.rows[series][index]
        if (
            date.fromisoformat(day) - date.fromisoformat(row.observation_date)
        ).days > max_age:
            return None
        return row

    def change(self, series, day, past, max_age=10):
        current, previous = self.asof(series, day, max_age), self.asof(
            series, past, max_age
        )
        if (
            current is None
            or previous is None
            or min(current.value, previous.value) <= 0
        ):
            return None, []
        return math.log(current.value / previous.value), [current, previous]


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def public_observations(directory, evidence):
    import QuantLib as ql

    observations = []
    fixings = defaultdict(dict)
    for row in rows(directory / "backtest-input-quotes.csv"):
        if row["field"] == "PX_LAST" and row["ticker"] in (
            "SOFRRATE INDEX",
            "FEDL01 INDEX",
        ):
            fixings[row["ticker"]][row["day"]] = float(row["value"])
    us_calendar = ql.UnitedStates(ql.UnitedStates.Settlement)
    for day in sorted(set(fixings["SOFRRATE INDEX"]) & set(fixings["FEDL01 INDEX"])):
        observations.append(
            Observation(
                "usd_cash_spread",
                day,
                advance(us_calendar, day, 1),
                (fixings["SOFRRATE INDEX"][day] - fixings["FEDL01 INDEX"][day]) * 100,
                "frozen_Bloomberg_SOFRRATE_and_FEDL01_effective_day_next_US_bank_day_rule",
                "bp",
            )
        )
    for row in rows(directory / "nzd-daily.csv"):
        if row["settlement_cash_m"]:
            observations.append(
                Observation(
                    "nzd_cash",
                    row["observation_date"],
                    row["conservative_available_at"][:10],
                    float(row["settlement_cash_m"]),
                    row["source_url"],
                    "NZD_million",
                )
            )
    for row in rows(directory / "nzd-monthly.csv"):
        if row["net_fx_and_basis_swaps_m"]:
            period = date.fromisoformat(row["period"] + "-01")
            end = period.replace(
                day=calendar.monthrange(period.year, period.month)[1]
            ).isoformat()
            observations.append(
                Observation(
                    "nzd_d10_net",
                    end,
                    row["conservative_available_at"][:10],
                    float(row["net_fx_and_basis_swaps_m"]),
                    row["source_url"],
                    "NZD_million_monthly_accounting",
                )
            )
    sonia_path = evidence / "boe-sonia-bankrate.json"
    if sonia_path.is_file():
        rates = json.loads(sonia_path.read_text())
        bank = dict(rates["IUDBEDR"])
        cal = ql.UnitedKingdom(ql.UnitedKingdom.Settlement)
        for day, value in rates["IUDSOIA"]:
            prior = max((d for d in bank if d <= day), default=None)
            if prior:
                available = advance(cal, day, 3)
                observations.append(
                    Observation(
                        "gbp_sonia_spread",
                        day,
                        available,
                        (value - bank[prior]) * 100,
                        "https://www.bankofengland.co.uk/statistics/details/further-details-about-wholesale-interbank-sterling-market-data/",
                        "bp",
                    )
                )
    external = evidence / "official-factors.csv"
    if external.is_file():
        for row in rows(external):
            observations.append(
                Observation(
                    row["series"],
                    row["observation_date"],
                    row["available_date"],
                    float(row["value"]),
                    row["source_url"],
                    row["unit"],
                    row.get("timing", "conservative_rule_proxy_current_vintage"),
                )
            )
    return observations


def features(directory, evidence, start="2020-01-01", end="2026-11-26"):
    book = FactorBook(public_observations(directory, evidence))
    panel = {
        (r["pair"], r["day"]): r
        for r in rows(directory / "panel.csv")
        if r["tenor"] == "1W"
    }
    date_overrides = {
        (r["pair"], r["day"], r["tenor"]): (r["near"], r["far"])
        for r in rows(directory / "backtest-date-overrides.csv")
    }
    aud = rows(directory / "aud-events.csv")
    cash_legs = defaultdict(list)
    gbp_cal, sgd_cal = calendar_for(["GBP/USD"]), calendar_for(["USD/SGD"])
    for operation in rows(directory / "boe-sales-operations.csv"):
        cash_legs["GBP/USD"].append(
            (
                operation["settlement_date"],
                advance(gbp_cal, operation["trade_date"], 1),
                -float(operation["sales_proceeds_gbp_m"]),
            )
        )
    for bill in rows(directory / "mas-bills.csv"):
        known = advance(sgd_cal, bill["auction_date"], 1)
        cash_legs["USD/SGD"].extend(
            [
                (
                    bill["issue_date"],
                    known,
                    (
                        -float(bill["issue_cash_proxy_sgd_m"])
                        if bill["issue_cash_proxy_sgd_m"]
                        else None
                    ),
                ),
                (bill["maturity_date"], known, float(bill["auction_face_sgd_m"])),
            ]
        )
    output, all_pulses = [], defaultdict(set)
    for pair in ("EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD", "USD/SGD"):
        cal = calendar_for([pair])
        days = banking_days(cal, start, end)
        if pair == "AUD/USD":
            for event in aud:
                target = next((d for d in days if d > event["available_date"]), None)
                if target and event["available_date"] >= start:
                    all_pulses[pair].add(target)
        for day in days:
            supplied_dates = date_overrides.get((pair, day, "1W"))
            near, far = supplied_dates or model_value_dates(pair, day, "1W")
            flags = _turn_flags(near, far)
            row = dict(
                pair=pair,
                day=day,
                near=near,
                far=far,
                date_source=(
                    "vendor_reference_date_recalculation"
                    if supplied_dates
                    else "joint_calendar_model"
                ),
                ordinary_turn=int(flags["month_turn"] and not flags["quarter_turn"]),
                **flags,
                aud_issue=int(day in all_pulses[pair]),
                qualified_1W_curve=pair != "USD/SGD",
                proofs={},
            )
            source = panel.get((pair, day), {})
            for name, age in (
                ("usd_cash_spread", 5),
                ("us_reserves", 21),
                ("eur_reserves", 21),
                ("eur_excess_liquidity", 10),
                ("us_on_rrp", 10),
                ("gbp_str_allocation", 21),
            ):
                observation = book.asof(name, day, age)
                row[name] = observation.value if observation else None
                row["proofs"][name] = [observation.__dict__] if observation else []
            for name in ("local_ois", "usd_ois", "vix", "dollar_return"):
                row[name] = float(source[name]) if source.get(name) else None
            row["local_minus_usd_ois_pct"] = (
                row["local_ois"] - row["usd_ois"]
                if row["local_ois"] is not None and row["usd_ois"] is not None
                else None
            )
            legs = cash_legs[pair]
            past = advance(cal, day, -5)
            covered = (
                bool(legs)
                and min(l[0] for l in legs) <= past
                and day <= max(l[0] for l in legs)
            )
            relevant = [l for l in legs if past < l[0] <= day]
            row["covered_instrument_cash5_m"] = (
                sum(l[2] for l in relevant)
                if covered and all(l[2] is not None and l[1] <= day for l in relevant)
                else None
            )
            row["covered_cash_scope"] = (
                "APF_sales_only"
                if pair == "GBP/USD"
                else "MAS_bills_proxy_only" if pair == "USD/SGD" else "none"
            )
            sonia = book.asof("gbp_sonia_spread", day, 10)
            row["sonia_spread"] = sonia.value if sonia else None
            row["proofs"]["sonia_spread"] = [sonia.__dict__] if sonia else []
            cash, proof = book.change("nzd_cash", day, advance(cal, day, -5), 10)
            row["nzd_cash_5bank_log_change"] = cash
            row["proofs"]["nzd_cash_5bank_log_change"] = [p.__dict__ for p in proof]
            net = book.asof("nzd_d10_net", day, 100)
            row["nzd_d10_net"] = net.value if net else None
            row["nzd_d10_release"] = net.available_date if net else None
            row["proofs"]["nzd_d10_net"] = [net.__dict__] if net else []
            us, up = book.change("us_reserves", day, advance(cal, day, -20), 21)
            eur, ep = book.change("eur_reserves", day, advance(cal, day, -20), 21)
            row["relative_liquidity_20bank_change"] = (
                us - eur if us is not None and eur is not None else None
            )
            row["proofs"]["relative_liquidity_20bank_change"] = [
                p.__dict__ for p in up + ep
            ]
            row.update(sgd_calendar_features(dict(day=day, near=near, far=far)))
            output.append(row)
    return output, book


FAMILIES = (
    dict(
        id="EUR_ordinary",
        pair="EUR/USD",
        factor=None,
        quantile=None,
        trigger="turn",
        description="EUR普通月底基準",
    ),
    dict(
        id="EUR_USD_stress",
        pair="EUR/USD",
        factor="usd_cash_spread",
        quantile=0.5,
        trigger="turn",
        description="EUR普通月底＋已可得美元現金壓力高於訓練中位數",
    ),
    dict(
        id="EUR_relative_liquidity",
        pair="EUR/USD",
        factor="relative_liquidity_20bank_change",
        quantile=0.5,
        trigger="turn",
        description="EUR普通月底＋美歐準備金代理20銀行日相對增幅高於訓練中位數",
    ),
    dict(
        id="GBP_SONIA_stress",
        pair="GBP/USD",
        factor="sonia_spread",
        quantile=0.75,
        trigger="cross",
        description="已可得SONIA−Bank Rate首次高於訓練75分位",
    ),
    dict(
        id="AUD_issue",
        pair="AUD/USD",
        factor=None,
        quantile=None,
        trigger="issue",
        description="部分Kangaroo名單發債日收盤已知假設，下一銀行日",
    ),
    dict(
        id="NZD_cash_increase",
        pair="NZD/USD",
        factor="nzd_cash_5bank_log_change",
        quantile=0.75,
        trigger="cross_positive",
        description="已可得settlement cash五銀行日正增幅首次高於訓練75分位",
    ),
    dict(
        id="NZD_D10_release",
        pair="NZD/USD",
        factor="nzd_d10_net",
        quantile=0.5,
        trigger="release",
        description="已可得D10月度淨額高於訓練中位數的新發布期",
    ),
    dict(
        id="SGD_MCB",
        pair="USD/SGD",
        factor=None,
        quantile=None,
        trigger="mcb",
        description="MCB維持期末兩日；缺合格1W曲線時禁止模擬交易",
    ),
)


def quantile(values, q):
    values = sorted(values)
    if not values:
        return None
    index = (len(values) - 1) * q
    low = int(index)
    return values[low] + (values[min(low + 1, len(values) - 1)] - values[low]) * (
        index - low
    )


def threshold(family, data):
    if family["factor"] is None:
        return None
    values = [
        r[family["factor"]]
        for r in data
        if r["day"] <= "2023-12-31"
        and r[family["factor"]] is not None
        and (family["trigger"] != "turn" or r["ordinary_turn"])
    ]
    return quantile(values, family["quantile"]) if len(values) >= 30 else None


def signal_dates(family, data, cutoff):
    output = []
    previous = None
    for row in data:
        value = row.get(family["factor"]) if family["factor"] else None
        known = family["factor"] is None or value is not None and cutoff is not None
        active = known and (family["factor"] is None or value > cutoff)
        kind = family["trigger"]
        if kind == "turn":
            signal = (
                row["ordinary_turn"]
                and previous is not None
                and not previous["ordinary_turn"]
                and active
            )
        elif kind == "issue":
            signal = bool(row["aud_issue"])
        elif kind == "mcb":
            signal = (
                row["mcb_last2"] and previous is not None and not previous["mcb_last2"]
            )
        elif kind == "release":
            signal = (
                active
                and previous is not None
                and row["nzd_d10_release"] != previous["nzd_d10_release"]
            )
        else:
            old = previous.get(family["factor"]) if previous else None
            signal = active and old is not None and old <= cutoff
            if kind == "cross_positive":
                signal = signal and value > 0
        if signal:
            output.append(row["day"])
        previous = row
    return output
