"""BNP-only cookie bridge contracts, all cookie values synthetic."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()
import base64
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.api.http_server import ApiHandler
from backend.crawlers import bnp_session
from backend.crawlers import crawler_jobs as jobs


class BNPSessionTests(unittest.TestCase):
    def cookie(self, domain=".bnpparibas.com"):
        return dict(
            name="synthetic-session",
            value="synthetic-secret",
            domain=domain,
            path="/",
            secure=True,
            httpOnly=True,
            sameSite="unspecified",
        )

    def test_bnp_only_cookies_survive_without_exposing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            response = bnp_session.save_edge_cookies(root, {"cookies": [self.cookie()]})
            self.assertEqual(response["count"], 1)
            self.assertNotIn("synthetic-secret", json.dumps(response))
            path = root / "state/browser-state.json"
            stored = json.loads(path.read_text())
            self.assertEqual(stored["cookies"][0]["expires"], -1)
            self.assertTrue(stored["cookies"][0]["httpOnly"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            previous = path.read_bytes()
            for domain in [
                "ml.com",
                "baml.com",
                "bnpparibas.com.evil.test",
                "evilbnpparibas.com",
                "mail.google.com",
            ]:
                with self.assertRaises(ValueError):
                    bnp_session.save_edge_cookies(
                        root, {"cookies": [self.cookie(domain)]}
                    )
                self.assertEqual(path.read_bytes(), previous)

    def test_manifest_has_fixed_identity_and_only_bnp_cookie_hosts(self):
        from backend.settings import ROOT

        manifest = json.loads(
            (ROOT / "integrations/brokers/bnp/edge-bridge/manifest.json").read_text()
        )
        digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
        identity = "".join(chr(97 + int(c, 16)) for c in digest)
        self.assertEqual(bnp_session.EXTENSION_ORIGIN, "chrome-extension://" + identity)
        self.assertEqual(manifest["permissions"], ["cookies"])
        self.assertEqual(
            set(manifest["host_permissions"]),
            {
                "https://bnpparibas.com/*",
                "https://markets360.bnpparibas.com/*",
                "https://ssologin.bnpparibas.com/*",
                "http://127.0.0.1/*",
            },
        )

    def handler(self, origin=None, client="127.0.0.1"):
        body = json.dumps({"cookies": [self.cookie()]}).encode()
        handler = object.__new__(ApiHandler)
        handler.path = bnp_session.SESSION_ENDPOINT
        handler.headers = {
            "Origin": origin or bnp_session.EXTENSION_ORIGIN,
            "Content-Length": str(len(body)),
        }
        handler.client_address = (client, 1234)
        handler.rfile = io.BytesIO(body)
        handler._send = Mock()
        return handler

    def test_endpoint_never_records_cookies_or_persists_documents(self):
        handler = self.handler()
        response = {"status": "success", "count": 1}
        with patch.object(jobs, "receive_bnp_edge_session", return_value=response):
            handler.do_POST()
        handler._send.assert_called_once_with(response, persist=False)
        self.assertNotIn("_request_payload", vars(handler))
        self.assertEqual(handler._origin(), bnp_session.EXTENSION_ORIGIN)
        handler.path = "/api/positions"
        self.assertNotEqual(handler._origin(), bnp_session.EXTENSION_ORIGIN)

    def test_endpoint_rejects_other_brokers_websites_and_lan(self):
        from backend.crawlers.bofa_edge import EXTENSION_ORIGIN

        for origin, client in [
            (EXTENSION_ORIGIN, "127.0.0.1"),
            ("https://evil.test", "127.0.0.1"),
            (bnp_session.EXTENSION_ORIGIN, "10.1.2.3"),
        ]:
            handler = self.handler(origin, client)
            with patch.object(jobs, "receive_bnp_edge_session") as receive:
                handler.do_POST()
            receive.assert_not_called()
            self.assertEqual(handler._send.call_args.args[1], 403)
            self.assertEqual(handler.rfile.tell(), 0)

    def test_manual_cookie_import_cannot_race_any_running_job(self):
        with (
            patch.object(jobs, "_JOBS", {"synthetic": {"state": "running"}}),
            patch.object(bnp_session, "save_edge_cookies") as save,
        ):
            with self.assertRaises(RuntimeError):
                jobs.receive_bnp_edge_session({"cookies": [self.cookie()]})
            save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
