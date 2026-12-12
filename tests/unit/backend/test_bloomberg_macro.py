from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import unittest
from unittest.mock import patch

from backend.settings import ROOT
from backend.validation import bloomberg_macro as bbg
from backend.validation.data_audit import (
    build_data_quality_report,
    current_official_checks_snapshot,
)
from backend.validation.pending_observations import pending_reviews
from scripts.source_review.apply_bloomberg_macro import apply


class BloombergMacroTests(unittest.TestCase):
    def test_exact_monthly_identity_and_no_fill(self):
        content = (ROOT / bbg.ARTIFACT).read_bytes()
        for change in (
            "fill",
            "definition",
            "date",
            "duplicate",
            "other_value",
            "figi",
        ):
            data = json.loads(content)
            prices = data["ticker_yoy"]["data"]
            if change == "fill":
                data["fill"] = True
            elif change == "definition":
                field = next(
                    r["fields"]
                    for r in data["reference"]["data"]
                    if r["security"] == "CSXHSPCY Index"
                )
                field["INDX_FREQ"] = "Weekly"
            elif change == "date":
                prices[0]["date"] = "2025-09-28"
            elif change == "duplicate":
                prices.append(prices[0])
            elif change == "other_value":
                prices[1]["value"] = prices[0]["value"]
            else:
                data["by_figi"]["data"]["messages"] = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                bbg.parse(data)

    def test_replacement_requires_unchanged_both_sides_and_receipt(self):
        values, _, originals = bbg.load_review()
        period = "2025-10"
        old = [r for r in originals if r["reference_period"] == period]
        self.assertEqual(len(old), 2)
        new = dict(
            series_id=bbg.SUPERCORE,
            reference_period=period,
            release_vintage=bbg.DAY,
            value=values[period],
            unit=bbg.UNIT,
            source=bbg.SOURCE,
            source_url=bbg.LINK,
        )
        gaps = pending_reviews()
        self.assertFalse(bbg.resolve_reviews(old, gaps))
        with patch.object(bbg, "DIGEST", "0" * 64):
            self.assertFalse(bbg.resolve_reviews(old + [new], gaps))
        for field, value in [
            ("value", 0),
            ("source", "BLS"),
            ("source_url", "https://www.bls.gov/"),
            ("unit", "level"),
        ]:
            bad = {**new, field: value}
            checked = bbg.resolve_reviews(old + [bad], gaps)
            self.assertEqual(list(checked), [bbg.key(new)])
            self.assertEqual(checked[bbg.key(new)]["status"], "mismatch")
        changed = {**old[0], "value": 0}
        checked = bbg.resolve_reviews([changed, old[1], new], gaps)
        self.assertNotIn(bbg.key(changed), checked)
        self.assertEqual(checked[bbg.key(old[1])]["status"], "superseded")

    def test_ytd_archived_and_official_feed_excludes_bbg(self):
        self.assertEqual(apply(), 0)
        audit = build_data_quality_report()
        rows = audit["observation_inventory"]
        self.assertEqual(audit["summary"]["superseded_observations"], 24)
        self.assertGreaterEqual(audit["summary"]["verified_bloomberg_observations"], 72)
        values, _, originals = bbg.load_review()
        active = [
            r
            for r in rows
            if r["verification_kind"] == "bloomberg" and r["series_id"] == bbg.SUPERCORE
        ]
        self.assertEqual({r["period"]: r["value"] for r in active}, values)
        self.assertFalse(
            any(key[1] == bbg.SUPERCORE for key in current_official_checks_snapshot())
        )
        old = {(r["series_id"], r["period"], r["release_vintage"]): r for r in rows}
        archived = json.loads(
            (ROOT / "data/audits/umich_retired_ytd_20261213.json").read_text()
        )["originals"]
        self.assertEqual(len(archived), 2)
        for original in originals:
            if original["series_id"] == bbg.MICHIGAN:
                self.assertNotIn(bbg.key(original), old)
                self.assertIn(original, archived)
                continue
            r = old[bbg.key(original)]
            self.assertEqual(r["value"], original["value"])
            self.assertEqual(r["source_url"], original["source_url"])
            self.assertFalse(r["verified_at"])
            self.assertEqual(r["status"], "superseded")
            self.assertEqual(r["replacement_value"], values[r["period"]])
