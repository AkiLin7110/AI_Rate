from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from collections import Counter
from unittest.mock import patch

from backend.validation import data_audit as audit
from backend.validation.vintage_evidence import (
    SOURCES,
    employment_rows,
    eurostat_rows,
    resolve_imports,
)


class VintageEvidenceTests(unittest.TestCase):
    def test_replay_uses_exact_geography_measure_and_update(self):
        data = json.loads(next(SOURCES.glob("raw_c1903f7b*.json")).read_bytes())
        rows = list(eurostat_rows(data))
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["series_id"], "EA_GDP")
        self.assertEqual(rows[0]["release_vintage"], "2026-12-09")
        self.assertIn("geo=EA21", rows[0]["source_url"])
        data["dimension"]["geo"]["category"]["index"] = {"EA20": 0}
        self.assertEqual(list(eurostat_rows(data)), [])
        data["dimension"]["geo"]["category"]["index"] = {"EA21": 0}
        data["dimension"]["unit"]["category"]["index"] = {"CLV_PCH_SM": 0}
        self.assertEqual(list(eurostat_rows(data)), [])

    def test_employment_requires_correct_series_and_skips_missing_month(self):
        data = json.loads(next(SOURCES.glob("raw_907671*.json")).read_bytes())
        rows = list(employment_rows(data, "US_UNEMPLOYMENT", "2026-09-27"))
        self.assertEqual(len(rows), 31)
        self.assertNotIn("2025-10", {r["period"] for r in rows})
        with self.assertRaises(ValueError):
            list(employment_rows(data, "US_PAYROLLS", "2026-09-27"))

    def test_config_batch_correction_requires_a_unique_official_record(self):
        url = "https://www.ifo.de/example"
        row = dict(
            series_id="IFO_GERMANY_BUSINESS",
            reference_period="2026-09",
            release_vintage="2026-09-16",
            unit="% y/y",
            value=89.9,
            source="ifo",
            source_url=url,
            received_at="2026-10-09T06:21:03Z",
        )
        real = {**row, "unit": "index, 2015=100, SA", "release_vintage": "2026-09-24"}
        proofs = {
            ("DE", row["series_id"], "2026-09", "2026-09-24"): (89.9, real["unit"], url)
        }
        self.assertEqual(list(resolve_imports("DE", [row, real], proofs))[0][0], real)
        for change in (
            dict(value=87),
            dict(unit="points"),
            dict(received_at="2026-10-10T00:00:00Z"),
            dict(source_url="https://example.com/"),
        ):
            other = {**row, **change}
            self.assertEqual(
                list(resolve_imports("DE", [other, real], proofs))[0], (other, {})
            )
        self.assertEqual(list(resolve_imports("DE", [row, real], {}))[0], (row, {}))

    def test_history_survives_refresh_but_not_withdrawal(self):
        def old_payroll():
            return next(
                r
                for r in audit.build_data_quality_report()["observation_inventory"]
                if r["series_id"] == "US_PAYROLLS"
                and r["release_vintage"] == "2026-09-27"
            )

        self.assertEqual(old_payroll()["status"], "verified")
        audit.reload_dynamic_official_checks()
        self.assertEqual(old_payroll()["status"], "verified")
        with (
            patch.object(audit, "historical_checks", return_value={}),
            patch.object(audit, "_quality_cached", None),
        ):
            self.assertEqual(old_payroll()["status"], "unverified")
        audit.reload_dynamic_official_checks()
        self.assertEqual(old_payroll()["status"], "verified")

    def test_reviewed_gaps_keep_sources_and_never_count_as_verified(self):
        audit_rows = audit.build_data_quality_report()["observation_inventory"]
        pending = [r for r in audit_rows if r.get("reviewed_at") == "2026-12-13"]
        self.assertEqual(
            Counter(r["series_id"] for r in pending),
            {"US_SUPERCORE_CPI": 24, "MACRO_US_SURVEYS_HEADLINE": 2},
        )
        for row in pending:
            if row["series_id"] == "US_SUPERCORE_CPI":
                self.assertEqual(row["status"], "superseded")
                self.assertEqual(row["replacement_vintage"], "2026-12-13")
            else:
                self.assertEqual(row["status"], "unverified")
                self.assertIn("CONSPXMD", row["observation_notes"])
            self.assertFalse(row["verified_at"])
            self.assertTrue(row["supporting_artifacts"])
            self.assertTrue(row["official_source_url"].startswith("https://"))
            if row["period"] == "2025-10":
                self.assertIn("撥款中斷", row["observation_notes"])
        archived = [
            r
            for r in audit_rows
            if r["version_label"] == "指數對存檔日" and not r.get("original_vintage")
        ]
        self.assertEqual(len(archived), 37)
        self.assertTrue(
            all(
                len(r["supporting_artifacts"]) == 2 and r["status"] == "verified"
                for r in archived
            )
        )
