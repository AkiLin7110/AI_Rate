"""Hypothetical fills must respect sides, cashflows, costs and evidence scope."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from pathlib import Path

from backend.market import fx_swap_execution as execution
from backend.market import fx_swap_verification as verification
from scripts.research.run_fx_swap_study import present_gates, render_execution_method
from tests.unit.backend import test_fx_swap_verification as ledger_tests


def receipt():
    return dict(
        enabled=True,
        source="user_request",
        assumption="full_fill_at_quoted_bid_ask",
        confirmed_at="2026-11-28T20:00:00+08:00",
    )


def event():
    return dict(
        pair="EUR/USD",
        day="2026-06-26",
        tenor="1M",
        near="2026-06-30",
        far="2026-07-31",
    )


class AssumedExecutionTests(unittest.TestCase):
    def fill(self, direction, **kwargs):
        return execution.assumed_fill(
            "EUR/USD",
            "2026-06-26",
            "2026-06-30",
            "2026-07-31",
            direction,
            1.1,
            10,
            12,
            **kwargs,
        )

    def test_explicit_user_receipt_required_and_can_be_disabled(self):
        self.assertFalse(execution.execution_policy({})["enabled"])
        self.assertFalse(execution.execution_policy(dict(enabled=False))["enabled"])
        for change in (
            dict(source="inferred"),
            dict(confirmed_at="2026-11-28T20:00:00"),
            dict(assumption="mid_fill"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                execution.execution_policy(dict(receipt(), **change))
        policy = execution.execution_policy(receipt())
        self.assertTrue(policy["enabled"])
        self.assertEqual(policy["fill_probability"], 1)
        self.assertFalse(policy["execution_verified"])
        self.assertFalse(policy["sends_orders"])

    def test_opposite_cashflows_pay_the_full_spread_once_at_far_date(self):
        buy, sell = [self.fill(d) for d in execution.DIRECTIONS]
        self.assertEqual((buy["selected_side"], sell["selected_side"]), ("bid", "ask"))
        self.assertEqual((buy["selected_points"], sell["selected_points"]), (10, 12))
        for key in ("near_base", "near_quote", "far_base"):
            self.assertEqual(buy[key] + sell[key], 0)
        self.assertAlmostEqual(buy["far_quote"] + sell["far_quote"], -200)
        self.assertEqual(buy["spread_shortfall_quote"], 100)
        self.assertEqual(sell["spread_shortfall_quote"], 100)
        self.assertTrue(buy["spread_already_in_cashflows"])
        self.assertFalse(buy["spread_shortfall_is_pv"])
        self.assertIsNone(buy["net_pnl"])

    def test_stress_widens_about_mid_and_cost_scales_with_notional(self):
        for multiplier in (1, 2, 3):
            b, a = [
                self.fill(d, spread_multiplier=multiplier) for d in execution.DIRECTIONS
            ]
            self.assertEqual((b["selected_points"] + a["selected_points"]) / 2, 11)
            self.assertAlmostEqual(b["far_quote"] + a["far_quote"], -200 * multiplier)
        small = self.fill(execution.DIRECTIONS[0], notional_base=100_000)
        self.assertEqual(small["spread_shortfall_quote"], 10)

    def test_negative_points_and_usd_sgd_keep_quote_currency_and_direction(self):
        for pair in ("EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD", "USD/SGD"):
            rows = [
                execution.assumed_fill(
                    pair, "2026-06-26", "2026-06-30", "2026-07-31", d, 1.2, -12, -10
                )
                for d in execution.DIRECTIONS
            ]
            self.assertAlmostEqual(sum(r["far_quote"] for r in rows), -200)
            self.assertEqual(
                rows[0]["quote_currency"], "SGD" if pair == "USD/SGD" else "USD"
            )
            self.assertEqual(rows[0]["base_currency"], pair.split("/")[0])

    def test_rejects_crossed_or_invalid_prices_dates_sizes_and_unsupported_direction(
        self,
    ):
        common = [
            "EUR/USD",
            "2026-06-26",
            "2026-06-30",
            "2026-07-31",
            execution.DIRECTIONS[0],
            1.1,
            10,
            12,
        ]
        for index, value in (
            (0, "USD/JPY"),
            (2, "2026-06-25"),
            (3, "2026-06-30"),
            (4, "buy"),
            (5, float("nan")),
            (6, 13),
            (7, float("inf")),
        ):
            args = common.copy()
            args[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                execution.assumed_fill(*args)
        for change in (dict(notional_base=0), dict(spread_multiplier=0.5)):
            with self.assertRaises(ValueError):
                self.fill(execution.DIRECTIONS[0], **change)

    def test_no_quote_fill_on_missing_or_crossed_data_and_no_previous_day_substitution(
        self,
    ):
        policy = execution.execution_policy(receipt())
        quotes = {
            ("EUR CURNCY", "PX_BID"): {"2026-06-26": 1.09},
            ("EUR CURNCY", "PX_ASK"): {"2026-06-26": 1.11},
            ("EUR1M CURNCY", "PX_BID"): {"2026-06-26": 10},
            ("EUR1M CURNCY", "PX_ASK"): {"2026-06-25": 12},
        }
        result = execution.execution_samples(policy, [event()], quotes)
        self.assertEqual(result["baseline_fills"], 0)
        self.assertEqual(len(result["gaps"]), 1)
        quotes["EUR1M CURNCY", "PX_ASK"]["2026-06-26"] = 12
        result = execution.execution_samples(policy, [event()], quotes)
        self.assertEqual(result["baseline_fills"], 2)
        self.assertEqual(result["scenario_fills"], 6)
        quotes["EUR1M CURNCY", "PX_ASK"]["2026-06-26"] = 9
        self.assertEqual(
            execution.execution_samples(policy, [event()], quotes)["gaps"][0]["reason"],
            "invalid_or_crossed_quote",
        )

    def test_assumption_waives_execution_source_only_and_preserves_other_ledger_requirements(
        self,
    ):
        policy = execution.execution_policy(receipt())
        record = ledger_tests.LedgerTests().record()
        del record["execution_source"]
        self.assertIn("execution_source", verification.ledger_mark(record)["missing"])
        marked = verification.ledger_mark(record, execution_assumption=policy)
        self.assertEqual(marked["net_pv_quote"], 0)
        self.assertTrue(marked["execution_assumed"])
        self.assertFalse(marked["execution_verified"])
        self.assertFalse(marked["profitable_strategy_established"])
        for key in ("cost_source", "costs_quote", "base_cash", "curve_source"):
            r = record.copy()
            del r[key]
            blocked = verification.ledger_mark(r, execution_assumption=policy)
            self.assertIn(key, blocked["missing"])
            self.assertNotIn("execution_source", blocked["missing"])
            self.assertIsNone(blocked["net_pv_quote"])

    def test_report_gate_assumed_without_promoting_data_profit_or_causality(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "execution-assumption.json").write_text(json.dumps(receipt()))
            result = verification.build_verification(root / "quotes.sqlite3", root, {})
            row = next(r for r in result["matrix"] if r["item"] == "成交與成本")
            self.assertEqual(row["execution_gate_status"], "assumed_pass")
            self.assertFalse(result["data_verified"])
            self.assertFalse(result["net_trade_established"])
            self.assertFalse(result["causal_explanation_established"])
            self.assertIsNone(result["net_pnl"])
            report = dict(
                gates=[
                    dict(
                        item="Dealer 可成交 bid/ask 與時間戳",
                        status="blocked",
                        reason="no RFQ",
                    )
                ]
            )
            self.assertIn("研究假設通過", present_gates(report, result)[0]["status"])
            self.assertIn("依使用者指示先假設可成交", render_execution_method(result))
            self.assertEqual(report["gates"][0]["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
