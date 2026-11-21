"""Signed forward points through daily anomalies and quote/capital backtests."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import math
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from backend.market import backtesting as bt
from backend.market import daily_anomalies as daily
from backend.market.backtest_metrics import is_return, pnl_move, signal_move
from backend.market.bp_defaults import bp_defaults
from backend.market.capital_backtest import simulate_capital
from backend.market.product_reactions import fx_swap_instruments
from backend.market.relative_value import basket_history, normal_profile
from tests.unit.backend.test_backtesting import points
from tests.unit.backend.test_capital_backtest import confirmed, scenario_params


def fixture():
    day = date(2026, 9, 1)
    rows = []
    while len(rows) < 22:
        if day.weekday() < 5:
            rows.append(
                dict(
                    observation_date=day.isoformat(),
                    value=-3 + len(rows) % 2,
                    source="bloomberg",
                )
            )
        day += timedelta(days=1)
    rows[-1]["value"] = 2
    return rows


class FxSwapAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.item = {
            **fx_swap_instruments()[5],
            "kind": "fx_swap",
            "countries": ["US", "UK"],
            "evidence_countries": ["US", "UK"],
        }
        self.p = scenario_params(
            threshold_points=1, point_cost=0.5, cost_bp=99, holding_period=2
        )

    def test_signed_levels_are_not_returns_or_dv01(self):
        self.assertFalse(is_return(self.item))
        for a, b in ((-2, 0), (0, 3), (3, -2)):
            self.assertEqual(signal_move(a, b, self.item), b - a)
            self.assertEqual(pnl_move(a, b, self.item), b - a)
        rows = points([-2, 0, 2])
        self.assertEqual(basket_history(self.item, lambda *args: rows), rows)

    def test_momentum_long_short_and_costs_use_points(self):
        for values, direction in (
            ([-4, -3, -2, -1, 0, 2, 4], 1),
            ([-2, -3, -4, -5, -6, -8, -9], -1),
        ):
            r = bt.simulate(points(values), self.p, self.item)
            t = r["trades"][0]
            self.assertEqual(r["pnl_basis"], "forward_points")
            self.assertEqual(t["direction"], direction)
            self.assertEqual(t["gross_bp"], 3)
            self.assertEqual(t["net_bp"], 2.5)
            self.assertEqual(t["entry_date"], "2026-01-04")
            self.assertAlmostEqual(r["equity"][-1]["net_bp"], r["net_bp"])

    def test_mean_reversion_reverses_point_direction_and_threshold_is_separate(self):
        rows = points([-4, -3, -1, -2, -3, -4])
        p = {**self.p, "strategy": "mean_reversion"}
        self.assertEqual(bt.simulate(rows, p, self.item)["trades"][0]["direction"], -1)
        self.assertEqual(
            bt._signal(
                rows,
                2,
                {**self.p, "threshold_points": 4, "threshold_bp": 0.01},
                self.item,
            )[0],
            0,
        )

    def test_normal_mean_zero_and_volatility_defaults_stay_finite(self):
        n = normal_profile(
            points([-1, 1, 0]), self.item, {**self.p, "normal_lookback": 2}
        )
        self.assertEqual(n["status"], "ok")
        self.assertEqual(n["mean"], 0)
        self.assertEqual(n["deviation_unit"], "points")
        self.assertTrue(math.isfinite(n["deviation_bp"]))
        rows = fixture()
        p = bp_defaults(rows, self.item, rows[-1]["observation_date"])
        self.assertEqual(p["unit"], "points")
        self.assertEqual(p["sample_count"], 20)
        self.assertEqual(p["suggested_bp"], 1.03)

    def test_daily_twofold_jump_retains_negative_zero_and_separate_floor(self):
        rows = fixture()
        p = daily.parameters(
            {"as_of": rows[-1]["observation_date"], "min_move_bp": 999}
        )
        result = daily.move_profile(rows, self.item, p)
        self.assertEqual(
            (result["move_bp"], result["mean_abs_bp"], result["threshold_bp"]),
            (5, 1, 2),
        )
        self.assertEqual(result["unit"], "points")
        self.assertTrue(result["is_anomaly"])
        self.assertFalse(
            daily.move_profile(rows, self.item, {**p, "min_move_points": 6})[
                "is_anomaly"
            ]
        )
        rows[-1]["value"] = -0.5
        self.assertTrue(daily.move_profile(rows, self.item, p)["is_anomaly"])
        rows[-1]["value"] = 0
        self.assertEqual(daily.move_profile(rows, self.item, p)["move_bp"], 3)

    def test_capital_requires_point_sensitivity_even_when_dv01_is_present(self):
        rows = points([-3, -2, -1, 0, 2, 4, -1])
        c = confirmed(self.p, dv01_per_million=100, add_profit_bp=1, stop_loss_bp=2)
        r = simulate_capital(
            rows, self.p, self.item, c, lambda i: bt._signal(rows, i, self.p, self.item)
        )
        self.assertEqual(r["status"], "needs_sensitivity")
        self.assertIn("每點", r["message"])

    def test_capital_add_weighted_basis_and_stop_use_point_money(self):
        p = {**self.p, "holding_period": 10, "point_cost": 0}
        rows = points([-3, -2, -1, 0, 2, 4, -1])
        c = confirmed(
            p,
            initial_capital=1000000,
            point_value_per_million=100,
            add_profit_bp=1,
            stop_loss_bp=2,
        )
        r = simulate_capital(
            rows, p, self.item, c, lambda i: bt._signal(rows, i, p, self.item)
        )
        t = r["trades"][0]
        self.assertEqual([b["value"] for b in t["tranches"]], [0, 4])
        self.assertEqual(t["invested_capital"], 2000000)
        self.assertEqual(
            (t["move_bp"], t["net_pnl"], t["stop_budget"]), (-3, -600, 400)
        )
        self.assertEqual(r["stop_count"], 1)
        self.assertEqual(r["parameters"]["move_unit"], "points")

    def test_catalog_and_both_apis_include_fifteen_with_country_mapping(self):
        rows = fixture()

        def history(country, series):
            return rows if series.startswith("PRODUCT_FXSWAP_") else []

        with (
            patch.object(bt, "_history", side_effect=history),
            patch.object(daily, "dated_reports", return_value=([], "ok", False)),
        ):
            items = [x for x in bt.catalog() if x["kind"] == "fx_swap"]
            self.assertEqual(len(items), 30)
            self.assertEqual(
                {x["fx_pair"]: x["evidence_countries"] for x in items}["USD/SGD"],
                ["US", "SG"],
            )
            for country, count in (("US", 30), ("UK", 5), ("DE", 5)):
                r = bt.run_backtest(
                    {
                        **self.p,
                        "start_date": rows[0]["observation_date"],
                        "end_date": rows[-1]["observation_date"],
                        "country": country,
                        "kind": "fx_swap",
                        "normal_lookback": 5,
                    }
                )
                self.assertEqual(len(r["results"]), count)
                self.assertTrue(
                    all(
                        x["pnl_basis"] == "forward_points"
                        and x["normal"]["deviation_unit"] == "points"
                        for x in r["results"]
                    )
                )
            r = daily.scan({"as_of": rows[-1]["observation_date"]})
            fx = [x for x in r["results"] if x["instrument"]["kind"] == "fx_swap"]
            self.assertEqual(len(fx), 30)
            self.assertTrue(all(x["is_anomaly"] and x["unit"] == "points" for x in fx))

    def test_source_leads_require_forward_points_and_correct_pair_countries(self):
        row = dict(
            id="test",
            title="Funding",
            report_type="BBG News",
            source_name="test",
            source_url="https://example.org/news",
            published_date="2026-09-30T10:00:00",
            body="UK FX swap forward points rose as USD funding liquidity tightened.",
        )
        context = daily.source_context(self.item, [row], "2026-09-30")
        self.assertEqual(context["status"], "leads")
        eur = {**self.item, "evidence_countries": ["US", "EA"]}
        self.assertEqual(
            daily.source_context(eur, [row], "2026-09-30")["status"], "no_match"
        )
        row["body"] = (
            "UK gilt yields rose as inflation changed the expected policy path."
        )
        self.assertEqual(
            daily.source_context(self.item, [row], "2026-09-30")["status"], "no_match"
        )

    def test_singapore_leads_need_singapore_pair_countries(self):
        row = dict(
            id="sg",
            title="SGD funding",
            report_type="BBG News",
            source_name="test",
            source_url="https://example.org/sgd",
            published_date="2026-09-30T10:00:00",
            body="Singapore FX swap forward points fell as SGD funding liquidity eased.",
        )
        sgd = {**self.item, "evidence_countries": ["US", "SG"]}
        self.assertEqual(
            daily.source_context(sgd, [row], "2026-09-30")["status"], "leads"
        )
        self.assertEqual(
            daily.source_context(self.item, [row], "2026-09-30")["status"],
            "no_match",
        )

    def test_point_parameter_validation(self):
        for key in ("threshold_points", "point_cost"):
            with self.assertRaises(ValueError):
                bt.parameters({**self.p, key: "nan"})
        with self.assertRaises(ValueError):
            daily.parameters({"min_move_points": 0})
