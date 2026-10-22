"""ANZ must not cache or import interrupted PDF transfers."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from reportlab.pdfgen.canvas import Canvas

from integrations.brokers.anz import download_helpers as anz_common
from integrations.brokers.anz import report_downloader as manual_download


class Response:
    def __init__(self, data):
        self.data = data
        self.headers = {
            "content-type": "application/pdf",
            "content-length": str(len(data)),
        }
        self.status_code = 200
        self.url = "https://research.anz.com/report.pdf"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        yield from (
            self.data[i : i + chunk_size] for i in range(0, len(self.data), chunk_size)
        )


class AnzPdfDownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.destination = self.root / "NZ_Morning_Focus_ANZ_20260923.pdf"
        self.good = self.root / "good.pdf"
        canvas = Canvas(str(self.good))
        canvas.drawString(30, 700, "ANZ Research NZ Morning Focus")
        canvas.save()
        self.good_bytes = self.good.read_bytes()
        self.truncated = self.good_bytes[: len(self.good_bytes) // 2]

    def tearDown(self):
        self.tmp.cleanup()

    def test_truncated_download_retries_and_atomically_replaces(self):
        session = Mock()
        session.get.side_effect = [Response(self.truncated), Response(self.good_bytes)]
        result = anz_common.download_file(
            session, "https://research.anz.com/report.pdf", self.destination
        )
        self.assertTrue(result["is_pdf"])
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(self.destination.read_bytes(), self.good_bytes)
        self.assertFalse(list(self.root.glob("*.part")))

    def test_both_truncated_attempts_leave_no_cached_pdf(self):
        self.destination.write_bytes(self.good_bytes)
        session = Mock()
        session.get.side_effect = [Response(self.truncated), Response(self.truncated)]
        result = anz_common.download_file(
            session, "https://research.anz.com/report.pdf", self.destination
        )
        self.assertFalse(result["is_pdf"])
        self.assertEqual(self.destination.read_bytes(), self.good_bytes)
        self.assertFalse(list(self.root.glob("*.part")))

    def test_corrupt_manifest_entry_is_repaired(self):
        self.destination.write_bytes(self.truncated)
        key = "2026-09-23__NZ Morning Focus"
        manifest = {
            "downloaded": {key: {"path": str(self.destination), "source": None}}
        }
        match = {
            "title": "NZ Morning Focus",
            "href": "https://research.anz.com/report.pdf",
        }
        page = Mock(url="https://research.anz.com/all_research")

        def fetch(_context, _url, output_path, _referer):
            output_path.write_bytes(self.good_bytes)
            return True, {"is_pdf": True}

        with (
            patch.object(manual_download, "close_preview_modal"),
            patch.object(
                manual_download, "try_download_via_requests", side_effect=fetch
            ) as download,
        ):
            result = manual_download.process_one_match(
                Mock(),
                page,
                {"output_dir": str(self.root)},
                match,
                "2026-09-23",
                manifest,
                True,
                [],
            )
        self.assertEqual(result["status"], "downloaded")
        self.assertEqual(download.call_count, 1)
        self.assertEqual(self.destination.read_bytes(), self.good_bytes)
        self.assertEqual(manifest["downloaded"][key]["path"], str(self.destination))


if __name__ == "__main__":
    unittest.main()
