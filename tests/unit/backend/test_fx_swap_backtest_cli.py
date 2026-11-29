"""Small real export pipeline: source statistics/DB immutable; output provenance."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from backend.market import fx_swap_backtest as bt
from backend.market import fx_swap_research_data as data
from scripts.research import backtest_fx_swap as cli
from scripts.research.run_fx_swap_study import backtest_snapshot
from tests.unit.backend.test_fx_swap_backtest import quotes, source
from tests.unit.backend.test_fx_swap_report_gates import source_report


class BacktestExportTests(unittest.TestCase):
    def test_export_pipeline_preserves_source_and_rejects_stale_or_changed_artifacts(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            receipts = root / "receipts"
            receipts.mkdir()
            for name, assumption in (
                ("execution-assumption", "full_fill_at_quoted_bid_ask"),
                ("cost-assumption", "round_trip_bid_ask_spread_only"),
            ):
                (receipts / f"{name}.json").write_text(
                    json.dumps(
                        dict(
                            enabled=True,
                            source="user_request",
                            assumption=assumption,
                            confirmed_at="2026-11-29T10:00:00+08:00",
                        )
                    )
                )
            payload = source_report()
            payload["study"] = dict(source()["study"], results=[])
            (root / "report.json").write_text(json.dumps(payload))
            original = (root / "report.json").read_bytes()
            database = root / "quotes.sqlite3"
            conn = data.connect(database)
            with conn:
                conn.executemany(
                    "INSERT INTO quotes VALUES(?,?,?,?,?)",
                    [
                        (ticker, field, day, value, "synthetic-test-only")
                        for (ticker, field), values in quotes().items()
                        for day, value in values.items()
                    ],
                )
            conn.close()
            database_before = hashlib.sha256(database.read_bytes()).hexdigest()
            run = bt.run_backtest

            def bounded(*args, **kwargs):
                return run(
                    *args, **kwargs, horizons=(3,), multipliers=(1,), shifts=(0,)
                )

            with (
                patch.object(cli.backtest, "run_backtest", side_effect=bounded),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(
                    cli.main(
                        [
                            "--database",
                            str(database),
                            "--output",
                            str(root),
                            "--receipts",
                            str(receipts),
                            "--end",
                            "2024-02-29",
                        ]
                    ),
                    0,
                )
            self.assertEqual((root / "report.json").read_bytes(), original)
            self.assertEqual(
                hashlib.sha256(database.read_bytes()).hexdigest(), database_before
            )
            evidence, _ = backtest_snapshot(root / "report.json")
            self.assertTrue(evidence["model_backtest_completed"])
            self.assertFalse(evidence["verified_net_trade_established"])
            self.assertEqual(len(evidence["summary"]), 8)
            self.assertIn(
                "已執行：逐筆貨幣損益模型回測", (root / "report.html").read_text()
            )
            with (root / "backtest-trades.csv").open("a") as stream:
                stream.write("tampered\n")
            self.assertIsNone(backtest_snapshot(root / "report.json")[0])
            self.assertIn("雜湊不符", backtest_snapshot(root / "report.json")[1])
            (root / "report.json").write_bytes(original + b"\n")
            self.assertIn("版本不一致", backtest_snapshot(root / "report.json")[1])

    def test_missing_authorization_does_not_create_backtest_or_modify_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "report.json").write_text(json.dumps(source_report()))
            before = (root / "report.json").read_bytes()
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.main(["--output", str(root), "--receipts", str(root / "absent")])
            self.assertFalse((root / "backtest.json").exists())
            self.assertEqual((root / "report.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
