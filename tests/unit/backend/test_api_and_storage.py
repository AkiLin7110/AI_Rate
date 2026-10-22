from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import base64
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import backend.api.http_server as server_app
from backend.api.http_server import (
    ApiHandler,
    build_overview,
    cors_origin,
    decode_report_pdf,
    parse_positions_csv,
)
from backend.storage.sqlite_store import (
    SHARED_DB,
    connect,
    get_macro_data,
    init_databases,
    insert_position,
)


class PersistenceTests(unittest.TestCase):

    def test_pdf_payload_validation(self):
        filename, content = decode_report_pdf(
            {
                "pdf_filename": "research.pdf",
                "pdf_base64": base64.b64encode(b"%PDF-1.4\n%%EOF").decode(),
            }
        )
        self.assertEqual(filename, "research.pdf")
        self.assertTrue(content.startswith(b"%PDF-"))

    def test_reports_schema_supports_pdf_and_article_analysis(self):
        init_databases()
        with connect(SHARED_DB) as conn:
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(reports)").fetchall()
            }
        self.assertTrue(
            {
                "key_points",
                "inference",
                "outcome",
                "zh_key_points",
                "zh_inference",
                "zh_outcome",
                "pdf_filename",
                "pdf_size",
                "source_name",
                "source_url",
                "published_date",
            }
            <= columns
        )
        with connect(SHARED_DB) as conn:
            trade_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(trade_sheets)").fetchall()
            }
        self.assertTrue(
            {
                "product_group",
                "decision",
                "win_rate",
                "reward_risk_ratio",
                "decision_reason",
                "funding_cost",
                "carry_bp",
                "roll_down_bp",
                "auto_analysis_json",
                "source_theme_ids_json",
                "source_theme_titles_json",
            }
            <= trade_columns
        )

    def test_reports_and_combined_trade_evaluations_preserve_sources(self):
        init_databases()
        with connect(SHARED_DB) as source:
            schemas = {
                name: source.execute(
                    "SELECT sql FROM sqlite_schema WHERE type='table' AND name=?",
                    (name,),
                ).fetchone()[0]
                for name in ("reports", "trade_sheets")
            }
        with tempfile.TemporaryDirectory() as temp_dir:
            test_db = Path(temp_dir) / "trade-evaluation.db"
            conn = sqlite3.connect(test_db)
            for schema in schemas.values():
                conn.execute(schema)
            conn.close()
            original_db = server_app.SHARED_DB
            server_app.SHARED_DB = test_db
            try:
                handler = object.__new__(ApiHandler)
                report = handler._save_report(
                    {
                        "report_date": "2026-09-06",
                        "published_date": "2026-09-05",
                        "source_name": "Example Research",
                        "source_url": "https://example.com/research",
                        "title": "Rates outlook",
                        "body": "Evidence-backed view",
                    }
                )
                trade = handler._save_trade(
                    {
                        "title": "US/UK relative value",
                        "product_group": "US/UK · 2 legs",
                        "decision": "do",
                        "win_rate": 0.62,
                        "reward_risk_ratio": 2.4,
                        "decision_reason": "Positive expected value with two independent catalysts.",
                        "funding_cost": "SOFR + 18bp",
                        "carry_bp": 106.5,
                        "roll_down_bp": 1.2,
                        "auto_analysis": {
                            "as_of": "2026-09-05",
                            "methodology": "curve proxy",
                        },
                        "source_theme_ids": ["theme-us", "theme-uk"],
                        "source_theme_titles": ["US duration", "UK curve"],
                    }
                )
            finally:
                server_app.SHARED_DB = original_db
        self.assertEqual(report["published_date"], "2026-09-05")
        self.assertEqual(report["source_name"], "Example Research")
        self.assertEqual(trade["product_group"], "US/UK · 2 legs")
        self.assertEqual(trade["funding_cost"], "SOFR + 18bp")
        self.assertAlmostEqual(trade["carry_bp"], 106.5)
        self.assertEqual(trade["auto_analysis"]["methodology"], "curve proxy")
        self.assertEqual(trade["source_theme_ids"], ["theme-us", "theme-uk"])
        self.assertAlmostEqual(trade["win_rate"], 0.62)

    def test_daily_review_schema_supports_checkins(self):
        init_databases()
        with connect(SHARED_DB) as conn:
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(daily_reviews)").fetchall()
            }
        self.assertTrue({"morning_checkin_at", "evening_checkout_at"} <= columns)

    def test_daily_review_checkins_preserve_written_review(self):
        init_databases()
        with connect(SHARED_DB) as source:
            schema = source.execute(
                "SELECT sql FROM sqlite_schema WHERE type='table' AND name='daily_reviews'"
            ).fetchone()[0]
        with tempfile.TemporaryDirectory() as temp_dir:
            test_db = Path(temp_dir) / "checkins.db"
            conn = sqlite3.connect(test_db)
            conn.execute(schema)
            conn.close()
            original_db = server_app.SHARED_DB
            server_app.SHARED_DB = test_db
            try:
                handler = object.__new__(ApiHandler)
                handler._save_review(
                    {
                        "review_date": "2099-01-02",
                        "learning": "curve reaction lesson",
                        "snapshot": {},
                    }
                )
                morning = handler._save_review(
                    {
                        "review_date": "2099-01-02",
                        "check_action": "morning",
                        "snapshot": {},
                    }
                )
                evening = handler._save_review(
                    {
                        "review_date": "2099-01-02",
                        "check_action": "evening",
                        "snapshot": {},
                    }
                )
            finally:
                server_app.SHARED_DB = original_db
        self.assertTrue(morning["morning_checkin_at"])
        self.assertTrue(evening["evening_checkout_at"])
        self.assertEqual(evening["learning"], "curve reaction lesson")

    def test_cors_accepts_dashboard_port_7110_only_on_loopback(self):
        self.assertEqual(cors_origin("http://localhost:7110"), "http://localhost:7110")
        self.assertEqual(cors_origin("http://127.0.0.1:7110"), "http://127.0.0.1:7110")
        self.assertEqual(cors_origin("https://example.com"), "http://localhost:7110")

    def test_external_id_upserts_instead_of_duplicating(self):
        with connect(SHARED_DB) as source:
            schema = source.execute(
                "SELECT sql FROM sqlite_schema WHERE type='table' AND name='positions'"
            ).fetchone()[0]
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(schema)
        payload = {
            "external_position_id": "TEST-IDEMPOTENT",
            "book": "Test",
            "trade_date": "2026-08-29",
            "asset_class": "cash",
            "country": "UK",
            "currency": "GBP",
            "ticker": "TEST Govt",
            "direction": 1,
            "quantity": 100,
            "notional": 100,
            "entry_price": 99,
            "market_price": 100,
            "tenor_bucket": "10Y",
            "dv01": 1,
            "fx_to_twd": 43,
        }
        first = insert_position(conn, payload)
        payload["market_price"] = 101
        second = insert_position(conn, payload)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(
            conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 1
        )
        self.assertEqual(second["market_price"], 101)
        conn.close()

    def test_csv_preview_does_not_commit(self):
        csv_text = "external_position_id,book,asset_class,country,currency,ticker,direction,quantity,notional,entry_price,dv01,fx_to_twd\nTEST-PREVIEW,Test,cash,UK,GBP,GT10 Govt,1,100,100,99,1,43\n"
        with connect(SHARED_DB) as conn:
            before = conn.execute(
                "SELECT COUNT(*) FROM positions WHERE external_position_id='TEST-PREVIEW'"
            ).fetchone()[0]
        result = parse_positions_csv(csv_text)
        with connect(SHARED_DB) as conn:
            after = conn.execute(
                "SELECT COUNT(*) FROM positions WHERE external_position_id='TEST-PREVIEW'"
            ).fetchone()[0]
        self.assertEqual(result["summary"]["valid"], 1)
        self.assertEqual(before, after)


class MacroTaxEnergyExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def test_macro_endpoint_shape_supports_all_countries_and_both_ranges(self):
        expected = {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        twelve_month = get_macro_data("ALL", "all", "12m")
        self.assertEqual(set(twelve_month["markets"]), expected)
        for country, market in twelve_month["markets"].items():
            self.assertTrue(
                {"inflation", "growth", "employment", "wages"}.issubset(
                    set(market["dimensions"])
                ),
                country,
            )
            for dimension_key, dimension in market["dimensions"].items():
                if dimension_key == "surveys":
                    # Surveys may be unavailable; do not require fabricated history.
                    self.assertIsInstance(dimension.get("indicators", []), list)
                    continue
                self.assertTrue(dimension["history"], country)
                self.assertEqual(len(dimension["history_5y"]), 5, country)
                self.assertTrue(dimension["indicators"], country)
                self.assertTrue(
                    all(
                        item["source_url"].startswith("https://")
                        for item in dimension["indicators"]
                    ),
                    country,
                )
                for indicator in dimension["indicators"]:
                    self.assertTrue(
                        indicator["history_12m"],
                        f"{country} {indicator['series_id']} 12m",
                    )
                    self.assertTrue(
                        indicator["history_5y"],
                        f"{country} {indicator['series_id']} 5y",
                    )
                    self.assertIn(
                        indicator["coverage"]["status"], {"complete", "partial"}
                    )
        five_year = get_macro_data("DE", "growth", "5y")
        self.assertEqual(
            len(five_year["markets"]["DE"]["dimensions"]["growth"]["history"]), 5
        )
        self.assertIn(
            "GDP_DE_REAL",
            {
                item["series_id"]
                for item in five_year["markets"]["DE"]["dimensions"]["growth"][
                    "indicators"
                ]
            },
        )

    def test_macro_summary_and_official_paths_share_canonical_series(self):
        payload = get_macro_data("ALL", "all", "12m")
        checked = 0
        for country, market in payload["markets"].items():
            for dimension_key, dimension in market["dimensions"].items():
                indicators = dimension.get("indicators", [])
                if not indicators:
                    continue
                primary = indicators[0]
                self.assertEqual(
                    dimension["headline"]["series_id"], primary["series_id"], country
                )
                self.assertEqual(
                    dimension["headline"]["period"], primary["period"], country
                )
                self.assertEqual(
                    dimension["headline"]["display"], primary["display"], country
                )
                self.assertEqual(
                    dimension["headline"]["source_url"], primary["source_url"], country
                )
                checked += 1
                expected = (
                    indicators[1:] if dimension_key in {"inflation", "growth"} else []
                )
                actual = dimension["summary_indicators"]
                self.assertEqual(
                    [
                        (
                            item["series_id"],
                            item["period"],
                            item["display"],
                            item["source_url"],
                            item["history_12m"],
                        )
                        for item in actual
                    ],
                    [
                        (
                            item["series_id"],
                            item["period"],
                            item["display"],
                            item["source_url"],
                            item["history_12m"],
                        )
                        for item in expected
                    ],
                    f"{country} {dimension_key}",
                )
                checked += len(expected)
        from backend.validation.data_audit import build_data_quality_report

        self.assertEqual(
            checked, build_data_quality_report()["summary"]["surface_series_checked"]
        )

    def test_overview_never_returns_sample_sources(self):
        payload = build_overview()
        rows = [*payload["curves"], *payload["supply"], *payload["events"]]
        self.assertTrue(
            all(
                str(row.get("source", "")).lower() not in {"demo", "mock"}
                for row in rows
            )
        )


class DailyRefreshReceiptTests(unittest.TestCase):
    def test_refresh_progress_does_not_invalidate_existing_quality_audit(self):
        import uuid

        from backend.market import daily_refresh as daily_updates
        from backend.validation import data_audit as data_quality

        before = data_quality._quality_db_stamp()
        daily_updates.begin_run("quality-heartbeat-" + str(uuid.uuid4()))
        after = data_quality._quality_db_stamp()
        self.assertEqual(before, after)

    def test_incremental_quality_checks_only_new_fingerprint_then_reuses_it(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        token = uuid.uuid4().hex
        item = {
            "country": "DE",
            "entity_key": "macro:DE_GDP:2026-Q3",
            "kind": "macro",
            "label": "GDP 季增率",
            "period": "2026-Q3",
            "display": "0.4 % q/q",
            "source_url": "https://ec.europa.eu/eurostat/",
            "fingerprint": token,
        }
        messages = []
        with (
            patch.object(daily_updates, "_displayable_receipt", return_value=True),
            patch.object(
                daily_updates,
                "update_run_message",
                side_effect=lambda _job, message: messages.append(message),
            ),
        ):
            first = daily_updates.check_quality_delta(
                "job-first", {}, {("DE", item["entity_key"]): item}
            )
            second = daily_updates.check_quality_delta(
                "job-second", {}, {("DE", item["entity_key"]): item}
            )
        self.assertEqual(first, {"checked": 1, "reused": 0, "failed": 0})
        self.assertEqual(second, {"checked": 0, "reused": 1, "failed": 0})
        self.assertIn("正在核對新資料（1/1）：DE · GDP 季增率 · 2026-Q3", messages)
        self.assertTrue(any("沒有新的資料需要核對" in message for message in messages))

    def test_orphan_test_receipt_cannot_appear_as_live_refresh(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        job = "orphan-progress-" + str(uuid.uuid4())
        daily_updates.ensure_schema()
        with connect(SHARED_DB) as conn:
            conn.execute(
                "INSERT INTO daily_refresh_runs(job_id,state,started_at,message) VALUES(?,?,?,?)",
                (job, "running", "2037-01-01T01:00:00Z", "不應顯示"),
            )
        self.assertIsNone(daily_updates.today_updates("2037-01-01")["last_run"])

    def test_eurostat_refresh_reports_country_indicator_and_dataset(self):
        from backend.official_data import (
            eurostat_core_macro as import_eurostat_official,
        )

        progress = []
        with patch.object(
            import_eurostat_official.requests,
            "get",
            side_effect=RuntimeError("stop after progress"),
        ):
            with self.assertRaises(RuntimeError):
                import_eurostat_official.capture(progress.append)
        self.assertEqual(progress, ["EA · GDP 季增率 · namq_10_gdp（1/20）"])

    def test_running_receipt_exposes_current_refresh_content(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        job = "receipt-progress-" + str(uuid.uuid4())
        daily_updates.begin_run(job)
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT state,message FROM daily_refresh_runs WHERE job_id=?", (job,)
            ).fetchone()
        self.assertEqual(row["state"], "running")
        self.assertIn("正在盤點", row["message"])
        daily_updates.update_run_message(job, "正在更新官方總經資料：BLS（1/7）")
        with connect(SHARED_DB) as conn:
            message = conn.execute(
                "SELECT message FROM daily_refresh_runs WHERE job_id=?", (job,)
            ).fetchone()["message"]
        self.assertEqual(message, "正在更新官方總經資料：BLS（1/7）")

    def test_receipt_does_not_display_unbacked_report_or_market_quote(self):
        from backend.market import daily_refresh as daily_updates

        self.assertFalse(
            daily_updates._displayable_receipt(
                {
                    "kind": "report",
                    "entity_key": "report:missing-document",
                    "country": "UK",
                }
            )
        )
        self.assertFalse(
            daily_updates._displayable_receipt(
                {
                    "kind": "market",
                    "entity_key": "market:missing-quote",
                    "country": "UK",
                    "period": "2026-09-24",
                    "display": "4.1 %",
                }
            )
        )

    def test_report_country_link_alone_is_not_new_content(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        token = str(uuid.uuid4())
        item = {
            "entity_key": "report:" + token,
            "kind": "report",
            "label": "Same report",
            "period": "2026-09-24",
            "display": "Broker",
            "source_url": "https://example.org/report",
            "fingerprint": "unchanged",
        }
        before = {("GLOBAL", item["entity_key"]): {**item, "country": "GLOBAL"}}
        after = {("UK", item["entity_key"]): {**item, "country": "UK"}}
        job = "receipt-country-" + token
        daily_updates.begin_run(job)
        self.assertEqual(
            daily_updates.record_snapshot(job, before, after, "2026-09-24T01:00:00Z"), 0
        )

    def test_old_revisions_remain_visible_but_unchanged_history_does_not(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        token = str(uuid.uuid4())
        old_key = ("UK", "communication:old-" + token)
        old_item = {
            "country": "UK",
            "entity_key": old_key[1],
            "kind": "central_bank",
            "label": "Old revised statement",
            "period": "2025-01-01",
            "display": "neutral",
            "source_url": "https://example.org/old",
            "fingerprint": "old",
        }
        unchanged_key = ("UK", "communication:unchanged-" + token)
        unchanged_item = {**old_item, "entity_key": unchanged_key[1]}
        before = {old_key: old_item, unchanged_key: unchanged_item}
        after = {
            old_key: {**old_item, "fingerprint": "revised"},
            unchanged_key: unchanged_item,
        }
        job = "receipt-old-" + token
        daily_updates.begin_run(job)
        self.assertEqual(
            daily_updates.record_snapshot(job, before, after, "2026-09-24T01:00:00Z"), 1
        )
        rows = [
            item
            for item in daily_updates.today_updates("2026-09-24")["items"]
            if item["entity_key"].endswith(token)
        ]
        self.assertEqual(
            rows, []
        )  # Unverified central-bank text is not a daily update.

    def test_communication_receipt_ignores_storage_timestamp(self):
        from backend.market import daily_refresh as daily_updates

        items = daily_updates.snapshot()
        self.assertFalse(any(item["kind"] == "central_bank" for item in items.values()))
        self.assertFalse(any(item["kind"] == "market" for item in items.values()))
        from backend.validation.data_audit import build_data_quality_report

        verified = {
            (row["country"], row["series_id"], row["period"], row["source_url"])
            for row in build_data_quality_report()["observation_inventory"]
            if row["status"] == "verified"
        }
        self.assertTrue(
            all(
                (
                    item["country"],
                    item["entity_key"].split(":")[1],
                    item["period"],
                    item["source_url"],
                )
                in verified
                for item in items.values()
                if item["kind"] == "macro"
            )
        )

    def test_today_receipt_preserves_changed_value_after_second_sync(self):
        import uuid

        from backend.market import daily_refresh as daily_updates

        marker = str(uuid.uuid4())
        first_job, second_job = "receipt-first-" + marker, "receipt-second-" + marker
        key = ("UK", "macro:TEST_" + marker)
        old = {
            key: {
                "country": "UK",
                "entity_key": key[1],
                "kind": "macro",
                "label": "Yield test",
                "period": "2026-08",
                "display": "+3.1% y/y",
                "source_url": "https://www.ons.gov.uk/",
                "fingerprint": "old",
            }
        }
        new = {key: {**old[key], "display": "+3.3% y/y", "fingerprint": "new"}}
        daily_updates.begin_run(first_job)
        daily_updates.record_snapshot(first_job, old, new, "2026-09-24T01:00:00Z")
        with patch.object(daily_updates, "_displayable_receipt", return_value=True):
            first = daily_updates.today_updates("2026-09-24")
        row = next(item for item in first["items"] if item["entity_key"] == key[1])
        self.assertEqual(
            (row["change_type"], row["period"], row["previous_display"]),
            ("changed", "2026-08", "+3.1% y/y"),
        )
        daily_updates.begin_run(second_job)
        self.assertEqual(
            daily_updates.record_snapshot(second_job, new, new, "2026-09-24T03:00:00Z"),
            0,
        )
        with patch.object(daily_updates, "_displayable_receipt", return_value=True):
            second = daily_updates.today_updates("2026-09-24")
        row = next(item for item in second["items"] if item["entity_key"] == key[1])
        self.assertEqual((row["change_type"], row["display"]), ("changed", "+3.3% y/y"))

    def test_refresh_pipeline_records_new_broker_report(self):
        import uuid

        from backend.market import daily_refresh as daily_updates
        from backend.market.bloomberg_client import create_job, update_job

        token = str(uuid.uuid4())
        job = create_job("incremental")
        report = {
            "country": "UK",
            "entity_key": "report:new-" + token,
            "kind": "report",
            "label": "Daily Economic Brief",
            "period": "2026-09-24",
            "display": "J.P. Morgan Research",
            "source_url": "https://example.org/report",
            "fingerprint": token,
        }
        broker_result = {
            "status": "success",
            "added": 1,
            "updated": 0,
            "results": [
                {
                    "broker_id": "jpm",
                    "status": "success",
                    "added": 1,
                    "updated": 0,
                    "message": "已入庫",
                }
            ],
        }
        daily_updates.begin_run(job)
        self.assertTrue(daily_updates.LOCK.acquire(blocking=False))
        with (
            patch.object(
                daily_updates,
                "snapshot",
                side_effect=[{}, {("UK", report["entity_key"]): report}],
            ),
            patch.object(
                daily_updates,
                "check_quality_delta",
                return_value={"checked": 1, "reused": 0, "failed": 0},
            ),
        ):
            daily_updates.execute_refresh(
                job,
                {"include_brokers": True, "include_macro": False},
                lambda job_id, _: update_job(job_id, "offline", 0, "Bloomberg offline"),
                lambda: {"summary": {}},
                lambda: broker_result,
            )
        with patch.object(daily_updates, "_displayable_receipt", return_value=True):
            receipt = daily_updates.today_updates()
        row = next(
            item
            for item in receipt["items"]
            if item["entity_key"] == report["entity_key"]
        )
        self.assertEqual((row["change_type"], row["country"]), ("new", "UK"))
        with connect(SHARED_DB) as conn:
            job_row = conn.execute(
                "SELECT status,result_json FROM refresh_jobs WHERE id=?", (job,)
            ).fetchone()
        self.assertEqual(job_row["status"], "offline")
        self.assertEqual(json.loads(job_row["result_json"])["brokers"]["added"], 1)
        self.assertEqual(receipt["last_run"]["state"], "completed")

    def test_reimported_unchanged_report_is_not_counted_as_update(self):
        from backend.market import daily_refresh as daily_updates
        from backend.market.bloomberg_client import create_job, update_job

        job = create_job("incremental")
        report = {
            ("UK", "report:unchanged"): {
                "country": "UK",
                "entity_key": "report:unchanged",
                "kind": "report",
                "label": "Existing report",
                "period": "2026-09-24",
                "display": "Broker",
                "source_url": "https://example.org/report",
                "fingerprint": "same",
            }
        }
        daily_updates.begin_run(job)
        self.assertTrue(daily_updates.LOCK.acquire(blocking=False))
        with patch.object(daily_updates, "snapshot", side_effect=[report, report]):
            daily_updates.execute_refresh(
                job,
                {"include_brokers": True, "include_macro": False},
                lambda job_id, _: update_job(job_id, "offline", 0, "Bloomberg offline"),
                lambda: {"summary": {}},
                lambda: {"status": "success", "added": 0, "updated": 1, "results": []},
            )
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT result_json FROM refresh_jobs WHERE id=?", (job,)
            ).fetchone()
        self.assertEqual(json.loads(row["result_json"])["brokers"]["updated"], 0)
        self.assertEqual(
            daily_updates.report_change_counts(job), {"added": 0, "updated": 0}
        )

    def test_report_only_refresh_skips_official_and_market_data(self):
        from backend.market import daily_refresh as daily_updates
        from backend.market.bloomberg_client import create_job

        job = create_job("incremental")
        market_calls = []
        quality_calls = []
        daily_updates.begin_run(job)
        self.assertTrue(daily_updates.LOCK.acquire(blocking=False))
        with (
            patch.object(daily_updates, "snapshot", side_effect=[{}, {}]),
            patch.object(
                daily_updates,
                "check_quality_delta",
                return_value={"checked": 0, "reused": 0, "failed": 0},
            ),
        ):
            daily_updates.execute_refresh(
                job,
                {"include_data": False, "include_brokers": True},
                lambda *args: market_calls.append(args),
                lambda: quality_calls.append(True) or {"summary": {}},
                lambda: {"status": "success", "added": 0, "updated": 0, "results": []},
            )
        with connect(SHARED_DB) as conn:
            row = conn.execute(
                "SELECT status,result_json FROM refresh_jobs WHERE id=?", (job,)
            ).fetchone()
        result = json.loads(row["result_json"])
        self.assertEqual(market_calls, [])
        self.assertEqual(quality_calls, [])
        self.assertEqual(row["status"], "success")
        self.assertEqual(result["market_status"], "skipped")
        self.assertEqual(result["official_sources"], [])


if __name__ == "__main__":
    unittest.main()
