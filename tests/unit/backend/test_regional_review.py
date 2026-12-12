"""Regional supplements require dated, retained evidence and scoped values."""

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.validation import regional_review as review


class RegionalReviewTests(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads(review.DATA_FILE.read_text(encoding="utf-8"))

    def test_reviewed_bundle_covers_requested_content_without_replacing_history(self):
        review.validate_regional_review(self.bundle)
        markets = self.bundle["markets"]
        equity = markets["FR"]["equity"]
        self.assertEqual(equity["period"], "2026-11-30")
        self.assertEqual(len(equity["sectors"]), 11)
        self.assertAlmostEqual(sum(r["value"] for r in equity["sectors"]), 99.99)
        self.assertFalse(any("Other" in r["label"] for r in equity["sectors"]))
        self.assertEqual(
            len({r["name"] for m in markets.values() for r in m["companies"]}), 12
        )
        self.assertEqual(
            {c: len(m["politics"]) for c, m in markets.items()},
            {"US": 51, "UK": 3, "EA": 21, "DE": 16, "FR": 18, "IT": 21, "ES": 19},
        )
        self.assertEqual(
            sum(bool(r.get("party")) for m in markets.values() for r in m["politics"]),
            148,
        )
        self.assertTrue(any("ITL1" in p["detail"] for p in markets["UK"]["pending"]))
        self.assertTrue(all(m.get("national") for m in markets.values()))
        self.assertEqual(
            next(r for r in markets["FR"]["politics"] if r["code"] == "FRY3")["holder"],
            "Jean-Paul Fereira",
        )
        compensation = [
            r for r in markets["EA"]["economics"] if "compensation" in r["id"]
        ]
        self.assertEqual({r["period"] for r in compensation}, {"2023", "2024"})
        for release in compensation:
            self.assertFalse(
                {r["code"] for r in release["rows"]}
                & {r["code"] for r in release.get("missing_rows", [])}
            )
        industry = next(
            r for r in markets["DE"]["economics"] if "industries" in r["id"]
        )
        self.assertEqual(industry["rows"], [])
        self.assertEqual(len(industry["missing_rows"]), 96)

    def test_invalid_numbers_units_provenance_and_false_gdp_claims_are_rejected(self):
        def corrupt(mutator):
            data = copy.deepcopy(self.bundle)
            mutator(data["markets"])
            return data

        cases = [
            corrupt(lambda m: m["US"]["companies"][0].update(revenue=float("nan"))),
            corrupt(lambda m: m["US"]["companies"][0].update(currency="")),
            corrupt(lambda m: m["US"]["companies"][0].update(revenue_gdp_ratio=2)),
            corrupt(lambda m: m["US"]["companies"][0]["components"][0].update(value=0)),
            corrupt(lambda m: m["US"]["politics"][0].update(party_source_url="")),
            corrupt(
                lambda m: m["US"]["politics"][0].update(
                    source_url="https://example.com/not-the-retained-source"
                )
            ),
            corrupt(lambda m: m["FR"]["equity"]["sectors"][0].update(value=99)),
            corrupt(
                lambda m: m["UK"]["economics"][0]["rows"].append(
                    m["UK"]["economics"][0]["rows"][0]
                )
            ),
            corrupt(lambda m: m["US"]["politics"][0].update(evidence_ids=["unknown"])),
            corrupt(lambda m: m["US"].update(national={})),
            corrupt(lambda m: m["US"].update(national=[])),
            corrupt(
                lambda m: m["US"]["national"]["structure"][0].update(
                    source_url="https://example.com/unretained"
                )
            ),
            corrupt(
                lambda m: m["US"]["politics"][0].update(
                    party_basis="inferred_from_region"
                )
            ),
        ]
        for data in cases:
            with self.assertRaises(ValueError):
                review.validate_regional_review(data)

    def test_missing_and_tampered_evidence_is_withheld_with_explicit_pending_reason(
        self,
    ):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "data/official_sources/regional-review-2026-12-12"
            folder.mkdir(parents=True)
            proof = b"reviewed original"
            digest = hashlib.sha256(proof).hexdigest()
            url = "https://www.ons.gov.uk/official-fixture"
            source = dict(
                source_name="ONS fixture",
                source_url=url,
                checked_at="2026-12-12",
                evidence_ids=["proof"],
            )
            markets = {
                c: dict(companies=[], economics=[], politics=[], pending=[])
                for c in review.MARKETS
            }
            markets["UK"]["economics"] = [
                dict(
                    source,
                    id="gva",
                    title="GVA",
                    period="2024",
                    unit="GBP million",
                    scope="Current price",
                    geography="ITL1",
                    rows=[dict(code="UKC", name="North East", value=1)],
                )
            ]
            markets["UK"]["national"] = dict(
                source,
                system="Fixture parliamentary system",
                note="Scope fixture",
                structure=[dict(label="Parliament", value="Fixture", source_url=url)],
                leadership=[dict(office="PM", holder="Fixture", source_url=url)],
                governing=[],
                opposition=[],
                sources=[dict(name="Fixture", url=url)],
            )
            data = dict(
                checked_at="2026-12-12",
                methodology="Fixture",
                markets=markets,
                evidence=[
                    dict(
                        id="proof",
                        file="proof.txt",
                        sha256=digest,
                        kind="download",
                        source_url=url,
                    )
                ],
            )
            config = root / "review.json"
            config.write_text(json.dumps(data))
            with (
                patch.object(review, "DATA_FILE", config),
                patch.object(review, "ROOT", root),
            ):
                for raw in (None, b"tampered", proof):
                    if raw is not None:
                        (folder / "proof.txt").write_bytes(raw)
                    result = review.regional_review()["markets"]["UK"]
                    self.assertEqual(len(result["economics"]), 1 if raw == proof else 0)
                    self.assertEqual("national" in result, raw == proof)
                    if raw != proof:
                        self.assertIn(
                            "證據缺少或指紋不符", result["pending"][0]["detail"]
                        )


if __name__ == "__main__":
    unittest.main()
