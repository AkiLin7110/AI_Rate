"""Verify point-in-time data entry without touching the live desk."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from unittest.mock import patch

from backend.market.desk_curves import curve_nodes
from backend.market.desk_inputs import change_records, records
from backend.storage.sqlite_store import SHARED_DB, connect, init_databases


class DeskInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def setUp(self):
        with connect(SHARED_DB) as conn:
            conn.execute("DELETE FROM desk_records")
        self.quote = dict(
            bank="UK",
            asOf="2025-09-11",
            meeting="2025-09-18",
            source="desk test",
            base=4,
            rate=3.85,
        )

    def update(self, kind, rows, action="save", revision=None):
        response, status = change_records(
            kind,
            dict(
                revision=revision or records(kind)["revision"], rows=rows, action=action
            ),
        )
        self.assertEqual(status, 200)
        return response

    def test_csv_preview_and_atomic_replacement(self):
        header = "\ufeffbank,asOf,meeting,rate,source\r\n"
        csv = header + 'UK,2025-09-11,2025-09-18,-0.25,"Desk, September"\r\n'
        revision = records("pricing")["revision"]
        preview, status = change_records(
            "pricing", dict(action="preview", csv=csv, revision=revision)
        )
        self.assertEqual((status, preview["replaced"]), (200, []))
        self.assertEqual(records("pricing")["rows"], [])
        self.assertEqual(preview["rows"][0]["source"], "Desk, September")
        self.assertEqual(preview["rows"][0]["rate"], -0.25)
        self.update("pricing", preview["rows"])
        second = self.update("pricing", [self.quote], "preview")
        self.assertEqual(second["replaced"], [0])
        saved = self.update("pricing", second["rows"])
        self.assertEqual(len(saved["rows"]), 1)
        self.assertIsNone(saved["rows"][0]["broker"])
        self.assertEqual(saved, records("pricing"))
        self.assertEqual(self.update("pricing", saved["rows"], "delete")["rows"], [])

    def test_stale_updates_and_deletes_cannot_overwrite_changes(self):
        old = records("pricing")["revision"]
        saved = self.update("pricing", [self.quote])
        for action in ("delete", "save"):
            _, status = change_records(
                "pricing", dict(revision=old, action=action, rows=saved["rows"])
            )
            self.assertEqual(status, 409)
        _, status = change_records(
            "pricing",
            dict(
                revision=saved["revision"],
                action="delete",
                rows=[{**self.quote, "rate": 0}],
            ),
        )
        self.assertEqual(status, 409)
        self.assertEqual(records("pricing"), saved)

    def test_invalid_import_does_not_leave_partial_rows(self):
        for extra in [
            {},
            {"bank": "FR"},
            {"asOf": "2025-10-01"},
            {"asOf": "2099-01-01"},
            {"source": " "},
            {"meeting": "2025-09-04"},
            {"meeting": "2025-10-02", "base": 2.0},
            {"unknown": 1},
            {"rate": "nan"},
            {"rate": "1,200"},
            {"desk": True},
            {"rate": None},
            {"meeting": "2025-09-31"},
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.update("pricing", [self.quote, {**self.quote, **extra}])
        for csv in ["bank,bank\nUS,US", "bank,asOf\nUS", "a,b\n1,2,3"]:
            with self.assertRaises(ValueError):
                change_records("pricing", dict(action="preview", csv=csv))
        self.assertEqual(records("pricing")["rows"], [])

    def test_only_pricing_accepts_desk_records(self):
        for kind in ("surprise", "unknown", None):
            with (
                self.subTest(kind=kind),
                self.assertRaisesRegex(ValueError, "央行定價"),
            ):
                records(kind)
            for action in ("preview", "save", "delete"):
                with (
                    self.subTest(kind=kind, action=action),
                    self.assertRaisesRegex(ValueError, "央行定價"),
                ):
                    change_records(kind, {"action": action, "rows": [self.quote]})
        self.assertEqual(records("pricing")["rows"], [])

    def test_legacy_surprise_rows_stay_untouched(self):
        legacy = ("surprise", "legacy", '{"indicator":"CPI"}', "2025-09-11")
        with connect(SHARED_DB) as conn:
            conn.execute(
                "INSERT INTO desk_records(kind,record_key,data,updated_at) VALUES(?,?,?,?)",
                legacy,
            )
        self.assertEqual(records("pricing")["rows"], [])
        saved = self.update("pricing", [self.quote])
        self.assertEqual(len(saved["rows"]), 1)
        self.update("pricing", saved["rows"], "delete")
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT kind,record_key,data,updated_at FROM desk_records WHERE kind='surprise'"
            ).fetchone()
        self.assertEqual(tuple(row), legacy)

    def test_curve_endpoint_excludes_other_products_and_future_points(self):
        rows = {
            "PRODUCT_US_GOVT_2Y": [
                dict(
                    observation_date=d, value=v, received_at="time", source_run_id="abc"
                )
                for d, v in [
                    ("2025-01-04", 4),
                    ("2025-01-02", 0),
                    ("2099-01-01", 1),
                    ("2025-01-03", float("nan")),
                ]
            ]
        }
        with patch(
            "backend.market.desk_curves.load_product_histories", return_value=rows
        ):
            data = curve_nodes()
        items = data["items"]
        self.assertEqual(len(items), 72)
        self.assertEqual({r["asset_class"] for r in items}, {"cash", "irs"})
        self.assertEqual(
            next(r["history"] for r in items if r["series_id"] == "PRODUCT_US_GOVT_2Y"),
            [{"date": "2025-01-02", "value": 0}, {"date": "2025-01-04", "value": 4}],
        )
