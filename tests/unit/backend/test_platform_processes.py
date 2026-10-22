"""Platform-specific operations are selected without requiring a live Bloomberg API."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import unittest
from unittest.mock import Mock, patch

from backend import processes
from backend.market import bloomberg_client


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

    def test_mac_does_not_probe_bloomberg_or_import_sdk(self):
        with (
            patch.object(bloomberg_client.sys, "platform", "darwin"),
            patch.object(bloomberg_client.socket, "create_connection") as connect,
        ):
            status = bloomberg_client.connection_status()
            self.assertFalse(status["supported"])
            self.assertFalse(status["connected"])
            connect.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "Windows"):
                bloomberg_client._get_blp()

    def test_windows_probes_sdk_and_desktop_connection(self):
        fake = Mock()
        with (
            patch.object(bloomberg_client.sys, "platform", "win32"),
            patch.dict("sys.modules", {"blpapi": fake, "xbbg": fake}),
            patch.object(bloomberg_client.socket, "create_connection") as connect,
        ):
            status = bloomberg_client.connection_status()
            self.assertTrue(status["connected"])
            self.assertTrue(all(status["packages"].values()))
            connect.assert_called_once_with(("127.0.0.1", 8194), timeout=0.75)
