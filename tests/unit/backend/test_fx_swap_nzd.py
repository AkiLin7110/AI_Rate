"""RBNZ fixtures check meaning, publication lags, dates and provenance."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from backend.market import fx_swap_nzd as nzd
from scripts.research import verify_fx_swap as cli
from tests.unit.backend.test_fx_swap_report_gates import source_report


def workbook(sheets):
    """Minimal OOXML input fixture, not a delivered or edited spreadsheet."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    wb = ET.Element("workbook", xmlns=ns)
    ws = ET.SubElement(wb, "sheets")
    rels = ET.Element(
        "Relationships",
        xmlns="http://schemas.openxmlformats.org/package/2006/relationships",
    )
    shared = ET.Element("sst", xmlns=ns)
    strings = []
    parts = {}
    for number, (name, rows) in enumerate(sheets.items(), 1):
        ET.SubElement(
            ws,
            "sheet",
            {"name": name, "sheetId": str(number), f"{{{relns}}}id": f"rId{number}"},
        )
        ET.SubElement(
            rels,
            "Relationship",
            Id=f"rId{number}",
            Target=f"worksheets/sheet{number}.xml",
            Type=relns + "/worksheet",
        )
        sheet = ET.Element("worksheet", xmlns=ns)
        data = ET.SubElement(sheet, "sheetData")
        for index, values in rows.items():
            row = ET.SubElement(data, "row", r=str(index))
            for col, value in values.items():
                attrs = {"r": f"{col}{index}"}
                if isinstance(value, str):
                    if value not in strings:
                        strings.append(value)
                        ET.SubElement(ET.SubElement(shared, "si"), "t").text = value
                    attrs["t"] = "s"
                    value = strings.index(value)
                ET.SubElement(ET.SubElement(row, "c", attrs), "v").text = str(value)
        parts[f"xl/worksheets/sheet{number}.xml"] = ET.tostring(sheet)
    parts.update(
        {
            "xl/workbook.xml": ET.tostring(wb),
            "xl/_rels/workbook.xml.rels": ET.tostring(rels),
            "xl/sharedStrings.xml": ET.tostring(shared),
        }
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return output.getvalue()


def d12_rows():
    return {
        "Standing Facilities": {
            3: {"B": "Settlement Cash", "E": "Total"},
            4: {"E": "FX Swaps"},
            5: {"B": "$m", "E": "$m"},
            6: {"A": "2026-11-25", "B": 100, "E": 0},
            7: {"A": "2026-11-26", "B": 150, "E": 200},
        },
        "Standing Repurchase Facility": {
            3: {"D": "Total Sucessful Bids"},
            4: {"D": "$m", "F": "Date", "G": "Date"},
            5: {"A": "05-Oct-2022", "D": 10, "F": "05-Oct-2022", "G": "06-Oct-2022"},
            6: {"A": "06-Oct-2022", "D": "-", "F": "06-Oct-2022", "G": "07-Oct-2022"},
        },
    }


def d10_rows(close=149):
    return {
        "History_D10 (Apr 99 to Dec 07)": {
            2: {"B": "($NZ million)"},
            4: {"T": "8. Cash at end of month"},
            5: {
                "N": "Net FX Swaps and Basis Swaps",
                "S": "Net total liquidity management operations during month:",
            },
            7: {"A": "Dec 2007", "K": 150, "N": -20, "S": -50, "T": 100},
        },
        "History_D10 (Jan 08 onwards)": {
            2: {"B": "($NZ million)"},
            4: {"W": "8. Cash at end of month"},
            5: {
                "N": "Net FX Swaps and Basis Swaps",
                "V": "Net total liquidity management operations during month:",
            },
            7: {"A": "Nov 2026", "K": 170, "N": 35, "V": close - 170, "W": close},
        },
    }


class NzdDataTests(unittest.TestCase):
    def test_excel_and_mixed_text_dates_and_missing_symbols(self):
        for value in ("2022-10-05", "5 Oct 2022", "05-Oct-2022", "44839"):
            self.assertEqual(nzd.source_date(value), date(2022, 10, 5))
        self.assertEqual(nzd.source_number("0"), 0)
        for value in ("", None, "-", ".."):
            self.assertIsNone(nzd.source_number(value))
        for value in ("nan", "inf", "#REF!"):
            with self.assertRaises(ValueError):
                nzd.source_number(value)

    def test_d12_cash_change_and_gross_never_become_net_injection(self):
        daily, flows, audit = nzd.parse_d12(workbook(d12_rows()))
        self.assertEqual(daily[1]["cash_change_m"], 50)
        self.assertEqual(daily[1]["total_fx_swaps_gross_m"], 200)
        self.assertIsNone(daily[1]["net_fx_injection_m"])
        self.assertFalse(daily[1]["cash_change_is_policy_operation"])
        self.assertFalse(daily[1]["historical_publication_verified"])
        self.assertEqual([r["principal_cashflow_proxy_m"] for r in flows], [-10, 10])
        self.assertEqual([r["cash_date"] for r in flows], ["2022-10-05", "2022-10-06"])
        self.assertTrue(all(not r["complete_system_net_injection"] for r in flows))
        self.assertEqual(audit["srf_unavailable_allocation_rows"], 1)

    def test_gaps_missing_zero_duplicate_and_gross_sign_are_not_hidden(self):
        sheets = d12_rows()
        sheets["Standing Facilities"][7]["A"] = "2026-11-30"
        sheets["Standing Facilities"][7]["E"] = ".."
        daily, _, audit = nzd.parse_d12(workbook(sheets))
        self.assertEqual(daily[0]["total_fx_swaps_gross_m"], 0)
        self.assertIsNone(daily[1]["total_fx_swaps_gross_m"])
        self.assertEqual(daily[1]["gross_missing_symbol"], "..")
        self.assertFalse(daily[1]["cash_change_is_one_model_bank_day"])
        self.assertEqual(len(audit["daily_calendar_differences"]), 1)
        for value in (-10, "-1"):
            sheets = d12_rows()
            sheets["Standing Facilities"][7]["E"] = value
            with self.assertRaisesRegex(ValueError, "gross"):
                nzd.parse_d12(workbook(sheets))
        sheets = d12_rows()
        sheets["Standing Facilities"][7]["A"] = "2026-11-25"
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            nzd.parse_d12(workbook(sheets))

    def test_monthly_signed_net_and_closing_columns_are_mapped_across_schema_change(
        self,
    ):
        rows = nzd.parse_d10(workbook(d10_rows()))
        self.assertEqual([r["net_fx_and_basis_swaps_m"] for r in rows], [-20, 35])
        self.assertEqual([r["closing_cash_m"] for r in rows], [100, 149])
        self.assertTrue(all(r["source_accounting_residual_m"] == 0 for r in rows))
        self.assertTrue(all(r["frequency"] == "monthly" for r in rows))
        self.assertEqual(rows[-1]["publication_day_rule"], "2026-12-31")
        sheets = d10_rows()
        sheets["History_D10 (Jan 08 onwards)"][5]["N"] = "Gross FX swaps"
        with self.assertRaisesRegex(ValueError, "column"):
            nzd.parse_d10(workbook(sheets))

    def test_publication_lag_holidays_dst_and_asof_boundary(self):
        daily = nzd.publication_proxy(date(2026, 12, 24), "daily")
        self.assertEqual(daily["publication_day_rule"], "2026-12-29")
        self.assertEqual(
            daily["conservative_available_at"], "2026-12-30T00:00:00+13:00"
        )
        monthly = nzd.publication_proxy(date(2026, 9, 1), "monthly")
        self.assertEqual(monthly["publication_day_rule"], "2026-10-30")
        self.assertEqual(
            monthly["conservative_available_at"], "2026-11-02T00:00:00+13:00"
        )
        self.assertFalse(
            nzd.candidate_asof(monthly, "2026-11-01T23:59:59+13:00")[
                "candidate_available"
            ]
        )
        result = nzd.candidate_asof(monthly, "2026-11-02T00:00:00+13:00")
        self.assertTrue(result["candidate_available"])
        self.assertFalse(result["verified_trade_signal"])
        self.assertIn(
            "+12:00",
            nzd.publication_proxy(date(2026, 6, 1), "daily")[
                "conservative_available_at"
            ],
        )
        with self.assertRaises(ValueError):
            nzd.candidate_asof(monthly, "2026-11-02T00:00:00")

    def test_import_preserves_bytes_hashes_reconciliation_and_source_tampering_is_rejected(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            source.mkdir()
            receipts = root / "receipts"
            a = source / "d12.xlsx"
            b = source / "d10.xlsx"
            a.write_bytes(workbook(d12_rows()))
            b.write_bytes(workbook(d10_rows(close=100)))
            before = a.read_bytes()
            result = nzd.import_workbooks(receipts, a, b)
            self.assertEqual(a.read_bytes(), before)
            self.assertEqual(
                result["audit"]["monthly_cash_reconciliation"][0]["difference_nzd_m"],
                50,
            )
            self.assertTrue(result["daily"][0]["cross_source_month_requires_review"])
            loaded = nzd.load_evidence(receipts)
            self.assertEqual(nzd.summary(loaded)["rounding_exceptions"], 1)
            self.assertFalse(loaded["point_in_time_publication_verified"])
            raw = receipts / result["source_files"][0]["file"]
            raw.write_bytes(raw.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                nzd.load_evidence(receipts)

    def test_cli_import_and_report_copy_raw_evidence_without_changing_original_statistics(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            receipts = root / "receipts"
            output = root / "report"
            output.mkdir()
            a = root / "d12.xlsx"
            b = root / "d10.xlsx"
            a.write_bytes(workbook(d12_rows()))
            b.write_bytes(workbook(d10_rows()))
            report = source_report()
            report["gates"].append(
                dict(
                    item="NZD settlement cash／淨注入事件",
                    status="blocked",
                    reason="403",
                )
            )
            (output / "report.json").write_text(json.dumps(report))
            before = (output / "report.json").read_bytes()
            common = [
                "--receipts",
                str(receipts),
                "--output",
                str(output),
                "--database",
                str(root / "quotes.sqlite3"),
            ]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli.main(
                        ["nzd", *common, "--d12-file", str(a), "--d10-file", str(b)]
                    ),
                    0,
                )
                self.assertEqual(cli.main(["report", *common]), 0)
            self.assertEqual((output / "report.json").read_bytes(), before)
            self.assertIn("日／月歷史檔已取得", (output / "report.html").read_text())
            self.assertTrue((output / "nzd-daily.csv").is_file())
            self.assertEqual(len(list((output / "evidence/nzd").glob("*.xlsx"))), 2)
            result = json.loads((output / "verification.json").read_text())
            self.assertFalse(result["data_verified"])
            self.assertFalse(result["net_trade_established"])
            self.assertFalse(result["causal_explanation_established"])
            self.assertIsNone(result["net_pnl"])


if __name__ == "__main__":
    unittest.main()
