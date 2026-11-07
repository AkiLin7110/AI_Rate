"""Complete shared product universe, source parity and unit-aware strategies."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend.market import product_reactions as products
from backend.market.backtesting import (
    _history,
    catalog,
    parameters,
    run_backtest,
    simulate,
)
from backend.market.relative_value import (
    basket_history,
    derived_instruments,
    normal_profile,
)
from backend.storage.sqlite_store import connect
from tests.unit.backend.test_backtesting import params, points


class ProductBacktestTests(unittest.TestCase):
    def setUp(self):
        self.bases = products.product_instruments()
        self.by_id = {x["series_id"]: x for x in self.bases}
        self.equity = self.by_id["PRODUCT_US_EQUITY"]
        self.oas = self.by_id["PRODUCT_CREDIT_USD_IG_OAS"]

    def test_catalog_covers_all_145_reaction_products_and_shared_markets(self):
        with patch("backend.market.backtesting._history", return_value=[]):
            items = catalog()
        by_id = {x["series_id"]: x for x in items}
        expected = [*self.bases, *products.swap_spread_instruments()]
        self.assertEqual(len(expected), 145)
        self.assertEqual(len(items), len(by_id))
        self.assertTrue({x["series_id"] for x in expected} <= by_id.keys())
        for item in expected:
            found = by_id[item["series_id"]]
            self.assertEqual(found["unit"], item["unit"])
            self.assertEqual(found["ticker"], item["ticker"])
            self.assertEqual(found["points"], 0)
        for series in (
            "PRODUCT_EUR_IRS_10Y",
            "PRODUCT_EURUSD",
            "PRODUCT_CREDIT_EUR_IG_OAS",
        ):
            self.assertIn("DE", by_id[series]["countries"])
        self.assertIn("EA", by_id["PRODUCT_DE_SWAP_SPREAD_10Y"]["countries"])
        self.assertTrue(any(x["kind"] == "cross_country" for x in items))
        self.assertTrue(any(x["kind"] == "curve" for x in items))
        eur_curve = next(
            x for x in items if x["kind"] == "curve" and x["country"] == "EA"
        )
        self.assertIn("DE", eur_curve["countries"])
        # Price, FX and credit rows must never be paired into yield baskets.
        derived = derived_instruments(self.bases, lambda *args: [])
        for item in derived:
            self.assertIn(item["asset_class"], ("cash", "irs"))

    def test_product_reader_matches_receipt_rules_and_retains_full_large_index_history(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(products, "COUNTRY_DIR", Path(folder)):
                with connect(Path(folder) / "market_us.sqlite3") as conn:
                    conn.execute(
                        "CREATE TABLE observations(series_id,observation_date,value,source,source_run_id,received_at)"
                    )
                    conn.executemany(
                        "INSERT INTO observations VALUES(?,?,?,?,?,?)",
                        [
                            (self.equity["series_id"], day, value, source, receipt, day)
                            for day, value, source, receipt in [
                                ("2024-01-01", 5000, "bloomberg", "receipt-old"),
                                ("2026-01-01", 6000, "bloomberg", "receipt"),
                                ("2026-01-02", 9999, "official", "official-receipt"),
                                ("2026-01-03", 9999, "bloomberg", ""),
                                ("2026-01-04", 9999, "bloomberg", "seed_example"),
                                ("2026-01-05", float("inf"), "bloomberg", "receipt"),
                            ]
                        ],
                    )
                rows = _history("US", self.equity["series_id"])
        self.assertEqual([x["value"] for x in rows], [5000, 6000])
        self.assertEqual(rows[0]["source_run_id"], "receipt-old")

    def test_price_momentum_and_daily_pnl_use_fixed_entry_notional(self):
        result = simulate(points([100, 110, 120, 200, 220, 210]), params(), self.equity)
        self.assertEqual(result["pnl_basis"], "return_bp")
        self.assertEqual(result["trades"][0]["direction"], 1)
        self.assertAlmostEqual(result["net_bp"], 495)
        self.assertAlmostEqual(result["equity"][-1]["net_bp"], result["net_bp"])
        self.assertAlmostEqual(result["max_drawdown_bp"], 502.5)
        short = simulate(points([200, 180, 160, 100, 90, 80]), params(), self.equity)
        self.assertEqual(short["trades"][0]["direction"], -1)
        self.assertAlmostEqual(short["net_bp"], 1995)
        reverse = simulate(
            points([100, 110, 120, 200, 220, 210]),
            params(strategy="mean_reversion"),
            self.equity,
        )
        self.assertEqual(reverse["trades"][0]["direction"], -1)

    def test_price_threshold_and_cost_are_independent_of_dv01_inputs(self):
        p = {
            **params(),
            "threshold_bp": 1000,
            "cost_bp": 100,
            "threshold_pct": 5,
            "return_cost_bp": 10,
        }
        rows = points([100, 100, 105, 100, 110, 120])
        result = simulate(rows, p, self.equity)
        self.assertAlmostEqual(result["net_bp"], 1990)
        self.assertEqual(result["trades"][0]["signal_date"], "2026-01-03")
        open_result = simulate(rows[:4], p, self.equity)
        self.assertAlmostEqual(open_result["net_bp"], -5)
        self.assertEqual(open_result["trades"][0]["status"], "open")

    def test_credit_bp_is_not_multiplied_twice_and_signed_spreads_are_valid(self):
        rows = points([100, 110, 120, 200, 220, 210])
        result = simulate(rows, params(), self.oas)
        self.assertAlmostEqual(result["net_bp"], 9)
        self.assertEqual(result["pnl_basis"], "dv01_bp")
        negative = basket_history(self.oas, lambda *args: points([-5, 0, 10]))
        self.assertEqual(len(negative), 3)
        price = basket_history(self.equity, lambda *args: points([-5, 0, 5000]))
        self.assertEqual([x["value"] for x in price], [5000])

    def test_normal_for_price_is_native_level_with_relative_percent_deviation(self):
        p = {**params(), "normal_lookback": 2}
        profile = normal_profile(points([5000, 6000, 6600]), self.equity, p)
        self.assertEqual(profile["mean"], 5500)
        self.assertEqual(profile["deviation_unit"], "%")
        self.assertAlmostEqual(profile["deviation_value"], 20)
        self.assertAlmostEqual(profile["deviation_bp"], 2000)
        self.assertAlmostEqual(profile["contributions"][0]["contribution_bp"], 2000)
        bp = normal_profile(points([100, 120, 130]), self.oas, p)
        self.assertEqual(bp["deviation_value"], 20)
        self.assertEqual(bp["deviation_unit"], "bp")

    def test_swap_spread_native_bp_matches_product_reaction_and_leg_attribution(self):
        item = next(
            x
            for x in products.swap_spread_instruments()
            if x["series_id"] == "PRODUCT_US_SWAP_SPREAD_10Y"
        )
        histories = {
            item["legs"][0]["series_id"]: points([4, 4.1, 4.3]),
            item["legs"][1]["series_id"]: points([3, 3.2, 3.3]),
        }
        rows = basket_history(item, lambda country, series: histories[series])
        profile = normal_profile(rows, item, {**params(), "normal_lookback": 2})
        self.assertAlmostEqual(rows[-1]["value"], 100)
        self.assertAlmostEqual(profile["deviation_bp"], 5)
        self.assertAlmostEqual(
            sum(x["contribution_bp"] for x in profile["contributions"]), 5
        )
        received = {
            key: [
                {**x, "received_at": x["observation_date"], "source_run_id": "receipt"}
                for x in values
            ]
            for key, values in histories.items()
        }
        reaction = next(
            x
            for x in products.swap_spread_reactions(
                self.bases, received, date(2026, 1, 3)
            )
            if x["series_id"] == item["series_id"]
        )
        self.assertAlmostEqual(reaction["latest"]["value"], rows[-1]["value"])

    def test_run_uses_all_four_shared_periods_without_future_data(self):
        rows = [
            dict(
                observation_date=day,
                value=value,
                source="bloomberg",
                received_at=day,
                source_run_id="receipt",
            )
            for day, value in [
                ("2026-08-06", 5000),
                ("2026-10-06", 5500),
                ("2026-10-30", 6000),
                ("2026-11-05", 6100),
                ("2026-11-06", 6200),
                ("2026-11-08", 9999),
            ]
        ]
        expected = products.summarize(self.equity, rows, date(2026, 11, 7))
        with (
            patch(
                "backend.market.backtesting.catalog",
                return_value=[{**self.equity, "kind": "equity"}],
            ),
            patch("backend.market.backtesting._history", return_value=rows),
        ):
            result = run_backtest(
                dict(
                    start_date="2026-01-01",
                    end_date="2026-11-07",
                    kind="equity",
                    normal_lookback=2,
                )
            )["results"][0]
        self.assertEqual(result["market_reaction"]["changes"], expected["changes"])
        self.assertEqual(result["market_reaction"]["trends"], expected["trends"])
        self.assertEqual(result["market_reaction"]["latest"]["value"], 6200)
        self.assertEqual(result["normal"]["current_value"], 6200)

    def test_new_parameter_ranges_and_csv_price_rejection(self):
        for bad in (
            {"threshold_pct": 0},
            {"threshold_pct": "NaN"},
            {"return_cost_bp": -1},
            {"return_cost_bp": True},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parameters({**params(), **bad})
        with patch(
            "backend.market.backtesting.catalog",
            return_value=[{**self.equity, "kind": "equity"}],
        ):
            with self.assertRaisesRegex(ValueError, "百分比利率"):
                run_backtest(
                    {
                        **params(),
                        "kind": "equity",
                        "series_id": self.equity["series_id"],
                        "csv_text": "date,value\n2026-01-01,100",
                    }
                )
