from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from pathlib import Path

from backend.storage.sqlite_store import ROOT
from scripts.source_review.verify_boe_captured_pdfs import extract as extract_pdf
from scripts.source_review.verify_fomc_statements import extract


class PrimaryReviewRevisions(unittest.TestCase):
    def test_mismatched_bis_pdf_is_not_accepted_as_profile_evidence(self):
        from pypdf import PdfReader

        from backend.validation.data_audit import build_data_quality_report

        cover = (
            PdfReader(ROOT / "data/official_sources/pereira_bis_20251110.pdf")
            .pages[0]
            .extract_text()
        )
        self.assertIn("29 September 2025", cover)
        self.assertIn("Single Resolution Mechanism", cover)
        self.assertNotIn("navigating risks and opportunities", cover)
        row = next(
            r
            for r in build_data_quality_report()["speech_inventory"]
            if r["speaker"] == "Álvaro Santos Pereira"
        )
        self.assertEqual(row["status"], "verified")
        self.assertIn("financial-sector-assessment-program", row["source_url"])
        self.assertNotIn("artificial-intelligence", row["source_url"])
        self.assertEqual(row["date"], "2026-10-13")
        self.assertIn("BIS 出版", row["date_scope"])
        self.assertIn("2026-09-22", row["date_scope"])
        self.assertEqual(row["stance"], "unclassified")

    def test_bis_date_conflict_requires_originating_bank_programme(self):
        from backend.validation.data_audit import build_data_quality_report

        row = next(
            r
            for r in build_data_quality_report()["speech_inventory"]
            if r["speaker"] == "José Luis Escrivá"
        )
        self.assertEqual(row["status"], "verified")
        self.assertEqual(row["date"], "2026-09-04")
        self.assertIn("2026-09-22", row["date_scope"])
        self.assertIn("Banco de España programme", row["date_scope"])
        self.assertEqual(row["stance"], "unclassified")

    def test_fomc_fractional_rates_and_explicit_vote(self):
        rows = json.loads(
            (ROOT / "data/official_sources/fomc_statement_reviews.json").read_text()
        )["reviews"]
        july = next(r["check"] for r in rows if r["check"]["date"] == "2026-07-29")
        parsed = extract(
            (ROOT / july["local_source_path"]).read_bytes(), july["source_url"]
        )
        self.assertEqual(parsed["decision_facts"]["lower"], 3.5)
        self.assertEqual(parsed["decision_facts"]["upper"], 3.75)
        self.assertIn("9–3", parsed["summary"])
        self.assertEqual(parsed["verification_scope"], "reviewed_decision_facts")
        with self.assertRaises(ValueError):
            extract(
                (ROOT / july["local_source_path"]).read_bytes(),
                july["source_url"].replace("20260729", "20260916"),
            )
        with self.assertRaises(ValueError):
            extract(
                (ROOT / july["local_source_path"]).read_bytes(),
                july["source_url"].replace("www.federalreserve.gov", "example.com"),
            )

    def test_linked_pdf_publication_and_event_date_are_distinct(self):
        path = ROOT / "data/official_sources/boe_pdf_web_captures/capture_011.json"
        capture = json.loads(path.read_text())
        parent = json.loads(
            (
                ROOT
                / "data/official_sources/boe_web_captures"
                / Path(capture["capture"]).name
            ).read_text()
        )
        proof = extract_pdf(
            capture,
            parent,
            {
                "source_url": capture["page_url"],
                "official_name": "Mark Carney",
                "title": "wrong old event title",
            },
            path,
        )
        self.assertEqual(proof["title"], "The Future of Work")
        self.assertEqual(proof["date"], "2018-04-13")
        self.assertEqual(proof["event_date"], "2018-04-12")
        self.assertEqual(proof["verification_scope"], "identity_and_cover_excerpt_only")
        with self.assertRaises(ValueError):
            extract_pdf(
                capture,
                {**parent, "url": "https://example.com"},
                {
                    "source_url": capture["page_url"],
                    "official_name": "Mark Carney",
                    "title": "",
                },
                path,
            )

    def test_all_current_numeric_proofs_retain_primary_artifact(self):
        from backend.validation.data_audit import build_data_quality_report

        rows = build_data_quality_report()["observation_inventory"]
        for row in rows:
            if row["status"] == "verified":
                self.assertTrue(row["source_artifact"], row)
                self.assertTrue((ROOT / row["source_artifact"]).is_file(), row)

    def test_mpc_votes_are_facts_without_personal_stance(self):
        from backend.validation.data_audit import build_data_quality_report

        profiles = [
            r
            for r in build_data_quality_report()["speech_inventory"]
            if r["kind"] == "official_profile" and r["bank"] == "BOE"
        ]
        self.assertEqual(len(profiles), 9)
        self.assertEqual(sum("提高" in r["summary"] for r in profiles), 3)
        self.assertTrue(
            all(
                r["status"] == "verified"
                and r["stance"] == "unclassified"
                and r["original_claim"]
                and r["identity_source_url"]
                for r in profiles
            )
        )

    def test_conversation_speaker_and_answer_are_not_host_or_question(self):
        from scripts.source_review.verify_european_speech_sources import (
            extract as parse_speech,
        )

        reviews = json.loads(
            (ROOT / "data/official_sources/european_speech_reviews.json").read_text()
        )["reviews"]
        checked = next(r["check"] for r in reviews if "3652aa828f" in r["source_url"])
        result = parse_speech(
            (ROOT / checked["local_source_path"]).read_bytes(),
            checked["source_url"],
            "ECB",
        )
        self.assertEqual(result["speaker"], "Frank Elderson")
        import lxml.html

        document = lxml.html.fromstring(
            (ROOT / checked["local_source_path"]).read_bytes()
        )
        answers = [
            " ".join(" ".join(p.itertext()).split())
            for p in document.xpath(
                '//h2[@class="ecb-pressContentSubtitle"]/following-sibling::p'
            )
            if not p.xpath("./strong")
        ]
        self.assertTrue(any(result["original_excerpt"] in answer for answer in answers))
        self.assertNotIn("Why are we still talking", result["original_excerpt"])
        for r in reviews:
            if any(t in r["source_url"] for t in ["14514573a6", "6f1dc4ac86"]):
                self.assertEqual(r["check"]["speaker"], "Isabel Schnabel")

    def test_all_official_identity_checks_do_not_verify_unsupported_policy_signals(
        self,
    ):
        from backend.validation.data_audit import build_data_quality_report

        rows = [
            r
            for r in build_data_quality_report()["speech_inventory"]
            if r["kind"] == "official_profile"
        ]
        self.assertEqual(len(rows), 48)
        self.assertTrue(
            all(
                r["identity_status"] == "verified" and r["stance"] == "unclassified"
                for r in rows
            )
        )
        self.assertEqual([r["speaker"] for r in rows if r["status"] != "verified"], [])
        self.assertTrue(
            all(
                r["original_claim"] and r["identity_source_url"] and r["next_action"]
                for r in rows
            )
        )

    def test_source_retention_rejects_foreign_origin_and_saves_exact_bytes(self):
        import hashlib
        import tempfile
        from unittest.mock import patch

        from backend.validation import evidence_store as source_evidence

        class Response:
            url = "https://ec.europa.eu/eurostat/api/example"
            headers = {"Content-Type": "application/json"}
            content = b'{"value":3.3}'

            def raise_for_status(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data/official_sources").mkdir(parents=True)
            with patch.object(source_evidence, "ROOT", root):
                response = Response()
                path = source_evidence.retain_response(response)
                self.assertEqual((root / path).read_bytes(), response.content)
                self.assertIn(hashlib.sha256(response.content).hexdigest(), path)
                response.url = "https://example.com/data"
                with self.assertRaises(ValueError):
                    source_evidence.retain_response(response)
                self.assertEqual(
                    len(list((root / "data/official_sources").iterdir())), 1
                )

    def test_latest_verified_decisions_include_us_uk_and_ea(self):
        from backend.workspace.workspace_projection import trader_workspace

        decisions = trader_workspace()["decisions"]
        by_country = {d["country"]: d for d in reversed(decisions)}
        for code in ("US", "UK", "EA"):
            self.assertIn(code, by_country)
            self.assertIn(
                by_country[code]["verification_scope"],
                ("reviewed_decision_facts", "reviewed_summary_or_decision"),
            )


if __name__ == "__main__":
    unittest.main()
