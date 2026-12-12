from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import copy
import unittest

from backend.validation.data_audit import build_data_quality_report
from backend.validation.observation_calculations import (
    load_checks,
    recompute,
)
from scripts.maintenance.reconcile_ea21_unemployment import build as ea21_build
from scripts.maintenance.reconcile_survey_headlines import build as survey_build
from scripts.maintenance.reconcile_ytd_observations import build


class CalculatedObservationTests(unittest.TestCase):
    def setUp(self):
        self.rows = load_checks()

    def find(self, c, d, p="2026 YTD"):
        return next(
            r
            for r in self.rows
            if r["country"] == c
            and r["series_id"] == f"MACRO_{c}_{d.upper()}_HEADLINE"
            and r["period"] == p
        )

    def test_complete_reproducible_evidence(self):
        self.assertEqual(len(self.rows), 39)
        for r in self.rows:
            self.assertEqual(recompute(r), r["value"])
            self.assertTrue(r["cutoff_period"])
            self.assertTrue(r["definition"])

    def test_captured_inputs_rebuild_same_values(self):
        rebuilt = build() + survey_build() + [ea21_build()[1]]
        self.assertEqual(
            {(r["country"], r["series_id"], r["period"]): r["value"] for r in rebuilt},
            {
                (r["country"], r["series_id"], r["period"]): r["value"]
                for r in self.rows
            },
        )

    def test_bea_september_revision_rechecks_levels_not_rounded_growth(self):
        rows = sorted(
            (r for r in self.rows if r["series_id"] == "MACRO_US_GROWTH_HEADLINE"),
            key=lambda r: r["release_vintage"],
        )
        self.assertEqual(
            [r["release_vintage"] for r in rows], ["2026-09-27", "2026-09-30"]
        )
        self.assertNotEqual(rows[0]["inputs"], rows[1]["inputs"])
        self.assertEqual(recompute(rows[-1]), 2.4)
        wrong = copy.deepcopy(rows[-1])
        wrong["inputs"][0]["values"] = rows[0]["inputs"][0]["values"]
        with self.assertRaises(ValueError):
            recompute(wrong)

    def test_reject_changed_input(self):
        r = copy.deepcopy(self.rows[0])
        r["inputs"][0]["values"][0] = "999"
        with self.assertRaises(ValueError):
            recompute(r)

    def test_reject_changed_hash(self):
        r = copy.deepcopy(self.rows[0])
        r["inputs"][0]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            recompute(r)

    def test_reject_wrong_country(self):
        r = copy.deepcopy(self.rows[0])
        r["inputs"][0]["dimensions"]["geo"] = "EA21"
        with self.assertRaises(ValueError):
            recompute(r)

    def test_reject_wrong_window(self):
        r = copy.deepcopy(self.rows[0])
        r["inputs"][1]["periods"].pop()
        r["inputs"][1]["values"].pop()
        with self.assertRaises(ValueError):
            recompute(r)

    def test_uk_unemployment_nonoverlapping_quarters(self):
        r = self.find("UK", "employment")
        self.assertEqual(r["inputs"][0]["periods"], ["2026 Q1", "2026 Q2"])
        self.assertEqual(r["value"], 5.0)

    def test_latest_actual_period_not_empty_terminal(self):
        for c in ["DE", "FR", "IT", "ES"]:
            self.assertEqual(self.find(c, "employment")["cutoff_period"], "2026-07")

    def test_partial_survey_year_is_explicit(self):
        r = self.find("UK", "surveys", "2022")
        self.assertEqual(len(r["inputs"][0]["periods"]), 8)
        self.assertIn("非全年", r["definition"])

    def test_spf_target_date_crosschecked_to_survey_round(self):
        r = self.find("EA", "surveys")
        self.assertEqual(r["inputs"][0]["periods"], ["2026 Q1", "2026 Q2", "2026 Q3"])
        self.assertEqual(r["value"], 2.1)

    def test_official_missing_separate_from_numeric_verified(self):
        report = build_data_quality_report()
        missing = [
            r
            for r in report["observation_inventory"]
            if r["status"] == "official_missing"
        ]
        self.assertEqual(len(missing), 4)
        self.assertTrue(all(r["value"] is None and r["verified_at"] for r in missing))

    def test_withdrawn_evidence_cannot_keep_old_verified_status(self):
        from unittest.mock import patch

        with patch(
            "backend.validation.observation_calculations.load_checks", return_value=[]
        ):
            report = build_data_quality_report()
            keys = {(r["country"], r["series_id"], r["period"]) for r in self.rows}
            affected = [
                r
                for r in report["observation_inventory"]
                if (r["country"], r["series_id"], r["period"]) in keys
            ]
            # Multiple release vintages may exist for one observation. Every original
            # observation must remain present, and every vintage must lose verification.
            self.assertEqual(
                {(r["country"], r["series_id"], r["period"]) for r in affected}, keys
            )
            self.assertTrue(all(r["status"] != "verified" for r in affected))
        self.assertEqual(
            build_data_quality_report()["summary"]["verified_calculated_observations"],
            39,
        )

    def test_reject_fabricated_numeric_value_for_official_missing(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from backend.storage.sqlite_store import COUNTRY_DIR

        with tempfile.TemporaryDirectory() as folder:
            for original in COUNTRY_DIR.glob("*.sqlite3"):
                with (
                    sqlite3.connect(f"file:{original}?mode=ro", uri=True) as src,
                    sqlite3.connect(Path(folder) / original.name) as dst,
                ):
                    src.backup(dst)
            clone = Path(folder) / "market_us.sqlite3"
            with (
                sqlite3.connect(
                    f'file:{COUNTRY_DIR / "market_us.sqlite3"}?mode=ro', uri=True
                ) as src,
                sqlite3.connect(clone) as dst,
            ):
                src.backup(dst)
                dst.execute(
                    "UPDATE macro_release_vintages SET value=5 WHERE series_id='CPI_US_ALL' AND reference_period='2025-10'"
                )
            with patch("backend.validation.data_audit.COUNTRY_DIR", Path(folder)):
                report = build_data_quality_report()
            affected = [
                r
                for r in report["observation_inventory"]
                if r["series_id"] == "CPI_US_ALL" and r["period"] == "2025-10"
            ]
            self.assertEqual(len(affected), 2)
            self.assertTrue(all(r["status"] == "mismatch" for r in affected))
            self.assertTrue(
                any(
                    f["code"] == "official_missing_mismatch" for f in report["findings"]
                )
            )

    def test_michigan_final_month_from_original_sentence(self):
        from backend.storage.sqlite_store import ROOT
        from scripts.source_review.verify_umich_latest_final import parse

        rows = parse(
            (
                ROOT / "data/official_sources/umich_september_final_20260927.html"
            ).read_bytes()
        )
        self.assertEqual(
            {r["series_id"]: r["value"] for r in rows},
            {"UMICH_1Y_INFL": 4.6, "UMICH_5Y_INFL": 3.4},
        )
        self.assertTrue(
            all(
                r["period"] == "2026-09" and r["version_label"] == "官網最終結果取得日"
                for r in rows
            )
        )

    def test_michigan_wrong_final_month_not_accepted(self):
        from backend.storage.sqlite_store import ROOT
        from scripts.source_review.verify_umich_latest_final import parse

        raw = (
            (ROOT / "data/official_sources/umich_september_final_20260927.html")
            .read_bytes()
            .replace(
                b"Final Results for September 2026", b"Final Results for October 2026"
            )
        )
        with self.assertRaises(ValueError):
            parse(raw)

    def test_all_baseline_records_accounted(self):
        import json

        from backend.storage.sqlite_store import ROOT

        d = json.loads(
            (ROOT / "data/audits/observation_resolution_106_20260927.json").read_text()
        )
        self.assertEqual(len(d["rows"]), 106)
        self.assertEqual(d["summary"]["unresolved"], 26)
        self.assertEqual(d["summary"]["replaced_with_verified_calculation"], 76)

    def test_ea21_backcast_and_ytd_membership_consistent(self):
        annual, ytd = ea21_build()
        self.assertEqual([r["value"] for r in annual], [6.7, 6.5, 6.4, 6.4])
        self.assertEqual(ytd["value"], 6.4)
        self.assertEqual(ytd["cutoff_period"], "2026-07")
        self.assertTrue(all("EA21" in r["unit"] for r in annual))
        self.assertEqual(ytd["inputs"][0]["dimensions"]["geo"], "EA21")
        wrong = copy.deepcopy(ytd)
        wrong["inputs"][0]["dimensions"]["geo"] = "EA20"
        with self.assertRaises(ValueError):
            recompute(wrong)

    def test_public_microdata_not_current_ytd_coverage(self):
        from scripts.source_review.verify_remaining_observation_inputs import (
            coverage,
            run,
        )

        r = run()
        self.assertEqual(r["michigan"]["public_microdata"]["last_month"], "202602")
        self.assertEqual(r["michigan"]["public_microdata"]["cases"], 41039)
        self.assertTrue(
            all(
                x[0]["period"] == "2025-M10"
                for x in r["supercore"]["missing_inputs"].values()
            )
        )
        with self.assertRaises(ValueError):
            coverage(b"CASEID,YYYYMM,PX1,WT,METHOD\n1,202613,4,1,2\n")


if __name__ == "__main__":
    unittest.main()
