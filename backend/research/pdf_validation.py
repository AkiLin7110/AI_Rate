"""Reject a confirmed misassigned PDF, including renamed download copies."""

import hashlib
import threading
from pathlib import Path

RETAIL_FORECAST_SHA256 = (
    "4f98e49a824eb755d7fa425d7cedaa2acfdd90bc1249c9cc15d85c2fd0865410"
)
RETAIL_FORECAST_FILENAME = (
    "Barclays_Data_Science_and_Applied_AI_UK_July_Retail_Sales_Forecast.pdf"
)


def report_pdf_matches(path: Path, expected_filename: str) -> bool:
    if not path.is_file():
        return False
    content = path.read_bytes()
    if not content.startswith(b"%PDF-"):
        return False
    if hashlib.sha256(content).hexdigest() in {
        "1eae847664a808397f08614fdf77dd4fd3fac34a36d678c6a916bcf8b0e5a83a",
        "d93c5dfcb8573adc0611d08c80b7f07b56b925dd20ff0a6f5cf3cb9a3543601a",
        "a2243710990020f2a8b8c74f51948d33f9b9b38ba694cc626311de512c161602",
    }:
        return False
    # Legacy generated digests are not broker originals. These markers are
    # emitted uncompressed by the old local report generator.
    if b"EXECUTIVE SUMMARY & CORE THESIS" in content and b"Official Portal:" in content:
        return False
    # This document was copied under five other brokers' filenames. File size
    # and a PDF header alone cannot establish that it belongs to that report.
    if hashlib.sha256(content).hexdigest() == RETAIL_FORECAST_SHA256:
        return (
            expected_filename == RETAIL_FORECAST_FILENAME
            or expected_filename.startswith("download-barclays-")
            or expected_filename == RETAIL_FORECAST_SHA256 + ".pdf"
        )
    return True


_AVAILABILITY: dict[tuple[str, str], tuple[int, int, bool]] = {}
_AVAILABILITY_LOCK = threading.Lock()


def report_pdf_available(path: Path, expected_filename: str) -> bool:
    """Original PDF with readable pages; cached until the file size or mtime changes.

    Report listings check every stored PDF. Re-reading and parsing hundreds of
    files on each request made the library exceed the dashboard timeout.
    """
    try:
        stat = path.stat()
    except OSError:
        return False
    key = (str(path), expected_filename)
    signature = (stat.st_size, stat.st_mtime_ns)
    # Concurrent page loads wait for one check instead of parsing the same file twice.
    with _AVAILABILITY_LOCK:
        cached = _AVAILABILITY.get(key)
        if cached and cached[:2] == signature:
            return cached[2]
        available = False
        if report_pdf_matches(path, expected_filename):
            from pypdf import PdfReader

            try:
                available = len(PdfReader(str(path), strict=False).pages) > 0
            except Exception:
                pass
        _AVAILABILITY[key] = (*signature, available)
        return available


_DIGESTS: dict[str, tuple[int, int, str]] = {}


def report_pdf_digest(path: Path) -> str:
    """SHA-256 of a stored PDF; cached until the file size or mtime changes."""
    stat = path.stat()
    signature = (stat.st_size, stat.st_mtime_ns)
    with _AVAILABILITY_LOCK:
        cached = _DIGESTS.get(str(path))
        if cached and cached[:2] == signature:
            return cached[2]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _DIGESTS[str(path)] = (*signature, digest)
        return digest
