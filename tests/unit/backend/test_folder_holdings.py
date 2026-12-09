"""Identify explicit report exposure without inventing positions from historical P&L."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend.workspace import folder_pnl
from backend.workspace.folder_holdings import bond_holdings, murex_holdings
from tests.unit.backend.test_folder_pnl import write_report


class FolderHoldingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / folder_pnl.FOLDER_NAME
        self.path = write_report(self.folder, "2026-12-08", include_holdings=True)
        self.sheets = folder_pnl.worksheets(self.path)

    def test_live_with_zero_pnl_is_held_but_dead_expired_and_unknown_are_not(self):
        data = murex_holdings(self.sheets, "2026-12-08")
        self.assertEqual(data["held_count"], 15)
        self.assertEqual(data["review_count"], 2)
        self.assertEqual(data["dead_count"], 1)
        held = [r for r in data["items"] if r["state"] == "held"]
        self.assertEqual(held[0]["daily_pnl_twd"], 0)
        self.assertEqual(held[0]["trade_number"], "10000")
        self.assertEqual(held[0]["book"], "BOOK")
        self.assertNotIn("direction", held[0])
        self.assertNotIn("notional", held[0])
        self.assertNotIn("10016", [r["trade_number"] for r in data["items"]])
        self.assertEqual(data["products"], [dict(label="Bond Future", count=15)])

    def test_duplicate_live_trade_is_one_review_record_and_subtotals_are_excluded(self):
        rows = self.sheets["Murex"]
        rows[30] = {**rows[5], "I": rows[5]["I"] + 1}
        rows[31] = {**rows[6], "J": "Total trade"}
        result = murex_holdings(self.sheets, "2026-12-08")
        self.assertEqual(result["held_count"], 14)
        self.assertEqual(result["review_count"], 3)
        duplicate = next(r for r in result["items"] if r["trade_number"] == "10000")
        self.assertIn("多筆 LIVE", duplicate["reason"])
        self.assertIsNone(duplicate["maturity"])
        self.assertIsNone(duplicate["daily_pnl_twd"])

    def test_maturity_on_report_day_is_visible_and_missing_columns_are_explicit(self):
        self.sheets["Murex"][5]["I"] = (date(2026, 12, 8) - date(1899, 12, 30)).days
        result = murex_holdings(self.sheets, "2026-12-08")
        item = next(r for r in result["items"] if r["trade_number"] == "10000")
        self.assertEqual(item["state"], "held")
        self.assertIn("到期當日", item["reason"])
        del self.sheets["Murex"][1]["J"]
        self.assertFalse(murex_holdings(self.sheets, "2026-12-08")["available"])

    def test_conflicting_statuses_for_one_trade_are_reviewed_once(self):
        self.sheets["Murex"][30] = {**self.sheets["Murex"][5], "J": "MKT_OP"}
        data = murex_holdings(self.sheets, "2026-12-08")
        self.assertEqual(data["held_count"], 14)
        self.assertEqual(data["review_count"], 3)
        self.assertEqual(data["unknown_count"], 0)
        matches = [r for r in data["items"] if r["trade_number"] == "10000"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["state"], "review")
        self.assertIn("多筆狀態", matches[0]["reason"])

    def test_bonds_use_size_and_bpv_instead_of_historical_pnl(self):
        rows = folder_pnl.bond_rows(self.sheets, "2026-12-08")
        rows[1]["year"] = 9999
        result = bond_holdings(rows)
        self.assertEqual(result["held_count"], 1)
        self.assertEqual(result["flat_count"], 1)
        self.assertEqual(result["items"][0]["bpv_usd"], -5)
        self.assertIsNone(result["items"][0]["size_label"])
        self.assertEqual(result["items"][1]["size_label"], "USD 面額")
        rows[0]["holding"]["size"] = None
        rows[0]["holding"]["bpv_usd"] = None
        self.assertEqual(bond_holdings(rows)["unknown_count"], 1)
        rows[0]["holding"]["bpv_usd"] = -1
        self.assertEqual(bond_holdings(rows)["held_count"], 1)

    def test_unknown_status_is_visible_for_review_without_inventing_live(self):
        self.sheets["Murex"][5]["J"] = "MKT_OP"
        data = murex_holdings(self.sheets, "2026-12-08")
        self.assertEqual(data["held_count"], 14)
        self.assertEqual(data["unknown_count"], 1)
        row = next(r for r in data["items"] if r["trade_number"] == "10000")
        self.assertEqual(row["state"], "unclassified")
        self.assertIn("MKT_OP", row["reason"])

    def test_summary_uses_only_latest_snapshot_and_excludes_stale_bonds(self):
        with patch.object(folder_pnl, "SOURCE_ROOT", self.root):
            result = folder_pnl.summary("2026-12-09")["holdings"]
            self.assertEqual(result["report_date"], "2026-12-08")
            self.assertEqual(result["murex"]["held_count"], 15)
            self.assertTrue(result["bonds"]["available"])
            write_report(self.folder, "2026-12-09")
            result = folder_pnl.summary("2026-12-09")["holdings"]
            self.assertFalse(result["murex"]["available"])
            self.path.rename(self.folder / "20261209_mpl.xlsx")
            result = folder_pnl.summary("2026-12-09")["holdings"]
            self.assertFalse(result["bonds"]["available"])


if __name__ == "__main__":
    unittest.main()
