"""Exercise the public workbook reader without making network requests."""

import struct
import unittest
from datetime import date
from unittest.mock import patch

from backend.market import term_premium as acm

TODAY = date(2026, 12, 11)


def record(kind, value=b""):
    return struct.pack("<HH", kind, len(value)) + value


def workbook(days, *, offset=0, missing=False):
    # Minimal BIFF8 fixture. Split a date between SST and CONTINUE.
    names = (
        ["DATE"]
        + [
            f"{field}{n:02d}"
            for field in ("ACMY", "ACMTP", "ACMRNY")
            for n in range(1, 11)
        ]
        + days
    )
    sst = struct.pack("<II", len(names), len(names)) + b"".join(
        struct.pack("<HB", len(name), 0) + name.encode("ascii") for name in names
    )
    start = record(0x0809)
    end = record(0x0A)
    labels = record(0x00FC, sst[:-3]) + record(0x003C, b"\x00" + sst[-3:])
    title = b"\0\0\x09\0ACM Daily"
    position = len(start) + len(labels) + len(end) + len(title) + 8
    book = start + record(0x85, struct.pack("<I", position) + title) + labels + end
    book += start + record(0x200, struct.pack("<IIHHH", 0, len(days) + 1, 0, 31, 0))
    for i in range(31):
        book += record(0x00FD, struct.pack("<HHHI", 0, i, 0, i))
    for row in range(1, len(days) + 1):
        book += record(0x00FD, struct.pack("<HHHI", row, 0, 0, 30 + row))
        for col, v in enumerate([4.0 + offset] * 10 + [-0.25] * 10 + [4.25] * 10, 1):
            if missing and col == 3:
                continue
            book += record(0x0203, struct.pack("<HHHd", row, col, 0, v))
    book += end
    header = bytearray(512)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<HHH", header, 26, 3, 65534, 9)
    count = (len(book) + 511) // 512
    struct.pack_into("<I", header, 48, count)
    directory = bytearray(512)
    directory[:18] = "Workbook\0".encode("utf-16le")
    directory[66] = 2
    struct.pack_into("<IQ", directory, 116, 0, len(book))
    return header + book.ljust(count * 512, b"\x00") + directory


class TermPremiumTest(unittest.TestCase):
    def test_daily_only_with_three_columns_per_tenor_and_five_year_window(self):
        raw = workbook(["10-Dec-2021", "11-Dec-2021", "10-Dec-2026"])
        payload = acm._parse(raw, TODAY)
        self.assertEqual(payload["asOf"], "2026-12-10")
        self.assertEqual(
            [row["date"] for row in payload["rows"]], ["2021-12-11", "2026-12-10"]
        )
        row = payload["rows"][-1]
        self.assertEqual(row["fitted"], [4] * 10)
        self.assertEqual(row["premium"], [-0.25] * 10)
        self.assertEqual(row["expected"], [4.25] * 10)

    def test_missing_headers_cells_corrupt_stream_or_inconsistent_rate(self):
        ok = workbook(["10-Dec-2026"])
        for bad in (
            b"<html></html>",
            ok[:1200],
            ok.replace(b"ACM Daily", b"ACM Wrong"),
            ok.replace(b"ACMTP01", b"ACMTP02"),
            workbook(["10-Dec-2026"], missing=True),
            workbook(["10-Dec-2026"], offset=0.1),
            workbook(["10-Dec-2026"], offset=float("nan")),
        ):
            with self.assertRaises(ValueError):
                acm._parse(bad, TODAY)

    def test_future_unordered_or_duplicate_dates_are_rejected(self):
        for days in [
            ["12-Dec-2026"],
            ["09-Dec-2026"] * 2,
            ["10-Dec-2026", "09-Dec-2026"],
        ]:
            with self.assertRaises(ValueError):
                acm._parse(workbook(days), TODAY)

    def test_short_or_oversized_response_cannot_replace_valid_history(self):
        with patch.object(acm.requests, "get") as get:
            response = get.return_value.__enter__.return_value
            response.iter_content.return_value = [workbook(["09-Dec-2026"])]
            with self.assertRaisesRegex(ValueError, "日資料不足"):
                acm.fetch()
            with patch.object(acm, "_LIMIT", 256):
                with self.assertRaisesRegex(ValueError, "超出上限"):
                    acm.fetch()
            response.raise_for_status.assert_called()
