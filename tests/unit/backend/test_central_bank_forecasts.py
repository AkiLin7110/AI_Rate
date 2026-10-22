from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from backend.market.forecast_archive import central_bank_forecasts, compare_paths
from backend.storage.sqlite_store import ROOT


class CentralBankForecastTests(unittest.TestCase):
    def test_comparison_requires_same_horizon_definition_and_scenario(self):
        metric = dict(
            metric_id="core_inflation",
            label="Core",
            unit="% Q4/Q4",
            definition="Q4/Q4",
            status="published",
            points=[dict(horizon="2027", value=2.5), dict(horizon="2029", value=2.0)],
        )
        prior = deepcopy(metric)
        prior["points"] = [dict(horizon="2027", value=2.6)]
        compared = compare_paths([metric], [prior])[0]["points"]
        self.assertEqual(compared[0]["revision_pp"], -0.1)
        self.assertEqual(compared[1]["comparison_status"], "horizon_not_in_previous")
        self.assertIsNone(compared[1]["revision_pp"])
        self.assertEqual(
            compare_paths([metric], [prior], False)[0]["points"][0][
                "comparison_status"
            ],
            "scenario_changed",
        )
        prior["unit"] = "% annual average"
        self.assertEqual(
            compare_paths([metric], [prior])[0]["points"][0]["comparison_status"],
            "definition_changed",
        )
        self.assertNotIn("revision_pp", metric["points"][0])

    def test_release_archive_covers_all_seven_countries(self):
        data = central_bank_forecasts("2026-10-12")
        self.assertEqual(
            set(data["countries"]), {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
        )
        self.assertEqual(set(data["banks"]), {"US", "UK", "EA"})
        self.assertFalse(data["excluded_releases"])
        for bank in data["banks"].values():
            self.assertGreaterEqual(len(bank["releases"]), 2)
            dates = [r["forecast_date"] for r in bank["releases"]]
            self.assertEqual(dates, sorted(set(dates), reverse=True))
            for release in bank["releases"]:
                for scenario in release["scenarios"]:
                    self.assertTrue(
                        {
                            "core_inflation",
                            "gdp",
                            "output_gap",
                            "unemployment",
                            "policy_rate",
                        }.issubset({p["metric_id"] for p in scenario["paths"]})
                    )

    def test_fed_and_ecb_official_revisions_and_new_horizon(self):
        data = central_bank_forecasts("2026-10-12")
        fed = data["banks"]["US"]["releases"][0]
        core = next(
            m
            for m in fed["scenarios"][0]["paths"]
            if m["metric_id"] == "core_inflation"
        )
        self.assertEqual(core["points"][0]["value"], 3.4)
        self.assertEqual(core["points"][0]["revision_pp"], 0.1)
        self.assertIsNone(
            next(p for p in core["points"] if p["horizon"] == "2029")["revision_pp"]
        )
        ecb = data["banks"]["EA"]["releases"][0]
        unemployment = next(
            m for m in ecb["scenarios"][0]["paths"] if m["metric_id"] == "unemployment"
        )
        self.assertEqual(unemployment["points"][0]["revision_pp"], -0.1)
        self.assertIn("EURIBOR", ecb["rate_assumption"])

    def test_boe_scenarios_missing_core_and_different_quarters(self):
        releases = central_bank_forecasts("2026-10-12")["banks"]["UK"]["releases"]
        self.assertEqual(len(releases[1]["scenarios"]), 3)
        current = releases[0]["scenarios"][0]["paths"]
        core = next(m for m in current if m["metric_id"] == "core_inflation")
        self.assertEqual(core["points"], [])
        self.assertEqual(core["status"], "not_in_source_table")
        self.assertTrue(
            all(p["revision_pp"] is None for m in current for p in m["points"])
        )
        rate = next(m for m in current if m["metric_id"] == "policy_rate")
        self.assertEqual([p["value"] for p in rate["points"]], [3.8, 4.2, 4.2, 4.2])

    def test_as_of_does_not_show_future_releases(self):
        data = central_bank_forecasts("2026-06-30")
        self.assertTrue(
            all(
                r["forecast_date"] <= "2026-06-30"
                for b in data["banks"].values()
                for r in b["releases"]
            )
        )
        self.assertEqual(len(data["banks"]["US"]["releases"]), 1)

    def test_missing_artifact_is_excluded(self):
        raw = json.loads((ROOT / "config/central_bank_forecasts.json").read_text())
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "config").mkdir()
            (root / "config/central_bank_forecasts.json").write_text(json.dumps(raw))
            with patch("backend.market.forecast_archive.ROOT", root):
                data = central_bank_forecasts("2026-10-12")
            self.assertEqual(data["banks"], {})
            self.assertEqual(len(data["excluded_releases"]), 6)

    def test_saved_values_can_be_reconstructed_from_official_artifacts(self):
        from scripts.builders.generate_central_bank_forecasts import import_release

        dataset = json.loads((ROOT / "config/central_bank_forecasts.json").read_text())
        manifest = json.loads(
            (ROOT / "config/central_bank_forecast_sources.json").read_text()
        )
        metadata = {(r["bank"], r["forecast_date"]): r for r in manifest["releases"]}
        for saved in dataset["releases"]:
            artifact = ROOT / saved["source_artifact"]
            replay = import_release(
                metadata[(saved["bank"], saved["forecast_date"])],
                artifact.read_text(encoding="utf-8-sig"),
                saved["source_artifact"],
                saved["sha256"],
            )
            self.assertEqual(replay["scenarios"], saved["scenarios"])
            self.assertEqual(replay["rate_assumption"], saved["rate_assumption"])


if __name__ == "__main__":
    unittest.main()
