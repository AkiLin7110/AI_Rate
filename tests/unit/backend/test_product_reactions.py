"""Period arithmetic, source isolation and refresh coverage without a Terminal."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api import http_server
from backend.market import bloomberg_client as client
from backend.market import bloomberg_parallels as bridge
from backend.market import product_reactions as products
from backend.storage.sqlite_store import connect, init_databases


def point(day, value):
    return dict(
        observation_date=day,
        value=value,
        received_at="2026-11-07T01:00:00Z",
        source_run_id="test-fetch",
    )


class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.item = products.product_instruments()[0]

    def test_yield_moves_use_calendar_anchors_and_previous_trading_day(self):
        rows = [
            point("2026-08-06", 3),
            point("2026-10-06", 3.5),
            point("2026-10-30", 4),
            point("2026-11-05", 4.1),
            point("2026-11-06", 4.2),
        ]
        result = products.summarize(self.item, rows, date(2026, 11, 7))
        for period, expected, baseline in [
            ("daily", 10, "2026-11-05"),
            ("weekly", 20, "2026-10-30"),
            ("monthly", 70, "2026-10-06"),
            ("3m", 120, "2026-08-06"),
        ]:
            change = result["changes"][period]
            self.assertAlmostEqual(change["value"], expected)
            self.assertEqual(change["baseline_date"], baseline)
            self.assertEqual(change["unit"], "bp")
            self.assertEqual(result["trends"][period][0]["date"], baseline)

    def test_equity_and_fx_are_price_returns_not_point_differences(self):
        for item in products.product_instruments():
            if item["asset_class"] not in ("equity", "fx"):
                continue
            with self.subTest(item=item["name"]):
                result = products.summarize(
                    item,
                    [point("2026-11-05", 100), point("2026-11-06", 105)],
                    date(2026, 11, 7),
                )
                self.assertAlmostEqual(result["changes"]["daily"]["value"], 5)
                self.assertEqual(result["changes"]["daily"]["unit"], "%")

    def test_month_ends_leap_year_weekend_and_signed_yields(self):
        self.assertEqual(
            products.months_before(date(2024, 3, 31), 1), date(2024, 2, 29)
        )
        self.assertEqual(
            products.months_before(date(2026, 3, 31), 1), date(2026, 2, 28)
        )
        result = products.summarize(
            self.item,
            [point("2026-11-06", -0.1), point("2026-11-09", 0)],
            date(2026, 11, 9),
        )
        self.assertAlmostEqual(result["changes"]["daily"]["value"], 10)
        self.assertEqual(result["changes"]["daily"]["baseline_date"], "2026-11-06")

    def test_sparse_stale_missing_invalid_and_future_data(self):
        result = products.summarize(
            self.item,
            [
                point("2026-01-01", 3),
                point("2026-11-06", 4),
                point("2026-11-08", 99),
                point("2026-11-05", float("nan")),
            ],
            date(2026, 11, 7),
        )
        self.assertEqual(result["latest"]["value"], 4)
        self.assertTrue(
            all(change["value"] is None for change in result["changes"].values())
        )
        self.assertEqual(
            products.summarize(self.item, [], date(2026, 11, 7))["status"], "missing"
        )
        self.assertEqual(
            products.summarize(self.item, [point("2026-10-01", 1)], date(2026, 11, 7))[
                "status"
            ],
            "stale",
        )

    def test_catalogue_has_all_seven_markets_tenors_and_shared_euro_quotes(self):
        items = products.product_instruments()
        self.assertEqual(len({item["series_id"] for item in items}), len(items))
        for country in products.COUNTRIES:
            matching = [
                item
                for item in items
                if country in item.get("markets", [item["country"]])
            ]
            self.assertTrue(any(item["asset_class"] == "equity" for item in matching))
            self.assertTrue(any(item["asset_class"] == "fx" for item in matching))
            self.assertEqual(
                {item["tenor"] for item in matching if item["unit"] == "pct"},
                {f"{years}Y" for years in products.TENORS},
            )
        us_yield = next(
            item for item in items if item["series_id"] == "PRODUCT_US_GOVT_10Y"
        )
        self.assertEqual(us_yield["ticker"], "USGG10YR Index")

    def test_credit_spreads_are_absolute_bp_and_total_returns_are_percent(self):
        credit = [
            item
            for item in products.product_instruments()
            if item["asset_class"] == "credit"
        ]
        self.assertEqual(len(credit), 13)
        self.assertEqual(
            {item["credit_group"] for item in credit}, {"oas", "cds", "total_return"}
        )
        for item in credit:
            with self.subTest(item=item["name"]):
                self.assertEqual(item["markets"], [])
                result = products.summarize(
                    item,
                    [point("2026-11-05", 200), point("2026-11-06", 210)],
                    date(2026, 11, 7),
                )
                change = result["changes"]["daily"]
                self.assertAlmostEqual(
                    change["value"], 5 if item["credit_group"] == "total_return" else 10
                )
                self.assertEqual(
                    change["unit"],
                    "%" if item["credit_group"] == "total_return" else "bp",
                )
                if item["credit_group"] == "oas":
                    self.assertEqual(client._transform(0.91, item["transform"]), 91)
                if item["credit_group"] == "cds":
                    self.assertEqual(
                        client._transform(61.435, item["transform"]), 61.435
                    )

    def test_credit_zero_and_negative_spreads_remain_valid(self):
        item = next(
            item
            for item in products.product_instruments()
            if item.get("credit_group") == "oas"
        )
        result = products.summarize(
            item,
            [point("2026-11-04", -1), point("2026-11-05", 0), point("2026-11-06", 2)],
            date(2026, 11, 7),
        )
        self.assertEqual(result["changes"]["daily"]["value"], 2)
        self.assertEqual(result["changes"]["daily"]["baseline_date"], "2026-11-05")


class SwapSpreadTests(unittest.TestCase):
    def setUp(self):
        self.instruments = products.product_instruments()
        self.rows = {
            "PRODUCT_USD_IRS_10Y": [
                point("2026-08-06", 4.1),
                point("2026-10-06", 4.1),
                point("2026-10-30", 4.1),
                point("2026-11-05", 4.1),
                dict(point("2026-11-06", 4.2), source_run_id="swap-receipt"),
            ],
            "PRODUCT_US_GOVT_10Y": [
                point("2026-08-06", 4.6),
                point("2026-10-06", 4.5),
                point("2026-10-30", 4.4),
                point("2026-11-05", 4.3),
                dict(point("2026-11-06", 4.35), source_run_id="bond-receipt"),
            ],
        }

    def spread(self, series="PRODUCT_US_SWAP_SPREAD_10Y"):
        return next(
            item
            for item in products.swap_spread_reactions(
                self.instruments, self.rows, date(2026, 11, 7)
            )
            if item["series_id"] == series
        )

    def test_same_day_spread_and_period_changes_are_absolute_bp(self):
        spread = self.spread()
        self.assertEqual(spread["unit"], "bp")
        self.assertAlmostEqual(spread["latest"]["value"], -15)
        for period, expected in (
            ("daily", 5),
            ("weekly", 15),
            ("monthly", 25),
            ("3m", 35),
        ):
            self.assertAlmostEqual(spread["changes"][period]["value"], expected)
            self.assertEqual(spread["changes"][period]["unit"], "bp")
        legs = spread["latest"]["components"]
        self.assertEqual(
            [leg["source_run_id"] for leg in legs], ["swap-receipt", "bond-receipt"]
        )
        self.assertEqual(
            [leg["ticker"] for leg in legs], ["USOSFR10 Curncy", "USGG10YR Index"]
        )
        self.assertTrue(all(leg["date"] == "2026-11-06" for leg in legs))

    def test_unmatched_invalid_and_future_legs_never_fill_history(self):
        self.rows["PRODUCT_USD_IRS_10Y"].extend(
            [
                point("2026-11-07", 99),
                point("2026-11-08", 99),
                point("2026-11-04", float("nan")),
            ]
        )
        self.rows["PRODUCT_US_GOVT_10Y"].extend(
            [
                point("2026-11-08", 1),
                point("2026-11-04", 1),
            ]
        )
        spread = self.spread()
        self.assertEqual(spread["latest"]["date"], "2026-11-06")
        self.assertAlmostEqual(spread["latest"]["value"], -15)
        self.assertNotIn(
            "2026-11-04", [point["date"] for point in spread["trends"]["weekly"]]
        )
        self.rows["PRODUCT_US_GOVT_10Y"] = [point("2026-11-03", 4)]
        self.assertEqual(self.spread()["status"], "missing")
        self.rows["PRODUCT_US_GOVT_10Y"] = []
        self.assertIsNone(self.spread()["latest"])

    def test_zero_spread_and_missing_baseline_are_preserved(self):
        self.rows["PRODUCT_US_GOVT_10Y"] = [point("2026-11-06", 4.2)]
        spread = self.spread()
        self.assertEqual(spread["latest"]["value"], 0)
        self.assertIsNone(spread["changes"]["daily"]["value"])

    def test_all_markets_pair_correct_curves_without_fetching_synthetic_tickers(self):
        spreads = products.swap_spread_reactions(
            self.instruments, {}, date(2026, 11, 7)
        )
        self.assertEqual(len(spreads), 6 * len(products.TENORS))
        self.assertFalse(
            any(
                item["asset_class"] == "swap_spread"
                for item in products.product_instruments()
            )
        )
        for country in products.COUNTRIES:
            matching = [item for item in spreads if country in item["markets"]]
            self.assertEqual(
                {item["tenor"] for item in matching},
                {f"{years}Y" for years in products.TENORS},
            )
        for country, prefix in (
            ("US", "USOSFR"),
            ("UK", "BPSO"),
            ("DE", "EUSA"),
            ("FR", "EUSA"),
            ("IT", "EUSA"),
            ("ES", "EUSA"),
        ):
            self.assertIn(
                prefix, self.spread(f"PRODUCT_{country}_SWAP_SPREAD_10Y")["ticker"]
            )
        self.assertIn(
            "歐元區以德國公債為基準", self.spread("PRODUCT_DE_SWAP_SPREAD_10Y")["quote"]
        )


class StorageAndRefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def test_only_bloomberg_receipts_reach_the_projection(self):
        series = products.product_instruments()[0]["series_id"]
        with connect(products.COUNTRY_DIR / "market_us.sqlite3") as conn:
            for day, source, receipt, value in [
                ("2091-01-01", "bloomberg", "seed_example", 99),
                ("2091-01-02", "official", "review", 98),
                ("2091-01-03", "bloomberg", "", 97),
                ("2091-01-04", "bloomberg", "product-receipt", 4),
            ]:
                conn.execute(
                    "INSERT OR REPLACE INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
                    (series, day, value, source, receipt, "2091-01-05T00:00:00Z"),
                )
        data = products.product_reactions(date(2091, 1, 5))
        row = next(item for item in data["items"] if item["series_id"] == series)
        self.assertEqual(row["latest"]["value"], 4)
        self.assertIsNone(row["changes"]["daily"]["value"])
        # The derived projection must not reintroduce rejected source rows.
        swap_series = "PRODUCT_USD_IRS_1Y"
        with connect(products.COUNTRY_DIR / "market_us.sqlite3") as conn:
            for day in ("2091-01-01", "2091-01-02", "2091-01-03", "2091-01-04"):
                conn.execute(
                    "INSERT OR REPLACE INTO observations(series_id,observation_date,value,source,source_run_id,received_at) VALUES(?,?,?,?,?,?)",
                    (
                        swap_series,
                        day,
                        4.2,
                        "bloomberg",
                        "swap-receipt",
                        "2091-01-05T00:00:00Z",
                    ),
                )
        data = products.product_reactions(date(2091, 1, 5))
        spread = next(
            item
            for item in data["items"]
            if item["series_id"] == "PRODUCT_US_SWAP_SPREAD_1Y"
        )
        self.assertAlmostEqual(spread["latest"]["value"], 20)
        self.assertIsNone(spread["changes"]["daily"]["value"])

    def test_more_than_eight_instruments_are_all_fetched(self):
        items = [
            dict(item, country="US", asset_class="cash")
            for item in products.product_instruments()[:11]
        ]
        with (
            patch.object(client, "connection_status", return_value={"connected": True}),
            patch.object(client, "get_country_instruments", return_value=items),
            patch.object(
                client, "fetch_batch", return_value={"status": "success", "rows": 1}
            ) as fetch,
            patch.object(client, "update_job") as update,
        ):
            client.run_refresh("products-test", {"dataset": "products"})
        self.assertEqual([len(call.args[1]) for call in fetch.call_args_list], [8, 3])
        self.assertEqual(update.call_args.args[1], "success")

    def test_failed_batch_isolates_bad_security_and_records_partial_result(self):
        items = products.product_instruments()[:2]
        results = [
            {"status": "failed"},
            {"status": "success", "rows": 5},
            {"status": "failed", "message": "Not authorized"},
        ]
        with (
            patch.object(client, "connection_status", return_value={"connected": True}),
            patch.object(client, "get_country_instruments", return_value=items),
            patch.object(client, "fetch_batch", side_effect=results),
            patch.object(client, "update_job") as update,
        ):
            client.run_refresh("products-test", {"dataset": "products"})
        self.assertEqual(update.call_args.args[1], "partial")
        self.assertEqual(len(update.call_args.args[4]["batches"]), 2)

    def test_partial_native_response_is_not_written(self):
        items = products.product_instruments()[:2]
        with patch.object(
            client,
            "_historical_rows",
            return_value=[dict(ticker=items[0]["ticker"], date="2092-01-02", value=4)],
        ):
            result = client.fetch_batch(
                "US",
                items,
                "products-native-coverage",
                start_override="2092-01-01",
                end_override="2092-01-03",
            )
        self.assertEqual(result["status"], "failed")
        with connect(products.COUNTRY_DIR / "market_us.sqlite3") as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM observations WHERE observation_date='2092-01-02' AND series_id LIKE 'PRODUCT_%'"
                ).fetchone()[0],
                0,
            )

    def test_watermark_does_not_skip_new_or_lagging_series(self):
        series = products.product_instruments()[0]["series_id"]
        self.assertIsNone(client._latest_observation("US", [series, "not-loaded-yet"]))

    def test_credit_oas_is_normalized_to_bp_in_storage(self):
        item = next(
            item
            for item in products.product_instruments()
            if item.get("credit_group") == "oas"
        )
        with patch.object(
            client,
            "_historical_rows",
            return_value=[dict(ticker=item["ticker"], date="2094-01-02", value=0.91)],
        ):
            result = client.fetch_batch(
                item["country"],
                [item],
                "credit-oas-units",
                start_override="2094-01-01",
                end_override="2094-01-03",
            )
        self.assertEqual(result["status"], "success")
        with connect(products.COUNTRY_DIR / "market_us.sqlite3") as conn:
            row = conn.execute(
                "SELECT value,raw_value FROM observations WHERE series_id=? AND observation_date='2094-01-02'",
                (item["series_id"],),
            ).fetchone()
        self.assertEqual(row["value"], 91)
        self.assertEqual(row["raw_value"], "0.91")

    def test_explicit_product_refresh_reloads_successful_same_day_request(self):
        item = products.product_instruments()[0]
        arguments = ("US", [item], "products-same-day")
        dates = dict(start_override="2093-01-01", end_override="2093-01-02")
        with patch.object(
            client,
            "_historical_rows",
            side_effect=[
                [dict(ticker=item["ticker"], date="2093-01-02", value=4)],
                [dict(ticker=item["ticker"], date="2093-01-02", value=4.1)],
            ],
        ) as fetch:
            self.assertEqual(
                client.fetch_batch(*arguments, **dates)["status"], "success"
            )
            self.assertEqual(
                client.fetch_batch(*arguments, **dates)["status"], "cached"
            )
            self.assertEqual(
                client.fetch_batch(*arguments, **dates, refresh_cached=True)["status"],
                "success",
            )
            self.assertEqual(fetch.call_count, 2)
        with connect(products.COUNTRY_DIR / "market_us.sqlite3") as conn:
            value = conn.execute(
                "SELECT value FROM observations WHERE series_id=? AND observation_date='2093-01-02'",
                (item["series_id"],),
            ).fetchone()[0]
        self.assertEqual(value, 4.1)

    def test_product_history_disables_holiday_filling_on_both_transports(self):
        frame = Mock(empty=False, columns=["PX_LAST"])
        frame.iterrows.return_value = iter(
            [("2026-01-02", SimpleNamespace(iloc=[4.5]))]
        )
        blp = SimpleNamespace(bdh=Mock(return_value=frame))
        with (
            patch.object(client.sys, "platform", "win32"),
            patch.object(client, "_get_blp", return_value=blp),
        ):
            client._historical_rows(
                ["A Index"],
                "PX_LAST",
                "2026-01-01",
                "2026-01-03",
                trading_days_only=True,
            )
        self.assertNotIn("Fill", blp.bdh.call_args.kwargs)
        self.assertNotIn("Days", blp.bdh.call_args.kwargs)
        with (
            patch.object(client.sys, "platform", "darwin"),
            patch.object(bridge, "historical_rows", return_value=[]) as history,
        ):
            client._historical_rows(
                ["A Index"],
                "PX_LAST",
                "2026-01-01",
                "2026-01-03",
                trading_days_only=True,
            )
        self.assertTrue(history.call_args.kwargs["trading_days_only"])

    def test_api_can_read_cache_and_queues_only_product_refresh(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), http_server.ApiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base + "/api/products") as response:
                data = json.load(response)
            self.assertEqual(data["countries"], list(products.COUNTRIES))
            with self.assertRaises(HTTPError) as error:
                urlopen(
                    Request(
                        base + "/api/products/refresh",
                        data=b"{}",
                        headers={"Content-Type": "application/json"},
                    )
                )
            self.assertEqual(error.exception.code, 422)
            dispatched = threading.Event()
            with patch.object(
                http_server, "run_refresh", side_effect=lambda *_: dispatched.set()
            ) as run:
                with urlopen(
                    Request(
                        base + "/api/products/refresh",
                        data=b'{"confirm":true}',
                        headers={"Content-Type": "application/json"},
                    )
                ) as response:
                    self.assertEqual(response.status, 202)
                    job = json.load(response)
                self.assertTrue(dispatched.wait(timeout=2))
                run.assert_called_once_with(
                    job["job_id"], {"dataset": "products", "retry_failed": True}
                )
        finally:
            server.shutdown()
            server.server_close()
