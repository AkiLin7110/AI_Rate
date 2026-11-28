"""Money PnL needs the original contract and a dated funded ledger."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest

from backend.market import fx_swap_pnl as pnl
from backend.market import fx_swap_verification as verify
from tests.unit.backend import test_fx_swap_verification as ledger_tests


class MonetaryPnlTests(unittest.TestCase):
    def record(self):
        return ledger_tests.LedgerTests().record()

    def contract(self, r):
        return {
            k: r[k] for k in ("pair", "near_date", "far_date", "far_base", "far_quote")
        }

    def test_interest_scale_is_19_44_not_full_notional_basis_return(self):
        r = pnl.interest_scale(1_000_000, 10, 7)
        self.assertAlmostEqual(r["interest_scale_amount"], 19.4444444444)
        self.assertIn("not_FX_swap_PnL", r["scope"])
        self.assertEqual(
            pnl.interest_scale(1_000_000, -10, 0)["interest_scale_amount"], 0
        )
        for args in (
            (0, 10, 7),
            (1_000_000, 10, -1),
            (1_000_000, float("nan"), 7),
            (1_000_000, 10, 7, 0),
        ):
            with self.assertRaises(ValueError):
                pnl.interest_scale(*args)

    def test_curve_must_match_original_far_and_mark_date(self):
        r = self.record()
        for key, value in (
            ("curve_maturity_date", "2026-05-02"),
            ("curve_valuation_date", "2026-03-31"),
        ):
            with self.assertRaises(ValueError):
                verify.ledger_mark(dict(r, **{key: value}))
        for key in ("curve_maturity_date", "curve_valuation_date"):
            missing = r.copy()
            del missing[key]
            self.assertIsNone(verify.ledger_mark(missing)["net_pv_quote"])

    def test_currency_decomposition_opening_value_and_capital_are_separate(self):
        r = dict(self.record(), costs_quote=2)
        result = pnl.trade_pnl(
            r, self.contract(r), opening_book_value_quote=10, capital_charge_quote=3
        )
        self.assertAlmostEqual(
            sum(result["components_quote"].values()), result["net_pv_quote"]
        )
        self.assertEqual(result["net_pv_quote"], -2)
        self.assertEqual(result["accounting_pnl_quote"], -12)
        self.assertEqual(result["capital_adjusted_pnl_quote"], -15)
        self.assertFalse(result["actual_trade_reconciled"])
        r["pair"] = "USD/SGD"
        self.assertEqual(
            pnl.trade_pnl(r, self.contract(r), opening_book_value_quote=0)[
                "report_currency"
            ],
            "SGD",
        )

    def test_original_contract_cannot_be_replaced_with_new_tenor_or_cashflows(self):
        r = self.record()
        c = self.contract(r)
        for change in (
            dict(far_date="2026-05-02"),
            dict(near_date="2026-02-02"),
            dict(far_quote=105),
            dict(pair="GBP/USD"),
        ):
            with self.assertRaises(ValueError):
                pnl.trade_pnl(dict(r, **change), c, opening_book_value_quote=0)

    def test_missing_money_inputs_never_filled_from_basis_and_capital_can_be_unknown(
        self,
    ):
        r = self.record()
        c = self.contract(r)
        del r["base_cash"]
        r["basis_change_bp"] = 10
        result = pnl.trade_pnl(r, c, opening_book_value_quote=0)
        self.assertIsNone(result["accounting_pnl_quote"])
        r = self.record()
        self.assertIsNone(
            pnl.trade_pnl(r, c, opening_book_value_quote=None)["accounting_pnl_quote"]
        )
        result = pnl.trade_pnl(r, c, opening_book_value_quote=0)
        self.assertEqual(result["accounting_pnl_quote"], 0)
        self.assertIsNone(result["capital_adjusted_pnl_quote"])

    def test_embedded_costs_and_capital_are_not_deducted_twice(self):
        r = dict(self.record(), costs_quote=2, costs_embedded_in_cashflows=True)
        with self.assertRaisesRegex(ValueError, "twice"):
            verify.ledger_mark(r)
        r = dict(self.record(), capital_embedded_in_costs=True)
        with self.assertRaisesRegex(ValueError, "Separate embedded"):
            pnl.trade_pnl(r, self.contract(r), opening_book_value_quote=0)
        with self.assertRaisesRegex(ValueError, "twice"):
            pnl.trade_pnl(
                r, self.contract(r), opening_book_value_quote=0, capital_charge_quote=1
            )

    def test_model_dates_show_original_and_new_1m_far_diverge(self):
        r = pnl.method_example()
        self.assertEqual(
            (r["original_far"], r["mark_date"], r["new_1m_far"]),
            ("2026-07-31", "2026-07-06", "2026-08-10"),
        )
        self.assertTrue(r["dates_are_model_examples_not_trade_confirmations"])
