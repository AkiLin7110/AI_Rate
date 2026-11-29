"""Independent cash arithmetic, lifecycle, failures and temporal-selection guards."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import unittest
from datetime import date, timedelta

from backend.market import fx_swap_backtest as bt
from backend.market.fx_liquidity_monitor import LOCAL_OIS, PAIRS, USD_OIS


def quotes(rate=0, spread=2):
    result = {}
    day = date(2024, 1, 1)
    while day <= date(2024, 4, 30):
        stamp = day.isoformat()
        for pair, (ccy, ticker, _, front) in PAIRS.items():
            spot = 1 if front else 2
            for field in ("PX_BID", "PX_ASK"):
                result.setdefault((ticker.upper(), field), {})[stamp] = spot
                for tenor in ("1W", "1M", "3M"):
                    result.setdefault((f"{ccy}{tenor} CURNCY", field), {})[stamp] = (
                        -spread / 2 if field == "PX_BID" else spread / 2
                    )
            for ticker in LOCAL_OIS[ccy]:
                if ticker:
                    result.setdefault((ticker.upper(), "PX_LAST"), {})[stamp] = rate
        for ticker in USD_OIS:
            result.setdefault((ticker.upper(), "PX_LAST"), {})[stamp] = rate
        day += timedelta(days=1)
    return result


def source():
    return dict(
        study=dict(
            currency_contrasts=[
                dict(
                    pair="EUR/USD",
                    versus=versus,
                    tenor="1W",
                    event=event,
                    horizon=h,
                    split="train_2020_2023",
                    effect_bp=10,
                    fdr_q=0.01,
                    sufficient_episodes=True,
                )
                for versus, event in (
                    ("AUD/USD", "month_turn"),
                    ("NZD/USD", "month_turn"),
                    ("NZD/USD", "quarter_turn"),
                )
                for h in bt.HORIZONS
            ]
        )
    )


class FundedBacktestTests(unittest.TestCase):
    def book(
        self, pair="EUR/USD", direction=1, spread=2, exit_day="2024-01-12", rate=0
    ):
        return bt.LegBook(
            bt.ModelMarket(quotes(rate, spread)),
            pair,
            "2024-01-08",
            exit_day,
            1_000_000,
            direction,
        )

    def test_mid_zero_and_two_sided_entry_spreads_are_losses_in_both_quote_directions(
        self,
    ):
        for pair in ("EUR/USD", "USD/SGD"):
            for direction in (1, -1):
                book = self.book(pair=pair, direction=direction)
                mark = book.mark(book.entry, liquidation=False)
                self.assertAlmostEqual(mark["gross_pnl_usd"], 0, places=7)
                self.assertLess(mark["net_pnl_usd"], 0)
                self.assertEqual(len(book.contracts), 1)

    def test_cash_accounts_accrue_only_after_near_using_actual_calendar_days(self):
        book = self.book(rate=3)
        book.advance("2024-01-09")
        self.assertEqual(book.cash["net"], [0, 0])
        book.advance("2024-01-11")
        self.assertAlmostEqual(book.cash["net"][0], 1_000_000 * (1 + 0.03 / 360))
        self.assertAlmostEqual(book.cash["net"][1], -1_000_000 * (1 + 0.03 / 360))
        before = book.cash["net"][0]
        book.advance("2024-01-16")  # weekend plus US holiday, five calendar days
        expected = before * (1 + 0.03 / 360) * (1 + 0.03 * 4 / 360)
        self.assertAlmostEqual(book.cash["net"][0], expected)

    def test_original_far_broken_date_unwind_matches_manual_dollar_cost(self):
        book = self.book(exit_day="2024-01-11")
        book.advance("2024-01-11")
        mark = book.mark("2024-01-11")
        ctx = book.market.context("EUR/USD", "2024-01-11")
        far = book.contracts[0]["far"]
        remaining = (date.fromisoformat(far) - date.fromisoformat(ctx["near"])).days
        width = (date.fromisoformat(ctx["far"]) - date.fromisoformat(ctx["near"])).days
        self.assertAlmostEqual(mark["gross_pnl_usd"], 0, places=7)
        self.assertAlmostEqual(
            mark["net_pnl_usd"], -100 - 100 * remaining / width, places=7
        )
        self.assertEqual(far, "2024-01-17")
        self.assertNotEqual(far, ctx["far"])

    def test_far_settlement_once_and_exit_at_far_does_not_roll(self):
        book = self.book(exit_day="2024-01-17")
        book.advance("2024-01-17")
        book.advance("2024-01-17")
        self.assertEqual(len(book.contracts), 1)
        self.assertEqual(book.cash["net"][0], 0)
        self.assertAlmostEqual(book.mark("2024-01-17")["net_pnl_usd"], -100)
        settlements = [r for r in book.ledger if r["kind"] == "far_settlement"]
        self.assertEqual(len(settlements), 2)  # one per gross/net book

    def test_ten_day_hold_has_real_matching_date_roll_and_preserves_original_contract(
        self,
    ):
        cal = bt.calendar_for(["EUR/USD"])
        exit_day = bt.advance(cal, "2024-01-08", 10)
        book = self.book(exit_day=exit_day)
        original = copy.deepcopy(book.contracts[0])
        book.advance(exit_day)
        self.assertEqual(len(book.contracts), 2)
        self.assertEqual(book.contracts[1]["near"], original["far"])
        self.assertEqual(book.contracts[0]["far_quote"], original["far_quote"])
        self.assertEqual(book.contracts[0]["far"], original["far"])
        self.assertTrue(book.contracts[0]["far_settled"])
        self.assertLess(book.mark(exit_day)["net_pnl_usd"], -100)
        self.assertAlmostEqual(book.mark(exit_day)["gross_pnl_usd"], 0, places=7)

    def test_quote_inversion_sgd_pnl_is_usd_not_sgd_and_costs_are_not_double_counted(
        self,
    ):
        book = self.book(pair="USD/SGD", exit_day="2024-01-17")
        book.advance("2024-01-17")
        # Receive 1m USD near, deliver 2m SGD; receive 1,999,900 SGD far.
        self.assertAlmostEqual(book.cash["net"][1], -100)
        self.assertAlmostEqual(book.mark("2024-01-17")["net_pnl_usd"], -50)

    def test_spread_scenarios_monotone_and_stub_is_explicit_not_a_filled_quote(self):
        market = bt.ModelMarket(quotes())
        values = []
        for multiple in (1, 2, 3):
            book = bt.LegBook(
                market, "EUR/USD", "2024-01-08", "2024-01-11", 1_000_000, 1, multiple
            )
            book.advance("2024-01-11")
            values.append(book.mark("2024-01-11")["net_pnl_usd"])
        self.assertGreater(values[0], values[1])
        self.assertGreater(values[1], values[2])
        _, _, method = market.forward("EUR/USD", "2024-01-11", "2024-01-12")
        self.assertEqual(method, "OIS_cash_spot_stub_model")
        with self.assertRaises(bt.MarketGap):
            market.forward("EUR/USD", "2024-01-11", "2025-01-01")

    def test_missing_exit_data_does_not_remove_prior_entry_or_fill_profit(self):
        q = quotes()
        del q["EUR CURNCY", "PX_BID"]["2024-01-11"]
        market = bt.ModelMarket(q)
        spec = bt.strategy_specs(source(), 3)[0]
        row, paths, books, gaps = bt.simulate_trade(
            market,
            spec,
            "2024-01-08",
            "2024-01-11",
            ["2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11"],
            1_000_000,
            1,
            0,
            "test",
        )
        self.assertEqual(row["status"], "blocked_after_entry")
        self.assertIsNotNone(paths["2024-01-08"])
        self.assertIsNone(paths["2024-01-11"])
        self.assertEqual(len(books), 1)
        self.assertEqual(gaps[0]["stage"], "after_entry")

    def test_same_day_rate_fallback_is_labelled_without_previous_date_filling(self):
        q = quotes()
        del q[LOCAL_OIS["NZD"][0].upper(), "PX_LAST"]["2024-01-08"]
        market = bt.ModelMarket(q)
        self.assertEqual(
            market.context("NZD/USD", "2024-01-08")["local_rate_tenor"], "1M"
        )
        for ticker in LOCAL_OIS["NZD"]:
            del q[ticker.upper(), "PX_LAST"]["2024-01-09"]
        with self.assertRaises(bt.MarketGap):
            market.context("NZD/USD", "2024-01-09")

    def test_direction_ignores_future_results_and_global_fdr(self):
        original = source()
        before = bt.strategy_specs(original, 3)
        changed = copy.deepcopy(original)
        for row in changed["study"]["currency_contrasts"]:
            row["fdr_q"] = 0.99
        changed["study"]["currency_contrasts"].append(
            dict(
                original["study"]["currency_contrasts"][0],
                split="oos_2024_onward",
                effect_bp=-99999,
            )
        )
        self.assertEqual(before, bt.strategy_specs(changed, 3))

    def test_capital_metrics_use_idle_daily_nav_and_fail_on_missing_or_nonpositive_nav(
        self,
    ):
        daily = [
            dict(net_nav_usd=n, reference_notional_usd=e, funded_debt_usd=0)
            for n, e in ((100, 0), (99, 1_000_000), (101, 2_000_000), (101, 0))
        ]
        result = bt.portfolio_metrics(daily, [], 100)
        self.assertAlmostEqual(result["capital_return_pct"], 1)
        self.assertAlmostEqual(result["max_drawdown_pct"], -1)
        self.assertEqual(result["max_concurrent_reference_notional_usd"], 2_000_000)
        self.assertIsNotNone(result["daily_nav_sharpe_252"])
        for bad in (None, 0, -1):
            changed = copy.deepcopy(daily)
            changed[1]["net_nav_usd"] = bad
            result = bt.portfolio_metrics(changed, [], 100)
            self.assertIsNone(result["daily_nav_sharpe_252"])
            self.assertIsNone(result["max_drawdown_pct"])

    def test_full_scenario_reconciles_closed_and_open_nav_and_includes_idle_days(self):
        market = bt.ModelMarket(quotes())
        result = bt.run_scenario(
            market,
            bt.strategy_specs(source(), 10)[0],
            10,
            "2024-01-01",
            "2024-02-29",
            1_000_000,
            10_000_000,
            1,
            0,
        )
        self.assertTrue(result["summary"]["complete_nav"])
        self.assertTrue(any(row["active_trades"] == 0 for row in result["daily"]))
        closed = sum(
            r["net_pnl_usd"]
            for r in result["trades"]
            if r["status"] == "closed_model_closeout"
        )
        open_value = sum(
            r["last_mark_usd"]
            for r in result["trades"]
            if r["status"] == "open_at_cutoff"
        )
        self.assertAlmostEqual(
            result["summary"]["total_net_pnl_usd"], closed + open_value
        )
        self.assertTrue(any(row["is_roll"] for row in result["contracts"]))

    def test_trade_dates_must_follow_training_and_capital_must_be_positive(self):
        market = bt.ModelMarket(quotes())
        for kwargs in (dict(start="2023-01-01"), dict(capital=0), dict(notional=-1)):
            with self.assertRaises(ValueError):
                bt.run_backtest(market, source(), **kwargs)

    def test_year_boundary_preserves_prior_nav_and_open_position_pnl(self):
        daily = [
            dict(day="2024-12-30", net_nav_usd=102),
            dict(day="2024-12-31", net_nav_usd=105),
            dict(day="2025-01-02", net_nav_usd=104),
            dict(day="2025-01-03", net_nav_usd=108),
        ]
        rows = bt.annual_nav_results(daily, 100)
        self.assertEqual(rows[0]["net_pnl_usd"], 5)
        self.assertEqual(rows[1]["starting_nav_usd"], 105)
        self.assertEqual(rows[1]["net_pnl_usd"], 3)
        self.assertEqual(sum(r["net_pnl_usd"] for r in rows), 8)

    def test_roll_overlap_nets_same_date_principal_before_liquidation_cost(self):
        book = self.book(exit_day="2024-01-23")
        book.advance("2024-01-16")
        self.assertEqual(len(book.contracts), 2)
        mark = book.mark("2024-01-16")
        rows = [
            r for r in mark["remaining_cashflow_groups"] if r["date"] == "2024-01-17"
        ]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["base"] == 0 for r in rows))
        net = next(r for r in rows if r["mode"] == "net")
        self.assertAlmostEqual(net["pv_usd"], -100)

    def test_invalid_financial_fill_is_recorded_as_rejected_not_abort(self):
        market = bt.ModelMarket(quotes(spread=30000))
        spec = bt.strategy_specs(source(), 3)[0]
        row, paths, _, gaps = bt.simulate_trade(
            market,
            spec,
            "2024-01-08",
            "2024-01-11",
            ["2024-01-08"],
            1_000_000,
            1,
            0,
            "invalid",
        )
        self.assertEqual(row["status"], "rejected_at_entry")
        self.assertIn("invalid_swap_fill", row["reason"])
        self.assertEqual(paths, {})
        self.assertEqual(gaps[0]["stage"], "entry")

    def test_overlapping_monthly_trades_all_enter_daily_nav_and_principal(self):
        market = bt.ModelMarket(quotes())
        result = bt.run_scenario(
            market,
            bt.strategy_specs(source(), 3)[0],
            40,
            "2024-01-01",
            "2024-04-30",
            1_000_000,
            10_000_000,
            1,
            0,
        )
        self.assertGreaterEqual(max(r["active_trades"] for r in result["daily"]), 2)
        self.assertGreaterEqual(
            result["summary"]["max_concurrent_reference_notional_usd"], 2_000_000
        )
        closed = sum(
            r["net_pnl_usd"]
            for r in result["trades"]
            if r["status"] == "closed_model_closeout"
        )
        open_value = sum(
            r["last_mark_usd"]
            for r in result["trades"]
            if r["status"] == "open_at_cutoff"
        )
        self.assertAlmostEqual(
            result["summary"]["total_net_pnl_usd"], closed + open_value
        )


if __name__ == "__main__":
    unittest.main()
