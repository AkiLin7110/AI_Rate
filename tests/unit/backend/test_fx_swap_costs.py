"""Spread-only estimates must count both sides once and preserve PnL scope."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from backend.market import fx_swap_costs as costs
from backend.market import fx_swap_execution as execution
from backend.market import fx_swap_verification as verification
from scripts.research import verify_fx_swap as cli
from scripts.research.run_fx_swap_study import present_gates, render_spread_cost_method
from tests.unit.backend.test_fx_swap_execution import receipt as execution_receipt
from tests.unit.backend.test_fx_swap_report_gates import source_report


def receipt():
    return dict(
        enabled=True,
        source="user_request",
        assumption="round_trip_bid_ask_spread_only",
        confirmed_at="2026-11-28T20:00:00+08:00",
    )


class SpreadCostTests(unittest.TestCase):
    def test_counts_entry_and_exit_half_spreads_once_and_net_uses_mid_gross(self):
        r = costs.spread_estimate("EUR/USD", 10, 12, 15, 19, gross_mid_pnl_quote=500)
        self.assertEqual(r["entry_half_spread_cost_quote"], 100)
        self.assertEqual(r["exit_half_spread_cost_quote"], 200)
        self.assertEqual(r["round_trip_cost_pips"], 3)
        self.assertEqual(r["round_trip_cost_quote"], 300)
        self.assertEqual(r["break_even_mid_gross_quote"], 300)
        self.assertEqual(r["spread_adjusted_estimated_pnl_quote"], 200)
        self.assertFalse(r["cost_is_pv"])
        same = costs.spread_estimate("EUR/USD", 10, 12, 10, 12, gross_mid_pnl_quote=0)
        self.assertEqual(same["spread_adjusted_estimated_pnl_quote"], -200)

    def test_negative_points_zero_spreads_sgd_units_and_linear_sensitivity(self):
        for pair in ("EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD", "USD/SGD"):
            for m in (1, 2, 3):
                r = costs.spread_estimate(
                    pair, -12, -10, -9, -5, multiplier=m, notional_base=100_000
                )
                self.assertAlmostEqual(r["round_trip_cost_quote"], 30 * m)
                self.assertEqual(
                    r["quote_currency"], "SGD" if pair == "USD/SGD" else "USD"
                )
                self.assertIsNone(r["spread_adjusted_estimated_pnl_quote"])
        self.assertEqual(
            costs.spread_estimate("EUR/USD", 0, 0, -1, -1)["round_trip_cost_quote"], 0
        )

    def test_rejects_invalid_inputs_and_policy_needs_explicit_authorization(self):
        self.assertFalse(costs.cost_policy(None)["enabled"])
        self.assertFalse(costs.cost_policy(dict(enabled=False))["enabled"])
        for change in (
            dict(source="inferred"),
            dict(confirmed_at="2026-11-28T20:00:00"),
            dict(assumption="all_costs_verified"),
        ):
            with self.assertRaises(ValueError):
                costs.cost_policy(dict(receipt(), **change))
        p = costs.cost_policy(receipt())
        self.assertTrue(p["excluded_costs_assumed_zero_for_estimate"])
        self.assertFalse(p["excluded_costs_verified_zero"])
        for args in (
            ("USD/JPY", 1, 2, 1, 2),
            ("EUR/USD", 3, 2, 1, 2),
            ("EUR/USD", 1, 2, 3, 2),
            ("EUR/USD", 1, 2, float("nan"), 2),
        ):
            with self.assertRaises(ValueError):
                costs.spread_estimate(*args)
        for kw in (
            dict(notional_base=0),
            dict(multiplier=0.5),
            dict(gross_mid_pnl_quote=float("inf")),
        ):
            with self.assertRaises(ValueError):
                costs.spread_estimate("EUR/USD", 1, 2, 1, 2, **kw)

    def sample(self, quotes):
        event = dict(
            pair="EUR/USD",
            day="2026-06-26",
            tenor="1W",
            near="2026-06-30",
            far="2026-07-07",
        )
        return costs.cost_samples(
            costs.cost_policy(receipt()),
            execution.execution_policy(execution_receipt()),
            [event],
            quotes,
        )

    def test_exact_exit_calendar_no_fill_forward_and_maturity_not_rolling_pnl(self):
        quotes = {
            ("EUR1W CURNCY", "PX_BID"): {
                "2026-06-26": 10,
                "2026-06-29": 15,
                "2026-07-13": 20,
            },
            ("EUR1W CURNCY", "PX_ASK"): {
                "2026-06-26": 12,
                "2026-06-29": 19,
                "2026-07-13": 26,
            },
        }
        r = self.sample(quotes)
        self.assertEqual(r["attempted"], 4)
        self.assertEqual(r["baseline_samples"], 2)
        self.assertEqual(len(r["rows"]), 6)
        self.assertEqual([r["horizon"] for r in r["gaps"]], [3, 5])
        baseline = [row for row in r["rows"] if row["spread_multiplier"] == 1]
        self.assertEqual([row["round_trip_cost_quote"] for row in baseline], [300, 400])
        self.assertEqual(
            [row["exit_day"] for row in baseline], ["2026-06-29", "2026-07-13"]
        )
        self.assertEqual([row["requires_roll"] for row in baseline], [False, True])
        self.assertTrue(all(row["gross_mid_pnl_quote"] is None for row in r["rows"]))
        self.assertIsNone(r["net_pnl"])
        self.assertFalse(r["net_trade_established"])
        quotes["EUR1W CURNCY", "PX_ASK"]["2026-06-29"] = 14
        r = self.sample(quotes)
        self.assertEqual(r["baseline_samples"], 1)
        self.assertEqual(r["gaps"][0]["reason"], "invalid_or_crossed_quote")
        quotes["EUR1W CURNCY", "PX_ASK"]["2026-06-29"] = float("nan")
        r = self.sample(quotes)
        self.assertEqual(r["gaps"][0]["quoted_points"][-1], "nan")
        json.dumps(r, allow_nan=False)

    def test_exit_spot_date_not_trade_date_determines_maturity_warning(self):
        event = dict(
            pair="EUR/USD",
            day="2026-06-26",
            tenor="1W",
            near="2026-06-29",
            far="2026-06-30",
        )
        quotes = {
            ("EUR1W CURNCY", "PX_BID"): {"2026-06-26": 10, "2026-06-29": 15},
            ("EUR1W CURNCY", "PX_ASK"): {"2026-06-26": 12, "2026-06-29": 19},
        }
        r = costs.cost_samples(
            costs.cost_policy(receipt()),
            execution.execution_policy(execution_receipt()),
            [event],
            quotes,
        )
        self.assertEqual(r["rows"][0]["exit_day"], "2026-06-29")
        self.assertEqual(r["rows"][0]["exit_near_model"], "2026-07-01")
        self.assertTrue(r["rows"][0]["requires_roll"])

    def test_policy_does_not_enable_execution_or_change_profit_and_causal_verdicts(
        self,
    ):
        p = costs.cost_policy(receipt())
        r = costs.cost_samples(p, dict(enabled=False), [], {})
        self.assertTrue(r["enabled"])
        self.assertFalse(r["execution_assumed"])
        self.assertEqual(r["baseline_samples"], 0)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cost-assumption.json").write_text(json.dumps(receipt()))
            (root / "execution-assumption.json").write_text(
                json.dumps(execution_receipt())
            )
            r = verification.build_verification(root / "quotes.sqlite3", root, {})
            self.assertEqual(
                next(row for row in r["matrix"] if row["item"] == "成交與成本")[
                    "cost_gate_status"
                ],
                "spread_only_assumed",
            )
            self.assertFalse(r["net_trade_established"])
            self.assertFalse(r["causal_explanation_established"])
            self.assertIsNone(r["net_pnl"])
            source = dict(
                gates=[
                    dict(
                        item="實際資金、roll、資本成本及淨 PnL",
                        status="blocked",
                        reason="fees",
                    )
                ]
            )
            self.assertIn("買賣價差估算", present_gates(source, r)[0]["status"])
            self.assertEqual(source["gates"][0]["status"], "blocked")

    def test_cli_persists_authorization_and_refreshes_both_pages_without_rewriting_study(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output, receipts = root / "report", root / "receipts"
            output.mkdir()
            (output / "report.json").write_text(json.dumps(source_report()))
            before = (output / "report.json").read_bytes()
            common = [
                "--receipts",
                str(receipts),
                "--output",
                str(output),
                "--database",
                str(root / "quotes.sqlite3"),
            ]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["costs", *common]), 0)
                self.assertEqual(cli.main(["report", *common]), 0)
            self.assertEqual((output / "report.json").read_bytes(), before)
            for page in ("report.html", "verification.html"):
                self.assertIn("id='spread-costs'", (output / page).read_text())
            self.assertTrue((output / "cost-assumption.json").exists())
            self.assertIn(
                "價差成本",
                render_spread_cost_method(
                    json.loads((output / "verification.json").read_text())
                ),
            )


if __name__ == "__main__":
    unittest.main()
