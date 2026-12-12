from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.official_data.ecfin_sentiment import parse as parse_ecfin_esi
from backend.research.pdf_summary import extractive_report_preview
from backend.storage.sqlite_store import ROOT
from backend.validation.data_audit import (
    OFFICIAL_OBSERVATION_CHECKS,
    build_data_quality_report,
)


class SourceProvenanceTests(unittest.TestCase):
    def test_source_link_does_not_verify_numeric_observation(self):
        report = build_data_quality_report()
        inventory = report["observation_inventory"]
        self.assertEqual(report["summary"]["database_rows_checked"], len(inventory))
        self.assertTrue(inventory)
        self.assertTrue(
            all(
                item["status"]
                in {
                    "unverified",
                    "verified",
                    "mismatch",
                    "official_missing",
                    "superseded",
                }
                and item["reason"]
                for item in inventory
            )
        )
        self.assertTrue(
            all("current_source" in item and "source_url" in item for item in inventory)
        )
        verified = sum(item["status"] == "verified" for item in inventory)
        self.assertGreaterEqual(verified, 200)
        self.assertEqual(report["summary"]["verified_observations"], verified)
        missing = sum(item["status"] == "official_missing" for item in inventory)
        self.assertEqual(report["summary"]["official_missing_observations"], missing)
        self.assertTrue(
            all(
                item["value"] is None and item["source_artifact"]
                for item in inventory
                if item["status"] == "official_missing"
            )
        )
        self.assertEqual(
            report["summary"]["unverified_observations"],
            len(inventory)
            - verified
            - missing
            - sum(item["status"] == "superseded" for item in inventory),
        )
        self.assertTrue(
            all(
                item["status"] != "verified"
                or (
                    item["verification_kind"] == "bloomberg"
                    and item["source_url"] == item["bloomberg_url"]
                    and not item["official_source_url"]
                    and item["source_artifact"]
                )
                or (
                    item["country"],
                    item["series_id"],
                    item["period"],
                    item["release_vintage"],
                )
                in OFFICIAL_OBSERVATION_CHECKS
                for item in inventory
            )
        )

    def test_broker_preview_only_excerpts_pdf_text_with_page(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broker.pdf"
            path.write_bytes(b"%PDF-1.4\n%%EOF")

            class Page:
                def extract_text(self):
                    return (
                        "Please see important disclosures on page 9.\n\n"
                        "Bond yields rose as the market reassessed inflation risks and the central bank outlook. "
                        "The authors expect policy rates to remain unchanged through the next quarter."
                    )

            class Reader:
                pages = [Page()]

            with patch("backend.research.pdf_summary.PdfReader", return_value=Reader()):
                result = extractive_report_preview(path, path.name)
            self.assertEqual(result["status"], "extractive")
            self.assertTrue(result["excerpts"])
            self.assertTrue(all(item["page"] == 1 for item in result["excerpts"]))
            self.assertTrue(
                all("disclosures" not in item["text"] for item in result["excerpts"])
            )
            self.assertTrue(
                all(
                    item["text"] in " ".join(Page().extract_text().split())
                    for item in result["excerpts"]
                )
            )

    def test_official_value_conflict_is_not_marked_verified(self):
        row = max(
            (
                item
                for item in build_data_quality_report()["observation_inventory"]
                if item["series_id"] == "CPIH_UK" and item["status"] == "verified"
            ),
            key=lambda item: (item["period"], item["release_vintage"]),
        )
        checks = dict(OFFICIAL_OBSERVATION_CHECKS)
        key = tuple(
            row[field]
            for field in ("country", "series_id", "period", "release_vintage")
        )
        expected, unit, url = checks[key]
        checks[key] = (expected + 1, unit, url)
        with patch("backend.validation.data_audit.OFFICIAL_OBSERVATION_CHECKS", checks):
            report = build_data_quality_report()
        item = next(
            item
            for item in report["observation_inventory"]
            if tuple(
                item[field]
                for field in ("country", "series_id", "period", "release_vintage")
            )
            == key
        )
        self.assertEqual(item["status"], "mismatch")
        self.assertTrue(
            any(f["code"] == "official_value_mismatch" for f in report["findings"])
        )

    def test_reviewed_speeches_remove_unfounded_stance_and_wrong_subject(self):
        report = build_data_quality_report()
        rows = [
            row
            for row in report["speech_inventory"]
            if row["kind"] == "communication"
            and row["country"] == "UK"
            and row["date"] in {"2026-09-23", "2026-09-24"}
        ]
        self.assertEqual(len(rows), 2)
        self.assertTrue(
            all(
                row["status"] == "verified"
                and row["stance"] == "unclassified"
                and row["original_excerpt"]
                and row["source_section"]
                for row in rows
            )
        )
        ruth = next(row for row in rows if row["speaker"] == "Ruth Smith")
        self.assertIn("倒閉處置", ruth["summary"])
        self.assertNotIn("薪資通膨黏性", ruth["summary"])

    def test_ons_ppi_uses_output_annual_column_and_retains_provisional_status(self):
        from scripts.data_import.load_ons_ppi_reviewed import parse

        rows = parse(
            (ROOT / "data/official_sources/ons_ppi_august2026.csv").read_bytes()
        )
        self.assertEqual(len(rows), 13)
        self.assertEqual(rows[-1]["value"], 3.7)
        self.assertEqual(rows[-2]["value"], 3.3)
        self.assertTrue(rows[-1]["provisional"] and rows[-2]["provisional"])
        self.assertNotEqual(
            rows[-1]["value"], 6.1
        )  # Input annual rate belongs to another measure.

    def test_ons_inflation_definitions_and_history_are_exact(self):
        from backend.official_data.ons_inflation import SERIES, parse

        for local_id, (code, _) in SERIES.items():
            rows = parse(
                (
                    ROOT / f"data/official_sources/ons_{code.lower()}_20260927.csv"
                ).read_bytes(),
                local_id,
            )
            self.assertEqual(len(rows), 13)
            self.assertTrue(all(row["unit"] == "% y/y" for row in rows))
            self.assertEqual(rows[-1]["release_vintage"], "2026-09-16")

    def test_dmp_uses_expected_three_month_mean_not_realised_or_single_month(self):
        from scripts.data_import.load_boe_dmp_official import parse

        rows = parse(
            (ROOT / "data/official_sources/boe_dmp_august2026.xlsx").read_bytes()
        )
        self.assertEqual(len(rows), 39)
        latest = {row["series_id"]: row for row in rows if row["period"] == "2026-08"}
        self.assertEqual(latest["BOE_DMP_1Y_CPI"]["value"], 3.134)
        self.assertEqual(latest["BOE_DMP_WAGE_EXP"]["value"], 3.408)
        self.assertEqual(latest["BOE_DMP_OUTPUT_PRICES"]["value"], 3.771)
        self.assertEqual(latest["BOE_DMP_WAGE_EXP"]["workbook_cell"], "F111")

    def test_bea_uses_price_addendum_not_real_pce_growth(self):
        from scripts.source_review.verify_bea_pce import parse

        rows = parse(
            (ROOT / "data/official_sources/bea_section2_20260927.xlsx").read_bytes()
        )
        self.assertEqual(len(rows), 26)
        latest = {r["series_id"]: r for r in rows if r["period"] == "2026-07"}
        self.assertEqual(latest["PCE_US_ALL"]["value"], 3.7)
        self.assertEqual(latest["PCE_US_CORE"]["value"], 3.3)
        self.assertTrue(latest["PCE_US_ALL"]["workbook_cell"].endswith("42"))

    def test_sce_selects_expected_rate_not_point_prediction(self):
        from scripts.source_review.verify_nyfed_sce import parse

        rows = parse(
            (ROOT / "data/official_sources/frbny_sce_20260927.xlsx").read_bytes()
        )
        self.assertEqual(len(rows), 13)
        self.assertEqual(rows[-1]["value"], 3.6)
        self.assertTrue(rows[-1]["workbook_cell"].startswith("B"))

    def test_official_excerpts_have_hash_and_no_inferred_stance(self):
        import hashlib

        from backend.validation.data_audit import OFFICIAL_SOURCE_EXCERPT_CHECKS

        self.assertGreaterEqual(len(OFFICIAL_SOURCE_EXCERPT_CHECKS), 418)
        for check in OFFICIAL_SOURCE_EXCERPT_CHECKS.values():
            content = (ROOT / check["local_source_path"]).read_bytes()
            self.assertEqual(
                hashlib.sha256(content).hexdigest(), check["response_sha256"]
            )
            if check.get("verification_scope") == "identity_and_cover_excerpt_only":
                self.assertTrue(1 <= len(check["original_excerpt"].split()) <= 20)
            else:
                self.assertEqual(len(check["original_excerpt"].split()), 20)
        rows = build_data_quality_report()["speech_inventory"]
        for row in rows:
            if (
                row["status"] == "verified"
                and row.get("original_excerpt")
                and row["kind"] == "communication"
            ):
                self.assertEqual(row["stance"], "unclassified")

    def test_official_annual_unemployment_retains_shutdown_note(self):
        from scripts.source_review.verify_us_annual import parse

        results = parse()
        row = next(
            r
            for country, dimension, rows in results
            if dimension == "employment"
            for r in rows
            if r["period"] == "2025"
        )
        self.assertEqual(row["value"], 4.3)
        self.assertIn("11-month averages that exclude October", row["definition"])

    def test_german_ifo_is_index_and_not_euro_area_percent(self):
        from scripts.source_review.verify_ifo_business import parse

        rows = parse((ROOT / "data/official_sources/ifo_gsk_202609.xlsx").read_bytes())
        self.assertEqual(rows[-1]["value"], 89.9)
        self.assertTrue(
            all(
                r["country"] == "DE" and r["unit"] == "index, 2015=100, SA"
                for r in rows
            )
        )
        self.assertTrue(all(r["workbook_cell"].startswith("B") for r in rows))

    def test_pdf_cover_check_does_not_infer_speech_or_accept_wrong_identity(self):
        from scripts.source_review.verify_ecb_speech_pdfs import extract

        content = (ROOT / "data/official_sources/ecb_lane_20260911.pdf").read_bytes()
        row = dict(
            official_name="Philip R. Lane",
            title="Outlook for the euro area economy",
            published_date="2026-09-11",
            source_url="https://www.ecb.europa.eu/press/key/date/2026/html/ecb.sp260911~a4d6526f00.en.pdf",
        )
        check = extract(content, row)
        self.assertEqual(check["verification_scope"], "identity_and_cover_excerpt_only")
        self.assertIn("physical page 1", check["source_section"])
        self.assertIn("非發言摘要", check["summary"])
        with self.assertRaises(ValueError):
            extract(content, {**row, "official_name": "Christine Lagarde"})
        with self.assertRaises(ValueError):
            extract(content, {**row, "published_date": "2026-09-10"})

    def test_profile_checks_require_named_sources_for_corrected_signals(self):
        report = build_data_quality_report()
        rows = [
            r for r in report["speech_inventory"] if r["kind"] == "official_profile"
        ]
        self.assertEqual(len(rows), 48)
        ecb_summaries = [
            r for r in rows if r["bank"] == "ECB" and r["status"] == "verified"
        ]
        self.assertGreaterEqual(len(ecb_summaries), 8)
        self.assertTrue(
            all(
                r["stance"] == "unclassified"
                and r["verification_scope"] == "reviewed_profile_summary_only"
                for r in ecb_summaries
            )
        )
        fed_votes = [
            r for r in rows if r["bank"] == "FED" and r["status"] == "verified"
        ]
        self.assertEqual(len(fed_votes), 12)
        self.assertEqual(sum("反對" in r["summary"] for r in fed_votes), 3)
        self.assertTrue(all(r["stance"] == "unclassified" for r in fed_votes))
        self.assertTrue(
            all(
                r["status"] == "verified"
                and r["stance"] == "unclassified"
                and r["verification_scope"] == "explicit_meeting_vote_only"
                for r in rows
                if r["bank"] == "BOE"
            )
        )
        wunsch = next(r for r in rows if r["speaker"] == "Pierre Wunsch")
        self.assertEqual(wunsch["status"], "verified")
        self.assertEqual(wunsch["date"], "2026-10-08")
        self.assertTrue(wunsch["source_url"].startswith("https://www.nbb.be/"))
        self.assertNotEqual(wunsch["source_url"], wunsch["original_source_url"])
        self.assertIn("ecb.is260910", wunsch["original_source_url"])
        self.assertEqual(wunsch["original_stance"], "hawkish")
        self.assertEqual(wunsch["stance"], "unclassified")

    def test_bailey_news_quote_does_not_infer_a_policy_signal(self):
        (row,) = [
            r
            for r in build_data_quality_report()["speech_inventory"]
            if r["bank"] == "BOE"
            and r["date"] == "2020-07-16"
            and r["speaker"] == "Andrew Bailey"
        ]
        self.assertEqual(row["status"], "verified")
        self.assertEqual(row["stance"], "unclassified")
        self.assertIn("financial education", row["original_excerpt"])
        self.assertIn("薪資通膨", row["original_claim"])
        self.assertNotIn("薪資通膨", row["summary"])
        self.assertIn("/news/2020/july/", row["source_url"])
        self.assertIn("/speech/2020/", row["original_source_url"])

    def test_cbi_july_orders_retain_august_release_reference(self):
        from scripts.source_review.verify_cbi_history import parse

        row = next(
            r
            for r in parse()
            if r["series_id"] == "CBI_UK_INDUSTRIAL_ORDERS" and r["period"] == "2026-07"
        )
        self.assertEqual((row["value"], row["release_vintage"]), (-45, "2026-08-20"))
        self.assertIn("from -45% in July", row["reviewed_excerpt"])

    def test_ecfin_workbook_selects_exact_country_esi_column(self):
        archive = (
            ROOT / "data" / "official_sources" / "ecfin_main_indicators_sa_202608.zip"
        ).read_bytes()
        url = "https://ec.europa.eu/economy_finance/db_indicators/surveys/documents/series/nace2_ecfin_2608/main_indicators_sa_nace2.zip"
        rows = parse_ecfin_esi(archive, url)
        self.assertEqual(len(rows), 60)
        latest = {row["country"]: row for row in rows if row["period"] == "2026-08"}
        self.assertEqual(
            {country: row["value"] for country, row in latest.items()},
            {"EA": 98.4, "DE": 94.1, "FR": 98.1, "IT": 100.5, "ES": 102.1},
        )


if __name__ == "__main__":
    unittest.main()
