"""Domain-scoped Edge cookie import; synthetic values never leave this test."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import base64
import hashlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.api.http_server import ApiHandler
from backend.crawlers import bofa_edge, bofa_reports
from backend.crawlers.bofa_edge import (
    EXTENSION_ORIGIN,
    SESSION_ENDPOINT,
    receive_edge_cookies,
    request_edge_session,
    save_edge_cookies,
)
from backend.crawlers.sync_state import CrawlFailure


def cookie(**changes):
    result = dict(
        name="synthetic-session",
        value="synthetic-secret",
        domain=".ml.com",
        path="/",
        secure=True,
        httpOnly=True,
        sameSite="unspecified",
    )
    result.update(changes)
    return result


class BofaEdgeTests(unittest.TestCase):
    def test_only_bofa_cookies_are_saved_atomically_with_session_attributes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            response = save_edge_cookies(
                root,
                {
                    "cookies": [
                        cookie(),
                        cookie(
                            name="report",
                            domain="rsch.baml.com",
                            sameSite="no_restriction",
                        ),
                    ]
                },
            )
            path = root / "state/browser-state.json"
            self.assertEqual(response["count"], 2)
            self.assertNotIn("synthetic-secret", json.dumps(response))
            stored = json.loads(path.read_text())
            self.assertEqual(stored["cookies"][0]["expires"], -1)
            self.assertTrue(stored["cookies"][0]["httpOnly"])
            self.assertEqual(stored["cookies"][1]["sameSite"], "None")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            previous = path.read_bytes()
            for bad in [
                cookie(domain="evilml.com"),
                cookie(domain="gmail.com"),
                cookie(expirationDate=float("inf")),
                cookie(value="secret\nheader"),
                cookie(expirationDate=time.time() - 10),
            ]:
                with self.assertRaises(ValueError):
                    save_edge_cookies(root, {"cookies": [bad]})
                self.assertEqual(path.read_bytes(), previous)

    def handler(self, origin=EXTENSION_ORIGIN, client="127.0.0.1", payload=None):
        body = json.dumps(
            payload if payload is not None else {"cookies": [cookie()]}
        ).encode()
        handler = object.__new__(ApiHandler)
        handler.path = SESSION_ENDPOINT
        handler.headers = {"Origin": origin, "Content-Length": str(len(body))}
        handler.client_address = (client, 1234)
        handler.rfile = io.BytesIO(body)
        handler._send = Mock()
        return handler

    def test_bridge_endpoint_never_records_authentication_payload_or_persists_documents(
        self,
    ):
        handler = self.handler()
        response = {"status": "success", "count": 1}
        with patch(
            "backend.crawlers.crawler_jobs.receive_bofa_edge_session",
            return_value=response,
        ) as receive:
            handler.do_POST()
        self.assertEqual(
            receive.call_args.args[0]["cookies"][0]["value"], "synthetic-secret"
        )
        handler._send.assert_called_once_with(response, persist=False)
        self.assertNotIn("_request_payload", vars(handler))
        self.assertEqual(handler._origin(), EXTENSION_ORIGIN)
        handler.path = "/api/positions"
        self.assertNotEqual(handler._origin(), EXTENSION_ORIGIN)

    def test_untrusted_origins_and_non_loopback_clients_cannot_import(self):
        for origin, client in [
            ("", "127.0.0.1"),
            ("http://localhost:7110", "127.0.0.1"),
            ("https://evil.test", "127.0.0.1"),
            (EXTENSION_ORIGIN, "10.5.20.5"),
        ]:
            handler = self.handler(origin, client)
            with patch(
                "backend.crawlers.crawler_jobs.receive_bofa_edge_session"
            ) as receive:
                handler.do_POST()
            self.assertEqual(handler._send.call_args.args[1], 403)
            self.assertEqual(handler.rfile.tell(), 0)
            receive.assert_not_called()

    def test_oversized_input_rejected_before_reading_and_invalid_cookie_is_safe(self):
        handler = self.handler()
        handler.headers["Content-Length"] = str(512 * 1024 + 1)
        handler.do_POST()
        self.assertEqual(handler._send.call_args.args[1], 413)
        self.assertEqual(handler.rfile.tell(), 0)
        handler = self.handler()
        with patch(
            "backend.crawlers.crawler_jobs.receive_bofa_edge_session",
            side_effect=ValueError("僅接受 BofA Cookie"),
        ):
            handler.do_POST()
        self.assertEqual(handler._send.call_args.args[1], 422)
        self.assertNotIn("synthetic-secret", str(handler._send.call_args))

    def test_cookie_import_cannot_race_a_running_crawler(self):
        from backend.crawlers import crawler_jobs as jobs

        with (
            patch.object(jobs, "_JOBS", {"test": {"state": "running"}}),
            patch("backend.crawlers.bofa_edge.save_edge_cookies") as save,
        ):
            with self.assertRaises(RuntimeError):
                jobs.receive_bofa_edge_session({"cookies": [cookie()]})
            save.assert_not_called()

    def test_manifest_is_scoped_and_has_the_expected_public_identity(self):
        from backend.settings import ROOT

        manifest = json.loads(
            (ROOT / "integrations/brokers/bofa/edge-bridge/manifest.json").read_text()
        )
        digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
        identity = "".join(chr(ord("a") + int(n, 16)) for n in digest)
        self.assertEqual(EXTENSION_ORIGIN, "chrome-extension://" + identity)
        self.assertEqual(manifest["permissions"], ["cookies"])
        self.assertEqual(
            set(manifest["host_permissions"]),
            {
                "https://ml.com/*",
                "https://baml.com/*",
                "https://markets.ml.com/*",
                "https://fedsso.ml.com/*",
                "https://rsch.baml.com/*",
                "https://research1.ml.com/*",
                "http://127.0.0.1/*",
            },
        )

    def test_waiting_worker_accepts_only_single_use_matching_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request_id = "a" * 48
            bofa_edge._write_request(
                root, dict(id=request_id, status="pending", expires=time.time() + 20)
            )
            for wrong in ["b" * 48, "非ASCII", ""]:
                with self.assertRaises(ValueError):
                    receive_edge_cookies(
                        root, dict(cookies=[cookie()], request_id=wrong), busy=True
                    )
            with self.assertRaises(RuntimeError):
                receive_edge_cookies(root, dict(cookies=[cookie()]))
            self.assertEqual(
                receive_edge_cookies(
                    root, dict(request_id=request_id, action="ready"), busy=True
                ),
                {"status": "ready"},
            )
            self.assertFalse((root / "state/browser-state.json").exists())
            response = receive_edge_cookies(
                root, dict(cookies=[cookie()], request_id=request_id), busy=True
            )
            self.assertEqual(response["count"], 1)
            with self.assertRaises(ValueError):
                receive_edge_cookies(
                    root, dict(cookies=[cookie()], request_id=request_id)
                )
            bofa_edge._write_request(
                root, dict(id=request_id, status="pending", expires=time.time() - 1)
            )
            with self.assertRaises(ValueError):
                receive_edge_cookies(
                    root, dict(cookies=[cookie()], request_id=request_id)
                )

    def test_bridge_request_is_bounded_cleans_up_and_works_while_job_running(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def export(*args, **kwargs):
                current = bofa_edge._read_request(root)
                self.assertEqual(
                    bofa_edge._request_path(root).stat().st_mode & 0o777, 0o600
                )
                receive_edge_cookies(
                    root, dict(cookies=[cookie()], request_id=current["id"]), busy=True
                )

            with (
                patch.object(
                    bofa_edge,
                    "edge_launch_options",
                    return_value={"executable_path": "synthetic-edge"},
                ),
                patch.object(
                    bofa_edge.subprocess, "Popen", side_effect=export
                ) as opened,
            ):
                request_edge_session(root, timeout=1)
                self.assertIn(
                    EXTENSION_ORIGIN + "/connect.html#request=",
                    opened.call_args.args[0][1],
                )
                self.assertFalse(bofa_edge._request_path(root).exists())
            with (
                patch.object(
                    bofa_edge,
                    "edge_launch_options",
                    return_value={"executable_path": "synthetic-edge"},
                ),
                patch.object(bofa_edge.subprocess, "Popen"),
            ):
                with self.assertRaises(CrawlFailure) as caught:
                    request_edge_session(root, timeout=0)
                self.assertEqual(caught.exception.code, "auth_required")
                self.assertFalse(bofa_edge._request_path(root).exists())

    def test_session_reuse_and_automatic_recovery_require_real_validation(self):
        for failures, expected, modes in [
            ([], "saved", []),
            (["auth_required"], "snapshot", ["snapshot"]),
            (["auth_required", "auth_required"], "refresh", ["snapshot", "refresh"]),
        ]:
            with (
                patch.object(
                    bofa_reports,
                    "verify_session",
                    side_effect=[*[CrawlFailure(code) for code in failures], None],
                ) as verify,
                patch.object(bofa_reports, "request_edge_session") as request,
            ):
                self.assertEqual(
                    bofa_reports.ensure_session(None, Path("unused")), expected
                )
                self.assertEqual(verify.call_count, len(failures) + 1)
                self.assertEqual([c.args[1] for c in request.call_args_list], modes)
        with (
            patch.object(
                bofa_reports,
                "verify_session",
                side_effect=CrawlFailure("network_error"),
            ),
            patch.object(bofa_reports, "request_edge_session") as request,
        ):
            with self.assertRaises(CrawlFailure):
                bofa_reports.ensure_session(None, Path("unused"))
            request.assert_not_called()
        with (
            patch.object(
                bofa_reports,
                "verify_session",
                side_effect=CrawlFailure("auth_required"),
            ),
            patch.object(bofa_reports, "request_edge_session") as request,
        ):
            with self.assertRaises(CrawlFailure):
                bofa_reports.ensure_session(None, Path("unused"))
            self.assertEqual(request.call_count, 2)

    def test_login_success_follows_authentication_not_just_cookie_receipt(self):
        with (
            patch("playwright.sync_api.sync_playwright"),
            patch.object(
                bofa_reports, "ensure_session", return_value="snapshot"
            ) as ensure,
        ):
            result = bofa_reports.login_bofa(Path("unused"))
        self.assertEqual(result["status"], "success")
        self.assertTrue(ensure.call_args.kwargs["sync_first"])
        with (
            patch("playwright.sync_api.sync_playwright"),
            patch.object(
                bofa_reports,
                "ensure_session",
                side_effect=CrawlFailure("auth_required"),
            ),
        ):
            with self.assertRaises(CrawlFailure):
                bofa_reports.login_bofa(Path("unused"))

    def test_missing_or_timed_out_edge_snapshot_still_attempts_sso_refresh(self):
        with (
            patch.object(
                bofa_reports,
                "request_edge_session",
                side_effect=[CrawlFailure("auth_required"), None],
            ) as request,
            patch.object(bofa_reports, "verify_session") as verify,
        ):
            method = bofa_reports.ensure_session(None, Path("unused"), sync_first=True)
        self.assertEqual(method, "refresh")
        self.assertEqual(
            [c.args[1] for c in request.call_args_list], ["snapshot", "refresh"]
        )
        verify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
