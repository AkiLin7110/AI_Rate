"""The dashboard adapters work without the retired mail bundle or machine paths."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import importlib
import json
import unittest
from pathlib import Path

from backend.crawlers import crawler_jobs, portal_worker
from backend.settings import DATA_DIR, ROOT


class BrokerAdapterTests(unittest.TestCase):
    def test_real_downloaders_import_without_legacy_directory(self):
        for broker in ("morgan_stanley", "nomura", "anz", "jpmorgan"):
            with self.subTest(broker=broker):
                module = importlib.import_module(
                    f"integrations.brokers.{broker}.report_downloader"
                )
                self.assertTrue(callable(module.main))
                self.assertTrue(
                    Path(module.__file__).is_relative_to(ROOT / "integrations")
                )

    def test_configured_outputs_are_runtime_local_for_both_cli_and_adapter(self):
        paths = {
            "morgan_stanley": [
                "download_dir",
                "log_dir",
                "state_dir",
                "history_file",
                "user_data_dir",
            ],
            "nomura": [
                "download_dir",
                "log_dir",
                "state_dir",
                "history_file",
                "user_data_dir",
            ],
            "anz": [
                "output_dir",
                "storage_state_path_abs",
                "manifest_path_abs",
                "logs_dir",
                "debug_dir",
                "run_log_dir",
                "summary_dir",
            ],
        }
        for broker, keys in paths.items():
            module = importlib.import_module(
                f"integrations.brokers.{broker}.report_downloader"
            )
            config = module.load_config()
            for key in keys:
                with self.subTest(broker=broker, key=key):
                    self.assertTrue(
                        Path(config[key])
                        .resolve()
                        .is_relative_to(DATA_DIR / "crawlers")
                    )

    def test_portal_loader_uses_new_adapter_paths(self):
        for broker in ("morgan_stanley", "nomura", "anz", "jpmorgan"):
            module = portal_worker.load_module(
                f"test_adapter_{broker}",
                portal_worker.BASE / broker / "report_downloader.py",
            )
            self.assertTrue(callable(module.main))

    def test_registry_only_advertises_current_worker(self):
        self.assertEqual(
            set(crawler_jobs.CRAWLER_REGISTRY),
            {
                "barclays",
                "hsbc",
                "jpm",
                "ms",
                "nomura",
                "anz",
                "bofa",
                "citi",
                "bnp",
                "sc",
            },
        )
        for meta in crawler_jobs.CRAWLER_REGISTRY.values():
            self.assertEqual(meta["script"], "backend/crawlers/portal_worker.py")
            self.assertNotIn("報告自動下載_mail", json.dumps(meta))
