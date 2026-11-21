"""Repeated heatmap classification stays fast without retaining stale edits."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from unittest.mock import patch

from backend.api import http_server as app


class ReportClassificationTests(unittest.TestCase):
    def test_classification_preserves_rates_macro_noise_and_prefix_boundaries(self):
        cases = [
            (dict(title="Rates Strategy: Treasury curve"), 160, 3, True),
            (dict(title="Inflation outlook"), 40, 1, False),
            (
                dict(title="Company earnings stock rating", body="price target"),
                -75,
                -1,
                False,
            ),
            (dict(title="General report", body="\nUS rates strategy\n"), 10, 3, True),
            (dict(title="General report", tags="rates strategy"), 0, 3, True),
            (dict(title="Plain", report_tier="FLAGSHIP"), 0, 3, True),
            (dict(title="Plain", report_type="Rates Strategy"), 0, 3, True),
            (dict(title="Plain", body="x" * 1400 + "inflation"), 5, 1, False),
            (dict(title="Plain", body="x" * 1500 + "inflation"), 0, 0, False),
        ]
        for report, score, tier, flagship in cases:
            with self.subTest(report=report):
                self.assertEqual(app.score_report_for_rates(report), score)
                self.assertEqual(app.rates_tier(report), tier)
                self.assertEqual(app.is_rates_strategy_flagship(report), flagship)

    def test_repeated_identical_content_does_not_repeat_regex_work(self):
        report = dict(
            title="Synthetic performance regression publication",
            body="\nRates Strategy\n",
        )
        with patch.object(app.re, "search", wraps=app.re.search) as search:
            for _ in range(200):
                self.assertEqual(app.rates_tier(dict(report)), 3)
            self.assertLessEqual(search.call_count, 2)

    def test_edits_to_every_classification_input_are_visible_immediately(self):
        report = dict(
            title="Synthetic editable publication",
            body="",
            tags="",
            report_type="",
            report_tier="",
        )
        self.assertEqual(app.rates_tier(report), 0)
        for key, value in [
            ("title", "Rates Strategy"),
            ("body", "Rates Strategy"),
            ("tags", "Rates Strategy"),
            ("report_type", "Rates Strategy"),
            ("report_tier", "flagship"),
        ]:
            changed = dict(report)
            changed[key] = value
            with self.subTest(field=key):
                self.assertEqual(app.rates_tier(changed), 3)
                self.assertEqual(app.rates_tier(report), 0)
        report["body"] = "inflation"
        self.assertEqual(app.score_report_for_rates(report), 5)
        report["body"] = "stock rating"
        self.assertEqual(app.score_report_for_rates(report), -15)
