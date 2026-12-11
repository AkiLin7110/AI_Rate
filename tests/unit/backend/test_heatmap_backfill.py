"""Reviewed values must reproduce raw bytes; importing keeps prior vintages."""

import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend.official_data import heatmap_backfill as importer


class HeatmapBackfillTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        folder = self.root / "data/official_sources"
        folder.mkdir(parents=True)
        self.content = b'{"primary":"fixture"}'
        self.digest = hashlib.sha256(self.content).hexdigest()
        self.artifact = f"data/official_sources/raw_{self.digest}.json"
        (self.root / self.artifact).write_bytes(self.content)
        self.row = dict(
            country="UK",
            series_id="UK_WAGES",
            period="2026-09",
            release_vintage="2026-11-17",
            value=3.5,
            unit="% y/y",
            source="ONS KAI9",
            source_url="https://www.ons.gov.uk/example/data",
            definition="Regular pay",
            response_sha256=self.digest,
            verified_at="2026-12-11",
            version_label="發布版本",
        )
        self.evidence = dict(
            schema_version=1,
            as_of="2026-12-11",
            observations=[{**self.row, "source_artifact": self.artifact}],
        )
        self.addCleanup(patch.stopall)
        patch.object(importer, "ROOT", self.root).start()
        self.decoder = patch.object(
            importer.heatmap_ons, "decode", return_value=[self.row]
        ).start()

    def test_replay_compares_all_reviewed_fields_with_exact_retained_bytes(self):
        importer.validate_reviewed_evidence(self.evidence)
        self.decoder.assert_called_once_with(
            self.content, "UK_WAGES", self.row["source_url"], date(2026, 12, 11)
        )
        for field, value in [
            ("value", 99),
            ("period", "2026-10"),
            ("definition", "Other measure"),
            ("country", "DE"),
        ]:
            evidence = copy.deepcopy(self.evidence)
            evidence["observations"][0][field] = value
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "disagree"),
            ):
                importer.validate_reviewed_evidence(evidence)

    def test_changed_or_missing_raw_source_and_duplicate_rows_are_rejected(self):
        path = self.root / self.artifact
        path.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "digest"):
            importer.validate_reviewed_evidence(self.evidence)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            importer.validate_reviewed_evidence(self.evidence)
        path.write_bytes(self.content)
        self.evidence["observations"] *= 2
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            importer.validate_reviewed_evidence(self.evidence)

    def test_primary_artifact_cannot_escape_evidence_store(self):
        outside = self.root / "other.json"
        outside.write_bytes(self.content)
        self.evidence["observations"][0]["source_artifact"] = str(outside)
        with self.assertRaisesRegex(ValueError, "outside"):
            importer.validate_reviewed_evidence(self.evidence)

    def test_publish_is_idempotent_and_retains_earlier_release_versions(self):
        markets = self.root / "markets"
        markets.mkdir()
        patch.object(importer, "COUNTRY_DIR", markets).start()
        path = markets / "market_uk.sqlite3"
        with sqlite3.connect(path) as conn:
            conn.execute("""CREATE TABLE macro_release_vintages
                (series_id TEXT,reference_period TEXT,release_vintage TEXT,value REAL,
                unit TEXT,source TEXT,source_url TEXT,received_at TEXT,
                PRIMARY KEY(series_id,reference_period,release_vintage))""")
            conn.execute(
                "INSERT INTO macro_release_vintages VALUES(?,?,?,?,?,?,?,?)",
                (
                    "UK_WAGES",
                    "2026-09",
                    "2026-10-20",
                    3.6,
                    "% y/y",
                    "ONS",
                    "old",
                    "old",
                ),
            )
        rows = self.evidence["observations"]
        importer.publish(rows, date(2026, 12, 11), "first")
        result = importer.publish(rows, date(2026, 12, 11), "second")
        self.assertEqual(result["observations"], 1)
        with sqlite3.connect(path) as conn:
            stored = conn.execute(
                "SELECT release_vintage,value FROM macro_release_vintages ORDER BY release_vintage"
            ).fetchall()
        self.assertEqual(stored, [("2026-10-20", 3.6), ("2026-11-17", 3.5)])
        manifest = json.loads((self.root / result["manifests"][0]).read_text())
        importer.validate_reviewed_evidence(manifest)
        self.assertEqual(
            len(
                json.loads(
                    (
                        self.root / "data/audits/heatmap_before_second_uk.json"
                    ).read_text()
                )["old_rows"]
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
