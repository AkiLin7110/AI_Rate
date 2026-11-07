"""Launchers must check readiness and surface startup causes before opening a page."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.development import launch_dashboard as launch


class LauncherReadinessTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="rates-啟動測試 ")
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        for name in ("python/bin/python3", "node/bin/node"):
            path = self.project / ".runtime" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.platform = patch.object(launch.sys, "platform", "darwin")
        self.platform.start()
        self.addCleanup(self.platform.stop)

    def test_child_failure_reports_reason_exit_and_log_without_opening_browser(self):
        def failed(*args, **kwargs):
            kwargs["stdout"].write(b"FATAL runtime manifest mismatch\n")
            return SimpleNamespace(poll=lambda: 42, returncode=42)

        with (
            patch.object(launch, "listener_owned", return_value=None),
            patch.object(launch.subprocess, "Popen", side_effect=failed),
            patch.object(launch.webbrowser, "open") as browser,
        ):
            with self.assertRaisesRegex(
                RuntimeError, "(?s)退出碼 42.*api.log.*manifest mismatch"
            ):
                launch.start_dashboard(self.project)
            browser.assert_not_called()

    def test_hung_startup_is_bounded_and_does_not_open_browser(self):
        with (
            patch.object(launch, "listener_owned", return_value=None),
            patch.object(
                launch.subprocess,
                "Popen",
                return_value=SimpleNamespace(poll=lambda: None),
            ),
            patch.object(launch.webbrowser, "open") as browser,
        ):
            with self.assertRaisesRegex(RuntimeError, "仍未就緒"):
                launch.start_dashboard(self.project, timeout=0)
            browser.assert_not_called()

    def test_unrelated_listener_is_refused_before_starting_any_child(self):
        with (
            patch.object(launch, "listener_owned", side_effect=[None, False]),
            patch.object(launch.subprocess, "Popen") as spawn,
        ):
            with self.assertRaisesRegex(RuntimeError, "7110.*占用"):
                launch.start_dashboard(self.project)
            spawn.assert_not_called()

    def test_both_owned_services_must_be_ready_before_browser_opens(self):
        events = []
        with (
            patch.object(launch, "listener_owned", return_value=True),
            patch.object(launch.subprocess, "Popen") as spawn,
            patch.object(launch, "ready", side_effect=[False, True, True]) as ready,
            patch.object(launch.time, "sleep"),
            patch.object(
                launch,
                "wait_for_page",
                side_effect=lambda *args: events.append("visible"),
            ) as page,
            patch.object(
                launch.webbrowser,
                "open",
                side_effect=lambda *args: events.append("open"),
            ) as browser,
        ):
            launch.start_dashboard(self.project)
            self.assertEqual(ready.call_count, 3)
            spawn.assert_not_called()
            page.assert_called_once()
            self.assertEqual(events, ["visible", "open"])
            browser.assert_called_once_with("http://localhost:7110/")

    def test_html_ready_but_page_not_rendered_does_not_open_browser(self):
        with (
            patch.object(launch, "listener_owned", return_value=True),
            patch.object(launch, "ready", return_value=True),
            patch.object(
                launch,
                "wait_for_page",
                side_effect=RuntimeError("工作台畫面尚未就緒"),
            ),
            patch.object(launch.webbrowser, "open") as browser,
        ):
            with self.assertRaisesRegex(RuntimeError, "畫面尚未就緒"):
                launch.start_dashboard(self.project)
            browser.assert_not_called()

    def test_page_probe_uses_project_python_same_url_and_remaining_budget(self):
        logs = self.project / ".runtime/logs"
        logs.mkdir()
        python = self.project / ".runtime/python/bin/python3"
        with (
            patch.object(launch.time, "monotonic", return_value=12),
            patch.object(
                launch.subprocess, "run", return_value=SimpleNamespace(returncode=0)
            ) as run,
        ):
            launch.wait_for_page(self.project, python, 15)
        args = run.call_args.args[0]
        options = run.call_args.kwargs
        self.assertEqual(args[0], str(python))
        self.assertEqual(
            args[4], str(self.project / "scripts/development/check_dashboard_page.py")
        )
        self.assertEqual(args[5:], ["http://localhost:7110/", "3"])
        self.assertEqual(options["timeout"], 3)
        self.assertEqual(options["cwd"], self.project)
        self.assertEqual(options["env"]["TMPDIR"], str(self.project / ".runtime/tmp"))

    def test_page_probe_failure_reports_render_log(self):
        (self.project / ".runtime/logs").mkdir()

        def failed(*args, **kwargs):
            kwargs["stdout"].write(b"main.tsx failed to load\n")
            kwargs["stdout"].flush()
            return SimpleNamespace(returncode=1)

        with patch.object(launch.subprocess, "run", side_effect=failed):
            with self.assertRaisesRegex(
                RuntimeError, "(?s)畫面尚未就緒.*page.log.*main.tsx failed"
            ):
                launch.wait_for_page(
                    self.project, Path("python"), launch.time.monotonic() + 10
                )

    def test_page_probe_timeout_reports_failure(self):
        (self.project / ".runtime/logs").mkdir()
        with patch.object(
            launch.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired("probe", 1),
        ):
            with self.assertRaisesRegex(RuntimeError, "畫面檢查逾時"):
                launch.wait_for_page(
                    self.project, Path("python"), launch.time.monotonic() + 1
                )

    def test_expired_startup_budget_does_not_spawn_page_probe(self):
        with patch.object(launch.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "已超過啟動等待時間"):
                launch.wait_for_page(self.project, Path("python"), 0)
            run.assert_not_called()

    def test_ready_rejects_unrelated_html_and_malformed_health(self):
        for path, body in (
            ("/api/ready", b"not JSON"),
            ("/api/ready", b"null"),
            ("/api/ready", b"[]"),
            ("/api/ready", b'{"service":"another","status":"ok"}'),
            ("/", b"<html>unrelated</html>"),
        ):
            response = Mock(status=200)
            response.read.return_value = body
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            opener = Mock()
            opener.open.return_value = response
            with (
                self.subTest(path=path, body=body),
                patch.object(launch, "build_opener", return_value=opener),
            ):
                self.assertFalse(launch.ready(8765, path))

    def test_mac_ownership_checks_chinese_cwd_and_runtime_executable(self):
        results = [
            subprocess.CompletedProcess([], 0, b"123\n"),
            subprocess.CompletedProcess(
                [], 0, f"n{self.project}/.runtime/workspace\n".encode()
            ),
            subprocess.CompletedProcess(
                [], 0, f"n{self.project}/.runtime/node/bin/node\n".encode()
            ),
        ]
        with (
            patch.object(launch.shutil, "which", return_value="lsof"),
            patch.object(launch.subprocess, "run", side_effect=results),
        ):
            self.assertTrue(launch.listener_owned(self.project, 7110))

    def test_windows_ownership_uses_utf8_and_keeps_chinese_paths(self):
        path = str(self.project / ".runtime/python/python.exe")
        result = subprocess.CompletedProcess(
            [],
            0,
            json.dumps({"count": 1, "paths": [path]}, ensure_ascii=False).encode(),
        )
        with (
            patch.object(launch.sys, "platform", "win32"),
            patch.object(launch.subprocess, "run", return_value=result) as run,
        ):
            self.assertTrue(launch.listener_owned(self.project, 8765))
            self.assertIn("UTF8Encoding", run.call_args.args[0][-1])
