import base64
import gzip
import subprocess
import unittest
from unittest.mock import patch

from backend.market import bloomberg_client as client
from backend.market import bloomberg_parallels as bridge
from backend.market import bloomberg_ssh


class BloombergRoutingTests(unittest.TestCase):
    def setUp(self):
        state = patch.multiple(
            client,
            _active_transport=None,
            _reconnect_status=None,
            _reconnect_time=0,
            _connection_generation=0,
        )
        state.start()
        self.addCleanup(state.stop)
        available = patch.object(client, "_ssh_available", return_value=True)
        available.start()
        self.addCleanup(available.stop)

    def test_auto_keeps_working_parallels_as_primary(self):
        with (
            patch.object(
                client,
                "_probe_connection_status",
                return_value={
                    "connected": True,
                    "transport": "parallels",
                    "message": "ready",
                },
            ),
            patch.object(bridge, "probe_ssh") as ssh,
        ):
            status = client._finish_reconnect(source="auto")

        self.assertEqual(status["transport"], "parallels")
        self.assertEqual(client._active_transport, "parallels")
        ssh.assert_not_called()

    def test_failed_parallels_switches_history_and_reference_to_ssh(self):
        config = {"ssh_host": "windows.example"}
        offline = {"connected": False, "message": "VM suspended"}
        ready = {"connected": True, "transport": "ssh", "message": "SSH ready"}
        with (
            patch.object(client.sys, "platform", "darwin"),
            patch.object(client, "_probe_connection_status", return_value=offline),
            patch.object(bridge, "probe_ssh", return_value=ready) as ssh,
            patch.object(client.bloomberg_ssh, "configuration", return_value=config),
            patch.object(bridge, "historical_rows") as history,
            patch.object(bridge, "reference_rows") as reference,
        ):
            status = client._finish_reconnect(source="auto")
            client._historical_rows(["A Index"], "PX_LAST", "2026-12-01", "2026-12-02")
            client._reference_rows(["A Index"], ["PX_LAST"])

        self.assertEqual(status["transport"], "ssh")
        self.assertIn("Parallels 未連線", status["message"])
        ssh.assert_called_once_with(verify_quote=True)
        self.assertEqual(history.call_args.kwargs["config"], config)
        self.assertEqual(reference.call_args.kwargs["config"], config)

    def test_manual_ssh_failure_keeps_reachable_parallels(self):
        offline = {"connected": False, "message": "SSH denied"}
        ready = {"connected": True, "transport": "parallels", "message": "ready"}
        with (
            patch.object(client, "_active_transport", "parallels"),
            patch.object(bridge, "probe_ssh", return_value=offline),
            patch.object(client, "_probe_connection_status", return_value=ready),
        ):
            status = client._finish_reconnect(source="ssh")

        self.assertEqual(status["transport"], "parallels")
        self.assertIn("內網 Windows 未連線", status["message"])

    def test_ssh_session_without_a_quote_does_not_pass_initial_validation(self):
        config = {"ssh_host": "windows.example", "ssh_port": 22}
        with (
            patch.object(bridge.bloomberg_ssh, "configuration", return_value=config),
            patch.object(bridge, "_execute", return_value={"rows": []}) as worker,
        ):
            status = bridge.probe_ssh(verify_quote=True)

        self.assertFalse(status["connected"])
        self.assertIn("未回傳驗證報價", status["message"])
        self.assertEqual(worker.call_args.args, ("reference", config))

    def test_ssh_sends_the_full_worker_as_compressed_input(self):
        config = {
            "ssh_host": "windows.example",
            "ssh_port": 22,
            "ssh_user": "Windows User",
            "identity_file": None,
        }
        worker = "# Bloomberg worker\n" * 600
        with (
            patch.object(bloomberg_ssh.shutil, "which", return_value="/usr/bin/ssh"),
            patch.object(
                bloomberg_ssh.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, b"", b""),
            ) as run,
        ):
            bloomberg_ssh.run(worker, config, 25)

        args = run.call_args.args[0]
        self.assertEqual(args[args.index("-l") + 1], "Windows User")
        self.assertIn("StrictHostKeyChecking=yes", args)
        self.assertEqual(
            gzip.decompress(base64.b64decode(run.call_args.kwargs["input"])).decode(),
            worker,
        )
