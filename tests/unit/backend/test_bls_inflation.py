from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.official_data import bls_inflation as importer
from backend.official_data.bls_inflation import SERIES, parse
from backend.storage.sqlite_store import ROOT


class InflationTests(unittest.TestCase):
    def test_cpi_only_refresh_preserves_ppi_and_prior_vintages(self):
        originals = {
            sid: (
                ROOT / f"data/official_sources/bls_{official_id}_20260927.json"
            ).read_bytes()
            for sid, official_id in SERIES.items()
        }
        previous = json.loads(importer.DESTINATION.read_text())
        ppi = [
            row
            for row in previous["observations"]
            if row["series_id"] == "PPI_US_FINAL"
        ]

        class Response:
            def __init__(self, sid):
                self.content = originals[sid]

            def raise_for_status(self):
                pass

            def json(self):
                return json.loads(self.content)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data/audits").mkdir(parents=True)
            evidence = root / "evidence.json"
            evidence.write_text(json.dumps(previous))
            config = root / "config.json"
            config.write_text(
                json.dumps(
                    {
                        "markets": [
                            {
                                "dimensions": {
                                    "inflation": {
                                        "indicators": [
                                            {"series_id": sid} for sid in SERIES
                                        ]
                                    }
                                }
                            }
                        ]
                    }
                )
            )
            db_path = root / "market_us.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "CREATE TABLE macro_release_vintages (series_id TEXT,reference_period TEXT,release_vintage TEXT,value REAL,unit TEXT,source TEXT,source_url TEXT,received_at TEXT,PRIMARY KEY(series_id,reference_period,release_vintage))"
                )
                conn.execute(
                    "INSERT INTO macro_release_vintages VALUES ('CPI_US_ALL','2026-08','2020-01-01',1,'% y/y','prior','old','old')"
                )
                conn.execute(
                    "INSERT INTO macro_release_vintages VALUES ('PPI_US_FINAL','2026-08','2020-01-01',999,'% y/y','prior','old','old')"
                )
            with (
                patch.object(importer, "ROOT", root),
                patch.object(importer, "COUNTRY_DIR", root),
                patch.object(importer, "DESTINATION", evidence),
                patch.object(importer, "MACRO_DETAIL_PATH", config),
                patch.object(
                    importer.requests,
                    "get",
                    side_effect=[Response("CPI_US_ALL"), Response("CPI_US_CORE")],
                ) as fetch,
                patch.object(importer, "retain_response") as retain,
            ):
                result = importer.capture(series_ids=("CPI_US_ALL", "CPI_US_CORE"))
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(retain.call_count, 2)
            self.assertEqual(result["verified"], 24)
            updated = json.loads(evidence.read_text())
            self.assertEqual(
                [
                    {k: v for k, v in row.items() if k != "captured_at"}
                    for row in updated["observations"]
                    if row["series_id"] == "PPI_US_FINAL"
                ],
                [{k: v for k, v in row.items() if k != "captured_at"} for row in ppi],
            )
            self.assertEqual(updated["captured_at"][-6:], "+08:00")
            self.assertEqual(len(list(root.glob("bls_inflation_archive_*.json"))), 1)
            with sqlite3.connect(db_path) as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT value FROM macro_release_vintages WHERE series_id='PPI_US_FINAL'"
                    ).fetchone()[0],
                    999,
                )
                self.assertEqual(
                    conn.execute(
                        "SELECT value FROM macro_release_vintages WHERE series_id='CPI_US_ALL' AND release_vintage='2020-01-01'"
                    ).fetchone()[0],
                    1,
                )

    def test_missing_official_month_is_not_filled(self):
        for local_id, official_id in SERIES.items():
            content = (
                ROOT / f"data/official_sources/bls_{official_id}_20260927.json"
            ).read_bytes()
            rows = parse(
                json.loads(content), local_id, official_id, "2026-09-27", content
            )
            self.assertEqual(len(rows), 13 if local_id == "PPI_US_FINAL" else 12)
            if local_id != "PPI_US_FINAL":
                self.assertFalse(any(row["period"] == "2025-10" for row in rows))
            self.assertTrue(
                all(row["current_index"] and row["prior_year_index"] for row in rows)
            )

    def test_wrong_bls_series_is_rejected(self):
        content = (
            ROOT / "data/official_sources/bls_CUUR0000SA0_20260927.json"
        ).read_bytes()
        with self.assertRaisesRegex(ValueError, "Unexpected BLS"):
            parse(
                json.loads(content),
                "CPI_US_CORE",
                "CUUR0000SA0L1E",
                "2026-09-27",
                content,
            )
