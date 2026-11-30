"""Calendar identification and no-lookahead event timing in new diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.research import analyze_fx_swap_triggers as trigger


class TriggerDiagnosticsTests(unittest.TestCase):
    def test_exclusive_buckets_do_not_double_count_year_or_quarter(self):
        flags = [
            dict(month_turn=1, quarter_turn=q, year_turn=y)
            for q, y in ((0, 0), (1, 0), (1, 1))
        ]
        self.assertEqual([trigger.bucket(r) for r in flags], list(trigger.BUCKETS))
        self.assertEqual(
            trigger.bucket(dict(month_turn=0, quarter_turn=0, year_turn=0)), "none"
        )

    def test_missing_target_is_dropped_not_replaced_with_next_quote(self):
        rows = [
            dict(
                pair="EUR/USD",
                tenor="1W",
                day=day,
                basis=value,
                **{k: 0 for k in trigger.CONTROLS},
            )
            for day, value in (("2024-01-02", 1), ("2024-01-04", 3), ("2024-01-05", 4))
        ]
        actual = trigger.responses(rows, 1)
        self.assertEqual([r["day"] for r in actual], ["2024-01-04"])
        self.assertEqual(actual[0]["outcome"], 1)

    def test_event_mapping_is_fixed_before_response_availability(self):
        dates = [dict(day=d) for d in ("2024-01-02", "2024-01-03", "2024-01-04")]
        pulse, _ = trigger.mapped_pulses(
            dates, [dict(day="2024-01-02", value=1)], "day", "value"
        )
        self.assertEqual(pulse, {"2024-01-03": 1})
        self.assertNotIn("2024-01-04", pulse)
        # A response gap on the original target does not change this mapping.
        response_days = {"2024-01-02", "2024-01-04"}
        self.assertEqual(set(pulse) & response_days, set())

    def test_pre_sample_events_do_not_migrate_and_signed_cash_nets(self):
        dates = [dict(day=d) for d in ("2024-01-02", "2024-01-03")]
        values = [
            dict(day=d, value=v)
            for d, v in (("2023-12-01", 5), ("2024-01-02", -2), ("2024-01-02", 1))
        ]
        pulse, _ = trigger.mapped_pulses(
            dates, values, "day", "value", publication=True
        )
        self.assertEqual(pulse, {"2024-01-02": -1})

    def test_srf_announcement_does_not_cancel_different_cash_dates(self):
        events = [
            dict(
                cash_date=d,
                conservative_available_at="2024-01-03T00:00:00+13:00",
                value=v,
            )
            for d, v in (("2024-01-02", -10), ("2024-01-05", 10))
        ]
        known = trigger.known_srf_cash_events(events)
        self.assertEqual(
            [r["effective_known_cash_day"] for r in known], ["2024-01-03", "2024-01-05"]
        )

    def test_unknown_allocation_after_holiday_masks_entire_target_day(self):
        dates = [dict(day=d) for d in ("2024-01-12", "2024-01-16", "2024-01-17")]
        allowed = trigger.covered_event_days(
            dates, ["2024-01-16", "2024-01-17"], ["2024-01-15"]
        )
        self.assertEqual(allowed, {"2024-01-17"})

    def test_mcb_anchor_weekday_and_holiday_features(self):
        a = trigger.sgd_calendar_features(
            dict(day="2008-09-09", near="2024-12-24", far="2025-01-02")
        )
        self.assertEqual(a["mcb_last2"], 1)
        self.assertEqual(a["mcb_shift7_placebo"], 0)
        self.assertEqual(a["weekday_1"], 1)
        self.assertEqual(a["contract_calendar_days"], 9)
        self.assertGreaterEqual(a["sg_holiday_weekdays"], 2)
        self.assertGreaterEqual(a["us_holiday_weekdays"], 2)

    def test_sonia_public_data_not_used_on_effective_date(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sonia.json"
            path.write_text(
                json.dumps(
                    dict(IUDSOIA=[["2024-01-02", 5.2]], IUDBEDR=[["2024-01-02", 5.25]])
                )
            )
            rows = [
                dict(day=d)
                for d in ("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05")
            ]
            trigger.sonia_controls(rows, path)
            self.assertTrue(
                all(r["known_sonia_minus_bankrate_bp"] is None for r in rows[:3])
            )
            self.assertAlmostEqual(rows[-1]["known_sonia_minus_bankrate_bp"], -5)

    def test_episode_support_is_ordinary_months_for_nested_gbp_model(self):
        rows = [
            dict(pair="GBP/USD", day=f"2024-01-{d:02d}", month_turn=v, bucket=b)
            for d, v, b in (
                (1, 0, "none"),
                (2, 1, "ordinary"),
                (3, 1, "ordinary"),
                (4, 0, "none"),
                (5, 1, "quarter_ex_year"),
            )
        ]
        self.assertEqual(trigger.episodes(rows, "month_turn"), 1)

    def test_nonfinite_and_nonidentifiable_designs_do_not_show_estimates(self):
        with self.assertRaises(ValueError):
            trigger.number("nan")
        rows = [
            dict(
                pair="EUR/USD",
                day="2024-01-02",
                end_day="2024-01-03",
                outcome=0,
                event=1,
            )
        ] * 20
        result = trigger.regression(rows, ["event"], "constant", controls=())
        self.assertEqual(result[0]["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
