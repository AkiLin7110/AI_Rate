"""Exact source semantics and native history are required for heatmap proofs."""

import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.official_data import heatmap_eurostat as importer
from backend.validation import evidence_store

AS_OF = date(2026, 12, 11)


def fixture(local_id="HICP_DE_CORE"):
    names = {
        "DE": "Germany",
        "FR": "France",
        "IT": "Italy",
        "ES": "Spain",
        "EA21": "Euro area – 21 countries (from 2026)",
    }
    if local_id.startswith("HICP_"):
        _, geo, suffix = local_id.split("_")
        category = "TOTAL" if suffix == "ALL" else "TOT_X_NRG_FOOD"
        dimensions = {
            "freq": ("M", "Monthly"),
            "unit": ("RCH_A", "Annual rate of change"),
            "coicop18": (
                category,
                (
                    "Total"
                    if suffix == "ALL"
                    else "Overall index excluding energy, food, alcohol and tobacco"
                ),
            ),
            "geo": (geo, names[geo]),
        }
        title = "Harmonised index of consumer prices (HICP) - ECOICOP ver.2 - indices and rates of change, monthly data"
    else:
        geo = "EA21" if local_id == "EA_WAGES" else local_id.split("_")[0]
        dimensions = {
            "freq": ("Q", "Quarterly"),
            "s_adj": ("CA", "Calendar adjusted data, not seasonally adjusted data"),
            "unit": (
                "PCH_SM",
                "Percentage change compared to same period in previous year",
            ),
            "nace_r2": (
                "B-S",
                "Industry, construction and services (except activities of households as employers and extra-territorial organisations and bodies)",
            ),
            "lcstruct": ("D11", "Wages and salaries (total)"),
            "geo": (geo, names[geo]),
        }
        title = (
            "Labour cost index by NACE Rev. 2 activity - nominal value, quarterly data"
        )
    periods = (
        ["2026-08", "2026-09", "2026-10", "2026-11"]
        if local_id.startswith("HICP_")
        else ["2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3"]
    )
    data = {
        "class": "dataset",
        "source": "ESTAT",
        "label": title,
        "updated": "2026-12-01T11:00:00+0100",
        "id": [*dimensions, "time"],
        "size": [*[1] * len(dimensions), len(periods)],
        "dimension": {
            **{
                key: {
                    "category": {
                        "index": {value: 0},
                        "label": {value: label},
                    }
                }
                for key, (value, label) in dimensions.items()
            },
            "time": {"category": {"index": {p: i for i, p in enumerate(periods)}}},
        },
        "value": {str(i): 3 + i / 10 for i in range(len(periods))},
        "status": {},
    }
    return data


def decode(data, local_id="HICP_DE_CORE", as_of=AS_OF):
    return importer.decode(
        json.dumps(data).encode(), local_id, importer.source_url(local_id, as_of), as_of
    )


class HeatmapEurostatTests(unittest.TestCase):
    def test_exact_country_core_and_original_bytes_determine_proofs(self):
        data = fixture()
        data["status"] = {"3": "e"}
        content = json.dumps(data).encode()
        rows = importer.decode(
            content, "HICP_DE_CORE", importer.source_url("HICP_DE_CORE", AS_OF), AS_OF
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["country"], "DE")
        self.assertEqual(rows[-1]["period"], "2026-11")
        self.assertEqual(rows[-1]["flags"], "e")
        self.assertIn("官方估計", rows[-1]["definition"])
        self.assertIn(
            "excluding energy, food, alcohol and tobacco", rows[-1]["definition"]
        )
        self.assertEqual(
            rows[-1]["response_sha256"], hashlib.sha256(content).hexdigest()
        )
        self.assertEqual(rows[-1]["verified_at"], "2026-12-11")
        self.assertNotIn("source_artifact", rows[-1])
        self.assertEqual(rows, decode(data))

    def test_quarterly_missing_unreleased_tail_uses_three_contiguous_published_quarters(
        self,
    ):
        data = fixture("FR_WAGES")
        del data["value"]["4"]
        data["status"] = {"3": "p"}
        rows = decode(data, "FR_WAGES")
        self.assertEqual(rows[-1]["period"], "2026-Q2")
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["flags"], "p")
        self.assertIn("官方初值", rows[-1]["definition"])
        self.assertIn("hourly wages and salaries", rows[-1]["unit"])
        self.assertFalse(any(row["period"] == "2026-Q3" for row in rows))

    def test_ea_wage_history_is_explicitly_ea21_and_never_spliced_with_ea20(self):
        rows = decode(fixture("EA_WAGES"), "EA_WAGES")
        self.assertTrue(all(row["geo"] == "EA21" for row in rows))
        self.assertIn("[EA21]", rows[-1]["unit"])
        self.assertIn(
            "Whole retained history uses geography EA21", rows[-1]["definition"]
        )
        bad = fixture("EA_WAGES")
        bad["dimension"]["geo"]["category"]["index"] = {"EA20": 0}
        with self.assertRaisesRegex(ValueError, "geo"):
            decode(bad, "EA_WAGES")

    def test_wrong_dataset_title_dimension_measure_geo_and_ambiguity_are_rejected(self):
        mutations = [
            lambda d: d.update(label="Another dataset"),
            lambda d: d.update(source="OTHER"),
            lambda d: d["dimension"]["coicop18"]["category"]["label"].update(
                TOT_X_NRG_FOOD="Incorrect definition"
            ),
            lambda d: d["dimension"]["unit"]["category"].update(index={"RCH_M": 0}),
            lambda d: d["dimension"]["geo"]["category"].update(index={"FR": 0}),
            lambda d: d["dimension"]["geo"]["category"]["index"].update(FR=1),
            lambda d: d["size"].__setitem__(0, 2),
            lambda d: d["id"].insert(0, "extra"),
            lambda d: d["dimension"]["time"]["category"]["index"].update(
                {"2026-11": 2}
            ),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                data = fixture()
                mutate(data)
                with self.assertRaises(ValueError):
                    decode(data)

    def test_unexpected_url_or_query_cannot_claim_a_local_series(self):
        content = json.dumps(fixture()).encode()
        url = importer.source_url("HICP_DE_CORE", AS_OF)
        for bad in [
            url.replace("ec.europa.eu", "example.com"),
            url.replace("geo=DE", "geo=FR"),
            url.replace("prc_hicp_minr", "another_dataset"),
            url + "&geo=FR",
        ]:
            with self.subTest(url=bad), self.assertRaises(ValueError):
                importer.decode(content, "HICP_DE_CORE", bad, AS_OF)

    def test_future_release_and_nonfinite_nonnumeric_observations_are_rejected(self):
        data = fixture()
        data["updated"] = "2026-12-12T11:00:00Z"
        with self.assertRaisesRegex(ValueError, "release"):
            decode(data)
        for bad in ["3.1", "not a number", True, float("nan"), float("inf")]:
            with self.subTest(value=bad):
                data = fixture()
                data["value"]["3"] = bad
                with self.assertRaisesRegex(ValueError, "finite number"):
                    decode(data)

    def test_missing_middle_or_skipped_native_period_cannot_create_a_trend(self):
        for value in [None, "remove"]:
            data = fixture()
            if value is None:
                data["value"]["2"] = None
            else:
                del data["value"]["2"]
            with self.assertRaisesRegex(ValueError, "consecutive"):
                decode(data)
        data = fixture()
        data["dimension"]["time"]["category"]["index"] = {
            "2026-07": 0,
            "2026-08": 1,
            "2026-10": 2,
            "2026-11": 3,
        }
        with self.assertRaisesRegex(ValueError, "consecutive"):
            decode(data)

    def test_freshness_boundaries_and_future_observations_are_checked(self):
        monthly = fixture()
        self.assertEqual(
            decode(monthly, as_of=date(2027, 3, 1))[-1]["period"], "2026-11"
        )
        with self.assertRaisesRegex(ValueError, "freshness"):
            decode(monthly, as_of=date(2027, 4, 1))
        data = fixture("DE_WAGES")
        del data["value"]["4"]
        self.assertEqual(decode(data, "DE_WAGES")[-1]["period"], "2026-Q2")
        with self.assertRaisesRegex(ValueError, "freshness"):
            decode(data, "DE_WAGES", date(2027, 1, 1))
        data = fixture()
        data["updated"] = "2026-08-01"
        with self.assertRaisesRegex(ValueError, "future"):
            decode(data, as_of=date(2026, 8, 1))

    def test_only_trailing_twelve_months_or_eight_quarters_are_retained(self):
        for local_id, periods, count in [
            (
                "HICP_DE_ALL",
                [f"2025-{m:02}" for m in range(1, 13)]
                + [f"2026-{m:02}" for m in range(1, 12)],
                12,
            ),
            (
                "EA_WAGES",
                [
                    f"{year}-Q{quarter}"
                    for year in [2024, 2025]
                    for quarter in range(1, 5)
                ]
                + ["2026-Q1", "2026-Q2", "2026-Q3"],
                8,
            ),
        ]:
            data = fixture(local_id)
            data["size"][-1] = len(periods)
            data["dimension"]["time"]["category"]["index"] = {
                p: i for i, p in enumerate(periods)
            }
            data["value"] = {str(i): 3.2 for i in range(len(periods))}
            self.assertEqual(len(decode(data, local_id)), count)

    def test_capture_retains_real_bytes_and_continues_after_individual_failure(self):
        def get(url, **kwargs):
            local_id = next(
                sid
                for sid in importer.SERIES_IDS
                if importer.source_url(sid, AS_OF) == url
            )
            if local_id == "HICP_DE_ALL":
                raise importer.requests.RequestException("one unavailable source")
            content = json.dumps(fixture(local_id)).encode()
            return SimpleNamespace(
                content=content,
                url=url,
                headers={"Content-Type": "application/json"},
                raise_for_status=lambda: None,
            )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch.object(importer, "ROOT", root),
                patch.object(evidence_store, "ROOT", root),
                patch.object(importer.requests, "get", side_effect=get),
            ):
                rows, errors = importer.capture(AS_OF)
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0]["series_id"], "HICP_DE_ALL")
            self.assertEqual(len({row["series_id"] for row in rows}), 12)
            for row in rows:
                artifact = root / row["source_artifact"]
                self.assertTrue(artifact.is_file())
                self.assertEqual(
                    hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    row["response_sha256"],
                )
                reproved = importer.decode(
                    artifact.read_bytes(), row["series_id"], row["source_url"], AS_OF
                )
                self.assertIn(
                    {k: v for k, v in row.items() if k != "source_artifact"}, reproved
                )


if __name__ == "__main__":
    unittest.main()
