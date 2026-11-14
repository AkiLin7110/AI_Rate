"""Cumulative history must preserve real zero, missing marks and date bounds."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from unittest.mock import patch

from backend.workspace.position_performance import cumulative_points


class PerformanceTests(unittest.TestCase):
    def test_observed_dates_accumulate_once_without_zero_fill_or_future_rows(self):
        rows = [
            dict(position_id=p, pnl_date=d, price_pnl=v)
            for p, d, v in [
                ("a", "2025-12-31", 9999),
                ("a", "2026-01-02", 0),
                ("a", "2026-01-05", 10),
                ("b", "2026-01-05", -3),
                ("a", "2026-01-06", 9999),
            ]
        ]
        points = cumulative_points(rows, "2026-01-01", "2026-01-05", 3)
        self.assertEqual([p["date"] for p in points], ["2026-01-02", "2026-01-05"])
        self.assertEqual([p["value"] for p in points], [0, 7])
        self.assertEqual(points[-1]["available"], 2)
        self.assertEqual(points[-1]["total"], 3)
        self.assertEqual(points[0]["daily_pnl"], 0)
        self.assertEqual(cumulative_points([], "2026-01-01", "2026-01-05", 3), [])

    def test_ledger_uses_period_boundaries_and_does_not_carry_an_unknown_endpoint(self):
        ledger = dict(
            position_id="ledger",
            executions=[],
            quotes=[dict(date=d) for d in ["2026-01-02", "2026-01-03", "2026-01-10"]],
        )
        values = {"2026-01-02": 5, "2026-01-03": 10, "2026-01-10": None}

        def period(items, quotes, start, end):
            value = values[end]
            return dict(price_pnl=value) if value is not None else None

        with patch(
            "backend.workspace.position_executions.period_flow", side_effect=period
        ):
            points = cumulative_points(
                [dict(position_id="ledger", pnl_date="2026-01-02", price_pnl=50)],
                "2026-01-01",
                "2026-01-10",
                1,
                [ledger],
            )
        self.assertEqual([p["value"] for p in points], [5, 10, None])
        self.assertEqual(points[-1]["available"], 0)
