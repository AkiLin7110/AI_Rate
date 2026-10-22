"""Isolate persistent databases while using the disposable document cache for reading."""
from __future__ import annotations

import atexit
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(os.environ.get("RATES_WORKSPACE", Path(__file__).resolve().parents[2]))
SOURCE_ROOT = Path(os.environ.get("RATES_PROJECT_ROOT", PROJECT_ROOT))
_sandbox = None

def ensure_test_database() -> Path:
    global _sandbox
    if _sandbox is not None:
        return Path(_sandbox.name) / "data"
    if "backend.settings" in sys.modules:
        raise RuntimeError("Initialize test isolation before importing the backend")
    temporary_root = SOURCE_ROOT / ".runtime/tmp/tests"
    temporary_root.mkdir(parents=True, exist_ok=True)
    _sandbox = tempfile.TemporaryDirectory(prefix="rates-unit-", dir=temporary_root)
    atexit.register(_sandbox.cleanup)
    destination = Path(_sandbox.name) / "data"
    source = SOURCE_ROOT / "data"
    (destination / "markets").mkdir(parents=True)
    for original in [source / "rates_workspace.sqlite3", *(source / "markets").glob("*.sqlite3")]:
        if not original.is_file():
            raise FileNotFoundError(original)
        target = destination / original.relative_to(source)
        # A closed read-write connection folds SQLite WAL files back into the source.
        with closing(sqlite3.connect(original)) as connection, closing(sqlite3.connect(target)) as snapshot:
            connection.backup(snapshot)
    os.environ["RATES_DATABASE_DIRECTORY"] = str(destination)
    os.environ["RATES_TESTING"] = "1"
    return destination
