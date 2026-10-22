from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import sqlite3
import unittest
from unittest.mock import patch

from backend.research.report_changes import (
    annotate_activity,
    load_report_receipts,
    local_timestamp,
    report_activity,
)

DAY = "2026-10-15"
NOW = "2026-10-15T02:30:00Z"


def report(identity="one", **extra):
    return {
        "id": identity,
        "title": identity,
        "source_name": "Nomura",
        "source_url": "https://example.com/" + identity,
        "published_date": "2026-10-02",
        "report_date": DAY,
        "pdf_filename": "one.pdf",
        "created_at": "2026-10-02T02:00:00Z",
        "updated_at": "2026-10-02T02:00:00Z",
        **extra,
    }


class ReportActivityTests(unittest.TestCase):
    def test_taipei_midnight_boundary_and_naive_legacy_utc(self):
        result = report_activity(
            [
                report("new", created_at="2026-10-14T16:00:00Z"),
                report("old", created_at="2026-10-14T15:59:59Z"),
            ],
            DAY,
        )
        self.assertEqual([item["report_id"] for item in result["items"]], ["new"])
        self.assertEqual(result["items"][0]["activity_at"], "2026-10-15T00:00:00+08:00")
        self.assertEqual(local_timestamp("2026-10-14T16:00:00").date().isoformat(), DAY)

    def test_publication_is_not_ingestion_or_content_change(self):
        result = report_activity([report(published_date=DAY)], DAY)
        self.assertEqual(result["published_count"], 1)
        self.assertEqual(
            (
                result["new_count"],
                result["changed_count"],
                result["record_updated_count"],
            ),
            (0, 0, 0),
        )
        self.assertEqual(result["items"][0]["change_type"], "published_only")
        self.assertIsNone(result["items"][0]["activity_at"])

    def test_report_date_cannot_substitute_for_missing_publication_date(self):
        self.assertEqual(
            report_activity([report(published_date="", report_date=DAY)], DAY)["items"],
            [],
        )

    def test_storage_retouch_does_not_prove_content_update(self):
        result = report_activity([report(updated_at=NOW)], DAY)
        self.assertEqual(result["changed_count"], 0)
        self.assertEqual(result["record_updated_count"], 1)
        self.assertIn("待核實", result["items"][0]["activity_label"])

    def test_recorded_content_diff_is_a_confirmed_update(self):
        result = report_activity(
            [report()],
            DAY,
            [{"report_id": "one", "change_type": "changed", "refreshed_at": NOW}],
        )
        self.assertEqual(result["changed_count"], 1)
        self.assertEqual(result["items"][0]["activity_label"], "今日刷新確認內容更新")

    def test_new_and_changed_receipts_deduplicate_without_losing_newness(self):
        receipts = [
            {"report_id": "one", "change_type": kind, "refreshed_at": stamp}
            for kind, stamp in [("new", NOW), ("changed", "2026-10-15T03:30:00Z")]
        ]
        result = report_activity([report()], DAY, receipts)
        self.assertEqual(
            (result["new_count"], result["changed_count"], len(result["items"])),
            (1, 0, 1),
        )
        self.assertEqual(result["items"][0]["activity_label"], "今日刷新新增可用研報")
        self.assertEqual(result["items"][0]["activity_at"], "2026-10-15T11:30:00+08:00")

    def test_out_of_scope_new_report_is_visible_but_not_a_consensus_signal(self):
        result = report_activity([report(created_at=NOW)], DAY)
        self.assertEqual(result["new_count"], 1)
        self.assertFalse(result["items"][0]["included_in_consensus"])
        self.assertFalse(result["items"][0]["used_in_evidence"])

    def test_evidence_badges_exclude_unverified_touches_and_do_not_mutate_cache(self):
        base = {
            "selected_report_ids": ["one", "two"],
            "rows": [{"report_ids": ["one", "two"], "strategies": []}],
        }
        reports = [report("one", created_at=NOW), report("two", updated_at=NOW)]
        result = annotate_activity(base, reports, DAY)
        self.assertEqual(result["rows"][0]["today_update_count"], 1)
        self.assertNotIn("today_reports", base)
        self.assertNotIn("today_update_count", base["rows"][0])
        self.assertTrue(
            all(item["used_in_evidence"] for item in result["today_reports"]["items"])
        )

    def test_malformed_date_only_future_and_old_receipts_do_not_become_today(self):
        for timestamp in (
            "not-a-date",
            DAY,
            "2026-10-15T16:00:00Z",
            "2026-10-14T01:00:00Z",
        ):
            self.assertEqual(
                report_activity(
                    [report(created_at=timestamp, updated_at=timestamp)], DAY
                )["items"],
                [],
            )
        receipts = [
            {
                "report_id": "one",
                "change_type": "changed",
                "refreshed_at": "2026-10-14T01:00:00Z",
            }
        ]
        self.assertEqual(report_activity([report()], DAY, receipts)["items"], [])

    def test_receipts_require_existing_report_source_pdf_and_actual_taipei_day(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.assertEqual(load_report_receipts(conn, [report()], "/tmp", DAY), [])
        conn.execute(
            "CREATE TABLE daily_refresh_items(entity_key,change_type,refreshed_at,payload_json,refresh_day)"
        )
        for identity, source, stamp, payload in [
            ("one", "https://example.com/one", NOW, None),
            ("orphan", "https://example.com/orphan", NOW, None),
            ("one", "https://bad.example", NOW, None),
            ("one", "https://example.com/one", "2026-10-14T01:00:00Z", None),
            ("one", "", NOW, "broken-json"),
        ]:
            conn.execute(
                "INSERT INTO daily_refresh_items VALUES(?,?,?,?,?)",
                (
                    "report:" + identity,
                    "changed",
                    stamp,
                    payload or json.dumps({"kind": "report", "source_url": source}),
                    DAY,
                ),
            )
        with patch(
            "backend.research.pdf_validation.report_pdf_matches", return_value=True
        ):
            self.assertEqual(
                len(load_report_receipts(conn, [report()], "/tmp", DAY)), 1
            )
        with patch(
            "backend.research.pdf_validation.report_pdf_matches", return_value=False
        ):
            self.assertEqual(load_report_receipts(conn, [report()], "/tmp", DAY), [])
        conn.close()


if __name__ == "__main__":
    unittest.main()
