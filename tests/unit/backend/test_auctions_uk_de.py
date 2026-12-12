"""Published DMO and Finanzagentur rows, with no network calls."""

import unittest
from datetime import date
from unittest.mock import patch

from backend.market import auctions_de as de
from backend.market import auctions_uk as uk


class DmoTests(unittest.TestCase):
    latest = (
        "10-Dec-2026 4 5/8% Treasury Gilt 2030 4,750.00 1,187.50 "
        "5,937.50 5,895.08 3.24 99.286 4.852 0.3"
    )
    today = date(2026, 12, 13)

    def test_post_auction_option_excluded_and_bids_unknown(self):
        data = uk._parse(self.latest + "\n" + self.latest, self.today)
        (row,) = data["rows"]
        self.assertEqual(data["asOf"], "2026-12-10")
        self.assertEqual((row["tenor"], row["instrument"]), ("4Y", "Treasury Gilt"))
        self.assertEqual(
            (row["awarded"], row["cover"], row["rate"]), (4.75, 3.24, 4.852)
        )
        self.assertIsNone(row["bids"])
        self.assertIsNone(row["maturity"])

    def test_index_linked_without_option_and_future_cutoff(self):
        line = (
            "06-Oct-2026  1 1/8% Index-linked Treasury Gilt 2035   "
            "1,250.00   1,250.00 1,260.74 3.62 93.960 1.860 N/A"
        )
        data = uk._parse(self.latest + "\n" + line, date(2026, 10, 6))
        (row,) = data["rows"]
        self.assertEqual(row["instrument"], "Index-linked Treasury Gilt")
        self.assertEqual(
            (row["awarded"], row["cover"], row["rate"]), (1.25, 3.62, 1.86)
        )

    def test_inconsistent_amount_or_challenge_is_not_a_valid_update(self):
        with self.assertRaises(ValueError):
            uk._parse(self.latest.replace("5,937.50", "4,750.00"), self.today)
        with patch.object(uk.requests, "get") as get:
            get.return_value.content = b"<html>Check</html>"
            with self.assertRaisesRegex(ValueError, "D2.1A"):
                uk.fetch()
            get.side_effect = uk.requests.Timeout()
            with self.assertRaisesRegex(ValueError, "D2.1A"):
                uk.fetch()


class FinanzagenturTests(unittest.TestCase):
    today = date(2026, 12, 13)
    header = {9: {"K": "Bids", "N": "Volumes"}, 10: {"Q": "Yield (%)4"}}
    schatz = {
        "B": "46364",
        "C": "DE000BU22155",
        "D": "Schatz",
        "F": "47100",
        "G": "2 Y",
        "H": "4000",
        "J": "Auc",
        "K": "6220",
        "N": "3049.39",
        "Q": "3.03",
        "R": "950.61",
        "S": "2",
    }
    bill = {
        "B": "46027",
        "C": "DE000BU0E287",
        "D": "Bubill",
        "F": "46127",
        "G": "12 M",
        "H": "2000",
        "J": "M-A",
        "K": "3590",
        "N": "1400",
        "Q": "1.988",
        "R": "600",
        "S": "2.6",
    }

    def test_retention_is_not_awarded_and_syndicates_are_not_auctions(self):
        data = de._history(
            {
                **self.header,
                12: self.bill,
                13: self.schatz,
                14: {"J": "Syn"},
                15: {"J": "OH"},
            },
            self.today,
        )
        self.assertEqual(len(data), 2)
        bill, schatz = data.values()
        self.assertEqual((bill["tenor"], bill["cover"]), ("12M", 2.6))
        self.assertEqual((schatz["auction"], schatz["tenor"]), ("2026-12-08", "2Y"))
        self.assertEqual(
            (schatz["bids"], schatz["awarded"], schatz["offer"]), (6.22, 3.04939, 4)
        )
        self.assertEqual((schatz["cover"], schatz["rate"]), (2.0, 3.03))
        for changes in ({"R": "0"}, {"S": "1.6"}, {"K": "nan"}):
            with self.assertRaises(ValueError):
                de._history({**self.header, 12: {**self.schatz, **changes}}, self.today)

    def test_quarterly_schedule_is_provisional_and_never_replaces_awards(self):
        day = date(2026, 12, 8)
        plans = {
            7: {"F": "Volume in € mn", "H": "ISIN"},
            42: {
                "B": "46364",
                "C": "Schatz",
                "D": "2 years",
                "F": "4000",
                "G": "47100",
                "H": "DE000BU22155",
            },
            43: {"C": "Bund", "D": "15/20/30 years", "F": "1000"},
        }
        data = {}
        de._plans(plans, day, self.today, data, de.CALENDAR)
        (scheduled,) = data.values()
        self.assertFalse(scheduled["result"])
        self.assertEqual(scheduled["offer"], 4.0)
        self.assertIsNone(scheduled["awarded"])
        data = de._history({**self.header, 13: self.schatz}, day)
        de._plans(plans, day, self.today, data, de.CALENDAR)
        (confirmed,) = data.values()
        self.assertTrue(confirmed["result"])
        self.assertEqual(confirmed["awarded"], 3.04939)

    def test_calendar_switches_year_and_rejects_unrelated_links(self):
        old = de.DOWNLOADS + "Issuance_outlook_2026_Update_Q3_en.xlsx"
        current = de.DOWNLOADS + "Issuance_outlook_2026_Update_Q4_en.xlsx"
        new = de.DOWNLOADS + "issuance_outlook_2027_en.xlsx"
        page = "".join(
            f'<a href="{link}">Excel</a>'
            for link in (
                old,
                current,
                new,
                new.replace(de.BASE, "https://example.org"),
            )
        )
        self.assertEqual(
            list(de._outlooks(page, self.today, date(2027, 1, 10))), [current, new]
        )
