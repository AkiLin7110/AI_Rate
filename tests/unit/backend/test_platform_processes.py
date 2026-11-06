"""Platform-specific operations are selected without requiring a live Bloomberg API."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend import processes
from backend.market import bloomberg_client

ROOT = Path(__file__).resolve().parents[3]
# A script file, not -c: only then does a failed Playwright start reproduce the
# shutdown abort caused by a watcher blocked inside sys.stdin.
WATCHED_CHILD = """import sys, time
sys.path.insert(0, sys.argv[1])
from backend.processes import exit_when_parent_closes_stdin
exit_when_parent_closes_stdin()
if sys.argv[2] == "wait":
    time.sleep(30)
if sys.argv[2] == "playwright":
    from playwright._impl import _transport
    from playwright.sync_api import sync_playwright
    missing = sys.argv[1] + "/missing-playwright-node"
    _transport.compute_driver_executable = lambda: (missing, missing)
    with sync_playwright():
        pass
"""


class PlatformProcessTests(unittest.TestCase):
    def test_windows_uses_taskkill_tree_and_never_killpg(self):
        process = Mock(pid=1234)
        process.poll.return_value = None
        with (
            patch.object(processes.os, "name", "nt"),
            patch.object(processes.subprocess, "run") as run,
            patch.object(processes.os, "killpg", create=True) as killpg,
        ):
            processes.terminate_process_tree(process, force=True)
            self.assertEqual(
                run.call_args.args[0], ["taskkill", "/PID", "1234", "/T", "/F"]
            )
            killpg.assert_not_called()
            self.assertEqual(
                processes.process_group_options(), {"creationflags": 0x200}
            )

    def test_completed_process_is_not_terminated(self):
        process = Mock()
        process.poll.return_value = 0
        with patch.object(processes.subprocess, "run") as run:
            processes.terminate_process_tree(process)
        run.assert_not_called()
        process.kill.assert_not_called()

    def watched_child(self, mode):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        script = Path(folder.name) / "watched_child.py"
        script.write_text(WATCHED_CHILD, encoding="utf-8")
        # Own process group: the child's cleanup must never reach the test runner.
        return subprocess.Popen(
            [sys.executable, str(script), str(ROOT), mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            **processes.process_group_options(),
        )

    def test_worker_exits_when_parent_closes_stdin(self):
        child = self.watched_child("wait")
        child.stdin.close()
        self.assertNotEqual(child.wait(timeout=15), 0)
        child.stderr.close()

    def test_watched_worker_exits_normally_while_parent_lives(self):
        for mode, code in [("exit", 0), ("playwright", 1)]:
            with self.subTest(mode):
                child = self.watched_child(mode)
                self.assertEqual(child.wait(timeout=30), code)
                self.assertNotIn(b"Fatal Python error", child.stderr.read())
                child.stdin.close()
                child.stderr.close()

    def test_mac_uses_parallels_without_probing_local_bloomberg(self):
        with (
            patch.object(bloomberg_client.sys, "platform", "darwin"),
            patch.object(bloomberg_client.socket, "create_connection") as connect,
            patch(
                "backend.market.bloomberg_parallels.connection_status",
                return_value={"supported": True, "connected": True},
            ) as bridge,
        ):
            status = bloomberg_client.connection_status()
            self.assertTrue(status["supported"])
            self.assertTrue(status["connected"])
            bridge.assert_called_once_with(force=False)
            connect.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "Windows"):
                bloomberg_client._get_blp()

    def test_windows_probes_sdk_and_desktop_connection(self):
        fake = Mock()
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(bloomberg_client.sys, "platform", "win32"),
            patch.dict("sys.modules", {"blpapi": fake, "xbbg": fake}),
            patch.object(bloomberg_client.socket, "create_connection") as connect,
        ):
            status = bloomberg_client.connection_status()
            self.assertTrue(status["connected"])
            self.assertTrue(all(status["packages"].values()))
            connect.assert_called_once_with(("127.0.0.1", 8194), timeout=0.75)
            fake.Session.return_value.openService.assert_called_once_with(
                "//blp/refdata"
            )
            fake.Session.return_value.stop.assert_called_once()
