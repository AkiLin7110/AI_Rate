"""The runtime rejects another platform and does not depend on the checkout location."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.platform_environment import validate_runtime_manifest
from backend.validation.official_downloads import fetch_official_document


class PortableEnvironmentTests(unittest.TestCase):
    def test_windows_manifest_matches_architecture_alias_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = {
                "platform": "win32",
                "architecture": "amd64",
                "browser_executable": "browsers/chrome.exe",
                "chromedriver": "selenium/chromedriver.exe",
            }
            (root / "manifest.json").write_text(json.dumps(manifest))
            self.assertEqual(
                validate_runtime_manifest(
                    root, operating_system="win32", architecture="x86_64"
                ),
                manifest,
            )
            with self.assertRaisesRegex(RuntimeError, "platform"):
                validate_runtime_manifest(
                    root, operating_system="darwin", architecture="arm64"
                )
            for path in [
                str(root / "chrome.exe"),
                "C:/Users/user/chrome.exe",
                "../outside.exe",
            ]:
                manifest["browser_executable"] = path
                (root / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaises(RuntimeError):
                    validate_runtime_manifest(
                        root, operating_system="win32", architecture="amd64"
                    )

    def test_moved_workspace_replaces_old_dependency_link(self):
        import manage

        with tempfile.TemporaryDirectory(prefix="portable workspace ") as folder:
            root = Path(folder)
            workspace = root / ".runtime/workspace"
            dependencies = root / ".runtime/node_modules"
            dependencies.mkdir(parents=True)
            workspace.mkdir()
            old = root / "old-node_modules"
            old.mkdir()
            link = workspace / "node_modules"
            if os.name == "nt":
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link), str(old)],
                    check=True,
                    capture_output=True,
                )
            else:
                link.symlink_to(old)
            with patch.multiple(
                manage,
                PROJECT_ROOT=root,
                RUNTIME_ROOT=root / ".runtime",
                WORKSPACE=workspace,
            ):
                manage.copy_sources()
            self.assertEqual(link.resolve(), dependencies.resolve())
            if os.name == "nt":
                self.assertTrue(link.is_junction())
            else:
                self.assertFalse(Path(os.readlink(link)).is_absolute())

    def test_official_fetch_preserves_https_and_expected_origin(self):
        redirect = Mock(is_redirect=True, headers={"Location": "/final"})
        response = Mock(is_redirect=False, content=b"verified official source")
        with patch(
            "backend.validation.official_downloads.requests.get",
            side_effect=[redirect, response],
        ) as get:
            self.assertEqual(
                fetch_official_document(
                    "https://official.test/start", expected_host="official.test"
                ),
                b"verified official source",
            )
            self.assertEqual(get.call_count, 2)
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            response.raise_for_status.assert_called_once()
        for destination in ["http://official.test/final", "https://other.test/final"]:
            redirect.headers = {"Location": destination}
            with patch(
                "backend.validation.official_downloads.requests.get",
                return_value=redirect,
            ) as get:
                with self.assertRaises(ValueError):
                    fetch_official_document(
                        "https://official.test/start", expected_host="official.test"
                    )
                self.assertEqual(get.call_count, 1)
