"""Native FX forward points, market mapping and a scoped quote refresh."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from backend.api import http_server as api
from backend.market import bloomberg_client as client
from backend.market import product_reactions as products
from backend.market.backtesting import catalog
from backend.storage.sqlite_store import (
    connect,
    get_country_instruments,
    init_databases,
)
from tests.unit.backend.test_error_recovery import handler


def point(day, value):
    return dict(
        observation_date=day,
        value=value,
        source="bloomberg",
        source_run_id="fx-swap-test",
        received_at=day,
    )


class FxSwapProductTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def test_catalog_uses_verified_tenors_and_one_year_alias(self):
        items = products.fx_swap_instruments()
        self.assertEqual(len(items), 30)
        self.assertEqual(len({i["series_id"] for i in items}), 30)
        for item in items:
            self.assertEqual(item["unit"], "points")
            self.assertEqual(item["field"], "PX_LAST")
            if item["tenor"] == "1Y":
                self.assertIn("12M Curncy", item["ticker"])
        for country, pairs, count in (
            (
                "US",
                {"EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "NZD/USD", "USD/SGD"},
                30,
            ),
            ("UK", {"GBP/USD"}, 5),
            ("EA", {"EUR/USD"}, 5),
            ("DE", {"EUR/USD"}, 5),
            ("FR", {"EUR/USD"}, 5),
            ("IT", {"EUR/USD"}, 5),
            ("ES", {"EUR/USD"}, 5),
        ):
            selected = [i for i in items if country in i["markets"]]
            self.assertEqual({i["fx_pair"] for i in selected}, pairs)
            self.assertEqual(len(selected), count)

    def test_research_pairs_use_bloomberg_forward_tickers_with_usd_leg(self):
        by_pair = {}
        for item in products.fx_swap_instruments():
            by_pair.setdefault(item["fx_pair"], []).append(item)
        for pair, prefix in (
            ("AUD/USD", "AUD"),
            ("NZD/USD", "NZD"),
            ("USD/SGD", "SGD"),
        ):
            items = by_pair[pair]
            self.assertEqual(
                [i["ticker"] for i in items],
                [f"{prefix}{t} Curncy" for t in ("1W", "1M", "3M", "6M", "12M")],
            )
            for item in items:
                # No AU/NZ/SG market databases exist; the USD leg hosts them.
                self.assertEqual(item["country"], "US")
                self.assertEqual(item["markets"], ["US"])
                self.assertEqual(item["forward_scale"], 4)
                self.assertTrue(
                    item["series_id"].startswith(
                        f"PRODUCT_FXSWAP_{pair.replace('/', '')}_"
                    )
                )

    def test_negative_points_use_absolute_differences_for_all_periods(self):
        item = products.fx_swap_instruments()[0]
        rows = [
            point(day, value)
            for day, value in (
                ("2026-08-06", -150),
                ("2026-10-06", -130),
                ("2026-10-30", -110),
                ("2026-11-05", -100),
                ("2026-11-06", -95),
            )
        ]
        result = products.summarize(item, rows, date(2026, 11, 7))
        self.assertEqual(result["latest"]["value"], -95)
        for period, value in (
            ("daily", 5),
            ("weekly", 15),
            ("monthly", 35),
            ("3m", 55),
        ):
            self.assertEqual(result["changes"][period]["value"], value)
            self.assertEqual(result["changes"][period]["unit"], "points")

    def test_zero_and_sign_crossing_are_valid_quotes_not_returns(self):
        item = products.fx_swap_instruments()[0]
        for before, after in ((-5, 0), (0, 5), (-2, 3), (2, -3)):
            result = products.summarize(
                item,
                [point("2026-11-05", before), point("2026-11-06", after)],
                date(2026, 11, 7),
            )
            self.assertEqual(result["latest"]["value"], after)
            self.assertEqual(result["changes"]["daily"]["value"], after - before)
            self.assertEqual(len(result["trends"]["daily"]), 2)

    def test_registered_receipt_quotes_reach_projection_but_not_return_backtest(self):
        registered = [
            i
            for i in get_country_instruments()
            if i["asset_class"] == "fx_swap"
            and i["series_id"].startswith("PRODUCT_FXSWAP_")
        ]
        self.assertEqual(len(registered), 30)
        item = products.fx_swap_instruments()[0]
        with connect(products.COUNTRY_DIR / "market_ea.sqlite3") as conn:
            for day, value, source, receipt in (
                ("2091-01-01", 999, "bloomberg", "seed_test"),
                ("2091-01-02", 999, "official", "official"),
                ("2091-01-03", -8, "bloomberg", "fx-swap-verified-test"),
                ("2091-01-04", 0, "bloomberg", "fx-swap-verified-test"),
            ):
                conn.execute(
                    "INSERT OR REPLACE INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
                    (item["series_id"], day, value, source, receipt, day),
                )
        row = next(
            i
            for i in products.product_reactions(date(2091, 1, 4))["items"]
            if i["series_id"] == item["series_id"]
        )
        self.assertEqual(row["latest"]["value"], 0)
        self.assertEqual(row["changes"]["daily"]["value"], 8)
        with patch("backend.market.backtesting._history", return_value=[]):
            forwards = [i for i in catalog() if i["asset_class"] == "fx_swap"]
            self.assertEqual(len(forwards), 30)
            self.assertTrue(
                all(i["unit"] == "points" and i["kind"] == "fx_swap" for i in forwards)
            )

    def test_scoped_refresh_never_fetches_spot_or_rates(self):
        fx = products.fx_swap_instruments()[:2]
        bond = products.product_instruments()[0]
        with (
            patch.object(client, "get_country_instruments", return_value=[*fx, bond]),
            patch.object(client, "connection_status", return_value={"connected": True}),
            patch.object(
                client,
                "fetch_batch",
                return_value={"status": "current", "rows": 0, "country": "EA"},
            ) as fetch,
            patch.object(client, "update_job"),
        ):
            client.run_refresh(
                "fx-swap-only", {"dataset": "products", "asset_class": "fx_swap"}
            )
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(
            [call.args[1] for call in fetch.call_args_list], [[i] for i in fx]
        )

    def test_normal_refresh_also_requests_each_forward_tenor_individually(self):
        fx = products.fx_swap_instruments()[:2]
        bond = products.product_instruments()[0]
        with (
            patch.object(client, "get_country_instruments", return_value=[*fx, bond]),
            patch.object(client, "connection_status", return_value={"connected": True}),
            patch.object(
                client,
                "fetch_batch",
                return_value={"status": "current", "rows": 0, "country": "EA"},
            ) as fetch,
            patch.object(client, "update_job"),
        ):
            client.run_refresh("all-markets", {})
        self.assertEqual(
            [call.args[1] for call in fetch.call_args_list], [[fx[0]], [fx[1]], [bond]]
        )

    def test_first_normal_forward_fetch_limits_history_to_trend_window(self):
        item = products.fx_swap_instruments()[0]
        with (
            patch.object(client, "_latest_observation", return_value=None),
            patch.object(client, "_request_allowed", return_value=(True, "new")),
            patch.object(client, "_record_ledger"),
            patch.object(client, "_historical_rows", return_value=[]) as history,
        ):
            client.fetch_batch(item["country"], [item], "incremental")
        self.assertEqual(
            history.call_args.args[2], (date.today() - timedelta(days=200)).isoformat()
        )
        self.assertTrue(history.call_args.kwargs["trading_days_only"])

    def test_long_forward_failure_retries_complete_segments(self):
        item = products.fx_swap_instruments()[1]
        first = date.today() - timedelta(days=199)
        windows = []

        def history(tickers, field, start, end, **kwargs):
            if not windows:
                windows.append((start, end))
                raise RuntimeError("long request failed")
            windows.append((start, end))
            return [dict(ticker=tickers[0], date=start, value=-2)]

        with (
            patch.object(client, "_request_allowed", return_value=(True, "new")),
            patch.object(client, "_record_ledger"),
            patch.object(client, "_historical_rows", side_effect=history),
        ):
            result = client.fetch_batch(
                item["country"], [item], "incremental", start_override=first.isoformat()
            )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["rows"], 4)
        self.assertEqual(windows[1][0], first.isoformat())
        self.assertEqual(windows[-1][1], date.today().isoformat())
        for left, right in zip(windows[1:], windows[2:]):
            self.assertEqual(
                date.fromisoformat(left[1]) + timedelta(days=1),
                date.fromisoformat(right[0]),
            )
        self.assertTrue(
            all(
                (date.fromisoformat(end) - date.fromisoformat(start)).days < 60
                for start, end in windows[1:]
            )
        )

    def test_failed_forward_segment_does_not_commit_partial_history(self):
        item = products.fx_swap_instruments()[2]
        first = (date.today() - timedelta(days=199)).isoformat()
        path = products.COUNTRY_DIR / "market_ea.sqlite3"
        with connect(path) as conn:
            before = conn.execute(
                "SELECT COUNT(*) FROM observations WHERE series_id=?",
                (item["series_id"],),
            ).fetchone()[0]
        with (
            patch.object(client, "_request_allowed", return_value=(True, "new")),
            patch.object(client, "_record_ledger"),
            patch.object(
                client,
                "_historical_rows",
                side_effect=[
                    RuntimeError("bulk failed"),
                    [dict(ticker=item["ticker"], date=first, value=-1)],
                    RuntimeError("segment failed"),
                ],
            ),
        ):
            result = client.fetch_batch(
                item["country"], [item], "incremental", start_override=first
            )
        self.assertEqual(result["status"], "failed")
        self.assertIn("segment failed", result["message"])
        with connect(path) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM observations WHERE series_id=?",
                    (item["series_id"],),
                ).fetchone()[0],
                before,
            )

    def test_empty_forward_segment_is_failure_before_any_database_write(self):
        item = products.fx_swap_instruments()[0]
        with (
            patch.object(client, "_latest_observation", return_value=None),
            patch.object(client, "_request_allowed", return_value=(True, "new")),
            patch.object(client, "_record_ledger"),
            patch.object(client, "connect") as database,
            patch.object(
                client,
                "_historical_rows",
                side_effect=[RuntimeError("bulk failed"), []],
            ),
        ):
            result = client.fetch_batch(item["country"], [item], "incremental")
        self.assertEqual(result["status"], "failed")
        self.assertIn("no observations for a segment", result["message"])
        database.assert_not_called()

    def test_api_dispatches_fx_scope_and_rejects_unknown_scope(self):
        value = handler(
            "/api/products/refresh", {"confirm": True, "asset_class": "fx_swap"}
        )
        with (
            patch.object(api, "persist_runtime_documents"),
            patch.object(api.threading, "Thread") as thread,
        ):
            value.do_POST()
        self.assertEqual(value.response_status, 202)
        args = thread.call_args.kwargs["args"]
        self.assertEqual(
            args[1],
            {"dataset": "products", "retry_failed": True, "asset_class": "fx_swap"},
        )
        invalid = handler(
            "/api/products/refresh", {"confirm": True, "asset_class": "unknown"}
        )
        with (
            patch.object(api, "persist_runtime_documents"),
            patch.object(api.threading, "Thread") as worker,
        ):
            invalid.do_POST()
        self.assertEqual(invalid.response_status, 422)
        self.assertIn("分類", json.loads(invalid.wfile.getvalue())["error"])
        worker.assert_not_called()
