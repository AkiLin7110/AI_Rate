"""Funding snapshot normalization and reloads use synthetic data only."""

import json
import tempfile
import unittest
from pathlib import Path

from backend.market.funding_dashboard import CURRENCIES, snapshot


def fixture():
    return dict(
        updated_at="2026-12-09 10:10:27",
        currencies={
            "USD": [
                dict(
                    category="Funding rates",
                    indicator="SOFR/IORB (bps)",
                    source="Synthetic SOFR - IORB",
                    decimals=1,
                    last_date="2026-12-08",
                    today=0,
                    m1=-2,
                    m3=None,
                    y1=1,
                    pct_rank=0,
                    emp_pct=40,
                    direction="high_tight",
                    signal_type="tight",
                    signal_text="original signal",
                )
            ],
            "GBP": [
                dict(
                    category="Liquidity measures",
                    indicator="STR, GBP billions",
                    source="Synthetic STRBTAA Index",
                    decimals=1,
                    last_date="2026-12-03",
                    today=154.23,
                    m1=139.958,
                    m3=123.656,
                    y1=97.103,
                    pct_rank=1,
                    emp_pct=100,
                    direction="high_tight",
                    signal_type="tight",
                )
            ],
        },
    )


class FundingSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "funding_dashboard_data.json"

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8-sig")

    def test_missing_source_is_actionable_without_market_access(self):
        result = snapshot((self.path,))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["currencies"], {})
        self.assertIn("重新讀取", result["reason"])

    def test_normalizes_all_currencies_without_recomputing_source_signals(self):
        self.write(fixture())
        result = snapshot((self.path,))
        self.assertEqual(result["status"], "ready")
        self.assertEqual(list(result["currencies"]), list(CURRENCIES))
        row = result["currencies"]["USD"][0]
        self.assertEqual(row["today"], 0)
        self.assertEqual(row["emp_pct"], 40)
        self.assertEqual(row["pct_rank"], 0)
        self.assertEqual(row["signal_type"], "tight")
        self.assertIsNone(row["m3"])
        self.assertEqual(result["currencies"]["EUR"], [])

    def test_older_exports_do_not_invent_percentiles_or_signals(self):
        data = fixture()
        row = data["currencies"]["USD"][0]
        for key in ("emp_pct", "direction", "signal_type"):
            row.pop(key)
        self.write(data)
        row = snapshot((self.path,))["currencies"]["USD"][0]
        self.assertIsNone(row["emp_pct"])
        self.assertEqual(row["signal_type"], "unavailable")

    def test_missing_value_does_not_carry_a_tight_signal(self):
        data = fixture()
        data["currencies"]["USD"][0].update(today=None, last_date="N/A")
        self.write(data)
        row = snapshot((self.path,))["currencies"]["USD"][0]
        self.assertIsNone(row["last_date"])
        self.assertEqual(row["signal_type"], "unavailable")

    def test_rereads_updated_or_removed_file_without_cached_values(self):
        data = fixture()
        self.write(data)
        self.assertEqual(snapshot((self.path,))["currencies"]["USD"][0]["today"], 0)
        data["currencies"]["USD"][0]["today"] = 9
        self.write(data)
        self.assertEqual(snapshot((self.path,))["currencies"]["USD"][0]["today"], 9)
        self.path.unlink()
        self.assertEqual(snapshot((self.path,))["currencies"], {})

    def test_invalid_numbers_dates_shapes_and_empty_payload_are_unavailable(self):
        for field, value in (
            ("today", float("nan")),
            ("today", float("inf")),
            ("today", True),
            ("today", "3"),
            ("emp_pct", 101),
            ("pct_rank", -1),
            ("last_date", "bad-date"),
            ("last_date", None),
            ("decimals", 20),
            ("source", ""),
        ):
            with self.subTest(field=field, value=value):
                data = fixture()
                data["currencies"]["USD"][0][field] = value
                self.write(data)
                result = snapshot((self.path,))
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["currencies"], {})
        for data in (
            {},
            [],
            dict(updated_at="bad", currencies={}),
            dict(updated_at="2026-12-09", currencies={}),
            dict(updated_at="2026-12-09", currencies={"USD": {}}),
        ):
            self.write(data)
            self.assertEqual(snapshot((self.path,))["status"], "unavailable")
        self.path.write_text("{partial", encoding="utf-8")
        self.assertEqual(snapshot((self.path,))["status"], "unavailable")

    def test_explicit_portable_source_takes_precedence_over_legacy(self):
        legacy = self.path.with_name("legacy.json")
        legacy.write_text(json.dumps(fixture()))
        data = fixture()
        data["currencies"]["USD"][0]["today"] = 7
        self.write(data)
        self.assertEqual(
            snapshot((self.path, legacy))["currencies"]["USD"][0]["today"], 7
        )
        self.path.write_text("broken")
        self.assertEqual(snapshot((self.path, legacy))["status"], "unavailable")
        self.path.unlink()
        self.assertEqual(snapshot((self.path, legacy))["status"], "ready")


if __name__ == "__main__":
    unittest.main()
