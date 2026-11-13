"""Reversible deletion excludes every valuation source without destroying history."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api import http_server as api
from backend.storage import sqlite_store as store
from backend.workspace import position_bbg as bbg
from backend.workspace import position_deletion as removal
from backend.workspace import position_executions as fills
from backend.workspace import position_groups as groups
from backend.workspace import position_pnl as pnl
from tests.unit.backend import test_position_groups as fixtures


class PositionDeletionTests(unittest.TestCase):
    create = fixtures.CurveTests.create
    position = fixtures.CurveTests.position
    fill = fixtures.CurveTests.fill

    @classmethod
    def setUpClass(cls):
        fixtures.CurveTests.setUpClass.__func__(cls)

    def setUp(self):
        fixtures.CurveTests.setUp(self)
        p = patch.object(removal, "SHARED_DB", self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_closed_delete_restore_preserves_group_fills_and_all_pnl(self):
        self.fill(self.long, "open", 4, 1000, fees=2)
        self.fill(self.long, "close", 4.1, 1000, day="2026-11-03", fees=3)
        for position, value in ((self.long, 100), (self.short, -40)):
            pnl.record_pnl(
                dict(
                    position_id=position["id"],
                    pnl_date="2026-11-03",
                    realized=value,
                    unrealized_change=0,
                )
            )
        before = store.get_position(self.long["id"])
        self.assertEqual(pnl.pnl_summary("2026-11-03", "USD")["day"]["net_pnl"], 60)
        response, status = removal.set_deleted(self.long["id"], True)
        self.assertEqual(status, 200)
        self.assertTrue(response["item"]["deleted_at"])
        self.assertFalse(store.get_position(self.long["id"]))
        self.assertEqual(
            [p["id"] for p in store.list_positions(None)], [self.short["id"]]
        )
        self.assertEqual(
            [p["id"] for p in store.list_positions("deleted")], [self.long["id"]]
        )
        self.assertEqual(pnl.pnl_summary("2026-11-03", "USD")["day"]["net_pnl"], -40)
        manual = groups.overview("2026-11-03", "manual")["items"][0]
        self.assertEqual([p["id"] for p in manual["legs"]], [self.short["id"]])
        self.assertEqual(manual["amounts"][0]["metrics"]["lifetime"]["value"], -40)
        bbg_report = bbg.summary("2026-11-03", "USD")
        self.assertEqual(
            [p["position_id"] for p in bbg_report["positions"]], [self.short["id"]]
        )
        with self.assertRaises(ValueError):
            bbg.spec_for(store.get_position(self.long["id"], include_deleted=True))
        _, status = removal.set_deleted(self.long["id"], False)
        self.assertEqual(status, 200)
        after = store.get_position(self.long["id"])
        for field in before:
            if field not in ("updated_at", "deleted_at"):
                self.assertEqual(after[field], before[field], field)
        self.assertEqual(after["status"], "closed")
        self.assertEqual(pnl.pnl_summary("2026-11-03", "USD")["day"]["net_pnl"], 60)
        with store.connect(self.path) as conn:
            self.assertEqual(len(fills.records(conn, self.long["id"])), 2)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM position_pnl_entries").fetchone()[0],
                2,
            )
        self.assertAlmostEqual(
            next(
                p
                for p in bbg.summary("2026-11-03", "USD")["positions"]
                if p["position_id"] == self.long["id"]
            )["lifetime"],
            -10005,
        )

    def test_tombstone_blocks_upsert_csv_manual_pnl_and_group_assignment(self):
        removal.set_deleted(self.long["id"], True)
        for payload in (
            {**self.long, "entry_price": 9},
            dict(external_position_id="L1", deleted_at=None),
        ):
            with store.connect(self.path) as conn:
                with self.assertRaises(ValueError):
                    store.insert_position(conn, payload)
        text = "external_position_id,book,country,currency,ticker,asset_class,entry_price\nL1,Test,US,USD,L1,bond,4\n"
        preview = api.parse_positions_csv(text)
        self.assertTrue(preview["errors"])
        self.assertEqual(preview["summary"]["valid"], 0)
        with self.assertRaises(ValueError):
            pnl.record_pnl(
                dict(
                    position_id=self.long["id"],
                    pnl_date="2026-11-03",
                    realized=1,
                    unrealized_change=0,
                )
            )
        self.assertTrue(
            pnl.import_pnl(
                dict(
                    csv_text="external_position_id,pnl_date,realized,unrealized_change\nL1,2026-11-03,1,0\n"
                )
            )["errors"]
        )
        with store.connect(self.path) as conn:
            with self.assertRaises(ValueError):
                groups.create(conn, dict(name="wrong", position_ids=[self.long["id"]]))
        self.assertTrue(
            store.get_position(self.long["id"], include_deleted=True)["deleted_at"]
        )

    def test_deleted_parent_blocks_fill_save_void_and_keeps_empty_group(self):
        opening = self.fill(self.long, "open", 4, 1000)["item"]
        removal.set_deleted(self.long["id"], True)
        with self.assertRaises(ValueError):
            self.fill(self.long, "add", 4.1, 100, time="10:00")
        with self.assertRaises(ValueError):
            fills.void(opening["id"])
        removal.set_deleted(self.short["id"], True)
        item = groups.overview("2026-11-03", "manual")["items"][0]
        self.assertEqual(item["status"], "empty")
        self.assertEqual(item["legs"], [])
        removal.set_deleted(self.long["id"], False)
        self.assertEqual(store.get_position(self.long["id"])["status"], "active")
        with store.connect(self.path) as conn:
            self.assertEqual(len(fills.records(conn, self.long["id"])), 1)

    def test_stale_edit_cannot_modify_deleted_position(self):
        stale = store.get_position(self.long["id"])
        removal.set_deleted(self.long["id"], True)
        with store.connect(self.path) as conn:
            with self.assertRaises(ValueError):
                store.insert_position(conn, {**stale, "entry_price": 9})
        saved = store.get_position(self.long["id"], include_deleted=True)
        self.assertEqual(saved["entry_price"], 4)
        self.assertTrue(saved["deleted_at"])
        ungrouped = self.position("unassigned", 1, group=False)
        removal.set_deleted(ungrouped["id"], True)
        with store.connect(self.path) as conn:
            with self.assertRaises(ValueError):
                store.insert_position(
                    conn,
                    {**ungrouped, "external_position_id": "renamed-after-deletion"},
                )
        self.assertEqual(len(store.list_positions(None)), 1)

    def test_late_bbg_job_skips_deleted_parent(self):
        def fetch(*args, **kwargs):
            removal.set_deleted(self.long["id"], True)
            return [dict(ticker="TEST Curncy", date="2026-11-03", value=4.1)]

        with (
            patch.object(bbg, "connection_status", return_value=dict(connected=True)),
            patch.object(bbg, "_historical_rows", side_effect=fetch),
            patch.object(bbg, "update_job") as update,
        ):
            bbg.run_refresh("test-job", dict(as_of="2026-11-03"))
        with store.connect(self.path) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM position_bbg_valuations WHERE position_id=?",
                    (self.long["id"],),
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM position_bbg_valuations WHERE position_id=?",
                    (self.short["id"],),
                ).fetchone()[0],
                1,
            )
        self.assertEqual(update.call_args.args[1], "partial")

    def start_api(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), api.ApiHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}/api"

    def call(self, path, payload=None, method=None, key=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-Idempotency-Key"] = key
        req = Request(
            self.base + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers,
            method=method or ("POST" if payload is not None else "GET"),
        )
        try:
            with urlopen(req) as r:
                return r.status, json.load(r)
        except HTTPError as r:
            return r.code, json.load(r)

    def test_browser_preflight_allows_delete_with_idempotency_header(self):
        self.start_api()
        origin = "http://localhost:7110"
        req = Request(
            self.base + "/positions/" + self.long["id"],
            method="OPTIONS",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "DELETE",
                "Access-Control-Request-Headers": "content-type,x-idempotency-key",
            },
        )
        with urlopen(req, timeout=5) as response:
            self.assertEqual(response.status, 204)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
            self.assertIn(
                "DELETE", response.headers["Access-Control-Allow-Methods"].split(",")
            )
            self.assertIn(
                "x-idempotency-key",
                response.headers["Access-Control-Allow-Headers"].lower(),
            )

    def test_api_delete_restore_retries_and_archived_edits(self):
        self.start_api()
        path = "/positions/" + self.long["id"]
        self.assertEqual(self.call(path, {}, "DELETE", "delete-once")[0], 200)
        self.assertEqual(self.call(path, {}, "DELETE", "delete-once")[0], 200)
        self.assertEqual(
            self.call("/positions?status=all")[1]["items"][0]["id"], self.short["id"]
        )
        self.assertEqual(len(self.call("/positions?status=deleted")[1]["items"]), 1)
        self.assertEqual(self.call(path, {"entry_price": 9}, "PATCH")[0], 404)
        self.assertEqual(self.call("/positions", self.long)[0], 422)
        self.assertEqual(
            self.call("/position-executions?position_id=" + self.long["id"])[0], 404
        )
        self.assertEqual(self.call(path + "/restore", {}, key="restore-once")[0], 200)
        self.assertEqual(self.call(path, {}, "DELETE", "delete-once")[0], 200)
        self.assertTrue(store.get_position(self.long["id"]))
        self.assertEqual(store.get_position(self.long["id"])["status"], "active")
        self.assertEqual(self.call("/positions/missing", {}, "DELETE")[0], 404)
        self.assertEqual(self.call("/positions/missing/restore", {})[0], 404)

    def test_deleted_conversion_keeps_original_plan_links(self):
        self.start_api()
        # The conversion fixture needs the existing trade-sheet schema as well.
        fixtures_store = store
        # Copy just its DDL from the isolated migrated schema, never production data.
        from backend.settings import SHARED_DB as source_db

        with fixtures_store.connect(source_db) as source:
            ddl = source.execute(
                "SELECT sql FROM sqlite_schema WHERE name='trade_sheets'"
            ).fetchone()[0]
        with store.connect(self.path) as conn:
            conn.execute(ddl)
        leg = dict(
            country="US",
            currency="USD",
            asset_class="bond",
            ticker="Curve test",
            tenor="5Y",
            direction=1,
            entry_price=4,
            notional=1000,
        )
        _, plan = self.call(
            "/trade-sheets",
            dict(
                title="Deletion conversion", manual_legs=[leg, {**leg, "direction": -1}]
            ),
        )
        path = "/trade-sheets/" + plan["id"] + "/positions"
        status, result = self.call(path, {})
        self.assertEqual(status, 201)
        original = [p["id"] for p in result["items"]]
        for pid in original:
            self.assertEqual(self.call("/positions/" + pid, {}, "DELETE")[0], 200)
        self.assertEqual(self.call(path, {})[0], 409)
        self.assertEqual(
            {p["id"] for p in self.call("/positions?status=deleted")[1]["items"]},
            set(original),
        )
