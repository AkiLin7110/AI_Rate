"""Reject a confirmed misassigned PDF, including renamed download copies."""

import hashlib
import json
import os
import threading
from importlib.util import find_spec
from pathlib import Path

from backend.settings import RUNTIME_DIR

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
_DIGESTS: dict[str, tuple[int, int, str]] = {}

# Results survive API restarts: re-parsing every stored PDF on the first
# dashboard load after a restart exceeded the request timeouts.
_CACHE_PATH = RUNTIME_DIR / "cache" / "report_pdf_checks.json"
_PDF_AES_AVAILABLE = find_spec("cryptography") is not None
_cache_loaded = False
_save_timer: threading.Timer | None = None


def _load_cache() -> None:
    """Merge saved results once; callers hold _AVAILABILITY_LOCK."""
    global _cache_loaded
    if _cache_loaded:
        return
    _cache_loaded = True
    try:
        saved = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
        saved_aes = saved.get("pdf_aes_available")
        for key, value in saved.get("available", []):
            # Older caches include failures from before AES support was installed.
            if saved_aes == _PDF_AES_AVAILABLE or (saved_aes is None and value[2]):
                _AVAILABILITY.setdefault(tuple(key), tuple(value))
        for key, value in saved.get("digests", {}).items():
            _DIGESTS.setdefault(key, tuple(value))
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def _save_cache() -> None:
    global _save_timer
    with _AVAILABILITY_LOCK:
        _save_timer = None
        payload = {
            "pdf_aes_available": _PDF_AES_AVAILABLE,
            "available": [
                [list(key), list(value)]
                for key, value in _AVAILABILITY.items()
                if os.path.exists(key[0])
            ],
            "digests": {
                key: list(value)
                for key, value in _DIGESTS.items()
                if os.path.exists(key)
            },
        }
    temporary = _CACHE_PATH.with_suffix(".tmp")
    try:
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temporary, _CACHE_PATH)
    except OSError:
        pass


def _schedule_save() -> None:
    """Write new results within two seconds; callers hold _AVAILABILITY_LOCK."""
    global _save_timer
    if _save_timer is None:
        _save_timer = threading.Timer(2.0, _save_cache)
        _save_timer.daemon = True
        _save_timer.start()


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
        _load_cache()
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
        _schedule_save()
        return available


def report_pdf_digest(path: Path) -> str:
    """SHA-256 of a stored PDF; cached until the file size or mtime changes."""
    stat = path.stat()
    signature = (stat.st_size, stat.st_mtime_ns)
    with _AVAILABILITY_LOCK:
        _load_cache()
        cached = _DIGESTS.get(str(path))
        if cached and cached[:2] == signature:
            return cached[2]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _DIGESTS[str(path)] = (*signature, digest)
        _schedule_save()
        return digest
