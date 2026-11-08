"""Point-in-time daily-move defaults and their API/simulation contracts."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import statistics
import threading
import unittest
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.market.backtesting import capital_bp_defaults, run_backtest
from backend.market.bp_defaults import bp_defaults
from backend.market.capital_backtest import capital_parameters, simulate_capital
from backend.market.relative_value import basket_history
from tests.unit.backend.test_backtesting import points
from tests.unit.backend.test_capital_backtest import confirmed, scenario_params


class BpDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.rows = points([4 + (i % 2) * 0.01 for i in range(21)])
        self.item = dict(country="US", series_id="x", unit="pct", kind="yield")

    def test_twenty_daily_changes_need_twenty_one_prior_quotes(self):
        short = bp_defaults(self.rows[:-1], self.item, "2026-01-22")
        self.assertEqual(short["sample_count"], 19)
        self.assertIsNone(short["suggested_bp"])
        profile = bp_defaults(self.rows, self.item, "2026-01-22")
        self.assertEqual(profile["sample_count"], 20)
        self.assertAlmostEqual(profile["std_bp"], statistics.stdev([1, -1] * 10))
        self.assertEqual(profile["suggested_bp"], 1.03)
        self.assertEqual(profile["first_date"], "2026-01-01")
        self.assertEqual(profile["last_date"], "2026-01-21")

    def test_anchor_day_and_future_quotes_cannot_change_suggestion(self):
        expected = bp_defaults(self.rows, self.item, "2026-01-22")
        future = [dict(row, value=999) for row in points([4] * 30)[21:]]
        self.assertEqual(
            bp_defaults(self.rows + future, self.item, "2026-01-22"), expected
        )
        early = bp_defaults(self.rows, self.item, "2026-01-21")
        self.assertEqual(early["sample_count"], 19)

    def test_native_bp_and_percentage_rates_have_same_move_units(self):
        native = [dict(row, value=row["value"] * 100) for row in self.rows]
        a = bp_defaults(self.rows, self.item, "2026-01-22")
        b = bp_defaults(native, {"unit": "bp"}, "2026-01-22")
        self.assertAlmostEqual(a["std_bp"], b["std_bp"])
        self.assertEqual(a["suggested_bp"], b["suggested_bp"])

    def test_prices_use_relative_daily_return_bp(self):
        values = [100 + i % 2 for i in range(21)]
        profile = bp_defaults(points(values), {"unit": "index"}, "2026-01-22")
        expected = statistics.stdev(
            [(b / a - 1) * 10000 for a, b in zip(values, values[1:])]
        )
        self.assertEqual(profile["unit"], "return_bp")
        self.assertAlmostEqual(profile["std_bp"], expected)

    def test_zero_volatility_and_stale_or_sparse_quotes_need_manual_thresholds(self):
        for values in ([4] * 21, [4 + i * 0.01 for i in range(21)]):
            profile = bp_defaults(points(values), self.item, "2026-01-22")
            self.assertEqual(profile["status"], "zero_volatility")
            self.assertIsNone(profile["suggested_bp"])
        stale = bp_defaults(self.rows, self.item, "2026-02-01")
        self.assertEqual(stale["status"], "stale_data")
        sparse = [
            dict(
                row,
                observation_date=(
                    date(2026, 1, 1) + timedelta(days=i + (9 if i >= 10 else 0))
                ).isoformat(),
            )
            for i, row in enumerate(self.rows)
        ]
        profile = bp_defaults(sparse, self.item, "2026-02-01")
        self.assertEqual(profile["sample_count"], 19)
        self.assertIsNone(profile["suggested_bp"])

    def test_small_positive_volatility_rounds_up_to_input_precision(self):
        rows = points([4 + (i % 2) * 0.000001 for i in range(21)])
        self.assertEqual(
            bp_defaults(rows, self.item, "2026-01-22")["suggested_bp"], 0.01
        )
        wide = bp_defaults(
            points([i % 2 * 1000000 for i in range(21)]), {"unit": "bp"}, "2026-01-22"
        )
        self.assertEqual(wide["status"], "out_of_range")
        self.assertIsNone(wide["suggested_bp"])

    def test_basket_volatility_uses_common_date_spread_not_sum_of_leg_volatility(self):
        item = {
            **self.item,
            "legs": [
                {"country": "US", "series_id": "a"},
                {"country": "US", "series_id": "b"},
            ],
        }
        right = [dict(row, value=row["value"] - 1) for row in self.rows]
        rows = basket_history(
            item, lambda country, key: self.rows if key == "a" else right
        )
        self.assertEqual(
            bp_defaults(rows, item, "2026-01-22")["status"], "zero_volatility"
        )
        rows = basket_history(
            item, lambda country, key: self.rows if key == "a" else right[:-1]
        )
        self.assertEqual(bp_defaults(rows, item, "2026-01-22")["sample_count"], 19)

    def test_scan_and_selected_date_endpoint_share_same_profile(self):
        with (
            patch("backend.market.backtesting.catalog", return_value=[self.item]),
            patch(
                "backend.market.backtesting._history",
                return_value=self.rows
                + [dict(self.rows[-1], observation_date="2026-01-22")],
            ),
        ):
            response = run_backtest(
                {**scenario_params(end_date="2026-01-22"), "series_id": "x"}
            )
            profile = capital_bp_defaults(
                {"country": "US", "series_id": "x", "as_of": "2026-01-22"}
            )
        self.assertEqual(response["results"][0]["bp_defaults"], profile)

    def test_missing_simulation_thresholds_freeze_prior_volatility_and_preserve_manual_override(
        self,
    ):
        p = scenario_params(end_date="2026-01-26")
        raw = confirmed(
            p,
            confirmed_on="2026-01-22",
            valid_until="2026-01-26",
            dv01_per_million=1000,
        )
        del raw["add_profit_bp"], raw["stop_loss_bp"]
        rows = self.rows + [
            dict(row, observation_date=f"2026-01-{day}")
            for day, row in zip((22, 23, 24), points([4, 4, 4.02]))
        ]
        for extra in ({}, {"stop_loss_bp": 5}):
            c = capital_parameters({**raw, **extra}, p)
            result = simulate_capital(rows, p, self.item, c, lambda i: (1, 10))
            self.assertEqual(result["parameters"]["add_profit_bp"], 1.03)
            self.assertEqual(
                result["parameters"]["stop_loss_bp"], extra.get("stop_loss_bp", 1.03)
            )
            self.assertIsNone(c["add_profit_bp"])
        c = capital_parameters(raw, p)
        with self.assertRaisesRegex(ValueError, "請手動設定"):
            simulate_capital(points([4] * 30), p, self.item, c, lambda i: (1, 10))

    def test_http_defaults_and_validation(self):
        from backend.api.http_server import ApiHandler

        server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with (
                patch("backend.market.backtesting.catalog", return_value=[self.item]),
                patch("backend.market.backtesting._history", return_value=self.rows),
            ):

                def post(body):
                    return urlopen(
                        Request(
                            f"http://127.0.0.1:{server.server_port}/api/backtests/bp-defaults",
                            data=json.dumps(body).encode(),
                            headers={"Content-Type": "application/json"},
                        )
                    )

                valid = {"country": "US", "series_id": "x", "as_of": "2026-01-22"}
                with post(valid) as response:
                    self.assertEqual(json.load(response)["suggested_bp"], 1.03)
                for extra in (
                    {"country": "all"},
                    {"series_id": "all"},
                    {"as_of": "invalid"},
                    {"series_id": "missing"},
                ):
                    with self.assertRaises(HTTPError) as error:
                        post({**valid, **extra})
                    self.assertEqual(error.exception.code, 422)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
