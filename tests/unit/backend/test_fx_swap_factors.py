"""Availability, frozen selection, funded NAV and resampling invariants."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import math
import unittest
from datetime import date, timedelta

from backend.market import fx_swap_backtest as bt
from backend.market.fx_swap_factors import (
    FAMILIES,
    FactorBook,
    Observation,
    signal_dates,
    threshold,
)
from scripts.research.backtest_fx_swap_factors import (
    bootstrap_tests,
    eligible_entries,
    evaluate,
    train_direction,
)
from tests.unit.backend.test_fx_swap_backtest import quotes


def observation(day, available, value, series="cash"):
    return Observation(series, day, available, value, "official-fixture", "million")


def family(key):
    return next(r for r in FAMILIES if r["id"] == key)


def training_result(net, gross, missing=None):
    return {
        "trades": [
            dict(
                entry=f"2023-01-{i + 1:02d}",
                status=(
                    "blocked_after_entry" if missing == i else "closed_model_closeout"
                ),
                net_pnl_usd=net,
                gross_pnl_usd=gross,
            )
            for i in range(8)
        ]
    }


class FactorAvailabilityTests(unittest.TestCase):
    def test_rejects_future_observation_and_nonfinite_value(self):
        for value in (math.inf, math.nan):
            with self.assertRaises(ValueError):
                observation("2024-01-01", "2024-01-02", value)
        with self.assertRaises(ValueError):
            observation("2024-01-02", "2024-01-01", 1)

    def test_asof_uses_public_availability_not_observation_date(self):
        book = FactorBook([observation("2024-01-01", "2024-01-03", 100)])
        self.assertIsNone(book.asof("cash", "2024-01-02"))
        self.assertEqual(book.asof("cash", "2024-01-03").value, 100)
        self.assertIsNone(book.asof("cash", "2024-01-12", max_age=10))
        self.assertIsNone(book.asof("missing", "2024-01-03"))

    def test_bank_date_change_is_asof_at_both_dates_not_release_count(self):
        book = FactorBook(
            [
                observation("2024-01-01", "2024-01-02", 100),
                observation("2024-01-05", "2024-01-09", 120),
                observation("2024-01-08", "2024-01-12", 900),
            ]
        )
        change, proof = book.change("cash", "2024-01-10", "2024-01-03")
        self.assertAlmostEqual(change, math.log(1.2))
        self.assertEqual([r.value for r in proof], [120, 100])
        self.assertEqual(book.change("cash", "2024-01-10", "2023-12-29"), (None, []))

    def test_nonpositive_levels_are_not_log_changes(self):
        book = FactorBook([observation("2024-01-01", "2024-01-01", 0)])
        self.assertEqual(book.change("cash", "2024-01-02", "2024-01-01"), (None, []))

    def test_log_change_independent_of_currency_unit_scale(self):
        a = FactorBook(
            [
                observation("2024-01-01", "2024-01-01", 100),
                observation("2024-01-03", "2024-01-03", 120),
            ]
        )
        b = FactorBook(
            [
                observation("2024-01-01", "2024-01-01", 100000),
                observation("2024-01-03", "2024-01-03", 120000),
            ]
        )
        self.assertEqual(
            a.change("cash", "2024-01-03", "2024-01-01")[0],
            b.change("cash", "2024-01-03", "2024-01-01")[0],
        )

    def test_threshold_ignores_all_later_data_and_missing_values(self):
        rows = [dict(day=f"2023-01-{i + 1:02d}", sonia_spread=i) for i in range(30)]
        cutoff = threshold(family("GBP_SONIA_stress"), rows)
        self.assertEqual(cutoff, 21.75)
        self.assertEqual(
            cutoff,
            threshold(
                family("GBP_SONIA_stress"),
                rows + [dict(day="2026-01-01", sonia_spread=1e9)],
            ),
        )
        self.assertIsNone(threshold(family("GBP_SONIA_stress"), rows[:29]))

    def test_crossing_requires_previous_known_observation_and_strict_threshold(self):
        rows = [
            dict(day=f"2024-01-{i + 1:02d}", sonia_spread=v)
            for i, v in enumerate([None, 8, 5, 6, 7, None, 9])
        ]
        self.assertEqual(
            signal_dates(family("GBP_SONIA_stress"), rows, 5), ["2024-01-04"]
        )

    def test_turn_filter_only_at_first_window_day_never_delayed_entry(self):
        rows = [
            dict(day=f"2024-01-{i + 1:02d}", ordinary_turn=t, usd_cash_spread=v)
            for i, (t, v) in enumerate([(0, 1), (1, 0), (1, 10), (0, 10), (1, 10)])
        ]
        self.assertEqual(
            signal_dates(family("EUR_USD_stress"), rows, 5), ["2024-01-05"]
        )
        self.assertEqual(signal_dates(family("EUR_ordinary"), rows[1:2], None), [])

    def test_release_signal_only_on_new_known_release(self):
        rows = [
            dict(day=f"2024-01-{i + 1:02d}", nzd_d10_net=10, nzd_d10_release=v)
            for i, v in enumerate(["a", "a", "b", "b"])
        ]
        self.assertEqual(
            signal_dates(family("NZD_D10_release"), rows, 5), ["2024-01-03"]
        )

    def test_positive_cash_filter_is_not_triggered_by_less_negative_change(self):
        rows = [
            dict(day="2024-01-01", nzd_cash_5bank_log_change=-2),
            dict(day="2024-01-02", nzd_cash_5bank_log_change=-0.1),
        ]
        self.assertEqual(signal_dates(family("NZD_cash_increase"), rows, -1), [])


class FundedFactorBacktestTests(unittest.TestCase):
    def test_one_open_position_and_period_boundary_do_not_read_market_outcomes(self):
        entries, skipped = eligible_entries(
            "EUR/USD",
            ["2024-01-08", "2024-01-09", "2024-01-17", "2024-01-29"],
            "2024-01-01",
            "2024-01-31",
        )
        self.assertEqual([r[0] for r in entries], ["2024-01-08", "2024-01-17"])
        self.assertEqual(
            {r["reason"] for r in skipped},
            {"one_open_position_per_strategy", "planned_exit_crosses_period_boundary"},
        )

    def test_both_directions_common_mask_and_negative_training_edge(self):
        plus, minus = training_result(-2, 1), training_result(-4, -1)
        result = train_direction(plus, minus)
        self.assertEqual(result["direction"], 1)
        self.assertFalse(result["train_edge_positive"])
        minus["trades"][0]["status"] = "blocked_after_entry"
        self.assertIsNone(train_direction(plus, minus)["direction"])

    def test_training_rejects_sample_asymmetry_and_impossible_cost_sign(self):
        plus, minus = training_result(2, 3), training_result(-4, -3)
        altered = copy.deepcopy(minus)
        altered["trades"][0]["entry"] = "2023-02-01"
        with self.assertRaises(ValueError):
            train_direction(plus, altered)
        with self.assertRaises(ValueError):
            train_direction(plus, training_result(2, -3))
        self.assertEqual(train_direction(plus, minus)["direction"], 1)

    def test_funded_cashflow_nav_reconciles_and_cost_stress_keeps_same_signals(self):
        market = bt.ModelMarket(quotes())
        signals = ["2024-01-08", "2024-01-23"]
        a = evaluate(
            market, family("EUR_ordinary"), signals, 1, "2024-01-01", "2024-01-31"
        )
        b = evaluate(
            market,
            family("EUR_ordinary"),
            signals,
            1,
            "2024-01-01",
            "2024-01-31",
            spread=3,
        )
        self.assertTrue(a["summary"]["complete_nav"])
        self.assertEqual(a["summary"]["closed_trades"], 2)
        self.assertAlmostEqual(
            a["summary"]["total_net_pnl_usd"],
            sum(r["net_pnl_usd"] for r in a["trades"]),
            places=6,
        )
        self.assertLess(
            b["summary"]["total_net_pnl_usd"], a["summary"]["total_net_pnl_usd"]
        )
        self.assertEqual(
            [r["entry"] for r in a["trades"]], [r["entry"] for r in b["trades"]]
        )
        self.assertEqual(a["daily"][-1]["active_trades"], 0)

    def test_missing_quotes_cannot_be_replaced_by_zero_profit(self):
        result = evaluate(
            bt.ModelMarket({}),
            family("EUR_ordinary"),
            ["2024-01-08"],
            1,
            "2024-01-01",
            "2024-01-31",
        )
        self.assertEqual(result["summary"]["rejected_entries"], 1)
        self.assertEqual(result["summary"]["closed_trades"], 0)
        self.assertTrue(result["gaps"])

    def test_bootstrap_joint_dates_is_reproducible_and_paired(self):
        days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(65)]

        def sample(step, excluded=()):
            return dict(
                summary=dict(complete_nav=True),
                daily=[
                    dict(day=d, net_nav_usd=1e7 + (i + 1) * step)
                    for i, d in enumerate(days)
                    if i not in excluded
                ],
            )

        inputs = {
            "EUR_ordinary": sample(1),
            "EUR_USD_stress": sample(2, (10, 20)),
            "incomplete": dict(summary=dict(complete_nav=False), daily=[]),
        }
        a = bootstrap_tests(inputs, repetitions=99)
        self.assertEqual(a, bootstrap_tests(inputs, repetitions=99))
        self.assertEqual(len(a), 3)
        self.assertEqual(a[0]["common_dates"], 63)
        self.assertEqual(a[0]["p_positive"], 0.01)
        self.assertAlmostEqual(
            a[2]["mean_common_bank_period_pnl_usd"],
            a[0]["mean_common_bank_period_pnl_usd"],
        )

    def test_zero_profit_not_significant_and_short_sample_blocked(self):
        rows = [
            dict(
                day=(date(2024, 1, 1) + timedelta(days=i)).isoformat(), net_nav_usd=1e7
            )
            for i in range(65)
        ]
        sample = dict(summary=dict(complete_nav=True), daily=rows)
        self.assertEqual(
            bootstrap_tests({"zero": sample}, repetitions=99)[0]["p_positive"], 1
        )
        sample["daily"] = rows[:20]
        self.assertEqual(bootstrap_tests({"short": sample})[0]["status"], "blocked")


class FactorFeatureIntegrationTests(unittest.TestCase):
    def test_actual_calendar_next_day_issue_missing_cash_and_blocked_sgd(self):
        import csv
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from backend.market.fx_swap_factors import features

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = {
                "panel.csv": (["pair", "day", "tenor"], []),
                "backtest-date-overrides.csv": (
                    ["pair", "day", "tenor", "near", "far"],
                    [["EUR/USD", "2024-01-08", "1W", "2024-01-10", "2024-02-01"]],
                ),
                "aud-events.csv": (["available_date"], [["2024-01-05"]]),
                "boe-sales-operations.csv": (
                    ["trade_date", "settlement_date", "sales_proceeds_gbp_m"],
                    [
                        ["2023-12-28", "2024-01-02", 1],
                        ["2024-01-09", "2024-01-09", 2],
                        ["2024-01-30", "2024-01-31", 3],
                    ],
                ),
                "mas-bills.csv": (
                    [
                        "auction_date",
                        "issue_date",
                        "maturity_date",
                        "auction_face_sgd_m",
                        "issue_cash_proxy_sgd_m",
                    ],
                    [],
                ),
            }
            for name, (header, values) in files.items():
                with (root / name).open("w") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(header)
                    writer.writerows(values)
            with patch(
                "backend.market.fx_swap_factors.public_observations", return_value=[]
            ):
                data, _ = features(root, root, "2024-01-01", "2024-01-31")
            indexed = {(r["pair"], r["day"]): r for r in data}
            self.assertEqual([r["day"] for r in data if r["aud_issue"]], ["2024-01-08"])
            self.assertIsNone(
                indexed["GBP/USD", "2024-01-09"]["covered_instrument_cash5_m"]
            )
            self.assertEqual(
                indexed["GBP/USD", "2024-01-10"]["covered_instrument_cash5_m"], -2
            )
            self.assertTrue(
                all(not r["qualified_1W_curve"] for r in data if r["pair"] == "USD/SGD")
            )
            self.assertTrue(
                all(r["relative_liquidity_20bank_change"] is None for r in data)
            )
