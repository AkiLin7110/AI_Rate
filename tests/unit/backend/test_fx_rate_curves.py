"""Morning briefing curves use only same-day quotes, in both FX directions."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest

from backend.market.fx_rate_curves import build_curves, fx_rate_instruments
from backend.market.product_reactions import fx_swap_instruments, product_instruments

DAY = "2026-12-11"


class FxRateCurveTests(unittest.TestCase):
    def test_additional_inputs_reuse_existing_spots_and_usd_one_year(self):
        rates = fx_rate_instruments()
        tickers = {item["ticker"] for item in rates}
        self.assertEqual(len(tickers), 31)
        self.assertEqual(len({item["series_id"] for item in rates}), len(rates))
        self.assertTrue({"AUD Curncy", "NZD Curncy", "SGD Curncy"} <= tickers)
        self.assertFalse(tickers & {i["ticker"] for i in product_instruments()})
        self.assertNotIn("SDSOA1Z Curncy", tickers)
        for item in rates:
            self.assertTrue(item["series_id"].startswith("PRODUCT_FXRATE_"))
            self.assertEqual(item["asset_class"], "fx_rate")
            self.assertEqual(item["field"], "PX_LAST")

    def test_forward_scale_and_twelve_month_alias_recover_both_funding_rates(self):
        forwards = fx_swap_instruments()
        for item in forwards:
            if item["ticker"] == "GBP12M Curncy":
                item["forward_scale"] = 5
        # GBP ACT/365F and USD ACT/360, with a negative GBP rate.
        outright = 1.25 * (1 + 0.04 * 365 / 360) / (1 - 0.002)
        history = {
            "GBPUSD Curncy": {DAY: 1.25},
            "GBP12M Curncy": {DAY: (outright - 1.25) * 1e5},
            "BPSWS1 Curncy": {DAY: -0.2},
            "USOSFR1 Curncy": {DAY: 4.0},
        }
        [frame] = build_curves(history, forwards)
        self.assertEqual(
            set(frame["pairs"]), {"EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD", "USD/SGD"}
        )
        self.assertEqual(set(frame["pairs"]["GBP/USD"]), {"1W", "1M", "3M", "6M", "1Y"})
        node = frame["pairs"]["GBP/USD"]["1Y"]
        self.assertAlmostEqual(node["implied"], -0.2)
        self.assertAlmostEqual(node["usd_implied"], 4.0)

    def test_zero_points_preserve_interest_factors_on_both_day_counts(self):
        history = {"USOSFRF Curncy": {DAY: 3.6}}
        for ticker in ("EURUSD", "AUD", "NZD"):
            history[f"{ticker} Curncy"] = {DAY: 1.0}
            history[f"{ticker[:3]}6M Curncy"] = {DAY: 0.0}
        pairs = build_curves(history, fx_swap_instruments())[0]["pairs"]
        self.assertAlmostEqual(pairs["EUR/USD"]["6M"]["implied"], 3.6)
        for pair in ("AUD/USD", "NZD/USD"):
            self.assertAlmostEqual(pairs[pair]["6M"]["implied"], 3.65)

    def test_sgd_quote_direction_and_unquoted_one_week_ois(self):
        history = {
            "SGD Curncy": {DAY: 1.3},
            "SGD1W Curncy": {DAY: -5.0},
            "USOSFR1Z Curncy": {DAY: 4.0},
            "SGD3M Curncy": {DAY: -65.0},
            "SDSOAC Curncy": {DAY: 0.0},
            "USOSFRC Curncy": {DAY: 4.0},
        }
        sgd = build_curves(history, fx_swap_instruments())[0]["pairs"]["USD/SGD"]
        self.assertLess(sgd["1W"]["implied"], 4.0)
        self.assertIsNone(sgd["1W"]["ois"])
        self.assertIsNone(sgd["1W"]["usd_implied"])
        self.assertEqual(sgd["3M"]["ois"], 0.0)
        self.assertAlmostEqual(sgd["3M"]["implied"], (0.995 * 1.01 - 1) * 36500 / 90)
        self.assertAlmostEqual(sgd["3M"]["usd_implied"], (1 / 0.995 - 1) * 400)

    def test_missing_or_invalid_fx_does_not_replace_ois_or_mix_days(self):
        previous = "2026-12-10"
        history = {
            "EURUSD Curncy": {previous: 1.1, DAY: 1.1},
            "EUR1M Curncy": {previous: 0.0},
            "USOSFRA Curncy": {"2026-12-09": 1.0, previous: 0.0, DAY: 3.0},
            "EESWEA Curncy": {DAY: 2.0},
            "EUR6M Curncy": {DAY: -12000},
            "USOSFRF Curncy": {DAY: 3.5},
            "EESWEF Curncy": {DAY: 2.5},
        }
        latest, prior = build_curves(history, fx_swap_instruments())
        self.assertEqual([latest["date"], prior["date"]], [DAY, previous])
        eur = latest["pairs"]["EUR/USD"]
        for tenor in ("1M", "6M"):
            self.assertIsNone(eur[tenor]["implied"])
            self.assertIsNone(eur[tenor]["usd_implied"])
        self.assertEqual(eur["1M"]["ois"], 2.0)
        self.assertEqual(eur["6M"]["usd_ois"], 3.5)
        self.assertEqual(prior["pairs"]["EUR/USD"]["1M"]["implied"], 0.0)

    def test_no_spurious_daily_change_across_long_gaps(self):
        history = {"USOSFRA Curncy": {"2026-12-02": 4.0, DAY: 4.1}}
        [frame] = build_curves(history, fx_swap_instruments())
        self.assertEqual(frame["date"], DAY)
        self.assertEqual(build_curves({}, fx_swap_instruments()), [])
