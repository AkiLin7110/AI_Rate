"""Independent curve/date/quote-direction checks; no invented performance."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import QuantLib as ql

from backend.market import fx_swap_curves as curves
from backend.market import fx_swap_verification as verification
from scripts.research.run_fx_swap_study import render_curve_method


def nodes(day="2026-11-27", security="YCSW0490 Index", rate=0.04):
    return [
        dict(
            curve_date=day,
            security=security,
            date=(date.fromisoformat(day) + timedelta(days=d)).isoformat(),
            discount_factor=math.exp(-rate * d / 365),
        )
        for d in (1, 10, 40, 100)
    ]


def event(day="2026-11-27", pair="EUR/USD"):
    return dict(day=day, pair=pair, tenor="1M", near="2026-12-01", far="2027-01-04")


class CurveMathTests(unittest.TestCase):
    def test_34_calendar_days_and_both_year_fractions_match_analytic_curve(self):
        for rate in (0.04, -0.005):
            for denominator in (360, 365):
                with self.subTest(rate=rate, denominator=denominator):
                    result = curves.matched_interval(
                        nodes(rate=rate),
                        "2026-11-27",
                        "2026-12-01",
                        "2027-01-04",
                        denominator,
                    )
                    self.assertEqual(result["days"], 34)
                    self.assertEqual(result["year_fraction"], 34 / denominator)
                    expected = math.exp(-rate * 34 / 365)
                    self.assertAlmostEqual(result["interval_df"], expected, places=14)
                    self.assertAlmostEqual(
                        result["simple_rate"],
                        math.expm1(rate * 34 / 365) / (34 / denominator),
                        places=13,
                    )
                    self.assertTrue(result["near"]["interpolated"])
                    if rate < 0:
                        self.assertGreater(result["interval_df"], 1)

    def test_nonflat_log_df_agrees_with_independent_quantlib_and_exact_nodes(self):
        rows = nodes()
        for row, value in zip(rows, (0.9999, 0.998, 0.992, 0.984)):
            row["discount_factor"] = value
        qdate = lambda d: ql.Date(d.day, d.month, d.year)
        anchor = date(2026, 11, 27)
        reference = ql.DiscountCurve(
            [qdate(anchor)] + [qdate(date.fromisoformat(r["date"])) for r in rows],
            [1.0] + [r["discount_factor"] for r in rows],
            ql.Actual365Fixed(),
        )
        result = curves.matched_interval(
            rows, anchor.isoformat(), "2026-12-01", "2027-01-04"
        )
        independent = reference.discount(ql.Date(4, 1, 2027)) / reference.discount(
            ql.Date(1, 12, 2026)
        )
        self.assertAlmostEqual(result["interval_df"], independent, places=14)
        self.assertNotEqual(result["interval_df"], result["far"]["df"])
        at_node = curves.dated_discount(rows, anchor.isoformat(), rows[1]["date"])
        self.assertEqual(at_node["df"], rows[1]["discount_factor"])
        self.assertFalse(at_node["interpolated"])
        self.assertEqual(
            curves.dated_discount(rows, anchor.isoformat(), anchor.isoformat())["df"], 1
        )

    def test_rejects_extrapolation_duplicate_mixed_and_invalid_nodes(self):
        base = nodes()
        bad = [
            [],
            base + [dict(base[0], discount_factor=0.5)],
            [dict(r, curve_date="2026-11-26") for r in base],
            [dict(base[0], security="OTHER"), *base[1:]],
            [dict(base[0], discount_factor=0), *base[1:]],
            [dict(base[0], discount_factor=float("nan")), *base[1:]],
        ]
        for rows in bad:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                curves.dated_discount(rows, "2026-11-27", "2026-12-01")
        for target in ("2026-11-26", "2027-11-27"):
            with self.assertRaises(ValueError):
                curves.dated_discount(base, "2026-11-27", target)
        with self.assertRaises(ValueError):
            curves.matched_interval(base, "2026-11-27", "2026-12-01", "2026-12-01")

    def test_identical_same_date_vendor_alias_is_merged_without_changing_df(self):
        base = nodes()
        before = json.dumps(base)
        expected = curves.dated_discount(base, "2026-11-27", "2026-12-01")
        actual = curves.dated_discount(
            base + [dict(base[0], term="ALIAS")], "2026-11-27", "2026-12-01"
        )
        self.assertEqual(actual["df"], expected["df"])
        self.assertEqual(actual["identical_alias_rows"], 1)
        self.assertEqual(json.dumps(base), before)

    def test_cip_and_usd_sgd_inverse_quote_use_same_economic_df(self):
        tau = 34 / 360
        usd, local = 1 / (1 + 0.04 * tau), 1 / (1 + 0.02 * tau)
        self.assertAlmostEqual(
            curves.local_usd_interval("EUR/USD", 1.2, 1.2 * local / usd, usd), local
        )
        self.assertAlmostEqual(
            curves.local_usd_interval("USD/SGD", 1.3, 1.3 * usd / local, usd), local
        )
        for bad in (0, -1, float("inf")):
            with self.assertRaises(ValueError):
                curves.local_usd_interval("EUR/USD", bad, 1.2, usd)


class MatchedEvidenceTests(unittest.TestCase):
    def test_missing_quotes_no_fill_missing_currency_and_date_are_explicit(self):
        usd = nodes()
        eur = nodes(security="YCSW0514 Index", rate=0.02)
        result = curves.match_samples(
            [event(), event(pair="AUD/USD"), event(day="2026-11-26")],
            usd + eur,
            {("EUR CURNCY", "PX_LAST"): {"2026-11-26": 1.1}},
        )
        self.assertEqual(
            (result["attempted"], result["matched"], result["blocked"]), (3, 1, 2)
        )
        self.assertEqual(result["fx_matched"], 0)
        self.assertIsNone(result["rows"][0]["local_funding_basis_bp"])
        self.assertIsNone(result["rows"][0]["net_pnl"])
        self.assertFalse(result["full_csa_curve_verified"])

    def test_indicative_basis_zero_under_cip_and_finite_shock_without_pnl_promotion(
        self,
    ):
        usd, eur = nodes(), nodes(security="YCSW0514 Index", rate=0.02)
        usd_ratio = math.exp(-0.04 * 34 / 365)
        local_ratio = math.exp(-0.02 * 34 / 365)
        spot = 1.2
        forward = spot * local_ratio / usd_ratio
        quotes = {
            ("EUR CURNCY", "PX_LAST"): {"2026-11-27": spot},
            ("EUR1M CURNCY", "PX_LAST"): {"2026-11-27": (forward - spot) * 1e4},
        }
        result = curves.match_samples([event()], usd + eur, quotes)
        row = result["rows"][0]
        self.assertAlmostEqual(row["local_funding_basis_bp"], 0, places=10)
        self.assertFalse(row["independent_pv_reconciled"])
        self.assertFalse(row["synchronized_timestamps_verified"])
        self.assertFalse(row["csa_terms_verified"])
        self.assertFalse(result["net_trade_established"])
        quotes["EUR1M CURNCY", "PX_LAST"]["2026-11-27"] += 1
        changed = curves.match_samples([event()], usd + eur, quotes)["rows"][0]
        self.assertLess(changed["local_funding_basis_bp"], 0)
        self.assertIsNone(changed["net_pnl"])
        quotes["EUR1M CURNCY", "PX_LAST"]["2026-11-27"] = float("nan")
        self.assertEqual(
            curves.match_samples([event()], usd + eur, quotes)["rows"][0]["fx_status"],
            "invalid_quote",
        )

    def test_report_has_matching_samples_and_scenario_without_rewriting_signed_terms(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            signed = dict(isda_signed=True, csa_signed=True, csa_terms_verified=False)
            (root / "contract-status.json").write_text(json.dumps(signed))
            (root / "date-comparison.json").write_text(
                json.dumps(dict(rows=[dict(event(), matches_model=True)], errors=[]))
            )
            (root / "curve-samples.json").write_text(
                json.dumps(
                    dict(rows=nodes() + nodes(security="YCSW0514 Index", rate=0.02))
                )
            )
            result = verification.build_verification(root / "quotes.sqlite3", root, {})
            self.assertEqual(result["matched_curves"]["matched"], 1)
            self.assertEqual(result["contract_status"], signed)
            self.assertEqual(result["csa_scenario"]["collateral_interest"], "SOFR")
            self.assertFalse(result["csa_scenario"]["actual_terms_verified"])
            self.assertFalse(result["data_verified"])
            self.assertIsNone(result["net_pnl"])
            text = render_curve_method(result)
            self.assertIn("1組取得兩幣同日期區間DF", text)
            self.assertIn("並非已簽CSA的實際條款", text)
            self.assertIn("不是獨立估值驗證", text)
            self.assertIn("67.6%", text)


if __name__ == "__main__":
    unittest.main()
