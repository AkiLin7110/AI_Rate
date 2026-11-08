"""Capital accounting, stop precedence and source availability regressions."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.market.backtesting import _signal, parameters, run_backtest
from backend.market.capital_backtest import capital_parameters, simulate_capital
from backend.market.deviation_reasons import match_reasons, original_excerpt
from tests.unit.backend.test_backtesting import points


def scenario_params(**extra):
    values = dict(
        start_date="2026-01-01",
        end_date="2026-01-20",
        strategy="momentum",
        kind="all",
        lookback=2,
        holding_period=10,
        threshold_pct=1,
        threshold_bp=1,
        cost_bp=0,
        return_cost_bp=0,
    )
    return parameters({**values, **extra})


def confirmed(p, **extra):
    values = dict(
        confirmed=True,
        initial_capital=100,
        confirmed_on="2026-01-01",
        valid_until="2026-01-20",
        evidence_date="2026-01-01",
        persistence="continuing",
        rationale="已核對當時原文的持續原因",
        invalidation="政策反向或論據撤回",
        source_url="https://example.org/research",
        add_profit_bp=500,
        stop_loss_bp=3000,
        add_fraction=1,
        max_multiple=2,
    )
    return capital_parameters({**values, **extra}, p)


class CapitalScenarioTests(unittest.TestCase):
    def simulate(self, values, p=None, item=None, **extra):
        p = p or scenario_params()
        c = confirmed(p, **extra)
        rows = points(values)
        return simulate_capital(
            rows,
            p,
            item or {"unit": "index"},
            c,
            lambda i: _signal(rows, i, p, item or {"unit": "index"}),
        )

    def test_profitable_add_uses_next_quote_and_aggregate_principal(self):
        r = self.simulate([90, 95, 100, 100, 110, 120, 80])
        trade = r["trades"][0]
        self.assertEqual(
            [t["date"] for t in trade["tranches"]], ["2026-01-04", "2026-01-06"]
        )
        self.assertEqual(trade["invested_capital"], 200)
        self.assertEqual(trade["stop_budget"], 60)
        self.assertAlmostEqual(trade["net_pnl"], -20 - 100 / 3)
        self.assertAlmostEqual(trade["return_pct"], (-20 - 100 / 3) / 2)
        self.assertEqual(trade["status"], "open")
        self.assertEqual(r["add_count"], 1)
        self.assertAlmostEqual(r["equity"][-1]["net_pnl"], r["net_pnl"])
        self.assertEqual(
            [point["value"] for point in r["equity"]], [90, 95, 100, 100, 110, 120, 80]
        )

    def test_stop_covers_initial_and_added_tranches_and_gap_can_exceed_bp_limit(self):
        r = self.simulate([90, 95, 100, 100, 110, 120, 60])
        t = r["trades"][0]
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertEqual(t["invested_capital"], 200)
        self.assertAlmostEqual(t["return_pct"], -45)
        self.assertEqual(r["stop_count"], 1)
        self.assertEqual(t["status"], "closed")

    def test_existing_stop_is_checked_before_pending_add_can_dilute_losses(self):
        r = self.simulate([90, 95, 100, 100, 110, 60])
        t = r["trades"][0]
        self.assertEqual(len(t["tranches"]), 1)
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertAlmostEqual(t["return_pct"], -40)

    def test_costs_apply_to_each_tranche_without_changing_bp_trigger(self):
        p = scenario_params()
        p["return_cost_bp"] = 100
        r = self.simulate([90, 95, 100, 100, 110, 120, 60], p)
        t = r["trades"][0]
        self.assertEqual(t["cost"], 2)
        self.assertAlmostEqual(t["net_pnl"], -92)
        r = self.simulate([90, 95, 100, 100, 70.5], p)
        self.assertEqual(r["trades"][0]["status"], "open")
        self.assertAlmostEqual(r["trades"][0]["move_bp"], -2950)
        r = self.simulate([90, 95, 100, 100, 70], p)
        self.assertEqual(r["trades"][0]["exit_reason"], "stop_loss")
        self.assertAlmostEqual(r["trades"][0]["return_pct"], -31)

    def test_no_losing_adds_or_adds_on_expired_thesis_and_maximum_is_enforced(self):
        r = self.simulate([90, 95, 100, 100, 99, 98, 97])
        self.assertEqual(r["add_count"], 0)
        r = self.simulate([90, 95, 100, 100, 110, 120, 130, 140], max_multiple=1.5)
        self.assertEqual(r["add_count"], 1)
        self.assertEqual(r["trades"][0]["invested_capital"], 150)
        r = self.simulate([90, 95, 100, 100, 110, 120, 130], valid_until="2026-01-05")
        self.assertEqual(r["add_count"], 0)
        self.assertEqual(r["trades"][0]["exit_reason"], "thesis_expired")

    def test_confirmation_date_cannot_enable_earlier_trades_and_future_quotes_do_not_leak(
        self,
    ):
        r = self.simulate([90, 95, 100, 100, 110, 120, 130], confirmed_on="2026-01-05")
        self.assertEqual(r["trades"][0]["entry_date"], "2026-01-06")
        p = scenario_params()
        p["end_date"] = "2026-01-06"
        a = self.simulate([90, 95, 100, 100, 110, 120, 60], p)
        b = self.simulate([90, 95, 100, 100, 110, 120, 999], p)
        self.assertEqual(a, b)

    def test_current_add_recommendation_requires_manual_confirmation_and_unexpired_data(
        self,
    ):
        r = self.simulate([90, 95, 100, 100, 110])
        # The requested end date is much later than the final quote.
        self.assertIsNone(r["recommendation"])
        p = scenario_params()
        p["end_date"] = "2026-01-05"
        r = self.simulate([90, 95, 100, 100, 110], p)
        self.assertEqual(r["recommendation"]["status"], "manual_confirmation_required")
        self.assertEqual(r["recommendation"]["capital"], 100)
        p["end_date"] = "2026-01-10"
        expired = self.simulate([90, 95, 100, 100, 110], p, valid_until="2026-01-06")
        self.assertIsNone(expired["recommendation"])

    def test_rate_bp_requires_explicit_sensitivity_and_converts_to_principal_loss(self):
        r = self.simulate([4, 4.1, 4.2, 4.3, 4.0], item={"unit": "pct"})
        self.assertEqual(r["status"], "needs_sensitivity")
        # 1,000,000本金每bp損益=10,000 => 100本金每bp損益=1。
        r = self.simulate(
            [4, 4.1, 4.2, 4.3, 4.0],
            item={"unit": "pct"},
            dv01_per_million=10000,
            stop_loss_bp=30,
        )
        self.assertEqual(r["trades"][0]["exit_reason"], "stop_loss")
        self.assertAlmostEqual(r["trades"][0]["net_pnl"], -30)

    def test_mean_reversion_short_add_and_stop_require_fading_reason(self):
        p = scenario_params(strategy="mean_reversion", lookback=4)
        r = self.simulate(
            [50, 50, 50, 50, 140, 140, 130, 120, 200], p, persistence="fading"
        )
        t = r["trades"][0]
        self.assertEqual(t["direction"], -1)
        self.assertEqual(len(t["tranches"]), 2)
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertAlmostEqual(t["return_pct"], -1150 / 21)

    def test_holding_exit_does_not_charge_for_an_add_that_cannot_be_held(self):
        r = self.simulate(
            [90, 95, 100, 100, 110, 120], scenario_params(holding_period=2)
        )
        self.assertEqual(r["add_count"], 0)
        self.assertEqual(r["trades"][0]["exit_reason"], "holding_period")
        self.assertAlmostEqual(r["trades"][0]["net_pnl"], 20)

    def test_api_validation_rejects_unconfirmed_incompatible_and_nonfinite_assumptions(
        self,
    ):
        p = scenario_params()
        valid = confirmed(p)
        for invalid in (
            {"confirmed": False},
            {"confirmed": "true"},
            {"initial_capital": 0},
            {"max_multiple": float("inf")},
            {"stop_loss_pct": 20},
            {"add_profit_pct": 5},
            {"add_profit_bp": 0},
            {"add_profit_bp": float("nan")},
            {"stop_loss_bp": -2},
            {"stop_loss_bp": float("inf")},
            {"stop_loss_bp": True},
            {"persistence": "uncertain"},
            {"persistence": "fading"},
            {"source_url": "javascript:alert(1)"},
            {"invalidation": ""},
            {"evidence_date": "2026-01-02"},
            {"valid_until": "2025-12-31"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                capital_parameters({**valid, **invalid}, p)
        self.assertIsNone(capital_parameters(None, p))

    def test_run_response_keeps_fixed_unit_results_and_capital_currency_separate(self):
        item = dict(
            country="US", series_id="x", name="Test", unit="index", kind="equity"
        )
        p = scenario_params()
        rows = points([90, 95, 100, 100, 110, 120, 60])
        with (
            patch("backend.market.backtesting.catalog", return_value=[item]),
            patch("backend.market.backtesting._history", return_value=rows),
        ):
            base = run_backtest({**p, "series_id": "x"})
            scaled = run_backtest({**p, "series_id": "x", "capital": confirmed(p)})
        self.assertNotIn("capital", base["results"][0])
        self.assertEqual(base["results"][0]["net_bp"], scaled["results"][0]["net_bp"])
        self.assertEqual(
            scaled["results"][0]["capital"]["trades"][0]["invested_capital"], 200
        )

    def test_country_disambiguates_same_series_id_for_capital_scenarios(self):
        p = scenario_params()
        items = [
            dict(country=c, series_id="shared", kind="yield", unit="pct", name=c)
            for c in ("US", "UK")
        ]
        with (
            patch("backend.market.backtesting.catalog", return_value=items),
            patch(
                "backend.market.backtesting._history",
                return_value=points([4, 4.1, 4.2, 4.3, 4.4]),
            ),
        ):
            with self.assertRaises(ValueError):
                run_backtest(
                    {
                        **p,
                        "country": "all",
                        "series_id": "shared",
                        "capital": confirmed(p),
                    }
                )
            r = run_backtest(
                {
                    **p,
                    "country": "UK",
                    "series_id": "shared",
                    "capital": confirmed(p, dv01_per_million=100),
                }
            )
            self.assertEqual(r["results"][0]["instrument"]["country"], "UK")


class CapitalComparisonTests(unittest.TestCase):
    def compare(self, values, p=None, raw=None, item=None, **extra):
        p = p or scenario_params()
        item = item or dict(country="US", series_id="x", unit="index", kind="equity")
        raw = raw or confirmed(p, **extra)
        with (
            patch("backend.market.backtesting.catalog", return_value=[item]),
            patch("backend.market.backtesting._history", return_value=points(values)),
        ):
            return run_backtest({**p, "series_id": "x", "capital": raw})["results"][0][
                "capital"
            ]

    def test_winner_comparison_uses_same_principal_and_accounts_for_extra_entry_cost(
        self,
    ):
        p = scenario_params(return_cost_bp=100)
        r = self.compare([90, 95, 100, 100, 110, 120, 130], p=p)
        baseline = r["without_additions"]
        self.assertAlmostEqual(r["net_pnl"], 30 + 100 / 12 - 1)
        self.assertAlmostEqual(baseline["net_pnl"], 29.5)
        self.assertAlmostEqual(r["net_pnl"] - baseline["net_pnl"], 100 / 12 - 0.5)
        self.assertEqual(r["add_count"], 1)
        self.assertEqual(baseline["add_count"], 0)
        self.assertEqual(baseline["parameters"], {**r["parameters"], "max_multiple": 1})
        self.assertNotIn("without_additions", baseline)
        self.assertEqual(
            [x["date"] for x in r["equity"]], [x["date"] for x in baseline["equity"]]
        )
        self.assertEqual(
            [x["value"] for x in r["equity"]], [x["value"] for x in baseline["equity"]]
        )

    def test_reversal_can_make_additions_worse(self):
        r = self.compare([90, 95, 100, 100, 110, 120, 60])
        self.assertAlmostEqual(r["net_pnl"], -90)
        self.assertAlmostEqual(r["without_additions"]["net_pnl"], -40)
        self.assertAlmostEqual(r["net_pnl"] - r["without_additions"]["net_pnl"], -50)

    def test_no_additions_or_no_trades_produce_identical_pnl(self):
        for values, extra in (
            ([90, 95, 100, 100, 110, 120, 130], {"max_multiple": 1}),
            ([90, 95, 100, 100, 110, 120, 130], {"add_profit_bp": 100000}),
            ([100] * 7, {}),
        ):
            with self.subTest(extra=extra):
                r = self.compare(values, **extra)
                baseline = r["without_additions"]
                self.assertEqual(r["add_count"], 0)
                for key in (
                    "net_pnl",
                    "realized_pnl",
                    "max_drawdown",
                    "equity",
                    "trades",
                ):
                    self.assertEqual(r[key], baseline[key])

    def test_scenarios_have_independent_weighted_stops_and_reentry_paths(self):
        r = self.compare([90, 95, 100, 100, 110, 120, 95, 90, 85], stop_loss_bp=1000)
        baseline = r["without_additions"]
        self.assertEqual(r["trades"][0]["mark_date"], "2026-01-07")
        self.assertEqual(baseline["trades"][0]["mark_date"], "2026-01-08")
        self.assertEqual(len(r["trades"]), 2)
        self.assertEqual(len(baseline["trades"]), 1)

    def test_automatic_bp_thresholds_are_frozen_for_both_scenarios(self):
        p = scenario_params(end_date="2026-01-24")
        raw = confirmed(p, confirmed_on="2026-01-22", valid_until="2026-01-24")
        del raw["add_profit_bp"], raw["stop_loss_bp"]
        r = self.compare(
            [100 + i % 2 for i in range(21)] + [100, 100, 102], p=p, raw=raw
        )
        self.assertGreater(r["parameters"]["add_profit_bp"], 0)
        self.assertEqual(
            r["without_additions"]["parameters"], {**r["parameters"], "max_multiple": 1}
        )
        self.assertNotIn("add_profit_bp", raw)

    def test_missing_rate_sensitivity_does_not_fabricate_baseline(self):
        r = self.compare(
            [4, 4.1, 4.2, 4.3, 4.0],
            item=dict(country="US", series_id="x", unit="pct", kind="yield"),
        )
        self.assertEqual(r["status"], "needs_sensitivity")
        self.assertNotIn("without_additions", r)


class CapitalBpTests(unittest.TestCase):
    def scenario(self, values, direction=1, unit="pct", cost_bp=0, **extra):
        p = scenario_params(cost_bp=cost_bp, return_cost_bp=cost_bp)
        c = confirmed(
            p,
            **{
                "initial_capital": 1000000,
                "dv01_per_million": 1000,
                "add_profit_bp": 2,
                "stop_loss_bp": 2,
                **extra,
            },
        )
        return simulate_capital(
            points(values), p, {"unit": unit}, c, lambda i: (direction, 10)
        )

    def test_rate_add_waits_for_exact_two_bp_and_executes_on_next_quote(self):
        r = self.scenario([4, 4, 3.9801, 3.98, 3.98])
        t = r["trades"][0]
        self.assertEqual(
            [x["date"] for x in t["tranches"]], ["2026-01-02", "2026-01-05"]
        )
        self.assertEqual(t["tranches"][1]["signal_date"], "2026-01-04")
        self.assertAlmostEqual(t["move_bp"], 1)
        self.assertAlmostEqual(t["net_pnl"], 2000)

    def test_rate_stop_waits_for_exact_two_bp_and_includes_closing_cost(self):
        r = self.scenario([4, 4, 4.0199, 4.02], cost_bp=1)
        t = r["trades"][0]
        self.assertEqual(t["mark_date"], "2026-01-04")
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertAlmostEqual(t["move_bp"], -2)
        self.assertAlmostEqual(t["net_pnl"], -3000)
        self.assertAlmostEqual(t["stop_budget"], 2000)

    def test_stop_uses_unequal_tranche_weighted_basis_for_both_directions(self):
        for direction, values in (
            (1, [4, 4, 3.98, 3.96, 4.01]),
            (-1, [4, 4, 4.02, 4.04, 3.99]),
        ):
            with self.subTest(direction=direction):
                r = self.scenario(values, direction=direction, add_fraction=0.5)
                t = r["trades"][0]
                self.assertEqual(t["invested_capital"], 1500000)
                self.assertEqual(t["exit_reason"], "stop_loss")
                self.assertAlmostEqual(t["move_bp"], -3.5 / 1.5)
                self.assertAlmostEqual(t["net_pnl"], -3500)
                self.assertAlmostEqual(t["stop_budget"], 3000)

    def test_pending_add_cannot_dilute_an_existing_two_bp_stop(self):
        r = self.scenario([4, 4, 3.98, 4.02])
        self.assertEqual(r["add_count"], 0)
        self.assertEqual(r["trades"][0]["exit_reason"], "stop_loss")
        self.assertAlmostEqual(r["trades"][0]["move_bp"], -2)

    def test_pending_add_is_cancelled_when_execution_quote_falls_below_threshold(self):
        r = self.scenario([4, 4, 3.98, 3.99])
        self.assertEqual(r["add_count"], 0)
        self.assertAlmostEqual(r["trades"][0]["move_bp"], 1)

    def test_pending_add_is_cancelled_when_strategy_direction_changes(self):
        p = scenario_params()
        c = confirmed(p, dv01_per_million=1000, add_profit_bp=2, stop_loss_bp=2)
        r = simulate_capital(
            points([4, 4, 3.98, 3.98]),
            p,
            {"unit": "pct"},
            c,
            lambda i: (1 if i < 3 else -1, 10),
        )
        self.assertEqual(r["add_count"], 0)
        self.assertAlmostEqual(r["trades"][0]["move_bp"], 2)

    def test_costs_do_not_change_market_move_or_add_trigger(self):
        r = self.scenario([4, 4, 3.98, 3.98], cost_bp=3)
        self.assertEqual(r["add_count"], 1)
        t = r["trades"][0]
        self.assertAlmostEqual(t["move_bp"], 1)
        self.assertAlmostEqual(t["cost"], 3000)
        self.assertAlmostEqual(t["net_pnl"], -1000)

    def test_bp_quoted_spread_is_not_multiplied_by_one_hundred(self):
        r = self.scenario([100, 100, 98, 96, 101], unit="bp")
        t = r["trades"][0]
        self.assertEqual(r["add_count"], 1)
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertAlmostEqual(t["move_bp"], -3)
        self.assertAlmostEqual(t["net_pnl"], -6000)

    def test_price_returns_use_bp_and_each_tranches_own_entry_price(self):
        r = self.scenario([100, 100, 100.0199, 100.02, 100.04, 99.99], unit="index")
        t = r["trades"][0]
        expected = ((99.99 / 100 - 1) + (99.99 / 100.04 - 1)) * 10000 / 2
        self.assertEqual(t["tranches"][1]["date"], "2026-01-05")
        self.assertEqual(t["exit_reason"], "stop_loss")
        self.assertAlmostEqual(t["move_bp"], expected)
        self.assertAlmostEqual(t["net_pnl"], expected * 200)

    def test_thresholds_are_configurable_and_omitted_values_require_historical_defaults(
        self,
    ):
        p = scenario_params()
        raw = confirmed(p)
        del raw["add_profit_bp"], raw["stop_loss_bp"]
        defaults = capital_parameters(raw, p)
        self.assertIsNone(defaults["add_profit_bp"])
        self.assertIsNone(defaults["stop_loss_bp"])
        r = self.scenario([4, 4, 3.98, 3.98], add_profit_bp=3)
        self.assertEqual(r["add_count"], 0)
        r = self.scenario([4, 4, 4.02], stop_loss_bp=3)
        self.assertEqual(r["stop_count"], 0)

    def test_stale_quotes_do_not_execute_entries_or_adds(self):
        p = scenario_params()
        c = confirmed(p, dv01_per_million=1000, add_profit_bp=2, stop_loss_bp=2)
        for values, dates in (
            ([4, 4], ["2026-01-01", "2026-01-09"]),
            (
                [4, 4, 3.98, 3.98],
                ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-11"],
            ),
        ):
            rows = [
                dict(row, observation_date=day)
                for row, day in zip(points(values), dates)
            ]
            r = simulate_capital(rows, p, {"unit": "pct"}, c, lambda i: (1, 10))
            self.assertEqual(r["add_count"], 0)
            if len(values) == 2:
                self.assertEqual(r["trades"], [])


class ReasonEvidenceTests(unittest.TestCase):
    def row(self, **extra):
        quote = "US Treasury yields rose as inflation remains persistent until the Fed changes policy."
        return dict(
            report_id="r1",
            report_title="US rates",
            original_paragraph=quote,
            published_date="2026-01-05",
            source_url="https://example.org/report",
            source_name="Research",
            tags="US",
            report_created_at="2026-01-05T09:00:00Z",
            report_updated_at="2026-01-05T09:00:00Z",
            theme_created_at="2026-01-05T09:00:00Z",
            theme_updated_at="2026-01-05T09:00:00Z",
            **extra,
        )

    def match(self, rows, item=None):
        return match_reasons(
            rows,
            item or {"country": "US", "kind": "yield"},
            "2026-01-10",
            lambda row: dict(quote=row["original_paragraph"], page=2),
        )

    def test_original_context_has_source_factors_and_duration_but_no_invented_causal_verdict(
        self,
    ):
        result = self.match([self.row(), self.row()])
        self.assertEqual(result["report_count"], 1)
        self.assertEqual(len(result["evidence"]), 1)
        evidence = result["evidence"][0]
        self.assertIn("通膨／薪資", evidence["factors"])
        self.assertEqual(evidence["duration_quotes"], [evidence["quote"]])
        self.assertEqual(result["persistence"], "unresolved")

    def test_excerpt_must_exist_in_real_pdf_and_page_is_located_from_original(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        quote = self.row()["original_paragraph"]
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): writer._add_object(font)}
                )
            }
        )
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 10 Tf 10 700 Td ({quote}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "original.pdf"
            with path.open("wb") as file:
                writer.write(file)
            row = {**self.row(), "pdf_filename": path.name, "original_page": "Page 99"}
            cache = {}
            found = original_excerpt(row, directory, cache)
            self.assertEqual(found, {"quote": quote, "page": 2})
            self.assertIsNone(
                original_excerpt(
                    {
                        **row,
                        "original_paragraph": "An invented causal explanation that does not exist in this PDF.",
                    },
                    directory,
                    cache,
                )
            )
            self.assertIsNone(
                original_excerpt(
                    {**row, "pdf_filename": "../original.pdf"}, directory, cache
                )
            )

    def test_explicit_bilateral_spread_evidence_is_retained_for_both_legs(self):
        row = self.row()
        row["original_paragraph"] = (
            "US Treasury versus UK Gilt spreads reflect persistent Fed and BoE policy divergence."
        )
        item = {"country": "US", "countries": ["US", "UK"], "kind": "cross_country"}
        r = self.match([row], item)
        self.assertEqual(r["evidence"][0]["market"], "UK／US")
        row["original_paragraph"] += " Canadian policy also influences the comparison."
        self.assertEqual(self.match([row], item)["evidence"], [])

    def test_future_sources_revisions_missing_dates_and_wrong_assets_are_excluded(self):
        row = self.row()
        for key in (
            "published_date",
            "report_created_at",
            "report_updated_at",
            "theme_created_at",
            "theme_updated_at",
        ):
            for value in ("2026-01-11", ""):
                if key == "published_date" and not value:
                    continue
                with self.subTest(key=key, value=value):
                    self.assertEqual(self.match([{**row, key: value}])["evidence"], [])
        self.assertEqual(
            self.match([self.row()], {"country": "US", "kind": "equity"})["evidence"],
            [],
        )
        self.assertEqual(
            self.match([self.row()], {"country": "UK", "kind": "yield"})["evidence"], []
        )
        self.assertEqual(
            self.match([{**row, "source_url": "javascript:bad"}])["evidence"], []
        )
        self.assertEqual(
            self.match([{**row, "source_url": "https://["}])["evidence"], []
        )
        result = match_reasons(
            [row], {"country": "US", "kind": "yield"}, "2026-01-10", lambda row: None
        )
        self.assertEqual(result["evidence"], [])
