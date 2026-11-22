"""每日監控 · 情境診斷：Bloomberg 與官方資料的解析、計算與快照。"""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.market import fx_liquidity_monitor as monitor


def weekdays(start: date, count: int) -> list[str]:
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += timedelta(days=1)
    return days


class ParserTests(unittest.TestCase):
    def test_nyfed_rates_keep_rate_and_volume_and_reject_other_types(self):
        payload = {
            "refRates": [
                {
                    "effectiveDate": "2026-11-19",
                    "type": "SOFR",
                    "percentRate": 3.91,
                    "volumeInBillions": 3161,
                },
                {
                    "effectiveDate": "2026-11-18",
                    "type": "SOFR",
                    "percentRate": 3.90,
                    "volumeInBillions": 3134,
                },
            ]
        }
        self.assertEqual(
            monitor.parse_nyfed_rates(payload, "sofr"),
            [("2026-11-18", 3.90, 3134.0), ("2026-11-19", 3.91, 3161.0)],
        )
        with self.assertRaises(ValueError):
            monitor.parse_nyfed_rates(payload, "effr")
        with self.assertRaises(ValueError):
            monitor.parse_nyfed_rates({"refRates": []}, "sofr")

    def test_nyfed_repo_sums_each_day_in_usd_billions_by_operation_type(self):
        payload = {
            "repo": {
                "operations": [
                    {
                        "operationDate": "2026-11-20",
                        "operationType": "Repo",
                        "auctionStatus": "Results",
                        "totalAmtAccepted": 0,
                    },
                    {
                        "operationDate": "2026-11-20",
                        "operationType": "Repo",
                        "auctionStatus": "Results",
                        "totalAmtAccepted": 1000000,
                    },
                    {
                        "operationDate": "2026-11-20",
                        "operationType": "Reverse Repo",
                        "auctionStatus": "Results",
                        "totalAmtAccepted": 401000000,
                    },
                    {
                        "operationDate": "2026-11-21",
                        "operationType": "Repo",
                        "auctionStatus": "Announcement",
                        "totalAmtAccepted": 5,
                    },
                ]
            }
        }
        self.assertEqual(
            monitor.parse_nyfed_repo(payload, "Repo"), [("2026-11-20", 0.001)]
        )
        self.assertEqual(
            monitor.parse_nyfed_repo(payload, "Reverse Repo"), [("2026-11-20", 0.401)]
        )

    def test_nyfed_treasury_operations_record_purchases(self):
        payload = {
            "treasury": {
                "auctions": [
                    {
                        "operationId": "OR 111826 25",
                        "auctionStatus": "Results",
                        "operationType": "Outright Bill Purchase",
                        "operationDate": "2026-11-18",
                        "settlementDate": "2026-11-19",
                        "maturityRangeStart": "2027-03-25",
                        "maturityRangeEnd": "2027-10-28",
                        "operationDirection": "P",
                        "auctionMethod": "Multiple Price",
                        "totalParAmtSubmitted": "24437000000",
                        "totalParAmtAccepted": "1756000000",
                    },
                    {
                        "operationId": "OR 112426 25",
                        "auctionStatus": "Announcement",
                        "operationDirection": "P",
                        "operationDate": "2026-11-24",
                    },
                ]
            }
        }
        [row] = monitor.parse_nyfed_treasury_ops(payload)
        self.assertEqual(row["direction"], "購入")
        self.assertEqual(row["accepted"], 1756000000.0)
        self.assertEqual(row["detail"]["maturity_end"], "2027-10-28")

    def test_soma_summary_converts_to_billions_from_start(self):
        payload = {
            "soma": {
                "summary": [
                    {
                        "asOfDate": "2024-01-03",
                        "total": "1",
                        "bills": "1",
                        "notesbonds": "1",
                        "mbs": "1",
                    },
                    {
                        "asOfDate": "2026-11-18",
                        "total": "6364865229304.70",
                        "bills": "580659926700",
                        "notesbonds": "3597864734500",
                        "mbs": "1876153373779.30",
                    },
                ]
            }
        }
        parsed = monitor.parse_soma_summary(payload, "2025-10-01")
        self.assertEqual(len(parsed["nyfed_soma_total"]), 1)
        self.assertAlmostEqual(parsed["nyfed_soma_bills"][0][1], 580.6599267)

    def test_fred_csv_checks_series_and_skips_blanks(self):
        content = b"observation_date,WRESBAL\n2026-11-04,2930088\n2026-11-11,\n"
        self.assertEqual(
            monitor.parse_fred_csv(content, "WRESBAL"), [("2026-11-04", 2930088.0)]
        )
        with self.assertRaises(ValueError):
            monitor.parse_fred_csv(content, "WTREGEN")

    def test_ecb_weekly_periods_become_friday_reference_dates(self):
        content = (
            "KEY,FREQ,TIME_PERIOD,OBS_VALUE\n"
            "ILM.W.U2.C.A070100.U2.EUR,W,2026-W46,3273235\n"
            "ILM.W.U2.C.A070100.U2.EUR,W,2026-W45,3276834\n"
        ).encode()
        self.assertEqual(
            monitor.parse_ecb_csv(content, "ILM/W.U2.C.A070100.U2.EUR"),
            [("2026-11-06", 3276834.0), ("2026-11-13", 3273235.0)],
        )
        with self.assertRaises(ValueError):
            monitor.parse_ecb_csv(content, "ILM/W.U2.C.L020200.U2.EUR")

    def test_boe_csv_reads_each_code(self):
        content = b"DATE,IUDSOIA,IUDBEDR\n18 Nov 2026,3.984,4\n19 Nov 2026,,4\n"
        parsed = monitor.parse_boe_csv(content, ["IUDSOIA", "IUDBEDR"])
        self.assertEqual(parsed["IUDSOIA"], [("2026-11-18", 3.984)])
        self.assertEqual(len(parsed["IUDBEDR"]), 2)
        with self.assertRaises(ValueError):
            monitor.parse_boe_csv(content, ["IUDMNPY"])

    def test_treasury_auctions_use_competitive_close_date_as_auction_date(self):
        items = [
            {
                "cusip": "91282CRE3",
                "securityType": "Note",
                "type": "TIPS",
                "securityTerm": "9-Year 8-Month",
                "competitiveAuctionCloseDate": "2026-11-19T00:00:00",
                "issueDate": "2026-11-30T00:00:00",
                "offeringAmount": "19000000000",
                "bidToCoverRatio": "2.43",
                "highYield": "2.903",
                "reopening": "Yes",
            },
            {"cusip": "", "competitiveAuctionCloseDate": "2026-11-19T00:00:00"},
        ]
        [row] = monitor.parse_treasury_auctions(items, "ust_auction")
        self.assertEqual(row["op_date"], "2026-11-19")
        self.assertEqual(row["settle_date"], "2026-11-30")
        self.assertEqual(row["label"], "9-Year 8-Month TIPS")
        self.assertEqual(row["detail"]["bid_to_cover"], 2.43)


class AnalyticsTests(unittest.TestCase):
    def test_implied_funding_matches_cip_for_local_front_and_back_pairs(self):
        days = 90
        # Report p.9 EUR/USD teaching case: S 1.10, USD 4%, EUR 2% → +54.73 pips.
        eur = monitor.implied_local_funding_pct(1.1, 54.73, 4.0, days, 360, True)
        self.assertAlmostEqual(eur, 2.0, places=2)
        # USD/SGD: S 1.30, USD 4%, SGD 2% → −65.24 pips; local is the quote leg.
        sgd = monitor.implied_local_funding_pct(1.3, -65.24, 4.0, days, 365, False)
        self.assertAlmostEqual(sgd, 2.0, places=2)
        # Lower EUR/USD points → dearer EUR funding; higher USD/SGD points → dearer SGD.
        self.assertGreater(
            monitor.implied_local_funding_pct(1.1, 40, 4.0, days, 360, True), eur
        )
        self.assertGreater(
            monitor.implied_local_funding_pct(1.3, -50, 4.0, days, 365, False), sgd
        )

    def test_carry_forward_aligns_policy_rate_change_dates(self):
        base = {"2026-01-02": 2.4, "2026-01-05": 2.5, "2026-02-02": 2.3}
        slow = {"2025-12-10": 2.5, "2026-01-05": 2.25}
        self.assertEqual(
            monitor._carry_forward(base, slow),
            {"2026-01-02": 2.5, "2026-01-05": 2.25, "2026-02-02": 2.25},
        )

    def test_summarize_reports_changes_and_one_year_z(self):
        days = weekdays(date(2025, 11, 3), 30)
        summary = monitor.summarize({day: float(i) for i, day in enumerate(days)})
        self.assertEqual(summary["latest"], 29.0)
        self.assertEqual(summary["change_1"], 1.0)
        self.assertEqual(summary["change_5"], 5.0)
        self.assertEqual(summary["change_20"], 20.0)
        self.assertGreater(summary["z_1y"], 1.5)
        self.assertEqual(summary["history"][-1], [days[-1], 29.0])

    def test_metrics_combine_bloomberg_and_official_series(self):
        days = weekdays(date(2026, 10, 1), 25)
        flat = lambda value: {day: value for day in days}  # noqa: E731
        bloomberg = {
            "EUR Curncy": flat(1.1),
            "EUR1M Curncy": flat(18.0),
            "EURON Curncy": flat(1.3),
            "USOSFRA Curncy": flat(4.0),
            "EESWEA Curncy": flat(2.0),
            "EUR003M Index": flat(2.3),
            "EESWEC Curncy": flat(2.1),
        }
        official = {
            "nyfed_sofr": flat(3.91),
            "fred_iorb": {"2025-12-11": 3.90},
            "ecb_estr": flat(1.93),
            "ecb_dfr": {"2025-06-11": 2.0},
        }
        metrics = monitor.build_metrics(dict(bloomberg=bloomberg, official=official))
        self.assertAlmostEqual(metrics["usd.sofr_iorb"]["series"][days[-1]], 1.0)
        self.assertAlmostEqual(
            metrics["eur.overnight_policy"]["series"][days[-1]], -7.0
        )
        self.assertAlmostEqual(metrics["eur.ois_spread_1M"]["series"][days[-1]], 200.0)
        self.assertAlmostEqual(metrics["eur.term_spread"]["series"][days[-1]], 20.0)
        self.assertIn("eur.points_ON", metrics)
        basis = metrics["eur.basis_1M"]["series"][days[-1]]
        expected = monitor.implied_local_funding_pct(1.1, 18.0, 4.0, 30, 360, True)
        self.assertAlmostEqual(basis, (expected - 2.0) * 100)
        self.assertEqual(metrics["eur.basis_1M"]["source"], "bloomberg")
        self.assertNotIn("gbp.basis_1M", metrics)


class CaptureTests(unittest.TestCase):
    def test_bloomberg_capture_logs_failures_and_snapshot_exposes_metrics(self):
        days = weekdays(date(2026, 10, 1), 25)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(monitor, "DATABASE_DIR", Path(folder)),
        ):

            def fetch(ticker, start, end):
                if ticker == "SIBCSORA Index":
                    raise RuntimeError("Parallels dropped the request")
                value = (
                    18.0
                    if ticker == "EUR1M Curncy"
                    else 1.1 if ticker == "EUR Curncy" else 2.0
                )
                return [{"date": day, "value": value} for day in days] + [
                    {"date": days[-1], "value": float("nan")}
                ]

            summary = monitor.capture_bloomberg(end=days[-1], fetch=fetch)
            self.assertEqual(summary["SIBCSORA Index"]["rows"], 0)
            self.assertEqual(summary["EUR Curncy"]["rows"], len(days))
            data = monitor.snapshot()
            self.assertIn("eur.basis_1M", data["metrics"])
            self.assertNotIn("history", json.dumps(data["captures"]))
            failed = [row for row in data["captures"] if row["status"] == "error"]
            self.assertEqual([row["series"] for row in failed], ["SIBCSORA Index"])
            self.assertEqual(data["operations"]["fed_treasury"], [])

    def test_official_capture_continues_after_a_source_fails(self):
        responses = {
            "nyfed_rrp": json.dumps(
                {
                    "repo": {
                        "operations": [
                            {
                                "operationDate": "2026-11-20",
                                "operationType": "Reverse Repo",
                                "auctionStatus": "Results",
                                "totalAmtAccepted": 401000000,
                            }
                        ]
                    }
                }
            ).encode(),
            "ust_upcoming": json.dumps(
                [
                    {
                        "cusip": "912797WC7",
                        "securityType": "Bill",
                        "securityTerm": "13-Week",
                        "competitiveAuctionCloseDate": "2026-11-24T00:00:00",
                        "issueDate": "2026-11-27T00:00:00",
                        "offeringAmount": "95000000000",
                    }
                ]
            ).encode(),
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(monitor, "DATABASE_DIR", Path(folder)),
        ):
            urls = {
                url: name
                for name, url, _ in monitor.official_tasks("2025-10-19", "2026-11-23")
            }

            def fetch(url):
                name = urls[url]
                if name not in responses:
                    raise OSError("offline")
                return responses[name]

            summary = monitor.capture_official(end="2026-11-23", fetch=fetch)
            self.assertEqual(summary["nyfed_rrp"]["rows"], 1)
            self.assertEqual(summary["ust_upcoming"]["rows"], 1)
            self.assertEqual(summary["ecb_estr"]["error"], "offline")
            data = monitor.snapshot()
            self.assertAlmostEqual(data["metrics"]["usd.rrp"]["latest"], 0.401)
            self.assertEqual(
                data["operations"]["ust_upcoming"][0]["label"], "13-Week Bill"
            )
            self.assertEqual(len(data["sources"]["unavailable"]), 5)


if __name__ == "__main__":
    unittest.main()
