"""TreasuryDirect matching, quote conventions and publication boundaries."""

import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from backend.market import bond_supply as supply

TODAY = date(2026, 12, 12)


def auction(**changes):
    return {
        "cusip": "91282CRX1",
        "securityType": "Note",
        "competitiveBidExpression": "Yield",
        "competitiveAuctionCloseDate": "2026-12-08T00:00:00",
        "announcementDate": "2026-12-03T00:00:00",
        "issueDate": "2026-12-15T00:00:00",
        "originalSecurityTerm": "10-Year",
        "securityTerm": "9-Year 11-Month",
        "reopening": "Yes",
        "offeringAmount": "39000000000",
        "bidToCoverRatio": "2.64",
        "highYield": "4.977",
        "directBiddersCompetitiveParAwarded": "8762800000",
        "indirectBiddersCompetitiveParAwarded": "28470252400",
        "primaryDealersCompetitiveParAwarded": "1552000000",
        "subtotalCompetitiveParAwardedInsideOfOfferingAmount": "38785052400",
        "grandTotalParAwarded": "39000052500",
        **changes,
    }


class AuctionTests(unittest.TestCase):
    def test_unsettled_reopening_uses_competitive_allocation(self):
        record = auction()
        data = supply._normalize([record, record], TODAY)
        self.assertEqual(data["asOf"], "2026-12-08")
        (row,) = data["rows"]
        self.assertEqual((row["kind"], row["tenor"]), ("Nominal", "10Y"))
        self.assertTrue(row["reopening"])
        self.assertEqual((row["rate"], row["cover"]), (4.977, 2.64))
        self.assertAlmostEqual(row["direct"], 100 * 8762800000 / 38785052400, 5)
        self.assertAlmostEqual(row["dealer"] + row["indirect"] + row["direct"], 100, 4)

    def test_announcements_do_not_count_future_auctions_as_results(self):
        bill = auction(
            securityType="Bill",
            cusip="912797VU8",
            securityTerm="6-Week",
            originalSecurityTerm="26-Week",
            competitiveBidExpression="Rate",
            announcementDate="2026-12-10",
            competitiveAuctionCloseDate="2026-12-15",
            issueDate="2026-12-17",
            bidToCoverRatio="",
            highRate="",
        )
        hidden = {**bill, "announcementDate": "2026-12-14"}
        data = supply._normalize([bill, hidden, auction()], TODAY)
        self.assertEqual(data["asOf"], "2026-12-10")
        pending, _ = data["rows"]
        self.assertEqual((pending["kind"], pending["tenor"]), ("Bill", "6W"))
        self.assertFalse(pending["result"])
        self.assertIsNone(pending["rate"])
        self.assertIsNone(pending["dealer"])
        with self.assertRaises(ValueError):
            supply._normalize([auction(), dict(bill, bidToCoverRatio="2")], TODAY)

    def test_allocation_reconciliation_preserves_zero_and_suppresses_bad_totals(self):
        for value in ("", "0", "100"):
            row = auction(directBiddersCompetitiveParAwarded=value)
            self.assertEqual(set(supply._shares(row).values()), {None})
        row = auction(
            directBiddersCompetitiveParAwarded="0",
            subtotalCompetitiveParAwardedInsideOfOfferingAmount="30022252400",
        )
        self.assertEqual(supply._shares(row)["direct"], 0)

    def test_shorter_reissues_tips_frn_and_cmb_keep_their_own_quotes(self):
        samples = [
            (
                auction(securityTerm="2-Year", originalSecurityTerm="5-Year"),
                ("Nominal", "2Y", 4.977),
            ),
            (
                auction(inflationProtected="Yes", highYield="-0.100"),
                ("TIPS", "10Y", -0.1),
            ),
            (
                auction(
                    securityTerm="1-Year 11-Month",
                    originalSecurityTerm="2-Year",
                    competitiveBidExpression="Discount Margin",
                    highDiscountMargin="0",
                ),
                ("FRN", "2Y", 0),
            ),
            (
                auction(
                    securityType="Bill",
                    cashManagementBill="Yes",
                    securityTerm="9-Day",
                    competitiveBidExpression="Rate",
                    highRate="4.1",
                ),
                ("CMB", "9D", 4.1),
            ),
        ]
        for sample, expected in samples:
            row = supply._normalize([sample], TODAY)["rows"][0]
            self.assertEqual((row["kind"], row["tenor"], row["rate"]), expected)

    def test_invalid_data_and_conflicting_duplicates_raise(self):
        for rows in (
            [],
            [auction(), auction(highYield="3.1")],
            [auction(issueDate="2026-12-01")],
            [auction(offeringAmount="NaN")],
            [auction(bidToCoverRatio="0")],
            [
                auction(
                    competitiveAuctionCloseDate="2023-12-13",
                    announcementDate="2023-12-10",
                )
            ],
        ):
            with self.assertRaises(ValueError):
                supply._normalize(rows, TODAY)

    def test_fetch_requests_future_settlement_dates_and_propagates_http_errors(self):
        with (
            patch.object(supply.requests, "get") as get,
            patch.object(supply, "datetime", wraps=supply.datetime) as clock,
        ):
            clock.now.return_value = datetime(2026, 12, 12)
            get.return_value.json.return_value = [auction()]
            self.assertEqual(supply.fetch()["observedOn"], TODAY.isoformat())
            arguments = get.call_args.kwargs["params"]
            self.assertEqual(
                arguments["startDate"], (TODAY - timedelta(days=730)).isoformat()
            )
            self.assertGreater(arguments["endDate"], "2026-12-17")
            get.return_value.raise_for_status.side_effect = supply.requests.HTTPError()
            with self.assertRaises(supply.requests.HTTPError):
                supply.fetch()
