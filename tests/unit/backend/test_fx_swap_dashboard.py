"""Frozen-result API and exact NAV differencing, including gaps and year-end."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import hashlib
import io
import json
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from backend.api.http_server import ApiHandler
from backend.market import fx_swap_dashboard as dashboard
from backend.market import fx_swap_research_data as data
from scripts.research import backtest_fx_swap as cli
from tests.unit.backend.test_fx_swap_backtest import quotes, source
from tests.unit.backend.test_fx_swap_report_gates import source_report


def make_fixture(root):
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
    database = root / "quotes.sqlite3"
    conn = data.connect(database)
    with conn:
        conn.executemany(
            "INSERT INTO quotes VALUES(?,?,?,?,?)",
            [
                (ticker, field, day, value, "dashboard-synthetic-test")
                for (ticker, field), values in quotes().items()
                for day, value in values.items()
            ],
        )
    conn.close()
    with redirect_stdout(io.StringIO()):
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
        )


class DashboardNavTests(unittest.TestCase):
    def test_daily_and_monthly_cross_year_use_prior_nav_not_closed_trades(self):
        rows = [
            dict(day=day, net_nav_usd=net, gross_nav_usd=gross)
            for day, net, gross in (
                ("2024-12-30", 101, 102),
                ("2024-12-31", 104, 106),
                ("2025-01-02", 102, 105),
                ("2025-01-03", 108, 112),
                ("2025-01-06", 108, 112),
            )
        ]
        daily, monthly = dashboard.nav_series(rows, 100)
        self.assertEqual([r["daily_pnl_usd"] for r in daily], [1, 3, -2, 6, 0])
        self.assertEqual([r["net_pnl_usd"] for r in monthly], [4, 4])
        self.assertEqual(monthly[1]["starting_net_nav_usd"], 104)
        self.assertEqual(
            sum(r["daily_pnl_usd"] for r in daily), daily[-1]["cumulative_net_pnl_usd"]
        )
        self.assertAlmostEqual(daily[2]["drawdown_pct"], (102 / 104 - 1) * 100)

    def test_missing_nav_does_not_become_zero_or_bridge_a_gap(self):
        rows = [
            dict(day=d, net_nav_usd=n, gross_nav_usd=n)
            for d, n in (
                ("2024-12-30", 100),
                ("2024-12-31", None),
                ("2025-01-02", 110),
                ("2025-01-03", 112),
            )
        ]
        daily, monthly = dashboard.nav_series(rows, 100)
        self.assertEqual(daily[0]["daily_pnl_usd"], 0)
        self.assertIsNone(daily[1]["daily_pnl_usd"])
        self.assertIsNone(daily[2]["daily_pnl_usd"])
        self.assertEqual(daily[3]["daily_pnl_usd"], 2)
        self.assertTrue(
            all(r["net_pnl_usd"] is None and not r["complete"] for r in monthly)
        )
        self.assertTrue(all(r["drawdown_pct"] is None for r in daily))

    def test_nonfinite_duplicate_dates_and_invalid_capital_are_rejected(self):
        for rows, capital in (
            ([dict(day="2024-01-02", net_nav_usd="nan")], 100),
            ([dict(day="2024-01-02", net_nav_usd=100)] * 2, 100),
            ([], 0),
        ):
            with self.assertRaises(ValueError):
                dashboard.nav_series(rows, capital)


class DashboardApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        make_fixture(cls.root)

    @classmethod
    def tearDownClass(cls):
        dashboard._validated.cache_clear()
        dashboard._detail.cache_clear()
        cls.folder.cleanup()

    def test_eight_strategies_filter_scenario_and_reconcile_daily_monthly_total(self):
        before = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in self.root.iterdir()
            if p.is_file()
        }
        result = dashboard.snapshot(directory=self.root)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["strategies"]), 8)
        self.assertEqual(len(result["comparison"]), 8)
        self.assertTrue(result["scope"]["artifact_hashes_checked"])
        self.assertFalse(result["scope"]["recomputed_or_sent_orders"])
        detail = result["detail"]
        self.assertAlmostEqual(
            detail["reconciliation"]["sum_daily_pnl_usd"],
            detail["summary"]["total_net_pnl_usd"],
        )
        self.assertAlmostEqual(
            detail["reconciliation"]["sum_monthly_pnl_usd"],
            detail["summary"]["total_net_pnl_usd"],
        )
        self.assertTrue(
            all(
                c["pair"] in ("EUR/USD", "AUD/USD")
                for r in detail["trades"]
                for c in r["contracts"]
            )
        )
        changed = dashboard.snapshot(
            dict(
                strategy="reference_USD_SGD_month",
                horizon="10",
                spread_multiplier="2",
                stub_shift_bp="25",
            ),
            directory=self.root,
        )
        self.assertEqual(changed["selection"]["strategy"], "reference_USD_SGD_month")
        selected = next(
            r for r in changed["strategies"] if r["id"] == "reference_USD_SGD_month"
        )
        self.assertEqual(selected["legs"][0]["near_receive"], "SGD")
        self.assertEqual(selected["legs"][0]["near_pay"], "USD")
        self.assertTrue(
            all(
                c["pair"] == "USD/SGD"
                for r in changed["detail"]["trades"]
                for c in r["contracts"]
            )
        )
        self.assertEqual(
            before,
            {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.iterdir()
                if p.is_file()
            },
        )

    def test_zero_trade_case_retains_zero_pnl_and_null_sharpe(self):
        result = dashboard.snapshot(
            dict(strategy="rv_EUR_NZD_quarter_turn"), directory=self.root
        )
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["detail"]["summary"]["signals"], 0)
        self.assertEqual(result["detail"]["summary"]["total_net_pnl_usd"], 0)
        self.assertIsNone(result["detail"]["summary"]["daily_nav_sharpe_252"])
        self.assertEqual(result["detail"]["trades"], [])

    def test_cache_validates_once_and_changed_artifact_never_reuses_old_success(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "copied"
            shutil.copytree(self.root, root)
            with patch.object(
                dashboard, "backtest_snapshot", wraps=dashboard.backtest_snapshot
            ) as validate:
                self.assertEqual(dashboard.snapshot(directory=root)["status"], "ready")
                self.assertEqual(
                    dashboard.snapshot(dict(horizon="3"), directory=root)["status"],
                    "ready",
                )
                self.assertEqual(validate.call_count, 1)
                with (root / "backtest-daily.csv").open("a") as stream:
                    stream.write("tampered\n")
                result = dashboard.snapshot(directory=root)
                self.assertEqual(result["status"], "unavailable")
                self.assertIsNone(result["detail"])
                self.assertEqual(result["comparison"], [])
                self.assertEqual(validate.call_count, 2)

    def test_missing_and_midload_update_return_no_performance(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(
                dashboard.snapshot(directory=Path(folder))["status"], "unavailable"
            )
        fingerprint = dashboard._fingerprint(self.root)
        with patch.object(
            dashboard, "_fingerprint", side_effect=[fingerprint, ("changed",)]
        ):
            result = dashboard.snapshot(directory=self.root)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("正在更新", result["reason"])
        self.assertIsNone(result["detail"])

    def test_invalid_selectors_do_not_silently_default(self):
        for params in (
            dict(horizon="5.0"),
            dict(horizon=""),
            dict(horizon="0"),
            dict(stub_shift_bp="nan"),
            dict(spread_multiplier="4"),
            dict(strategy="../../private"),
            dict(file=""),
        ):
            with self.assertRaises(ValueError):
                dashboard.snapshot(params, directory=self.root)

    def test_http_get_is_readonly_and_blank_duplicate_parameters_are_422(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        opener = build_opener(ProxyHandler({}))
        base = (
            f"http://127.0.0.1:{server.server_port}/api/fx-liquidity/strategy-backtests"
        )
        try:
            with (
                patch.object(dashboard, "DEFAULT_DIRECTORY", self.root),
                patch(
                    "backend.api.http_server.persist_runtime_documents",
                    side_effect=AssertionError("GET must not write"),
                ),
            ):
                with opener.open(base, timeout=30) as response:
                    result = json.loads(response.read())
                self.assertEqual(result["status"], "ready")
                self.assertEqual(result["selection"]["horizon"], 5)
                for query in (
                    "?horizon=",
                    "?strategy=",
                    "?horizon=&horizon=5",
                    "?bogus=",
                    "?spread_multiplier=nan",
                ):
                    with self.assertRaises(HTTPError) as failure:
                        opener.open(base + query, timeout=30)
                    self.assertEqual(failure.exception.code, 422)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
