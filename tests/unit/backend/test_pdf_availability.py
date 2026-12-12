from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfWriter

from backend.research import pdf_validation
from backend.research.pdf_validation import report_pdf_available


def pdf_bytes():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class ReportPdfAvailabilityTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # Non-ASCII folder names match the Windows and Mac project location.
        self.folder = Path(self.temp.name) / "永豐研報"
        self.folder.mkdir()
        self.path = self.folder / "report.pdf"
        self.path.write_bytes(pdf_bytes())
        # Never write the real runtime cache from tests.
        cache = patch.object(
            pdf_validation, "_CACHE_PATH", self.folder / "report_pdf_checks.json"
        )
        cache.start()
        self.addCleanup(cache.stop)
        self.addCleanup(self.cancel_pending_save)

    def tearDown(self):
        self.temp.cleanup()

    def cancel_pending_save(self):
        timer = pdf_validation._save_timer
        if timer:
            timer.cancel()
        pdf_validation._save_timer = None

    def restart(self):
        """Forget in-memory results as a new API process would."""
        self.cancel_pending_save()
        pdf_validation._AVAILABILITY.clear()
        pdf_validation._DIGESTS.clear()
        pdf_validation._cache_loaded = False

    def checks(self):
        return patch.object(
            pdf_validation,
            "report_pdf_matches",
            wraps=pdf_validation.report_pdf_matches,
        )

    def test_unchanged_file_is_checked_once(self):
        with self.checks() as check:
            self.assertTrue(report_pdf_available(self.path, "report.pdf"))
            self.assertTrue(report_pdf_available(self.path, "report.pdf"))
        self.assertEqual(check.call_count, 1)

    def test_replaced_file_is_checked_again(self):
        self.assertTrue(report_pdf_available(self.path, "report.pdf"))
        before = self.path.stat().st_mtime_ns
        self.path.write_bytes(b"not a pdf")
        # Windows timestamps can be coarse; move mtime explicitly.
        os.utime(self.path, ns=(before + 2_000_000_000, before + 2_000_000_000))
        self.assertFalse(report_pdf_available(self.path, "report.pdf"))

    def test_missing_file_is_unavailable(self):
        self.assertFalse(report_pdf_available(self.folder / "gone.pdf", "gone.pdf"))

    def test_parallel_listings_share_one_check(self):
        results = []
        with self.checks() as check:
            threads = [
                threading.Thread(
                    target=lambda: results.append(
                        report_pdf_available(self.path, "report.pdf")
                    )
                )
                for _ in range(4)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(results, [True] * 4)
        self.assertEqual(check.call_count, 1)

    def test_results_survive_restart_without_reparsing(self):
        self.restart()
        self.assertTrue(report_pdf_available(self.path, "report.pdf"))
        digest = pdf_validation.report_pdf_digest(self.path)
        pdf_validation._save_cache()
        self.restart()
        with (
            self.checks() as check,
            patch.object(
                pdf_validation.hashlib,
                "sha256",
                side_effect=AssertionError("re-hashed"),
            ),
        ):
            self.assertTrue(report_pdf_available(self.path, "report.pdf"))
            self.assertEqual(pdf_validation.report_pdf_digest(self.path), digest)
        check.assert_not_called()

    def test_saved_result_for_replaced_file_is_rechecked(self):
        self.restart()
        self.assertTrue(report_pdf_available(self.path, "report.pdf"))
        pdf_validation._save_cache()
        self.restart()
        before = self.path.stat().st_mtime_ns
        self.path.write_bytes(b"not a pdf")
        os.utime(self.path, ns=(before + 2_000_000_000, before + 2_000_000_000))
        self.assertFalse(report_pdf_available(self.path, "report.pdf"))

    def test_aes_pdf_is_rechecked_when_crypto_support_is_added(self):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.encrypt("", algorithm="AES-256")
        with self.path.open("wb") as output:
            writer.write(output)
        signature = self.path.stat()
        cached_failure = {
            "available": [
                [
                    [str(self.path), self.path.name],
                    [signature.st_size, signature.st_mtime_ns, False],
                ]
            ],
        }
        for cache in (cached_failure, dict(cached_failure, pdf_aes_available=False)):
            with self.subTest(cache=cache):
                self.restart()
                pdf_validation._CACHE_PATH.write_text(
                    json.dumps(cache), encoding="utf-8"
                )
                self.assertTrue(report_pdf_available(self.path, self.path.name))

    def test_unreadable_cache_file_falls_back_to_checking(self):
        self.restart()
        pdf_validation._CACHE_PATH.write_text("{not json", encoding="utf-8")
        self.assertTrue(report_pdf_available(self.path, "report.pdf"))


if __name__ == "__main__":
    unittest.main()
