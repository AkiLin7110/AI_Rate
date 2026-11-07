"""Relative-value units, date alignment, reference levels and request contracts."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from unittest.mock import patch

from backend.market.backtesting import run_backtest, simulate
from backend.market.relative_value import (
    basket_history,
    derived_instruments,
    normal_profile,
)
from tests.unit.backend.test_backtesting import params, points


def instrument(country, tenor, asset="cash"):
    return dict(
        series_id=f"PRODUCT_{country}_{asset}_{tenor}Y",
        country=country,
        tenor=f"{tenor}Y",
        asset_class=asset,
        ticker=f"{country}{tenor}",
        name=f"{country} {asset} {tenor}Y",
    )


class RelativeValueTests(unittest.TestCase):
    def setUp(self):
        self.us10 = instrument("US", 10)
        self.us2 = instrument("US", 2)
        self.de10 = instrument("DE", 10)
        self.items = [self.us10, self.us2, self.de10]
        self.histories = {
            self.us10["series_id"]: points([4, 4.1, 4.2, 4.3, 4.4, 4.5]),
            self.us2["series_id"]: points([3] * 6),
            self.de10["series_id"]: points([2] * 6),
        }
        self.derived = derived_instruments(self.items, self.history)
        self.curve = next(x for x in self.derived if x["kind"] == "curve")
        self.spread = next(x for x in self.derived if x["kind"] == "cross_country")

    def history(self, country, series_id):
        return self.histories.get(series_id, [])

    def test_catalog_only_matches_same_asset_and_appropriate_tenors(self):
        self.assertEqual(len(self.derived), 2)
        self.assertEqual(self.curve["legs"][0]["tenor"], "10Y")
        self.assertEqual(self.curve["legs"][1]["tenor"], "2Y")
        self.assertEqual(self.spread["countries"], ["DE", "US"])
        self.assertEqual(self.spread["legs"][0]["country"], "DE")
        self.assertEqual(self.spread["display_unit"], "bp")
        extra = [instrument("UK", 10, "irs"), instrument("US", 7)]
        expanded = derived_instruments([*self.items, *extra], self.history)
        self.assertEqual(len(expanded), 2)
        reversed_items = derived_instruments(list(reversed(self.items)), self.history)
        self.assertEqual(
            sorted(x["series_id"] for x in self.derived),
            sorted(x["series_id"] for x in reversed_items),
        )

    def test_basket_uses_intersection_without_forward_fill_and_keeps_both_sources(self):
        del self.histories[self.us2["series_id"]][2]
        self.histories[self.us2["series_id"]][0]["source"] = "bloomberg"
        rows = basket_history(self.curve, self.history)
        self.assertEqual(len(rows), 5)
        self.assertNotIn("2026-01-03", [x["observation_date"] for x in rows])
        self.assertEqual(rows[0]["value"], 1)
        self.assertEqual(rows[0]["leg_values"], [4, 3])
        self.assertEqual(rows[0]["sources"], ["bloomberg", "official"])
        self.assertEqual(simulate(rows, params())["sources"], ["bloomberg", "official"])

    def test_curve_and_cross_country_pnl_use_bp_once_and_opposite_directions(self):
        curve = simulate(basket_history(self.curve, self.history), params())
        spread = simulate(basket_history(self.spread, self.history), params())
        self.assertEqual(curve["trades"][0]["direction"], -1)
        self.assertEqual(spread["trades"][0]["direction"], 1)
        self.assertAlmostEqual(curve["net_bp"], 19)
        self.assertAlmostEqual(spread["net_bp"], 19)

    def test_normal_excludes_current_and_future_and_uses_independent_window(self):
        p = {**params(), "normal_lookback": 3, "end_date": "2026-01-05"}
        rows = basket_history(self.curve, self.history)
        profile = normal_profile(rows, self.curve, p)
        self.assertEqual(profile["status"], "ok")
        self.assertEqual(profile["first_date"], "2026-01-02")
        self.assertEqual(profile["age_days"], 0)
        self.assertEqual(profile["last_date"], "2026-01-04")
        self.assertAlmostEqual(profile["mean"], 1.2)
        self.assertAlmostEqual(profile["lower"], 1.1)
        self.assertAlmostEqual(profile["upper"], 1.3)
        self.assertAlmostEqual(profile["deviation_bp"], 20)
        self.assertAlmostEqual(profile["z_score"], 2)
        self.assertEqual(profile["percentile"], 100)
        rows[-1]["value"] = -999
        self.assertEqual(normal_profile(rows, self.curve, p), profile)
        rows[-2]["value"] += 1
        self.assertAlmostEqual(normal_profile(rows, self.curve, p)["mean"], 1.2)

    def test_contributions_use_aligned_dates_and_sum_to_deviation(self):
        # The missing short-leg date must also leave the long-leg mean sample.
        del self.histories[self.us2["series_id"]][3]
        rows = basket_history(self.curve, self.history)
        profile = normal_profile(rows, self.curve, {**params(), "normal_lookback": 2})
        self.assertAlmostEqual(profile["contributions"][0]["mean_pct"], 4.3)
        self.assertAlmostEqual(profile["contributions"][1]["contribution_bp"], 0)
        self.assertAlmostEqual(
            sum(c["contribution_bp"] for c in profile["contributions"]),
            profile["deviation_bp"],
        )
        self.histories[self.us2["series_id"]][-1]["value"] = 3.4
        profile = normal_profile(
            basket_history(self.curve, self.history),
            self.curve,
            {**params(), "normal_lookback": 2},
        )
        self.assertAlmostEqual(profile["contributions"][1]["contribution_bp"], -40)
        self.assertAlmostEqual(profile["deviation_bp"], -20)

    def test_normal_flat_history_and_insufficient_samples_are_explicit(self):
        p = {**params(), "normal_lookback": 2}
        flat = normal_profile(points([4, 4, 5]), self.us10, p)
        self.assertEqual(flat["mean"], 4)
        self.assertIsNone(flat["z_score"])
        self.assertEqual(flat["deviation_bp"], 100)
        self.assertEqual(flat["contributions"][0]["weight"], 1)
        for rows in ([], points([4, 4])):
            profile = normal_profile(rows, self.us10, p)
            self.assertEqual(profile["status"], "insufficient_data")
            self.assertIsNone(profile["mean"])
            self.assertEqual(profile["contributions"], [])
        old = normal_profile(
            points([4] * 5), self.us10, {**p, "start_date": "2026-02-01"}
        )
        self.assertEqual(old["status"], "insufficient_data")
        self.assertIsNone(old["as_of"])
        self.assertIsNone(old["age_days"])

    def test_country_matches_either_leg_kind_filters_and_history_is_cached(self):
        with (
            patch(
                "backend.market.backtesting.catalog",
                return_value=[*self.items, *self.derived],
            ),
            patch(
                "backend.market.backtesting._history", side_effect=self.history
            ) as history,
        ):
            result = run_backtest(
                {**params(), "country": "all", "kind": "all", "normal_lookback": 2}
            )
            self.assertEqual(len(result["results"]), 5)
            self.assertEqual(history.call_count, 3)
            result = run_backtest(
                {
                    **params(),
                    "country": "US",
                    "kind": "cross_country",
                    "normal_lookback": 2,
                }
            )
            self.assertEqual(len(result["results"]), 1)
            self.assertEqual(
                result["results"][0]["instrument"]["series_id"],
                self.spread["series_id"],
            )
            self.assertEqual(result["results"][0]["normal"]["status"], "ok")
            with self.assertRaisesRegex(ValueError, "兩腿已儲存行情"):
                run_backtest(
                    {
                        **params(),
                        "kind": "curve",
                        "series_id": self.curve["series_id"],
                        "csv_text": "date,value\n2026-01-01,1",
                    }
                )

    def test_reference_available_without_trigger_or_executable_backtest(self):
        with (
            patch("backend.market.backtesting.catalog", return_value=[self.us10]),
            patch("backend.market.backtesting._history", return_value=points([4] * 5)),
        ):
            result = run_backtest({**params(), "lookback": 20, "normal_lookback": 2})[
                "results"
            ][0]
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["signal"])
        self.assertEqual(result["normal"]["status"], "ok")
