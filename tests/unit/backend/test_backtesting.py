"""Deterministic research-engine and HTTP contract checks; no business-data writes."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.market.backtesting import (
    _history,
    catalog,
    csv_history,
    parameters,
    run_backtest,
    simulate,
)
from backend.storage.sqlite_store import connect


def points(values):
    return [
        dict(
            observation_date=(date(2026, 1, 1) + timedelta(days=i)).isoformat(),
            value=value,
            source="official",
        )
        for i, value in enumerate(values)
    ]


def params(**overrides):
    return parameters(
        dict(
            start_date="2026-01-01",
            end_date="2026-02-28",
            lookback=2,
            holding_period=2,
            threshold_bp=5,
            cost_bp=1,
            **overrides,
        )
    )


class BacktestTests(unittest.TestCase):
    def test_next_observation_entry_direction_cost_and_open_position(self):
        result = simulate(points([4, 4.1, 4.2, 4.5, 4.6, 4.7, 4.8]), params())
        first, second = result["trades"]
        self.assertEqual(first["signal_date"], "2026-01-03")
        self.assertEqual(first["entry_date"], "2026-01-04")
        self.assertEqual(first["mark_date"], "2026-01-06")
        self.assertEqual(first["direction"], -1)
        self.assertAlmostEqual(first["net_bp"], 19)
        self.assertEqual(second["entry_date"], "2026-01-07")
        self.assertEqual(second["status"], "open")
        self.assertAlmostEqual(second["net_bp"], -0.5)
        self.assertAlmostEqual(result["net_bp"], 18.5)
        self.assertAlmostEqual(result["realized_bp"], 19)
        self.assertEqual(result["win_rate"], 1)
        self.assertAlmostEqual(result["equity"][-1]["net_bp"], result["net_bp"])
        self.assertEqual(
            [row["value"] for row in result["equity"]],
            [4, 4.1, 4.2, 4.5, 4.6, 4.7, 4.8],
        )

    def test_drawdown_marks_intratrade_adverse_excursion(self):
        result = simulate(points([4, 4.1, 4.2, 4.3, 4.0, 4.5]), params())
        self.assertAlmostEqual(result["max_drawdown_bp"], 30.5)
        self.assertAlmostEqual(result["net_bp"], 19)

    def test_mean_reversion_uses_previous_window_and_opposite_direction(self):
        payload = params()
        payload["strategy"] = "mean_reversion"
        result = simulate(points([4, 4, 4.2, 4.3, 4.2, 4.1]), payload)
        trade = result["trades"][0]
        self.assertEqual(trade["direction"], 1)
        self.assertAlmostEqual(trade["net_bp"], 19)
        self.assertEqual(result["signal"]["direction"], -1)

    def test_falling_yield_momentum_is_long_duration(self):
        result = simulate(points([4.8, 4.7, 4.6, 4.5, 4.4, 4.3]), params())
        self.assertEqual(result["trades"][0]["direction"], 1)
        self.assertAlmostEqual(result["net_bp"], 19)

    def test_exact_threshold_is_inclusive_despite_float_representation(self):
        result = simulate(points([4, 4.02, 4.05, 4.10]), params())
        self.assertEqual(len(result["trades"]), 1)

    def test_single_in_range_observation_is_insufficient_even_with_warmup(self):
        p = params()
        p["start_date"] = "2026-01-04"
        result = simulate(points([4, 4.1, 4.2, 4.3]), p)
        self.assertEqual(result["status"], "insufficient_data")

    def test_end_date_truncation_and_future_changes_cannot_change_past(self):
        p = params()
        p["end_date"] = "2026-01-06"
        a = simulate(points([4, 4.1, 4.2, 4.3, 4.4, 4.5, 99]), p)
        b = simulate(points([4, 4.1, 4.2, 4.3, 4.4, 4.5, -99]), p)
        self.assertEqual(a, b)
        longer = simulate(points([4, 4.1, 4.2, 4.3, 4.4, 4.5, -99]), params())
        self.assertEqual(a["trades"][0], longer["trades"][0])

    def test_warmup_is_allowed_but_no_trade_before_start(self):
        p = params()
        p["start_date"] = "2026-01-04"
        result = simulate(points([4, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6]), p)
        self.assertEqual(result["warmup_count"], 3)
        self.assertEqual(result["trades"][0]["entry_date"], "2026-01-05")
        self.assertEqual(result["equity"][0]["date"], "2026-01-04")
        self.assertEqual(result["equity"][0]["value"], 4.3)
        self.assertEqual(result["equity"][0]["net_bp"], 0)

    def test_insufficient_and_no_signal_are_distinct(self):
        empty = simulate([], params())
        short = simulate(points([4, 4.1]), params())
        flat = simulate(points([4] * 20), params())
        self.assertEqual(empty["status"], "insufficient_data")
        self.assertEqual(short["status"], "insufficient_data")
        self.assertEqual(flat["status"], "ok")
        self.assertIsNone(flat["win_rate"])
        self.assertEqual(flat["trades"], [])
        self.assertIsNone(flat["signal"])

    def test_csv_sorts_but_rejects_duplicates_bad_dates_and_nonfinite(self):
        rows = csv_history("date,value\n2026-01-02,4.2\n2026-01-01,4.1")
        self.assertEqual(rows[0]["value"], 4.1)
        for text in [
            "date,value\n2026-01-01,4\n2026-01-01,5",
            "date,value\n2026-01-99,4",
            "date,value\n2026-01-01,NaN",
            "date,value\n2026-01-01,Infinity",
            "date,value\n2026-01-01,1e308",
            "date,value\n2026-01-01,4,extra",
            "x,y\n2026-01-01,4",
            "date,value\n",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                csv_history(text)

    def test_parameter_validation(self):
        invalid = [
            {"lookback": 2.1},
            {"lookback": True},
            {"lookback": None},
            {"holding_period": 0},
            {"cost_bp": -1},
            {"cost_bp": "NaN"},
            {"threshold_bp": 0},
            {"strategy": "unknown"},
            {"kind": "unknown"},
            {"normal_lookback": 1},
            {"normal_lookback": 2521},
            {"normal_lookback": 2.5},
            {"country": "../US"},
            {"start_date": "2026-03-01"},
            {"end_date": "bad"},
        ]
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValueError):
                parameters({**params(), **values})
        with self.assertRaises(ValueError):
            parameters([])

    def test_storage_excludes_seed_unrecognized_source_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("backend.market.backtesting.COUNTRY_DIR", Path(folder)):
                with connect(Path(folder) / "market_us.sqlite3") as conn:
                    conn.execute(
                        "CREATE TABLE observations (series_id,observation_date,value,source,source_run_id)"
                    )
                    conn.executemany(
                        "INSERT INTO observations VALUES (?,?,?,?,?)",
                        [
                            ("x", "2026-01-01", 4, "bloomberg", "request"),
                            ("x", "2026-01-02", 4.1, "official", None),
                            ("x", "2026-01-03", 99, "bloomberg", "seed_rates_1y"),
                            ("x", "2026-01-04", 99, "sample", None),
                            ("x", "2026-01-05", float("inf"), "bloomberg", None),
                        ],
                    )
                self.assertEqual(len(_history("US", "x")), 2)

    def test_catalog_filters_out_prices_and_inactive_instruments(self):
        with tempfile.TemporaryDirectory() as folder:
            with (
                patch("backend.market.backtesting.COUNTRY_DIR", Path(folder)),
                patch("backend.market.backtesting.COUNTRIES", ("US",)),
                patch("backend.market.backtesting._history", return_value=[]),
            ):
                with connect(Path(folder) / "market_us.sqlite3") as conn:
                    conn.execute(
                        "CREATE TABLE instruments (series_id,country,name,ticker,tenor,asset_class,unit,active)"
                    )
                    conn.executemany(
                        "INSERT INTO instruments VALUES (?,?,?,?,?,?,?,?)",
                        [
                            ("yield", "US", "Yield", "Y", "10Y", "cash", "pct", 1),
                            ("price", "US", "Price", "P", "10Y", "future", "price", 1),
                            ("old", "US", "Old", "O", "10Y", "irs", "pct", 0),
                        ],
                    )
                ids = {x["series_id"] for x in catalog()}
                self.assertIn("yield", ids)
                self.assertNotIn("price", ids)
                self.assertNotIn("old", ids)
                self.assertIn("PRODUCT_US_EQUITY", ids)

    def test_http_catalog_csv_execution_and_invalid_parameters(self):
        from backend.api.http_server import ApiHandler

        instrument = dict(
            series_id="US_TEST",
            country="US",
            name="Test yield",
            ticker="TEST",
            tenor="10Y",
            points=0,
            first_date=None,
            last_date=None,
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), ApiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch("backend.market.backtesting.catalog", return_value=[instrument]):
                base = f"http://127.0.0.1:{server.server_port}/api/backtests"
                with urlopen(base + "/instruments") as response:
                    self.assertEqual(json.load(response)["items"], [instrument])
                payload = dict(
                    **params(),
                    series_id="US_TEST",
                    csv_text="date,value\n"
                    + "\n".join(
                        f'{r["observation_date"]},{r["value"]}'
                        for r in points([4, 4.1, 4.2, 4.3, 4.4, 4.5])
                    ),
                )

                def post(body):
                    return urlopen(
                        Request(
                            base + "/run",
                            data=json.dumps(body).encode(),
                            headers={"Content-Type": "application/json"},
                        )
                    )

                with post(payload) as response:
                    result = json.load(response)["results"][0]
                    self.assertAlmostEqual(result["net_bp"], 19)
                    self.assertEqual(result["sources"], ["user_csv"])
                for bad in [
                    {**payload, "lookback": 1},
                    {**payload, "series_id": "all"},
                    {**payload, "series_id": "missing"},
                ]:
                    with self.assertRaises(HTTPError) as error:
                        post(bad)
                    self.assertEqual(error.exception.code, 422)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_discovery_ranks_valid_results_and_keeps_missing_data(self):
        items = [dict(series_id=s, country="US") for s in ["empty", "loser", "winner"]]
        with (
            patch("backend.market.backtesting.catalog", return_value=items),
            patch(
                "backend.market.backtesting._history",
                side_effect=[
                    [],
                    points([4, 4.1, 4.2, 4.5, 4.4, 4.3]),
                    points([4, 4.1, 4.2, 4.3, 4.4, 4.5]),
                ],
            ),
        ):
            result = run_backtest(params())
        self.assertEqual(
            [r["instrument"]["series_id"] for r in result["results"]],
            ["winner", "loser", "empty"],
        )
