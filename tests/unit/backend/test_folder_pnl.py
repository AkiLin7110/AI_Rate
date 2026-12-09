"""Report snapshots keep cumulative periods, sources and parallel blocks distinct."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from backend.api.http_server import ApiHandler
from backend.workspace import folder_pnl


def write_report(
    folder,
    stamp,
    daily=10,
    monthly=100,
    yearly=1000,
    extra_book=False,
    include_holdings=False,
):
    """Small OOXML fixture with totals, trades and two side-by-side bond blocks."""
    ns = folder_pnl.NS["m"]
    sheets = {}
    sheets["Murex"] = {
        1: dict(
            zip(
                "ABCDEFG",
                (
                    "Closing Entity",
                    "Portfolio",
                    "Family",
                    "PL_TWD_DAILY",
                    "PL_TWD_MONTHLY",
                    "PL_TWD_YEARLY",
                    "PL_USD_YEARLY",
                ),
            )
        ),
        2: dict(A="BANK", B="Total BANK", C="Total BANK", D=999999, E=999999, F=999999),
        3: dict(A="BANK", B="BOOK", C="Total BOOK", D=daily, E=monthly, F=yearly),
        4: dict(A="BANK", B="BOOK", C="IRD", D=999999, E=999999, F=999999),
    }
    if extra_book:
        sheets["Murex"][5] = dict(A="BANK", B="OLD", C="Total OLD", D=7, E=7, F=7)
    serial = (date.fromisoformat(stamp) - date(1899, 12, 30)).days
    if include_holdings:
        sheets["Murex"][1].update(
            dict(
                H="Trade Number",
                I="Maturity",
                J="Status",
                K="Currency",
                L="Typology",
                M="Displayed label",
            )
        )
        for offset in range(18):
            sheets["Murex"][5 + offset] = dict(
                A="BANK",
                B="BOOK",
                C="IRD",
                D=0,
                E=0,
                F=0,
                H=10000 + offset,
                I=(
                    serial + 30 if offset < 15 else serial - 1 if offset == 15 else None
                ),
                J="DEAD" if offset == 16 else "LIVE",
                K="USD",
                L="Bond Future",
                M=f"Contract {offset}",
            )
    sheets["債券價格"] = {
        1: dict(
            B="GBP 債券\u00a0 (TWD)", C="BPV(USD)", H="USD 債券 (TWD)", I="BPV(USD)"
        ),
        2: dict(B=100, C=-5, G="USD 面額", H=0, I=0),
        3: dict(
            B=serial,
            C="Daily",
            D="Monthly",
            E="Yearly",
            H=serial,
            I="Daily",
            J="Monthly",
            K="Yearly",
        ),
        4: dict(B="利息收入", C=3, D=30, E=300, H="利息收入", I=4, J=40, K=400),
        5: dict(B="資金成本", C=-1, D=-10, E=-100, H="資金成本", I=-4, J=-40, K=-400),
        6: dict(B="sum", C=2, D=20, E=200, H="sum", I=0, J=0, K=0),
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{stamp.replace("-", "")}_mpl.xlsx'
    with ZipFile(path, "w") as z:
        workbook = ET.Element(f"{{{ns}}}workbook")
        sheet_nodes = ET.SubElement(workbook, f"{{{ns}}}sheets")
        relationships = ET.Element("Relationships")
        for index, (name, rows) in enumerate(sheets.items(), 1):
            rid = f"rId{index}"
            ET.SubElement(
                sheet_nodes,
                f"{{{ns}}}sheet",
                {
                    "name": name,
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id": rid,
                },
            )
            ET.SubElement(
                relationships,
                "Relationship",
                Id=rid,
                Target=f"worksheets/sheet{index}.xml",
            )
            worksheet = ET.Element(f"{{{ns}}}worksheet")
            data = ET.SubElement(worksheet, f"{{{ns}}}sheetData")
            for number, cells in rows.items():
                row = ET.SubElement(data, f"{{{ns}}}row", r=str(number))
                for column, value in cells.items():
                    cell = ET.SubElement(row, f"{{{ns}}}c", r=f"{column}{number}")
                    if isinstance(value, str):
                        cell.set("t", "inlineStr")
                        ET.SubElement(
                            ET.SubElement(cell, f"{{{ns}}}is"), f"{{{ns}}}t"
                        ).text = value
                    elif value is not None:
                        ET.SubElement(cell, f"{{{ns}}}v").text = str(value)
            z.writestr(f"xl/worksheets/sheet{index}.xml", ET.tostring(worksheet))
        z.writestr("xl/workbook.xml", ET.tostring(workbook))
        z.writestr("xl/_rels/workbook.xml.rels", ET.tostring(relationships))
    return path


class FolderPnlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / folder_pnl.FOLDER_NAME
        patched = patch.object(folder_pnl, "SOURCE_ROOT", self.root)
        patched.start()
        self.addCleanup(patched.stop)
        folder_pnl.read_report.cache_clear()

    def test_period_snapshots_and_book_totals_do_not_double_count(self):
        write_report(self.folder, "2026-12-04", daily=999, monthly=999)
        write_report(self.folder, "2026-12-07", daily=10, monthly=100)
        write_report(self.folder, "2026-12-08", daily=-2, monthly=98, yearly=1008)
        write_report(self.folder, "2026-12-09", daily=99999)
        result = folder_pnl.summary("2026-12-08")
        self.assertEqual(result["file_count"], 3)
        murex, bonds = result["reports"]
        self.assertEqual(murex["metrics"], dict(day=-2, week=8, month=98, year=1008))
        self.assertEqual(len(murex["rows"]), 1)
        self.assertEqual(murex["missing_weekdays"], [])
        self.assertEqual(bonds["metrics"], dict(day=2, week=4, month=20, year=200))
        self.assertEqual([r["day"] for r in bonds["rows"]], [2, 0])
        self.assertEqual(bonds["rows"][0]["components"][1]["day"], -1)

    def test_missing_date_is_labelled_and_week_keeps_disappeared_books(self):
        write_report(self.folder, "2026-12-07", extra_book=True)
        write_report(self.folder, "2026-12-08", daily=20)
        result = folder_pnl.summary("2026-12-09")
        self.assertEqual(result["as_of"], "2026-12-09")
        self.assertEqual(result["latest_data_date"], "2026-12-08")
        report = result["reports"][0]
        self.assertEqual(report["metrics"]["week"], 37)
        old = next(r for r in report["rows"] if r["id"] == "BANK/OLD")
        self.assertIsNone(old["day"])
        self.assertEqual(old["week"], 7)

    def test_empty_folder_missing_weekday_and_refresh_after_replacement(self):
        self.assertEqual(folder_pnl.summary("2026-12-08")["reports"], [])
        write_report(self.folder, "2026-12-08", daily=0)
        first = folder_pnl.summary("2026-12-08")["reports"][0]
        self.assertEqual(first["missing_weekdays"], ["2026-12-07"])
        self.assertEqual(first["metrics"]["day"], 0)
        write_report(self.folder, "2026-12-08", daily=12345)
        second = folder_pnl.summary("2026-12-08")["reports"][0]
        self.assertEqual(second["metrics"]["day"], 12345)

    def test_missing_numeric_or_wrong_report_date_fails_visibly(self):
        path = write_report(self.folder, "2026-12-08", daily=None)
        with self.assertRaisesRegex(ValueError, "缺少有效數值"):
            folder_pnl.summary("2026-12-08")
        path.unlink()
        path = write_report(self.folder, "2026-12-08")
        path.rename(self.folder / "20261207_mpl.xlsx")
        result = folder_pnl.summary("2026-12-08")
        self.assertEqual(result["reports"][0]["metrics"]["day"], 10)
        self.assertIsNone(result["reports"][1]["metrics"]["day"])
        self.assertIn("與檔名", result["warnings"][0])

    def test_api_returns_folder_reports_and_validation_errors(self):
        write_report(self.folder, "2026-12-08")
        server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/positions/pnl/folder"
            with urlopen(url + "?as_of=2026-12-08") as response:
                data = json.load(response)
            self.assertEqual(data["reports"][0]["metrics"]["day"], 10)
            with self.assertRaises(HTTPError) as error:
                urlopen(url + "?as_of=invalid")
            self.assertEqual(error.exception.code, 422)
        finally:
            server.shutdown()
            server.server_close()

    def test_missing_bond_subtotal_does_not_reuse_the_next_currency_block(self):
        serial = (date(2026, 12, 8) - date(1899, 12, 30)).days
        rows = {
            1: dict(B="GBP 債券 (TWD)"),
            3: dict(B=serial, C="Daily", D="Monthly", E="Yearly"),
            4: dict(B="利息收入", C=3, D=30, E=300),
            14: dict(B="AUD 債券 (TWD)"),
            16: dict(B=serial, C="Daily", D="Monthly", E="Yearly"),
            25: dict(B="sum", C=9, D=90, E=900),
        }
        with self.assertRaisesRegex(ValueError, "GBP 債券 缺少 sum"):
            folder_pnl.bond_rows({"債券價格": rows}, "2026-12-08")
        with self.assertRaisesRegex(ValueError, "日期須為"):
            folder_pnl.summary("")

    def test_stale_bond_sheet_is_excluded_from_week_without_hiding_murex(self):
        write_report(self.folder, "2026-12-07")
        path = write_report(self.folder, "2026-12-08", daily=20)
        path.rename(self.folder / "20261209_mpl.xlsx")
        result = folder_pnl.summary("2026-12-09")
        murex, bonds = result["reports"]
        self.assertEqual(murex["metrics"]["day"], 20)
        self.assertEqual(murex["metrics"]["week"], 30)
        self.assertIsNone(bonds["metrics"]["day"])
        self.assertIsNone(bonds["metrics"]["month"])
        self.assertEqual(bonds["metrics"]["week"], 2)
        self.assertEqual(bonds["week_dates"], ["2026-12-07"])
        self.assertEqual(bonds["missing_weekdays"], ["2026-12-08", "2026-12-09"])
        self.assertIn("2026-12-08", result["warnings"][0])


if __name__ == "__main__":
    unittest.main()
