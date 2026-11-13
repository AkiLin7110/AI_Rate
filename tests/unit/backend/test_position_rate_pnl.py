"""Closed yield trades use explicit rates and position-sized DV01, never notional."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest

from backend.api.http_server import validate_position
from backend.workspace.position_rate_pnl import estimate
from backend.workspace.workspace_projection import manual_record


class ClosedRatePnlTests(unittest.TestCase):
    def position(self, **changes):
        return (
            dict(
                status="closed",
                direction=1,
                currency="USD",
                entry_price=4.1,
                quantity=0,
                notional=0,
                dv01=99999,
                details={
                    "exit_rate": 4.2,
                    "bbg_valuation": {"model": "yield_dv01", "dv01": 1000},
                },
            )
            | changes
        )

    def test_long_receive_and_short_pay_use_explicit_whole_position_dv01(self):
        row = self.position()
        self.assertEqual(
            estimate(row), dict(move_bp=10, dv01=1000, gross_pnl=-10000, currency="USD")
        )
        self.assertEqual(estimate(self.position(direction=-1))["gross_pnl"], 10000)
        self.assertEqual(estimate(self.position(entry_price=4.3))["gross_pnl"], 10000)
        result = manual_record("positions", row)
        self.assertEqual(result["exit_rate"], 4.2)
        self.assertEqual(result["rate_pnl_estimate"]["gross_pnl"], -10000)
        self.assertFalse(result["valuation_available"])
        self.assertNotIn("realized_pnl", result)

    def test_zero_negative_and_missing_rates_are_distinct(self):
        row = self.position(entry_price=-0.1)
        row["details"]["exit_rate"] = 0
        self.assertEqual(estimate(row)["gross_pnl"], -10000)
        row["entry_price"] = 0
        self.assertEqual(estimate(row)["gross_pnl"], 0)
        for missing in (None, "", "nan", "inf"):
            row["details"]["exit_rate"] = missing
            self.assertIsNone(estimate(row))
        self.assertIsNone(estimate(self.position(status="active")))
        for key, value in (
            ("entry_price", None),
            ("direction", 0),
            ("direction", "nan"),
        ):
            self.assertIsNone(estimate(self.position(**{key: value})))
        for invalid in (0, -1, "nan", "invalid"):
            row = self.position()
            row["details"]["bbg_valuation"]["dv01"] = invalid
            self.assertIsNone(estimate(row))

    def test_blank_inputs_do_not_become_zero_but_explicit_zero_is_preserved(self):
        payload = dict(book="test", entry_price="", quantity=None, notional="")
        self.assertEqual(validate_position(payload), [])
        self.assertNotIn("entry_price", payload)
        payload = dict(book="test", entry_price=0)
        self.assertEqual(validate_position(payload), [])
        self.assertEqual(payload["entry_price"], 0)

    def test_exit_validation_persists_zero_and_rejects_nonfinite_or_wrong_model(self):
        for rate in (0, -0.2, "4.2", ""):
            payload = self.position(book="test", exit_rate=rate)
            self.assertEqual(validate_position(payload), [])
            self.assertEqual(
                payload["details"]["exit_rate"], None if rate == "" else float(rate)
            )
        for rate in ("oops", "nan", "inf"):
            self.assertTrue(
                validate_position(self.position(book="test", exit_rate=rate))
            )
        self.assertTrue(validate_position(dict(book="test", exit_rate=4.2)))
