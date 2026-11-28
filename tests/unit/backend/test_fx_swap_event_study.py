"""Evidence checks for the new isolated FX swap research runner."""

from __future__ import annotations

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import importlib.util
import json
import math
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.market import fx_swap_event_study as study
from backend.market import fx_swap_research_data as data

SCIENTIFIC = all(importlib.util.find_spec(x) for x in ("numpy", "scipy", "QuantLib"))


class PricingTests(unittest.TestCase):
    def test_cip_restores_local_rate_for_all_pairs_and_different_day_counts(self):
        for pair, (_, _, dc, front) in study.PAIRS.items():
            spot, usd, local, days = 1.1, 4.0, 2.0, 94
            factor = (1 + usd / 100 * days / 360) / (1 + local / 100 * days / dc)
            forward = spot * (factor if front else 1 / factor)
            basis = study.local_basis_bp(
                pair,
                spot,
                (forward - spot) * 10000,
                usd,
                local,
                "2026-01-02",
                "2026-04-06",
            )
            self.assertAlmostEqual(basis, 0, places=9)

    def test_quote_direction_and_askb_sign_error(self):
        eur = study.local_basis_bp(
            "EUR/USD", 1.0941, 43.44, 4.22, 2.639, "2026-01-02", "2026-04-02"
        )
        self.assertAlmostEqual(eur, -1.7562767, places=6)
        self.assertGreater(
            study.local_basis_bp("USD/SGD", 1.3, 1, 4, 4, "2026-01-02", "2026-04-02"),
            study.local_basis_bp("USD/SGD", 1.3, 0, 4, 4, "2026-01-02", "2026-04-02"),
        )
        self.assertLess(
            study.local_basis_bp("AUD/USD", 0.65, 1, 4, 4, "2026-01-02", "2026-04-02"),
            study.local_basis_bp("AUD/USD", 0.65, 0, 4, 4, "2026-01-02", "2026-04-02"),
        )

    def test_invalid_quote_dates_are_rejected(self):
        with self.assertRaises(ValueError):
            study.local_basis_bp("EUR/USD", 1, -20000, 4, 2, "2026-01-02", "2026-04-02")
        with self.assertRaises(ValueError):
            study.local_basis_bp("EUR/USD", 1, 0, 4, 2, "2026-04-02", "2026-01-02")

    def test_fixed_maturity_cashflow_pv_includes_financed_near_accounts(self):
        # At maturity a fully covered CIP package returns base deposit 102
        # against forward delivery 102, receives quote 104, repays loan104.
        # Just before maturity, combine the financed accounts and far flows.
        flows = [dict(date="2026-04-02", base=-102, quote=104)]
        pv = study.contract_pv_quote(
            flows,
            "2026-04-01",
            1,
            lambda _: 1,
            lambda _: 1,
            base_cash=102,
            quote_cash=-104,
            costs_quote=0,
        )
        self.assertAlmostEqual(pv, 0)
        costly = study.contract_pv_quote(
            flows,
            "2026-04-01",
            1,
            lambda _: 1,
            lambda _: 1,
            base_cash=102,
            quote_cash=-104,
            costs_quote=2,
        )
        self.assertEqual(costly, -2)

    def test_residual_maturity_discount_changes_pv_and_settled_flows_rejected(self):
        flows = [dict(date="2026-04-02", base=100, quote=-102)]
        one = study.contract_pv_quote(
            flows,
            "2026-01-02",
            1.1,
            lambda _: 0.98,
            lambda _: 0.99,
            base_cash=0,
            quote_cash=0,
            costs_quote=0,
        )
        two = study.contract_pv_quote(
            flows,
            "2026-03-02",
            1.1,
            lambda _: 0.995,
            lambda _: 0.998,
            base_cash=0,
            quote_cash=0,
            costs_quote=0,
        )
        self.assertNotEqual(one, two)
        with self.assertRaises(ValueError):
            study.contract_pv_quote(
                flows,
                "2026-04-02",
                1,
                lambda _: 1,
                lambda _: 1,
                base_cash=0,
                quote_cash=0,
                costs_quote=0,
            )


@unittest.skipUnless(SCIENTIFIC, "Optional requirements-research.txt is not installed")
class StatisticalTests(unittest.TestCase):
    def test_full_event_pipeline_recovers_known_cross_currency_effect(self):
        import numpy as np

        rng = np.random.default_rng(7110)
        panel = []
        for pair, effect in [("EUR/USD", 4.0), ("AUD/USD", 1.0)]:
            cal = study.joint_calendar(pair)
            days = [
                (date(2022, 1, 1) + timedelta(days=i)).isoformat()
                for i in range(900)
                if cal.isBusinessDay(
                    study._ql_date((date(2022, 1, 1) + timedelta(days=i)).isoformat())
                )
            ]
            basis = 0.0
            for i, day in enumerate(days):
                event = int(i % 9 == 0)
                panel.append(
                    dict(
                        pair=pair,
                        tenor="1W",
                        day=day,
                        basis=basis,
                        test_event=event,
                        dollar_return=float(rng.normal()),
                        vix=20 + float(rng.normal()),
                        usd_cash_spread=float(rng.normal()),
                        d_local_ois=float(rng.normal()),
                        d_usd_ois=float(rng.normal()),
                        month_turn=0,
                        quarter_turn=0,
                        year_turn=0,
                    )
                )
                basis += effect * event + float(rng.normal(scale=0.2))
        with (
            patch.object(study, "EVENTS", ("test_event",)),
            patch.object(study, "HORIZONS", (1,)),
        ):
            result = study.event_study(panel, repetitions=99)
        contrast = next(r for r in result["currency_contrasts"] if r["split"] == "all")
        self.assertAlmostEqual(contrast["effect_bp"], 3.0, delta=0.1)
        self.assertLess(contrast["ci95"][0], 3.0)
        self.assertGreater(contrast["ci95"][1], 3.0)
        self.assertLess(contrast["fdr_q"], 0.01)
        self.assertTrue(contrast["sufficient_episodes"])

    def test_report_preserves_missing_pnl_and_hashes_event_and_date_inputs(self):
        from scripts.research.run_fx_swap_study import run_report

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "research.sqlite3"
            first = run_report(
                database, root / "output", "2022-01-01", "2024-12-31", 99
            )
            self.assertEqual(first["status"], "blocked_no_complete_panel")
            self.assertTrue(all(v is None for v in first["performance"].values()))
            self.assertEqual(first["net_pnl_status"], "blocked_missing_inputs")
            with closing(data.connect(database)) as conn, conn:
                conn.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                    (
                        "fixture",
                        "cash",
                        "AUD/USD",
                        "2023-01-02",
                        "2023-01-03",
                        -10,
                        "https://example.invalid/fixture",
                    ),
                )
            second = run_report(
                database, root / "output", "2022-01-01", "2024-12-31", 99
            )
            self.assertNotEqual(first["input_sha256"], second["input_sha256"])
            with closing(data.connect(database)) as conn, conn:
                conn.execute(
                    "INSERT INTO value_dates VALUES(?,?,?,?,?,?)",
                    (
                        "AUD/USD",
                        "2023-01-03",
                        "1M",
                        "2023-01-05",
                        "2023-02-06",
                        "https://example.invalid/fixture",
                    ),
                )
            third = run_report(
                database, root / "output", "2022-01-01", "2024-12-31", 99
            )
            self.assertNotEqual(second["input_sha256"], third["input_sha256"])
            saved = json.loads((root / "output/report.json").read_text())
            self.assertEqual(saved["input_sha256"], third["input_sha256"])
            self.assertTrue((root / "output/report.html").is_file())

    def test_joint_holidays_and_month_roll_are_not_fixed_thirty_days(self):
        self.assertEqual(
            study.model_value_dates("EUR/USD", "2026-11-27", "1M"),
            ("2026-12-01", "2027-01-04"),
        )
        self.assertEqual(
            study.model_value_dates("NZD/USD", "2026-11-27", "1M"),
            ("2026-12-01", "2027-01-05"),
        )

    def test_hac_aggregates_shared_date_scores_and_rejects_singular_design(self):
        import numpy as np

        rng = np.random.default_rng(42)
        dates = [(date(2020, 1, 1) + timedelta(days=i)).isoformat() for i in range(300)]
        x = np.column_stack((np.ones(300), rng.normal(size=300)))
        y = x @ np.array([1.0, 2.0]) + rng.normal(size=300)
        a = study.date_hac_fit(x, y, dates, 10)
        b = study.date_hac_fit(
            np.repeat(x, 2, axis=0),
            np.repeat(y, 2),
            [d for d in dates for _ in range(2)],
            10,
        )
        self.assertTrue(np.allclose(a["beta"], b["beta"]))
        # Duplicating perfectly dependent currencies cannot halve uncertainty.
        self.assertAlmostEqual(
            a["covariance"][1, 1],
            b["covariance"][1, 1],
            delta=0.02 * a["covariance"][1, 1],
        )
        with self.assertRaises(ValueError):
            study.date_hac_fit(np.column_stack((x, x[:, 1])), y, dates, 10)

    def test_direct_currency_contrast_is_the_difference_not_separate_significance(self):
        import numpy as np

        fit = dict(beta=np.array([1.0, 3.0]), covariance=np.eye(2), df=100)
        contrast = study.estimate_contrast(fit, [1, -1])
        self.assertEqual(contrast["effect_bp"], -2)
        self.assertAlmostEqual(contrast["se_bp"], math.sqrt(2))

    def test_fdr_is_monotone_and_preserves_unestimable_results(self):
        self.assertEqual(
            study.bh_adjust([0.01, 0.04, 0.03, None]), [0.03, 0.04, 0.04, None]
        )

    def test_paired_block_bootstrap_keeps_perfect_cross_currency_relationship(self):
        rows = []
        for i in range(90):
            d = (date(2020, 1, 1) + timedelta(days=i)).isoformat()
            rows.extend(
                [
                    dict(day=d, pair="EUR/USD", event=1, outcome=float(i)),
                    dict(day=d, pair="AUD/USD", event=1, outcome=float(i) * 2),
                ]
            )
        ci = study.block_bootstrap_means(rows, 20, 99)
        self.assertAlmostEqual(ci["AUD/USD"][0], 2 * ci["EUR/USD"][0])
        self.assertAlmostEqual(ci["AUD/USD"][1], 2 * ci["EUR/USD"][1])

    def test_unreleased_cash_fixing_and_future_prices_do_not_change_earlier_controls(
        self,
    ):
        quotes = {}
        days = ["2026-01-05", "2026-01-06", "2026-01-07"]
        for ticker, value in [
            ("EUR Curncy", 1.1),
            ("EUR1M Curncy", 17),
            ("USOSFRA Curncy", 4),
            ("EESWEA Curncy", 2),
        ]:
            quotes[ticker.upper(), "PX_LAST"] = dict.fromkeys(days, value)
        quotes["SOFRRATE INDEX", "PX_LAST"] = dict(zip(days, [4.0, 9.0, 99.0]))
        quotes["FEDL01 INDEX", "PX_LAST"] = dict.fromkeys(days, 3.0)
        before, _ = study.build_panel(quotes)
        quotes["SOFRRATE INDEX", "PX_LAST"]["2026-01-07"] = 999
        quotes["EUR1M CURNCY", "PX_LAST"]["2026-01-07"] = 999
        after, _ = study.build_panel(quotes)
        a = next(r for r in before if r["day"] == "2026-01-06")
        b = next(r for r in after if r["day"] == "2026-01-06")
        self.assertEqual(a, b)
        self.assertEqual(a["usd_cash_spread"], 100.0)
        self.assertIsNone(a["usd_up"])

    def test_imported_events_wait_for_effective_and_available_dates_and_keep_sign(self):
        quotes = {}
        days = ["2026-06-01", "2026-06-02", "2026-06-30", "2026-07-01"]
        for ticker, value in [
            ("AUD Curncy", 0.65),
            ("AUD1M Curncy", -7),
            ("USOSFRA Curncy", 4),
            ("ADSOA Curncy", 4.5),
        ]:
            quotes[ticker.upper(), "PX_LAST"] = dict.fromkeys(days, value)
        event = dict(
            pair="AUD/USD",
            event_type="cash",
            event_date="2026-06-30",
            available_date="2026-06-01",
            value=-10,
        )
        panel, _ = study.build_panel(quotes, events=[event])
        name = "external:AUD/USD:cash"
        self.assertEqual(
            [(r["day"], r[name]) for r in panel if r[name]], [("2026-07-01", -10)]
        )


class CaptureTests(unittest.TestCase):
    def test_capture_no_fill_resume_and_does_not_shift_failed_dates(self):
        calls = []

        def fetch(tickers, field, start, end, **kwargs):
            calls.append((tickers, field, start, end, kwargs))
            return [dict(ticker=t, date=start, value=1.0) for t in tickers]

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(
                data, "quote_groups", return_value=[(["EUR Curncy"], "PX_LAST")]
            ),
        ):
            p = Path(folder) / "research.sqlite3"
            first = data.capture(p, "2026-01-01", "2026-01-03", fetch=fetch)
            second = data.capture(p, "2026-01-01", "2026-01-03", fetch=fetch)
            self.assertEqual(first["ok"], 1)
            self.assertEqual(second["cached"], 1)
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0][-1]["trading_days_only"])
            audit = data.audit(p)
            self.assertEqual(audit["provenance"], [dict(fill_policy="none", rows=1)])

    def test_bad_batch_is_atomic_and_split_security_keeps_date_range(self):
        calls = []

        def fetch(tickers, field, start, end, **kwargs):
            calls.append((tickers, start, end))
            if len(tickers) > 1:
                return [dict(ticker=tickers[0], date=start, value=1.0)]
            return [dict(ticker=tickers[0], date=start, value=2.0)]

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(
                data,
                "quote_groups",
                return_value=[(["EUR Curncy", "AUD Curncy"], "PX_LAST")],
            ),
        ):
            p = Path(folder) / "research.sqlite3"
            data.capture(p, "2026-01-01", "2026-01-03", fetch=fetch)
            self.assertTrue(
                all(a == "2026-01-01" and b == "2026-01-03" for _, a, b in calls)
            )
            self.assertEqual(
                {v["2026-01-01"] for v in data.load_quotes(p).values()}, {2.0}
            )

    def test_actual_dates_import_requires_provenance_and_valid_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            csv = root / "dates.csv"
            csv.write_text(
                "pair,day,tenor,near_date,far_date,source_url\nEUR/USD,2026-01-01,1M,2026-01-05,2026-02-05,bloomberg://verified\n"
            )
            self.assertEqual(data.import_csv(root / "r.sqlite3", csv, "dates"), 1)
            csv.write_text(
                "pair,day,tenor,near_date,far_date,source_url\nEUR/USD,2026-01-01,1M,2026-02-05,2026-01-05,\n"
            )
            with self.assertRaises(ValueError):
                data.import_csv(root / "r.sqlite3", csv, "dates")


if __name__ == "__main__":
    unittest.main()
