"""Daily moves exclude the event from their baseline and never invent causes."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.market import daily_anomalies as daily
from backend.market.relative_value import basket_history
from tests.unit.backend.test_error_recovery import handler


def fixture():
    days, day = [], date(2026, 9, 1)
    while len(days) < 22:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += timedelta(days=1)
    values = [4 + (i % 2) * 0.01 for i in range(21)] + [4.05]
    return [
        dict(observation_date=day, value=value, source="bloomberg")
        for day, value in zip(days, values)
    ]


class DailyAnomalyTests(unittest.TestCase):
    def setUp(self):
        self.rows = fixture()
        self.item = dict(
            country="UK",
            series_id="test",
            name="UK 10Y",
            ticker="TEST",
            kind="yield",
            unit="pct",
        )
        self.p = daily.parameters(dict(as_of=self.rows[-1]["observation_date"]))

    def test_one_bp_normal_five_bp_event_uses_absolute_mean_and_excludes_event(self):
        row = daily.move_profile(self.rows, self.item, self.p)
        self.assertEqual(row["status"], "ok")
        self.assertTrue(row["is_anomaly"])
        self.assertEqual(row["sample_count"], 20)
        self.assertAlmostEqual(row["mean_abs_bp"], 1)
        self.assertAlmostEqual(row["mean_bp"], 0)
        self.assertAlmostEqual(row["move_bp"], 5)
        self.assertAlmostEqual(row["ratio"], 5)
        self.assertAlmostEqual(row["threshold_bp"], 2)
        future = [*self.rows, dict(observation_date="2026-11-02", value=999)]
        self.assertEqual(row, daily.move_profile(future, self.item, self.p))
        changed = [*self.rows[:-1], {**self.rows[-1], "value": 3.95}]
        other = daily.move_profile(changed, self.item, self.p)
        self.assertAlmostEqual(other["mean_abs_bp"], 1)
        self.assertAlmostEqual(other["move_bp"], -5)
        self.assertTrue(other["is_anomaly"])

    def test_floor_and_exact_threshold_are_respected(self):
        row = daily.move_profile(self.rows, self.item, {**self.p, "min_move_bp": 6})
        self.assertFalse(row["is_anomaly"])
        equal = [*self.rows[:-1], {**self.rows[-1], "value": 4.02}]
        self.assertTrue(daily.move_profile(equal, self.item, self.p)["is_anomaly"])

    def test_twenty_baseline_moves_plus_event_require_twenty_two_quotes(self):
        row = daily.move_profile(self.rows[1:], self.item, self.p)
        self.assertEqual(row["status"], "insufficient_data")
        self.assertEqual(row["sample_count"], 19)
        self.assertFalse(row["is_anomaly"])

    def test_zero_baseline_is_finite_and_uses_minimum_move(self):
        rows = [{**row, "value": 4} for row in self.rows]
        rows[-1]["value"] = 4.03
        result = daily.move_profile(rows, self.item, self.p)
        self.assertTrue(result["is_anomaly"])
        self.assertIsNone(result["ratio"])
        self.assertEqual(result["mean_abs_bp"], 0)
        json.dumps(result, allow_nan=False)

    def test_native_bp_and_prices_have_explicit_correct_units(self):
        native = daily.move_profile(
            [{**r, "value": r["value"] * 100} for r in self.rows],
            {**self.item, "unit": "bp"},
            self.p,
        )
        self.assertAlmostEqual(native["move_bp"], 5)
        prices = []
        price = 100
        for i, row in enumerate(self.rows):
            if i:
                price *= 1.05 if i == 21 else (1.01 if i % 2 else 0.99)
            prices.append({**row, "value": price})
        result = daily.move_profile(prices, {**self.item, "unit": "index"}, self.p)
        self.assertEqual(result["unit"], "return_bp")
        self.assertAlmostEqual(result["mean_abs_bp"], 100)
        self.assertAlmostEqual(result["move_bp"], 500)
        self.assertAlmostEqual(result["ratio"], 5)

    def test_stale_multiday_and_sparse_quotes_never_become_daily_anomalies(self):
        self.assertEqual(
            daily.move_profile(self.rows[:-1], self.item, self.p)["status"],
            "stale_data",
        )
        gap = [*self.rows[:-2], self.rows[-1]]
        self.assertEqual(
            daily.move_profile(gap, self.item, self.p)["status"], "gap_data"
        )
        baseline_gap = [*self.rows[:5], *self.rows[6:]]
        self.assertEqual(
            daily.move_profile(baseline_gap, self.item, self.p)["status"],
            "insufficient_data",
        )
        self.assertTrue(daily.single_session("2026-09-04", "2026-09-07"))
        self.assertFalse(daily.single_session("2026-09-03", "2026-09-07"))

    def test_invalid_points_and_weekend_quotes_do_not_pollute_baseline(self):
        rows = [
            *self.rows,
            dict(observation_date="2026-09-05", value=999),
            dict(observation_date="invalid", value=4),
            dict(observation_date="2026-09-06", value=float("inf")),
        ]
        self.assertEqual(
            daily.move_profile(rows, self.item, self.p),
            daily.move_profile(self.rows, self.item, self.p),
        )

    def test_curve_contributions_add_to_actual_spread_move(self):
        item = {
            **self.item,
            "kind": "curve",
            "legs": [
                dict(country="UK", series_id="a", name="10Y"),
                dict(country="UK", series_id="b", name="2Y"),
            ],
        }
        a = [{**r, "value": r["value"] + i * 0.01} for i, r in enumerate(self.rows)]
        b = [{**r, "value": 3 + i * 0.01} for i, r in enumerate(self.rows)]
        points = basket_history(item, lambda country, series: a if series == "a" else b)
        result = daily.move_profile(points, item, self.p)
        self.assertAlmostEqual(
            sum(x["contribution_bp"] for x in result["contributions"]),
            result["move_bp"],
        )

    def test_same_day_saved_body_is_a_lead_with_original_time_not_causality(self):
        day = self.p["as_of"]
        report = dict(
            id="news",
            title="UK rates",
            report_type="BBG News",
            published_date=day + "T15:30:00",
            source_url="https://example.com/news",
            body="UK gilt yields rose after inflation data changed the expected policy rate path.",
            updated_at="2026-11-01",
        )
        result = daily.source_context(self.item, [report], day)
        self.assertEqual(result["status"], "leads")
        self.assertEqual(result["leads"][0]["published_at"], day + "T15:30:00")
        self.assertEqual(result["leads"][0]["scope"], "market")
        self.assertTrue(result["leads"][0]["retrospective"])
        chinese = {
            **report,
            "body": "英國公債殖利率因通膨數據超出預期而上升，市場正在重新評估央行利率路徑。",
        }
        self.assertEqual(
            len(daily.source_context(self.item, [chinese], day)["leads"]), 1
        )
        french = {
            **report,
            "body": "French government bond yields rose after inflation data changed the policy rate path.",
        }
        self.assertEqual(
            len(
                daily.source_context({**self.item, "country": "FR"}, [french], day)[
                    "leads"
                ]
            ),
            1,
        )
        for replacement in (
            {"published_date": "2026-11-01"},
            {"source_url": "javascript:alert(1)"},
            {
                "body": "US Treasury yields rose as inflation and policy risks increased."
            },
            {"body": "", "inference": report["body"]},
        ):
            self.assertEqual(
                daily.source_context(self.item, [{**report, **replacement}], day)[
                    "leads"
                ],
                [],
            )
        self.assertEqual(
            daily.source_context(self.item, [], day, "unavailable")["status"],
            "unavailable",
        )

    def test_scan_shares_histories_and_validates_inputs(self):
        def catalog(history_loader=None):
            history = history_loader("UK", "test")
            self.assertEqual(len(history), 22)
            self.assertEqual(history[-1]["observation_date"], self.p["as_of"])
            return [self.item]

        with (
            patch.object(daily.backtesting, "catalog", side_effect=catalog),
            patch.object(
                daily.backtesting,
                "_history",
                return_value=[
                    *self.rows,
                    dict(observation_date="2026-11-01", value=99, source="bloomberg"),
                ],
            ) as load,
            patch.object(daily, "dated_reports", return_value=([], "ok", False)),
        ):
            result = daily.scan(dict(as_of=self.p["as_of"]))
        load.assert_called_once_with("UK", "test")
        self.assertEqual(
            result["summary"], dict(total=1, eligible=1, anomalies=1, unavailable=0)
        )
        for bad in (
            {"lookback": True},
            {"multiple": float("nan")},
            {"as_of": "wrong"},
            {"min_move_bp": 0},
            {"as_of": "2099-01-01"},
        ):
            with self.assertRaises(ValueError):
                daily.parameters(bad)
        self.assertEqual(
            daily.parameters(dict(as_of="2026-11-15"))["as_of"], "2026-11-13"
        )

    def test_excerpt_index_is_shared_without_cross_market_leakage(self):
        day = self.p["as_of"]
        report = dict(
            id="uk",
            title="UK news",
            report_type="BBG News",
            published_date=day,
            source_url="https://example.com/news",
            body="UK gilt yields rose after inflation data changed the expected policy rate path.",
        )
        cache = {}
        with patch.object(
            daily, "indexed_excerpts", wraps=daily.indexed_excerpts
        ) as parse:
            uk = daily.source_context(self.item, [report], day, excerpt_cache=cache)
            us = daily.source_context(
                {**self.item, "country": "US"}, [report], day, excerpt_cache=cache
            )
        parse.assert_called_once()
        self.assertEqual(len(uk["leads"]), 1)
        self.assertEqual(us["leads"], [])

    def test_http_scan_is_read_only_and_validation_is_422(self):
        value = handler("/api/market/daily-anomalies", dict(as_of=self.p["as_of"]))
        with (
            patch.object(daily, "scan", return_value={"summary": {"total": 0}}),
            patch("backend.api.http_server.persist_runtime_documents") as persist,
        ):
            value.do_POST()
        self.assertEqual(value.response_status, 200)
        persist.assert_not_called()
        invalid = handler("/api/market/daily-anomalies", {"lookback": 0})
        invalid.do_POST()
        self.assertEqual(invalid.response_status, 422)

    def test_report_query_preserves_same_day_timestamps_and_reports_text_limit(self):
        day = self.p["as_of"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sources.sqlite3"
            with sqlite3.connect(path) as conn:
                conn.execute(
                    "CREATE TABLE reports(id,title,report_type,source_name,source_url,published_date,report_date,created_at,updated_at,pdf_filename,body)"
                )
                conn.executemany(
                    "INSERT INTO reports VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (
                            "same",
                            "news",
                            "BBG News",
                            "BBG",
                            "https://example.com/news",
                            day + "T23:59:59",
                            day,
                            day,
                            day,
                            "",
                            "x" * 10001,
                        ),
                        (
                            "future",
                            "future",
                            "BBG News",
                            "BBG",
                            "https://example.com/future",
                            "2026-11-01T00:00:00",
                            "2026-11-01",
                            day,
                            day,
                            "",
                            "future",
                        ),
                    ],
                )
            with patch.object(daily, "SHARED_DB", path):
                rows, status, limited = daily.dated_reports(day)
            self.assertEqual(status, "ok")
            self.assertTrue(limited)
            self.assertEqual([r["id"] for r in rows], ["same"])
            self.assertEqual(rows[0]["published_date"], day + "T23:59:59")
            self.assertEqual(len(rows[0]["body"]), 10000)

    def test_twofold_default_manual_override_and_minimum_two_bp(self):
        self.assertEqual(self.p["multiple"], 2)
        rows = [*self.rows[:-1], {**self.rows[-1], "value": 4.025}]
        self.assertTrue(daily.move_profile(rows, self.item, self.p)["is_anomaly"])
        manual = daily.parameters(dict(as_of=self.p["as_of"], multiple=3))
        self.assertFalse(daily.move_profile(rows, self.item, manual)["is_anomaly"])
        quiet = [
            {**row, "value": 4 + (i % 2) * 0.001} for i, row in enumerate(self.rows)
        ]
        quiet[-1]["value"] = 4.015
        result = daily.move_profile(quiet, self.item, self.p)
        self.assertEqual(result["threshold_bp"], 2)
        self.assertFalse(result["is_anomaly"])
