"""An ONS capture keeps the exact bytes referenced by its numeric proofs."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.official_data import ons_inflation as ons
from backend.storage.sqlite_store import connect


class OnsSourceRetentionTests(unittest.TestCase):
    def test_capture_retains_response_bytes_for_every_numeric_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = root / "data/official_sources"
            sources.mkdir(parents=True)
            (root / "data/audits").mkdir()
            config = root / "macro.json"
            config.write_text(
                json.dumps(
                    {
                        "markets": [
                            {
                                "dimensions": {
                                    "inflation": {
                                        "indicators": [
                                            {"series_id": sid} for sid in ons.SERIES
                                        ]
                                    }
                                }
                            }
                        ]
                    }
                )
            )
            responses = {}
            for code, title in ons.SERIES.values():
                output = io.StringIO()
                writer = csv.writer(output)
                writer.writerows(
                    [
                        ("Title", title),
                        ("CDID", code),
                        ("Unit", "%"),
                        ("Source dataset ID", "MM23"),
                        ("Release date", "21-10-2026"),
                        ("Next release", "18-11-2026"),
                        ("PreUnit", ""),
                        ("Important notes", ""),
                    ]
                )
                writer.writerows(
                    (f"2025 {month}", "3.3")
                    for month in ("AUG", "SEP", "OCT", "NOV", "DEC")
                )
                writer.writerows(
                    (f"2026 {month}", "3.3")
                    for month in (
                        "JAN",
                        "FEB",
                        "MAR",
                        "APR",
                        "MAY",
                        "JUN",
                        "JUL",
                        "AUG",
                    )
                )
                responses[code.lower()] = output.getvalue().encode()
            countries = root / "markets"
            with connect(countries / "market_uk.sqlite3") as conn:
                conn.execute(
                    """CREATE TABLE macro_release_vintages(
                    series_id TEXT,reference_period TEXT,release_vintage TEXT,
                    value REAL,unit TEXT,source TEXT,source_url TEXT,received_at TEXT)"""
                )

            def response(*_, params, **__):
                code = params["uri"].split("/")[-2]
                return SimpleNamespace(
                    content=responses[code], raise_for_status=lambda: None
                )

            destination = sources / "ons_inflation_latest.json"
            with (
                patch.object(ons, "ROOT", root),
                patch.object(ons, "COUNTRY_DIR", countries),
                patch.object(ons, "MACRO_DETAIL_PATH", config),
                patch.object(ons, "DESTINATION", destination),
                patch.object(ons.requests, "get", side_effect=response),
            ):
                ons.capture()
            evidence = json.loads(destination.read_text())
            retained = {
                hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sources.glob("*.csv")
            }
            self.assertEqual(len(retained), 4)
            self.assertTrue(
                all(
                    row["response_sha256"] in retained
                    for row in evidence["observations"]
                )
            )
