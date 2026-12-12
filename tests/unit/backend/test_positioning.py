"""Validate the CFTC futures-only query and data checks offline."""

import unittest
from datetime import date
from unittest.mock import patch

from backend.market import positioning as p

TODAY = date(2026, 7, 1)


def report(code, day):
    row = {
        p.CODE: code,
        p.DATE: day + "T00:00:00.000",
        "futonly_or_combined": "FutOnly",
        "open_interest_all": "200",
        "conc_gross_le_4_tdr_long": "10.5",
        "conc_gross_le_4_tdr_short": "28",
    }
    for template in p.GROUPS.values():
        for side in ("long", "short"):
            row[template.format(side)] = "0"
    row["lev_money_positions_short"] = "100"
    row["asset_mgr_positions_long"] = "75"
    row["dealer_positions_long_all"] = "25"
    return row


class PositioningTests(unittest.TestCase):
    def setUp(self):
        limit = patch.object(p, "REPORTS", 2)
        limit.start()
        self.addCleanup(limit.stop)
        self.data = [
            report(code, day)
            for day in ("2026-06-30", "2026-06-23")
            for code in sorted(p.CONTRACTS)
        ]

    def test_query_is_bounded_to_six_treasuries_and_sorted_by_report(self):
        with patch.object(p.requests, "get") as get:
            get.return_value.json.return_value = self.data
            result = p.fetch()
            self.assertEqual(get.call_args.args, (p.URL,))
            params = get.call_args.kwargs["params"]
            self.assertEqual(params["$limit"], 12)
            self.assertEqual(params["$order"], f"{p.DATE} DESC,{p.CODE}")
            for code in p.CONTRACTS:
                self.assertIn(f"'{code}'", params["$where"])
            get.return_value.raise_for_status.assert_called_once()
        self.assertEqual(result["asOf"], "2026-06-30")
        self.assertEqual(
            [c["name"] for c in result["contracts"]],
            ["2Y", "5Y", "10Y", "Ultra 10Y", "Bond", "Ultra Bond"],
        )
        history = result["contracts"][2]["history"]
        self.assertEqual([w["date"] for w in history], ["2026-06-23", "2026-06-30"])
        self.assertEqual(history[-1]["positions"]["funds"], [0, 100])
        self.assertEqual(history[-1]["positions"]["managers"], [75, 0])
        self.assertEqual(history[-1]["long4"], 10.5)
        self.assertEqual(history[-1]["short4"], 28)

    def test_rejects_incomplete_or_divergent_report_dates(self):
        for bad in ([], self.data[:-1], self.data + [self.data[0]]):
            with self.assertRaises(ValueError):
                p._parse(bad, TODAY)
        self.data[0][p.DATE] = "2026-06-29"
        with self.assertRaises(ValueError):
            p._parse(self.data, TODAY)

    def test_futures_only_valid_contracts_and_balanced_counts(self):
        for key, value in [
            (p.CODE, "045601"),
            (p.DATE, "2026-07-07"),
            ("futonly_or_combined", "Combined"),
            ("open_interest_all", "90"),
            ("open_interest_all", "0"),
            ("asset_mgr_positions_long", "74"),
            ("lev_money_positions_short", None),
            ("nonrept_positions_long_all", False),
            ("dealer_positions_long_all", "25.5"),
            ("other_rept_positions_long", "-1"),
            ("conc_gross_le_4_tdr_short", "nan"),
            ("conc_gross_le_4_tdr_long", "101"),
        ]:
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                p._parse([{**self.data[0], key: value}, *self.data[1:]], TODAY)

    def test_missing_optional_concentration_does_not_become_zero(self):
        for row in self.data:
            del row["conc_gross_le_4_tdr_short"]
            row["conc_gross_le_4_tdr_long"] = "0"
        week = p._parse(self.data, TODAY)["contracts"][0]["history"][0]
        self.assertIsNone(week["short4"])
        self.assertEqual(week["long4"], 0)
