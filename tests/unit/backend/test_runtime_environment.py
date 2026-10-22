"""Protect the project's local-only executable and package boundary."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import runtime


class LocalEnvironmentTests(unittest.TestCase):
    def test_python_and_packages_are_project_owned(self):
        for value in [sys.executable, sys.prefix, sys.base_prefix, *sys.path]:
            self.assertTrue(
                Path(value or ".").resolve().is_relative_to(runtime.SOURCE_ROOT), value
            )
        self.assertTrue(sys.flags.isolated)
        self.assertEqual(sys.flags.utf8_mode, 1)
        for name in ["pypdf", "requests", "lxml", "pptx", "playwright", "selenium"]:
            self.assertTrue(
                Path(importlib.util.find_spec(name).origin)
                .resolve()
                .is_relative_to(runtime.SOURCE_ROOT),
                name,
            )

    def test_external_executable_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(runtime, "SOURCE_ROOT", Path(folder)):
                with self.assertRaises(RuntimeError):
                    runtime.project_executable(Path(sys.executable))

    def test_local_browser_and_driver_are_configured(self):
        self.assertTrue(
            Path(runtime.browser_launch_options()["executable_path"]).is_relative_to(
                runtime.SOURCE_ROOT
            )
        )
        self.assertTrue(
            runtime._manifest_executable("chromedriver").is_relative_to(
                runtime.SOURCE_ROOT
            )
        )

    def test_missing_browser_does_not_fall_back_to_system_chrome(self):
        with patch.object(
            runtime, "RUNTIME_DIR", runtime.SOURCE_ROOT / "missing-runtime"
        ):
            with self.assertRaisesRegex(RuntimeError, "manifest is missing"):
                runtime.browser_launch_options()

    def test_selenium_ignores_external_driver_override(self):
        from selenium.webdriver.chrome.options import Options

        with (
            patch.dict(os.environ, {"SE_CHROMEDRIVER": "/external/chromedriver"}),
            patch("selenium.webdriver.common.utils.free_port", return_value=12345),
            patch("selenium.webdriver.Chrome") as chrome,
        ):
            runtime.selenium_browser(Options())
            service = chrome.call_args.kwargs["service"]
            self.assertEqual(
                Path(service.path), runtime._manifest_executable("chromedriver")
            )
            self.assertIsNone(service.env_path())
