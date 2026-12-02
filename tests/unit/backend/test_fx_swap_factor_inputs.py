"""Official source schema, units and signed operation filtering."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import csv
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts.research.build_fx_swap_factor_inputs import normalize


class OfficialFactorParserTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for name, value in (
            ("ecb-current-accounts.csv", 100),
            ("ecb-deposit-facility.csv", 200),
        ):
            self.write_csv(
                name,
                dict(
                    UNIT="EUR",
                    UNIT_MULT="6",
                    FREQ="W",
                    TIME_PERIOD="2024-W01",
                    OBS_VALUE=value,
                    KEY="ILM.W.test",
                ),
            )
        self.write_csv(
            "ecb-excess-liquidity.csv",
            dict(
                UNIT="EUR",
                UNIT_MULT="6",
                FREQ="D",
                TIME_PERIOD="2024-01-05",
                OBS_VALUE=250,
            ),
        )
        with zipfile.ZipFile(self.root / "FRB_h41_xml.zip", "w") as stream:
            stream.writestr(
                "H41_data.xml",
                '<Root><Series SERIES_NAME="RESH4R_XAW_N.WW" UNIT_MULT="1000000"><Obs OBS_STATUS="A" TIME_PERIOD="2024-01-03" OBS_VALUE="1000"/></Series><Series SERIES_NAME="RESH4R_N.WW" UNIT_MULT="1000000"><Obs OBS_STATUS="A" TIME_PERIOD="2024-01-03" OBS_VALUE="99999"/></Series></Root>',
            )
        operations = [
            dict(
                operationType=kind,
                term=term,
                operationId=key,
                settlementDate="2024-01-05",
                totalAmtAccepted=amount,
            )
            for kind, term, key, amount in [
                ("Reverse Repo", "Overnight", "a", 10e6),
                ("Reverse Repo", "Overnight", "b", 20e6),
                ("Repo", "Overnight", "c", 100e6),
                ("Reverse Repo", "Term", "d", 100e6),
            ]
        ]
        self.raw = dict(repo=dict(operations=operations))
        (self.root / "nyfed-rrp-2024.json").write_text(json.dumps(self.raw))

    def write_csv(self, name, row):
        with (self.root / name).open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)

    def test_uses_correct_reserves_concept_and_filters_rrp_duplicates_and_terms(self):
        (self.root / "nyfed-rrp-2025.json").write_text(json.dumps(self.raw))
        output, _ = normalize(self.root)
        indexed = {r["series"]: r for r in output}
        self.assertEqual(indexed["eur_reserves"]["value"], 300)
        self.assertIn("not_excess", indexed["eur_reserves"]["unit"])
        self.assertEqual(indexed["us_reserves"]["value"], 1000)
        self.assertEqual(indexed["us_on_rrp"]["value"], 30)
        self.assertEqual(indexed["us_on_rrp"]["available_date"], "2024-01-08")
        self.assertEqual(
            indexed["eur_current_accounts"]["available_date"], "2024-01-10"
        )

    def test_rejects_conflicting_operation_vintage(self):
        self.raw["repo"]["operations"][0]["totalAmtAccepted"] = 11e6
        (self.root / "nyfed-rrp-2025.json").write_text(json.dumps(self.raw))
        with self.assertRaisesRegex(ValueError, "Conflicting ON RRP"):
            normalize(self.root)

    def test_rejects_ecb_unit_scale_drift(self):
        self.write_csv(
            "ecb-excess-liquidity.csv",
            dict(
                UNIT="EUR",
                UNIT_MULT="9",
                FREQ="D",
                TIME_PERIOD="2024-01-05",
                OBS_VALUE=250,
            ),
        )
        with self.assertRaisesRegex(ValueError, "unit or frequency"):
            normalize(self.root)

    def test_fed_official_mirror_cross_check_cannot_silently_disagree(self):
        self.write_csv(
            "fed-wresbal-retry.csv", dict(observation_date="2024-01-03", WRESBAL=2000)
        )
        with self.assertRaisesRegex(ValueError, "cross-check failed"):
            normalize(self.root)

    def test_boe_quantity_is_not_repo_market_rate(self):
        directory = self.root / "official-fixture"
        directory.mkdir()
        (directory / "boe-str.xlsx").touch()
        with patch(
            "scripts.research.build_fx_swap_factor_inputs.cells",
            return_value={
                2: dict(A="Operation date", D="Total Amount Allocated"),
                3: dict(A="2024-01-04", D="500"),
            },
        ):
            output, _ = normalize(self.root)
        row = next(r for r in output if r["series"] == "gbp_str_allocation")
        self.assertEqual(row["value"], 500)
        self.assertEqual(row["available_date"], "2024-01-05")
        self.assertIn("not_market_GC_repo", row["unit"])
