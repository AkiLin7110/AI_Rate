"""A daily receipt batch shares proof checks without relaxing row validation."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.market import daily_refresh as refresh
from backend.storage.sqlite_store import connect


class DailyReceiptSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.shared = root / "shared.sqlite3"
        self.countries = root / "markets"
        for name, value in (
            ("SHARED_DB", self.shared),
            ("COUNTRY_DIR", self.countries),
        ):
            replacement = patch.object(refresh, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)
        refresh.ensure_schema()
        with connect(self.shared) as conn:
            conn.execute(
                "CREATE TABLE refresh_jobs(id TEXT,status TEXT,result_json TEXT)"
            )
        with connect(self.countries / "market_uk.sqlite3") as conn:
            conn.execute("""CREATE TABLE macro_release_vintages(
                series_id TEXT,reference_period TEXT,release_vintage TEXT,
                value REAL,unit TEXT,source_url TEXT)""")
        self.day = "2095-01-02"

    def receipts(self, count=136):
        checks = {}
        for index in range(count):
            series = f"TEST_{index}"
            value = index + 1
            source = f"https://www.ons.gov.uk/test/{index}"
            item = dict(
                kind="macro",
                country="UK",
                entity_key=f"macro:{series}:2026-11",
                period="2026-11",
                source_url=source,
                display=f"{value:g} %",
                change_type="new",
                label=series,
            )
            checks[("UK", series, "2026-11", "2026-11-06")] = (value, "%", source)
            with connect(self.shared) as conn:
                conn.execute(
                    "INSERT INTO daily_refresh_items VALUES(?,?,?,?,?,?,?)",
                    (
                        "batch",
                        self.day,
                        self.day + "T00:00:00Z",
                        "UK",
                        item["entity_key"],
                        "new",
                        json.dumps(item),
                    ),
                )
            with connect(self.countries / "market_uk.sqlite3") as conn:
                conn.execute(
                    "INSERT INTO macro_release_vintages VALUES(?,?,?,?,?,?)",
                    (series, "2026-11", "2026-11-06", value, "%", source),
                )
        return checks

    def test_large_batch_loads_verified_snapshot_once(self):
        checks = self.receipts()
        with patch.object(
            refresh,
            "verified_checks_snapshot",
            side_effect=[checks, AssertionError("Proof snapshot scanned again")],
        ) as snapshot:
            result = refresh.today_updates(self.day)
        snapshot.assert_called_once_with()
        self.assertEqual(len(result["items"]), 136)
        self.assertEqual(result["counts"]["new"], 136)

    def test_empty_proof_snapshot_is_reused_and_rejects_all_receipts(self):
        self.receipts(3)
        with patch.object(
            refresh, "verified_checks_snapshot", return_value={}
        ) as snapshot:
            result = refresh.today_updates(self.day)
        snapshot.assert_called_once_with()
        self.assertEqual(result["items"], [])

    def test_refresh_quality_batch_also_loads_snapshot_once(self):
        checks = self.receipts(3)
        with connect(self.shared) as conn:
            payloads = conn.execute(
                "SELECT payload_json FROM daily_refresh_items"
            ).fetchall()
        after = {}
        for index, row in enumerate(payloads):
            item = dict(json.loads(row["payload_json"]), fingerprint=f"receipt-{index}")
            after[(item["country"], item["entity_key"])] = item
        with patch.object(
            refresh,
            "verified_checks_snapshot",
            side_effect=[checks, AssertionError("Proof snapshot scanned again")],
        ) as snapshot:
            result = refresh.check_quality_delta("batch", {}, after)
        snapshot.assert_called_once_with()
        self.assertEqual(result["checked"], 3)
        self.assertEqual(result["failed"], 0)

    def test_next_request_rechecks_withdrawn_proof(self):
        checks = self.receipts(3)
        with patch.object(
            refresh, "verified_checks_snapshot", side_effect=[checks, {}]
        ) as snapshot:
            first = refresh.today_updates(self.day)
            second = refresh.today_updates(self.day)
        self.assertEqual(snapshot.call_count, 2)
        self.assertEqual(len(first["items"]), 3)
        self.assertEqual(second["items"], [])

    def test_snapshot_reuse_still_rejects_changed_value_unit_and_source(self):
        checks = self.receipts(4)
        with connect(self.countries / "market_uk.sqlite3") as conn:
            conn.execute(
                "UPDATE macro_release_vintages SET value=99 WHERE series_id='TEST_0'"
            )
            conn.execute(
                "UPDATE macro_release_vintages SET unit='index' WHERE series_id='TEST_1'"
            )
            conn.execute(
                "UPDATE macro_release_vintages SET source_url='https://example.com' WHERE series_id='TEST_2'"
            )
        with patch.object(
            refresh, "verified_checks_snapshot", return_value=checks
        ) as snapshot:
            result = refresh.today_updates(self.day)
        snapshot.assert_called_once_with()
        self.assertEqual(
            [item["entity_key"] for item in result["items"]], ["macro:TEST_3:2026-11"]
        )

    def test_empty_batch_skips_verified_snapshot(self):
        with patch.object(refresh, "verified_checks_snapshot") as snapshot:
            self.assertEqual(refresh.today_updates(self.day)["items"], [])
        snapshot.assert_not_called()
