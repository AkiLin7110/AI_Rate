"""Immutable project sources, disposable runtime files and portable databases."""

import os
from pathlib import Path

SOURCE_ROOT = Path(
    os.environ.get("RATES_PROJECT_ROOT", Path(__file__).resolve().parents[1])
).resolve()
RUNTIME_DIR = SOURCE_ROOT / ".runtime"
ROOT = Path(os.environ.get("RATES_WORKSPACE", RUNTIME_DIR / "workspace")).resolve()
DATABASE_DIR = Path(
    os.environ.get("RATES_DATABASE_DIRECTORY", SOURCE_ROOT / "data")
).resolve()
DATA_DIR = Path(os.environ.get("RATES_DATA_DIR", ROOT / "data")).resolve()
COUNTRY_DIR = DATABASE_DIR / "markets"
SHARED_DB = DATABASE_DIR / "rates_workspace.sqlite3"
