"""Local operations keep information dates, cash dates and liquidity scope apart."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from backend.market import fx_swap_local_operations as ops
from scripts.research import verify_fx_swap as cli
from tests.unit.backend.test_fx_swap_nzd import workbook
from tests.unit.backend.test_fx_swap_report_gates import source_report


def boe_sheet():
    return {
        "APF gilt sales": {
            2: {
                "B": "Operation date",
                "C": "Settlement date",
                "D": "ISIN",
                "G": "Total allocation (proceeds £mn)",
                "H": "Total allocation (nominal £mn)",
            },
            3: {"B": "2026-01-05", "C": "2026-01-06", "D": "GB1", "G": 99, "H": 100},
            4: {"B": "2026-01-05", "C": "2026-01-06", "D": "GB2", "G": 49.5, "H": 50},
            5: {"B": "2026-01-05", "C": "2026-01-06", "D": "GB3", "G": 0, "H": 0},
        }
    }


MAS = """MAS Bills Auction Result Data

Issue Code,ISIN Code,Term to maturity at auction,Auction Amount (S$M),Auction Date,Issue Date,Maturity Date,Cut-off Price
MD25001A,SG1,7,50,29/12/2025,30/12/2025,06/01/2026,98
MD26001A,SG2,7,100,05/01/2026,06/01/2026,13/01/2026,99

"* historical footnote"
"""


class LocalOperationsTests(unittest.TestCase):
    def parsed(self, mas=MAS):
        bonds, operations = ops.parse_boe(workbook(boe_sheet()))
        return bonds, operations, ops.parse_mas(mas.encode())

    def test_boe_aggregates_proceeds_not_nominal_and_preserves_zero_allocations(self):
        bonds, operations, _ = self.parsed()
        self.assertEqual(len(bonds), 3)
        self.assertEqual(bonds[-1]["sales_proceeds_gbp_m"], 0)
        self.assertEqual(operations[0]["sales_proceeds_gbp_m"], 148.5)
        self.assertEqual(operations[0]["nominal_gbp_m"], 150)
        self.assertIsNone(operations[0]["announcement_date"])
        self.assertEqual(operations[0]["settlement_date"], "2026-01-06")

    def test_boe_rejects_duplicate_isin_bad_date_and_units(self):
        for change in ("duplicate", "date", "units", "negative"):
            data = boe_sheet()["APF gilt sales"]
            if change == "duplicate":
                data[4]["D"] = "GB1"
            elif change == "date":
                data[3]["C"] = "2026-01-04"
            elif change == "units":
                data[2]["G"] = "Nominal"
            else:
                data[3]["G"] = -1
            with self.assertRaises(ValueError):
                ops.parse_boe(workbook({"APF gilt sales": data}))

    def test_mas_uses_actual_dates_and_discount_price_with_raw_term_preserved(self):
        bills = ops.parse_mas(MAS.encode())
        self.assertEqual(bills[1]["issue_to_maturity_calendar_days"], 7)
        self.assertEqual(bills[1]["reported_term_raw"], "7")
        self.assertEqual(bills[1]["issue_cash_proxy_sgd_m"], 99)
        self.assertFalse(bills[1]["auction_amount_is_verified_allotment"])
        for text in (
            MAS + MAS.splitlines()[4] + "\n",
            MAS.replace("13/01/2026", "04/01/2026"),
            MAS.replace("Cut-off Price", "Mid Price"),
            MAS.replace(",100,05/01", ",-100,05/01"),
        ):
            with self.assertRaises(ValueError):
                ops.parse_mas(text.encode())

    def test_phase_events_and_same_day_net_use_cash_not_face_and_not_system_total(self):
        _, operations, bills = self.parsed()
        quotes = {
            (t, "PX_LAST"): {
                d: 1 for d in ("2025-12-30", "2026-01-05", "2026-01-06", "2026-01-07")
            }
            for t in ("GBP CURNCY", "SGD CURNCY")
        }
        result = ops.build_events(operations, bills, quotes, "2026-01-07")
        self.assertEqual(len(result["events"]), 8)
        gbp = next(r for r in result["daily_cashflows"] if r["pair"] == "GBP/USD")
        self.assertEqual(gbp["net_covered_cashflow_m"], -148.5)
        sgd = next(
            r
            for r in result["daily_cashflows"]
            if r["pair"] == "USD/SGD" and r["cash_date"] == "2026-01-06"
        )
        self.assertEqual(
            (
                sgd["gross_injection_m"],
                sgd["gross_drain_m"],
                sgd["net_covered_cashflow_m"],
            ),
            (50, 99, -49),
        )
        self.assertIsNone(sgd["system_net_injection_m"])
        self.assertTrue(
            all(not r["historical_publication_verified"] for r in result["events"])
        )
        self.assertEqual(
            {r["phase"] for r in result["events"]},
            {
                "auction_result_trade",
                "settlement",
                "auction_result",
                "issue",
                "maturity",
            },
        )

    def test_missing_price_propagates_to_net_and_zero_amount_stays_zero(self):
        _, operations, bills = self.parsed(
            MAS.replace(",13/01/2026,99", ",13/01/2026,-")
        )
        r = ops.build_events(operations, bills, {}, "2026-01-07")
        target = next(
            x
            for x in r["daily_cashflows"]
            if x["pair"] == "USD/SGD" and x["cash_date"] == "2026-01-06"
        )
        self.assertIsNone(target["net_covered_cashflow_m"])
        self.assertEqual(target["missing_cashflow_legs"], 1)
        zero = ops.parse_mas(
            MAS.replace(",100,05/01", ",0,05/01")
            .replace(",13/01/2026,99", ",13/01/2026,-")
            .encode()
        )
        self.assertEqual(zero[1]["issue_cash_proxy_sgd_m"], 0)

    def test_asof_and_exact_later_quote_do_not_backfill_or_use_future_information(self):
        _, operations, bills = self.parsed()
        quotes = {
            ("GBP CURNCY", "PX_LAST"): {
                "2026-01-05": 1,
                "2026-01-06": 1,
                "2026-01-07": 1,
                "2026-01-20": 1,
            }
        }
        r = ops.build_events(operations, bills, quotes, "2026-01-07")
        phases = {row["phase"]: row for row in r["events"] if row["pair"] == "GBP/USD"}
        self.assertEqual(
            phases["auction_result_trade"]["entry_quote_date_proxy"], "2026-01-06"
        )
        self.assertEqual(phases["settlement"]["entry_quote_date_proxy"], "2026-01-07")
        self.assertNotIn("2026-01-20", r["quote_days_by_pair"]["GBP/USD"])
        early = ops.build_events(operations, bills, quotes, "2026-01-04")
        self.assertFalse(
            any(x["phase"] == "auction_result_trade" for x in early["events"])
        )

    def test_import_hashes_original_bytes_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a = root / "boe.xlsx"
            b = root / "mas.csv"
            content = workbook(boe_sheet())
            a.write_bytes(content)
            b.write_text(MAS)
            r = ops.import_sources(root / "receipts", a, b, {}, "2026-01-07")
            self.assertEqual(a.read_bytes(), content)
            self.assertEqual(
                ops.summary(ops.load_evidence(root / "receipts"))["mas_bills"], 2
            )
            raw = root / "receipts" / r["source_files"][0]["file"]
            raw.write_bytes(raw.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                ops.load_evidence(root / "receipts")

    def test_cli_updates_original_report_and_does_not_promote_profit_or_causality(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a = root / "boe.xlsx"
            b = root / "mas.csv"
            out = root / "report"
            out.mkdir()
            a.write_bytes(workbook(boe_sheet()))
            b.write_text(MAS)
            report = source_report()
            report["gates"].append(
                dict(item="GBP／SGD 本地操作事件", status="blocked", reason="dates")
            )
            (out / "report.json").write_text(json.dumps(report))
            before = (out / "report.json").read_bytes()
            common = [
                "--output",
                str(out),
                "--receipts",
                str(root / "receipts"),
                "--database",
                str(root / "quotes.sqlite3"),
            ]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli.main(
                        [
                            "operations",
                            *common,
                            "--boe-file",
                            str(a),
                            "--mas-file",
                            str(b),
                            "--as-of",
                            "2026-01-07",
                        ]
                    ),
                    0,
                )
                self.assertEqual(cli.main(["report", *common]), 0)
            self.assertEqual((out / "report.json").read_bytes(), before)
            for name in ("report.html", "verification.html"):
                self.assertIn("id='local-operations'", (out / name).read_text())
                self.assertIn("id='ledger-pnl'", (out / name).read_text())
            r = json.loads((out / "verification.json").read_text())
            self.assertFalse(r["data_verified"])
            self.assertFalse(r["net_trade_established"])
            self.assertFalse(r["causal_explanation_established"])
            self.assertIsNone(r["net_pnl"])
