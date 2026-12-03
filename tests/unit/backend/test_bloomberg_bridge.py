"""Transport, failure and storage contracts; never contact a live Terminal."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import base64
import gzip
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.market import bloomberg_client as client
from backend.market import bloomberg_parallels as bridge
from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    connect,
    get_country_instruments,
    init_databases,
)


class ParallelsTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"RATES_TESTING": "0"})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.executable = patch.object(
            bridge.shutil, "which", return_value="/usr/local/bin/prlctl"
        )
        self.executable.start()
        self.addCleanup(self.executable.stop)
        self.config = {
            "vm": "Windows 11",
            "dll_path": r"C:\blp\API\Office Tools\Bloomberglp.Blpapi.dll",
        }
        bridge._status_cache = None
        bridge._probe_key = None
        self.addCleanup(setattr, bridge, "_status_cache", None)
        self.addCleanup(setattr, bridge, "_probe_key", None)

    def response(self, **overrides):
        value = {"version": 1, "ok": True, "rows": [], **overrides}
        return subprocess.CompletedProcess(
            [], 0, ("RATES_BBG_JSON:" + json.dumps(value)).encode(), b""
        )

    def test_request_is_encoded_data_and_fits_guest_command_limit(self):
        malicious = "X'; Write-Host INJECTED; # Index"
        with patch.object(
            bridge.subprocess, "run", return_value=self.response()
        ) as run:
            bridge._execute("history", self.config, tickers=[malicious])
        command = run.call_args.args[0]
        self.assertEqual(
            command[1:6],
            ["exec", "Windows 11", "--current-user", "powershell.exe", "-NoProfile"],
        )
        self.assertLess(sum(len(arg) + 1 for arg in command), 8191)
        self.assertNotIn("shell", run.call_args.kwargs)
        self.assertEqual(
            command[command.index("-NonInteractive") + 1 : -2],
            ["-WindowStyle", "Hidden"],
        )
        self.assertEqual(command[-2], "-Command")
        self.assertTrue(command[-1].startswith('"') and command[-1].endswith('"'))
        loader = command[-1][1:-1]
        compressed = re.search(r"FromBase64String\('([^']+)'\)", loader)[1]
        worker = gzip.decompress(base64.b64decode(compressed)).decode()
        payload = re.search(r"payloadBase64='([^']+)'", worker)[1]
        self.assertEqual(json.loads(base64.b64decode(payload))["tickers"], [malicious])
        self.assertNotIn(malicious, worker)

    def test_offline_timeout_malformed_and_api_errors_are_failures(self):
        cases = [
            subprocess.CompletedProcess([], 1, b"Guest is suspended", b""),
            subprocess.CompletedProcess([], 0, b"RATES_BBG_JSON:broken", b""),
            self.response(ok=False, error="Security permission denied"),
            self.response(version=2),
        ]
        for result in cases:
            with (
                self.subTest(result=result),
                patch.object(bridge.subprocess, "run", return_value=result),
            ):
                with self.assertRaises(RuntimeError):
                    bridge._execute("status", self.config)
        with patch.object(
            bridge.subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 45)
        ):
            with self.assertRaisesRegex(RuntimeError, "逾時"):
                bridge._execute("status", self.config)

    def test_compact_history_preserves_payload_and_removes_only_whole_line_comments(
        self,
    ):
        arguments = dict(
            tickers=["EUR Curncy", "EUR1M Curncy"],
            field="PX_LAST",
            start="2020-01-01",
            end="2026-11-26",
            trading_days_only=True,
        )
        commands = []
        with patch.object(
            bridge.subprocess,
            "run",
            side_effect=lambda command, **kwargs: (
                commands.append(command) or self.response()
            ),
        ):
            bridge._execute("history", self.config, **arguments)
            bridge._execute("history", self.config, compact_worker=True, **arguments)
        decoded = []
        for command in commands:
            compressed = re.search(r"FromBase64String\('([^']+)'\)", command[-1])[1]
            decoded.append(gzip.decompress(base64.b64decode(compressed)).decode())
        for text in decoded:
            payload = re.search(r"payloadBase64='([^']+)'", text)[1]
            self.assertEqual(
                json.loads(base64.b64decode(payload))["start"], "2020-01-01"
            )
            self.assertNotIn("compact_worker", json.loads(base64.b64decode(payload)))
        self.assertLess(len(commands[1][-1]), len(commands[0][-1]) - 200)
        self.assertEqual(
            decoded[1].splitlines()[1:],
            [
                line
                for line in decoded[0].splitlines()[1:]
                if line.strip() and not line.lstrip().startswith("#")
            ],
        )

    def test_readiness_failure_is_reported_and_releases_worker_for_retry(self):
        message = "Bloomberg 工作階段初始化逾時（SessionStarted）"
        with patch.object(
            bridge.subprocess,
            "run",
            side_effect=[self.response(ok=False, error=message), self.response()],
        ) as run:
            with self.assertRaisesRegex(RuntimeError, "SessionStarted"):
                bridge._execute("status", self.config)
            self.assertTrue(bridge._execute("status", self.config)["ok"])
            self.assertEqual(run.call_count, 2)

    def test_history_host_deadline_includes_start_service_and_response_budgets(self):
        with patch.object(
            bridge.subprocess, "run", return_value=self.response()
        ) as run:
            bridge._execute("history", self.config)
            self.assertGreater(run.call_args.kwargs["timeout"], 20 + 10 + 60)

    def test_curve_batch_uses_readonly_worker_and_encoded_dated_payload(self):
        days = [f"2024-01-{day:02d}" for day in range(1, 30)]
        with patch.object(
            bridge.subprocess, "run", return_value=self.response()
        ) as run:
            bridge._execute(
                "curve_history",
                self.config,
                compact_worker=True,
                security="YCSW0527 Index",
                days=days,
            )
        command = run.call_args.args[0]
        compressed = re.search(r"FromBase64String\('([^']+)'\)", command[-1])[1]
        worker = gzip.decompress(base64.b64decode(compressed)).decode()
        payload = re.search(r"payloadBase64='([^']+)'", worker)[1]
        decoded = json.loads(base64.b64decode(payload))
        self.assertEqual(decoded["days"], days)
        self.assertIn("$m.CorrelationID.Value", worker)
        self.assertIn("INTEREST_RATE_CURVE_ANALYTICS", worker)
        self.assertIn("REFERENCE_DATE", worker)
        self.assertNotIn("HistoricalDataRequest", worker)
        self.assertLess(len(command[-1]), bridge._GUEST_COMMAND_LIMIT)

    def test_automated_tests_cannot_accidentally_contact_bloomberg(self):
        with (
            patch.dict(os.environ, {"RATES_TESTING": "1"}),
            patch.object(bridge.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "disabled"):
                bridge._execute("status", self.config)
            run.assert_not_called()

    def test_status_cache_force_retry_and_configuration_changes(self):
        with (
            patch.object(bridge, "configuration", return_value=self.config) as config,
            patch.object(bridge, "_execute", return_value=self.response()) as execute,
        ):
            self.assertTrue(bridge.connection_status(force=True)["connected"])
            bridge.connection_status()["packages"]["dotnet"] = False
            self.assertTrue(bridge.connection_status()["packages"]["dotnet"])
            self.assertEqual(execute.call_count, 1)
            bridge.connection_status(force=True)
            self.assertEqual(execute.call_count, 2)
            config.return_value = dict(self.config, vm="Other Windows")
            bridge.connection_status(force=True)
            self.assertEqual(execute.call_count, 3)
            execute.side_effect = RuntimeError("Windows suspended")
            status = bridge.connection_status(force=True)
            self.assertFalse(status["connected"])
            self.assertIn("suspended", status["message"])

    def test_status_probe_uses_short_command_without_weakening_readiness(self):
        commands = []

        def guest(command, **kwargs):
            commands.append(command)
            # Reproduce the guest's length-sensitive hang before the SDK starts.
            if len(command[-1]) > 3300:
                raise subprocess.TimeoutExpired("prlctl", kwargs["timeout"])
            return self.response()

        with patch.object(bridge.subprocess, "run", side_effect=guest):
            status = bridge._probe_status(self.config)
        self.assertTrue(status["connected"], status["message"])
        compressed = re.search(r"FromBase64String\('([^']+)'\)", commands[0][-1])[1]
        worker = gzip.decompress(base64.b64decode(compressed)).decode()
        self.assertIn("Wait-BbgReady 'SessionStarted'", worker)
        self.assertIn("Wait-BbgReady 'ServiceOpened'", worker)
        self.assertIn("RATES_BBG_JSON:", worker)
        payload = re.search(r"payloadBase64='([^']+)'", worker)[1]
        self.assertEqual(json.loads(base64.b64decode(payload))["operation"], "status")
        with patch.object(
            bridge.subprocess,
            "run",
            return_value=self.response(ok=False, error="SessionStarted timeout"),
        ):
            offline = bridge._probe_status(self.config)
        self.assertFalse(offline["connected"])
        self.assertIn("SessionStarted", offline["message"])

    def test_page_status_does_not_wait_on_guest_or_duplicate_probes(self):
        with (
            patch.object(bridge, "configuration", return_value=self.config),
            patch.object(bridge.threading, "Thread") as thread,
            patch.object(bridge, "_execute") as execute,
        ):
            first = bridge.connection_status()
            second = bridge.connection_status()
            self.assertTrue(first["checking"])
            self.assertFalse(first["connected"])
            self.assertEqual(second["message"], first["message"])
            thread.assert_called_once()
            execute.assert_not_called()

    def test_local_configuration_is_optional_and_invalid_settings_fail_closed(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(bridge, "RUNTIME_DIR", Path(directory)),
            patch.dict(os.environ, {}, clear=True),
        ):
            self.assertEqual(bridge.configuration()["vm"], "Windows 11")
            path = Path(directory) / "bloomberg.json"
            path.write_text(json.dumps({"vm": "Rates Windows"}))
            self.assertEqual(bridge.configuration()["vm"], "Rates Windows")
            with patch.dict(os.environ, {"RATES_BLOOMBERG_VM": "Override"}):
                self.assertEqual(bridge.configuration()["vm"], "Override")
            path.write_text("[]")
            self.assertFalse(bridge.connection_status()["connected"])

    def test_history_rejects_empty_partial_unrequested_or_invalid_rows(self):
        valid = {"ticker": "A Index", "date": "2026-01-02", "value": 4.5}
        cases = [
            [],
            [dict(valid, value=float("nan"))],
            [dict(valid, value=True)],
            [dict(valid, ticker="B Index")],
            [dict(valid, date="2025-01-01")],
        ]
        for rows in cases:
            with (
                self.subTest(rows=rows),
                patch.object(bridge, "_execute", return_value={"rows": rows}),
            ):
                with self.assertRaises(ValueError):
                    bridge.historical_rows(
                        ["A Index"], "PX_LAST", "2026-01-01", "2026-01-03"
                    )
        with patch.object(bridge, "_execute", return_value={"rows": [valid]}):
            with self.assertRaisesRegex(ValueError, "coverage"):
                bridge.historical_rows(
                    ["A Index", "B Index"], "PX_LAST", "2026-01-01", "2026-01-03"
                )
            self.assertEqual(
                bridge.historical_rows(
                    ["A Index"], "PX_LAST", "2026-01-01", "2026-01-03"
                ),
                [valid],
            )

    def test_reference_uses_small_worker_and_validates_rows(self):
        with patch.object(
            bridge.subprocess, "run", return_value=self.response(rows=[])
        ) as run:
            bridge._execute(
                "reference", self.config, securities=["A Index"], fields=["NAME"]
            )
        loader = run.call_args.args[0][-1][1:-1]
        compressed = re.search(r"FromBase64String\('([^']+)'\)", loader)[1]
        worker = gzip.decompress(base64.b64decode(compressed)).decode()
        self.assertIn("ReferenceDataRequest", worker)
        self.assertNotIn("HistoricalDataRequest", worker)
        good = {"security": "A Index", "fields": {"NAME": "x"}, "invalid": "BAD"}
        with patch.object(bridge, "_execute", return_value={"rows": [dict(good)]}):
            self.assertEqual(
                bridge.reference_rows(["A Index"], ["NAME", "BAD"])[0]["invalid"],
                ["BAD"],
            )
        for rows in ([dict(good, security="B Index")], [dict(good, fields=None)], None):
            with (
                self.subTest(rows=rows),
                patch.object(bridge, "_execute", return_value={"rows": rows}),
            ):
                with self.assertRaises(ValueError):
                    bridge.reference_rows(["A Index"], ["NAME"])

    def test_verification_worker_preserves_native_messages_and_encoded_overrides(self):
        with patch.object(
            bridge.subprocess,
            "run",
            return_value=self.response(messages=["NOT_APPLICABLE_TO_HIST_DATA"]),
        ) as run:
            r = bridge._execute(
                "reference_override",
                self.config,
                compact_worker=True,
                securities=["EUR Curncy"],
                fields=["SETTLE_DT"],
                overrides=[dict(fieldId="REFERENCE_DATE", value="20200316")],
            )
        self.assertEqual(r["messages"], ["NOT_APPLICABLE_TO_HIST_DATA"])
        compressed = re.search(
            r"FromBase64String\('([^']+)'\)", run.call_args.args[0][-1]
        )[1]
        worker = gzip.decompress(base64.b64decode(compressed)).decode()
        self.assertIn("FieldInfoRequest", worker)
        self.assertIn("$e.SetElement('fieldId'", worker)
        encoded = re.search(r"payloadBase64='([^']+)'", worker)[1]
        self.assertEqual(
            json.loads(base64.b64decode(encoded))["overrides"],
            [dict(fieldId="REFERENCE_DATE", value="20200316")],
        )

    def test_guest_command_over_measured_limit_fails_before_starting(self):
        many = [f"/buid/CO{index:09d}" for index in range(400)]
        with patch.object(bridge.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "command-line"):
                bridge._execute(
                    "reference", self.config, securities=many, fields=["NAME"]
                )
        run.assert_not_called()
        self.assertLessEqual(bridge._GUEST_COMMAND_LIMIT, 4000)


class NativeAndPersistenceTests(unittest.TestCase):
    def test_native_sdk_failure_does_not_report_an_open_socket_as_connected(self):
        fake = Mock()
        fake.Session.return_value.start.return_value = True
        fake.Session.return_value.openService.return_value = False
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(client.sys, "platform", "win32"),
            patch.dict("sys.modules", {"blpapi": fake, "xbbg": fake}),
            patch.object(client.socket, "create_connection"),
            patch.object(bridge, "_execute") as execute,
        ):
            self.assertFalse(client.connection_status()["connected"])
            fake.Session.return_value.stop.assert_called_once()
            execute.assert_not_called()

    def test_native_cleanup_exception_is_an_offline_status(self):
        fake = Mock()
        fake.Session.return_value.stop.side_effect = RuntimeError("cleanup failed")
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(client.sys, "platform", "win32"),
            patch.dict("sys.modules", {"blpapi": fake, "xbbg": fake}),
            patch.object(client.socket, "create_connection"),
        ):
            status = client.connection_status()
            self.assertFalse(status["connected"])
            self.assertIn("cleanup failed", status["errors"][-1])

    def test_native_dataframe_conversion_does_not_invoke_parallels(self):
        frame = Mock(empty=False, columns=["PX_LAST"])
        frame.iterrows.return_value = iter(
            [("2026-01-02", SimpleNamespace(iloc=[4.5]))]
        )
        blp = SimpleNamespace(bdh=Mock(return_value=frame))
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(client.sys, "platform", "win32"),
            patch.object(client, "_get_blp", return_value=blp),
            patch.object(bridge, "historical_rows") as remote,
        ):
            rows = client._historical_rows(
                ["A Index"], "PX_LAST", "2026-01-01", "2026-01-03"
            )
            self.assertEqual(
                rows, [{"ticker": "A INDEX", "date": "2026-01-02", "value": 4.5}]
            )
            self.assertEqual(blp.bdh.call_args.kwargs["Fill"], "P")
            remote.assert_not_called()

    def test_bridge_writes_local_database_once_and_failures_preserve_cache(self):
        init_databases()
        item = next(
            i for i in get_country_instruments() if i["country"] == "US" and i["active"]
        )
        rows = [{"ticker": item["ticker"], "date": "2098-01-02", "value": 95.5}]
        with (
            patch.object(client.sys, "platform", "darwin"),
            patch.object(bridge, "historical_rows", return_value=rows) as fetch,
            patch.object(client, "_get_blp") as native,
        ):
            args = ("US", [item], "bridge_unit_test")
            dates = {"start_override": "2098-01-02", "end_override": "2098-01-02"}
            first = client.fetch_batch(*args, **dates)
            self.assertEqual(first["status"], "success")
            self.assertEqual(first["rows"], 1)
            self.assertEqual(client.fetch_batch(*args, **dates)["status"], "cached")
            fetch.assert_called_once()
            native.assert_not_called()
            with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
                stored = conn.execute(
                    "SELECT value,source FROM observations WHERE series_id=? AND observation_date=?",
                    (item["series_id"], "2098-01-02"),
                ).fetchone()
            self.assertAlmostEqual(
                stored["value"],
                client._transform(95.5, item.get("transform", "identity")),
            )
            self.assertEqual(stored["source"], "bloomberg")
            fetch.side_effect = RuntimeError("Windows disconnected")
            failed = client.fetch_batch("US", [item], "bridge_failure_test", **dates)
            self.assertEqual(failed["status"], "failed")
            with connect(COUNTRY_DIR / "market_us.sqlite3") as conn:
                self.assertEqual(
                    conn.execute(
                        "SELECT value FROM observations WHERE series_id=? AND observation_date=?",
                        (item["series_id"], "2098-01-02"),
                    ).fetchone()[0],
                    stored["value"],
                )

    def test_offline_refresh_does_not_fetch_and_preserves_job_contract(self):
        with (
            patch.object(
                client, "connection_status", return_value={"connected": False}
            ) as status,
            patch.object(client, "update_job") as update,
            patch.object(client, "fetch_batch") as fetch,
        ):
            client.run_refresh("test-offline", {})
            status.assert_called_once_with(force=True)
            self.assertEqual(update.call_args.args[1], "offline")
            fetch.assert_not_called()
