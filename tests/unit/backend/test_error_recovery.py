"""Failure recovery must explain errors and safely repeat uncertain operations."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend.api import http_server as api
from backend.market import bloomberg_client as client
from backend.market import bloomberg_parallels as bridge
from backend.market import daily_refresh
from backend.storage.sqlite_store import SHARED_DB, connect, init_databases, new_id


def handler(path="/api/trade-sheets", payload=None, key=None):
    value = api.ApiHandler.__new__(api.ApiHandler)
    value.command = "POST"
    value.path = path
    body = json.dumps(payload or {}).encode()
    value.headers = {"Content-Length": str(len(body))}
    if key:
        value.headers["X-Idempotency-Key"] = key
    value._request_payload = payload or {}
    value.rfile = io.BytesIO(body)
    value.wfile = io.BytesIO()
    value._headers = lambda status: setattr(value, "response_status", status)
    return value


class HttpRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def test_busy_refresh_identifies_active_job_without_starting_another_worker(self):
        job = client.create_job("incremental")
        daily_refresh.begin_run(job)
        daily_refresh.update_run_message(job, "正在更新 Bloomberg 市場資料")
        value = handler(
            "/api/refresh",
            {"confirm": True, "include_data": False, "include_brokers": True},
            new_id("waiting-refresh"),
        )
        self.assertTrue(daily_refresh.LOCK.acquire(blocking=False))
        try:
            with (
                patch.object(api, "persist_runtime_documents"),
                patch.object(api.threading, "Thread") as thread,
            ):
                value.do_POST()
            self.assertEqual(value.response_status, 409)
            response = json.loads(value.wfile.getvalue())
            self.assertEqual(response["code"], "refresh_busy")
            self.assertEqual(response["job_id"], job)
            self.assertIn("Bloomberg", response["message"])
            thread.assert_not_called()
            self.assertTrue(daily_refresh.LOCK.locked())
        finally:
            daily_refresh.LOCK.release()
            with connect(SHARED_DB) as conn:
                conn.execute("DELETE FROM daily_refresh_runs WHERE job_id=?", (job,))
                conn.execute("DELETE FROM refresh_jobs WHERE id=?", (job,))

    def test_busy_refresh_without_receipt_is_a_conflict_without_fake_job(self):
        value = handler("/api/refresh", {"confirm": True})
        with (
            patch.object(daily_refresh, "LOCK") as lock,
            patch.object(api, "persist_runtime_documents"),
            patch.object(api.threading, "Thread") as thread,
            patch.object(api, "connect") as connection,
        ):
            lock.acquire.return_value = False
            connection.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
            value.do_POST()
        self.assertEqual(value.response_status, 409)
        self.assertIsNone(json.loads(value.wfile.getvalue())["job_id"])
        lock.release.assert_not_called()
        thread.assert_not_called()

    def test_refresh_progress_includes_actual_bloomberg_batch(self):
        job = client.create_job("incremental")
        daily_refresh.begin_run(job)
        daily_refresh.update_run_message(job, "正在更新 Bloomberg 市場資料")
        client.update_job(job, "running", 0.5, "Fetching DE cash")
        value = handler("/api/refresh/" + job)
        value.command = "GET"
        try:
            value.do_GET()
            self.assertEqual(value.response_status, 200)
            response = json.loads(value.wfile.getvalue())
            self.assertEqual(response["status"], "running")
            self.assertIn("Bloomberg", response["message"])
            self.assertIn("Fetching DE cash", response["message"])
        finally:
            with connect(SHARED_DB) as conn:
                conn.execute("DELETE FROM daily_refresh_runs WHERE job_id=?", (job,))
                conn.execute("DELETE FROM refresh_jobs WHERE id=?", (job,))

    def test_error_response_never_repeats_failing_persistence(self):
        value = handler("/api/products/refresh")
        with patch.object(
            api, "persist_runtime_documents", side_effect=OSError("disk full")
        ) as persist:
            value.do_POST()
        self.assertEqual(value.response_status, 422)
        self.assertIn("confirm", json.loads(value.wfile.getvalue())["error"])
        persist.assert_not_called()

    def test_storage_failure_returns_json_then_same_key_retry_replays_one_write(self):
        title = new_id("test-write")
        key = new_id("retry")
        payload = {"title": title}
        first = handler(payload=payload, key=key)
        with patch.object(
            api, "persist_runtime_documents", side_effect=OSError("disk full")
        ):
            first.do_POST()
        self.assertEqual(first.response_status, 500)
        error = json.loads(first.wfile.getvalue())
        self.assertEqual(error["code"], "storage_failed")
        self.assertIn("disk full", error["error"])
        self.assertIn("可能已保存", error["error"])
        second = handler(payload=payload, key=key)
        with patch.object(api, "persist_runtime_documents"):
            second.do_POST()
        self.assertEqual(second.response_status, 200)
        with connect(SHARED_DB) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM trade_sheets WHERE title=?", (title,)
                ).fetchone()[0],
                1,
            )

    def test_concurrent_same_key_commits_only_once_and_rejects_changed_payload(self):
        key, title = new_id("concurrent"), new_id("title")
        values = [handler(payload={"title": title}, key=key) for _ in range(2)]
        with (
            patch.object(api, "persist_runtime_documents"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            list(pool.map(lambda value: value.do_POST(), values))
        self.assertEqual(
            json.loads(values[0].wfile.getvalue())["id"],
            json.loads(values[1].wfile.getvalue())["id"],
        )
        with connect(SHARED_DB) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM trade_sheets WHERE title=?", (title,)
                ).fetchone()[0],
                1,
            )
        different = handler(payload={"title": title + " changed"}, key=key)
        with patch.object(api, "persist_runtime_documents"):
            different.do_POST()
        self.assertEqual(different.response_status, 409)

    def test_idempotency_record_failure_rolls_back_mutation(self):
        key, title = new_id("rollback"), new_id("title")
        with connect(SHARED_DB) as conn:
            conn.execute(
                f"CREATE TRIGGER fail_replay BEFORE INSERT ON idempotency_keys WHEN NEW.key='{key}' BEGIN SELECT RAISE(ABORT, 'replay storage failed'); END"
            )
        try:
            value = handler(payload={"title": title}, key=key)
            with patch.object(api, "persist_runtime_documents"):
                value.do_POST()
            self.assertEqual(value.response_status, 500)
            with connect(SHARED_DB) as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT COUNT(*) FROM trade_sheets WHERE title=?", (title,)
                    ).fetchone()[0],
                    0,
                )
        finally:
            with connect(SHARED_DB) as conn:
                conn.execute("DROP TRIGGER fail_replay")

    def test_non_object_json_is_a_clear_client_error(self):
        value = handler()
        value.rfile = io.BytesIO(b"[]")
        value.headers["Content-Length"] = "2"
        value.do_POST()
        self.assertEqual(value.response_status, 400)
        self.assertIn("物件", json.loads(value.wfile.getvalue())["error"])

    def test_same_json_in_different_order_replays_and_product_dispatch_runs_once(self):
        key = new_id("dispatch")
        first = handler("/api/products/refresh", {"confirm": True, "unused": 1}, key)
        second = handler("/api/products/refresh", {"unused": 1, "confirm": True}, key)
        with (
            patch.object(api, "persist_runtime_documents"),
            patch.object(api.threading, "Thread") as thread,
        ):
            first.do_POST()
            second.do_POST()
        self.assertEqual(first.response_status, 202)
        self.assertEqual(second.response_status, 200)
        self.assertEqual(
            json.loads(first.wfile.getvalue()), json.loads(second.wfile.getvalue())
        )
        thread.assert_called_once()


class ConnectionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, client, "_reconnect_status", None)
        self.addCleanup(setattr, client, "_reconnect_time", 0)
        client._reconnect_status = None

    def test_reconnect_returns_immediately_deduplicates_then_exposes_failure_and_retry(
        self,
    ):
        started, finish, completed = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        real_status = client.connection_status
        calls = []

        def probe(*args, force=False):
            self.assertTrue(force)
            calls.append(force)
            started.set()
            self.assertTrue(finish.wait(2))
            return {
                "connected": False,
                "message": "Windows suspended",
                "errors": ["Windows suspended"],
            }

        real_finish = client._finish_reconnect

        def tracked_finish(*args):
            try:
                real_finish(*args)
            finally:
                completed.set()

        with (
            patch.object(client, "_probe_connection_status", side_effect=probe),
            patch.object(client, "_finish_reconnect", side_effect=tracked_finish),
            patch.object(api, "persist_runtime_documents") as persist,
        ):
            first = handler("/api/connection/reconnect")
            first.do_POST()
            self.assertEqual(first.response_status, 202)
            self.assertTrue(
                json.loads(first.wfile.getvalue())["connection"]["checking"]
            )
            self.assertTrue(started.wait(1))
            self.assertTrue(client.request_reconnect()["checking"])
            self.assertEqual(len(calls), 1)
            persist.assert_not_called()
            finish.set()
            self.assertTrue(completed.wait(2))
        self.assertIn("suspended", real_status()["message"])
        self.assertFalse(real_status()["checking"])
        with patch.object(
            client,
            "_probe_connection_status",
            return_value={"connected": True, "message": "ready"},
        ):
            client._finish_reconnect()
        self.assertTrue(real_status()["connected"])

    def test_unexpected_probe_error_is_terminal_and_retryable(self):
        with patch.object(
            client,
            "_probe_connection_status",
            side_effect=RuntimeError("SDK unavailable"),
        ):
            client._finish_reconnect()
        self.assertFalse(client._reconnect_status["checking"])
        self.assertIn("SDK unavailable", client._reconnect_status["message"])

    def test_old_parallels_background_probe_cannot_overwrite_forced_result(self):
        with (
            patch.object(bridge, "_status_generation", 2),
            patch.object(bridge, "_status_cache", None),
            patch.object(bridge, "_probe_status", return_value={"connected": False}),
        ):
            bridge._refresh_status({}, ("old", "dll"), 1)
            self.assertIsNone(bridge._status_cache)

    def test_new_forced_failure_replaces_cached_success_and_old_probe_cannot_overwrite(
        self,
    ):
        started, finish = threading.Event(), threading.Event()

        def probe(*args, force=False):
            if threading.current_thread() is not threading.main_thread():
                started.set()
                self.assertTrue(finish.wait(2))
                return {"connected": True, "message": "old success"}
            return {"connected": False, "message": "new disconnection"}

        with patch.object(client, "_probe_connection_status", side_effect=probe):
            old = threading.Thread(target=lambda: client.connection_status(force=True))
            old.start()
            self.assertTrue(started.wait(1))
            self.assertFalse(client.connection_status(force=True)["connected"])
            finish.set()
            old.join(2)
            self.assertFalse(old.is_alive())
        self.assertFalse(client.connection_status()["connected"])
        self.assertEqual(client.connection_status()["message"], "new disconnection")


class RefreshRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def test_restart_terminates_orphan_products_but_preserves_terminal_results(self):
        products = {}
        for status in ("queued", "running", "success", "partial", "offline", "failed"):
            job = client.create_job("products")
            client.update_job(job, status, 0, status)
            products[status] = job
        daily_refresh.recover_interrupted_runs()
        with connect(SHARED_DB) as conn:
            for previous, job in products.items():
                row = conn.execute(
                    "SELECT status,message FROM refresh_jobs WHERE id=?", (job,)
                ).fetchone()
                self.assertEqual(
                    row["status"],
                    "failed" if previous in {"queued", "running"} else previous,
                )
                if previous in {"queued", "running"}:
                    self.assertIn("重啟", row["message"])

    def test_same_day_failure_retains_reason_and_manual_retry_reaches_provider(self):
        from backend.storage.sqlite_store import get_country_instruments

        item = next(i for i in get_country_instruments() if i["country"] == "US")
        dates = {"start_override": "2097-01-01", "end_override": "2097-01-02"}
        with patch.object(
            client,
            "_historical_rows",
            side_effect=RuntimeError("Terminal disconnected"),
        ):
            self.assertEqual(
                client.fetch_batch("US", [item], "retry_test", **dates)["status"],
                "failed",
            )
        with patch.object(
            client,
            "_historical_rows",
            return_value=[{"ticker": item["ticker"], "date": "2097-01-01", "value": 5}],
        ) as fetch:
            blocked = client.fetch_batch("US", [item], "retry_test", **dates)
            self.assertEqual(blocked["status"], "blocked_after_failure")
            self.assertIn("Terminal disconnected", blocked["message"])
            self.assertTrue(blocked["retryable"])
            fetch.assert_not_called()
            self.assertEqual(
                client.fetch_batch(
                    "US", [item], "retry_test", retry_failed=True, **dates
                )["status"],
                "success",
            )
            fetch.assert_called_once()

    def test_daily_summary_keeps_market_and_broker_failure_causes(self):
        job = client.create_job("incremental")
        daily_refresh.begin_run(job)
        self.assertTrue(daily_refresh.LOCK.acquire(blocking=False))

        def fail_market(job_id, payload):
            client.update_job(job_id, "failed", 1, "SDK session failed")

        with (
            patch.object(daily_refresh, "snapshot", return_value={}),
            patch.object(daily_refresh, "check_quality_delta", return_value={}),
            patch.object(daily_refresh, "record_snapshot", return_value=0),
            patch.object(daily_refresh, "report_change_counts", return_value={}),
        ):
            daily_refresh.execute_refresh(
                job,
                {"include_data": True, "include_macro": False, "include_brokers": True},
                fail_market,
                lambda: {"summary": {}},
                lambda: {
                    "status": "error",
                    "message": "Broker session expired",
                    "results": [],
                },
            )
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT status,message,result_json FROM refresh_jobs WHERE id=?", (job,)
            ).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertIn("SDK session failed", row["message"])
        self.assertIn("Broker session expired", row["message"])
        self.assertNotIn("更新完成", row["message"])
        self.assertEqual(len(json.loads(row["result_json"])["issues"]), 2)
