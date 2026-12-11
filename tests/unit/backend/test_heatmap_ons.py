"""The ONS heatmap import accepts only reproducible native-frequency evidence."""

from __future__ import annotations

import calendar
import copy
import json
import unittest
from datetime import date
from unittest.mock import Mock, patch

import requests

from backend.official_data.heatmap_ons import SERIES, capture, decode

AS_OF = date(2026, 12, 11)


def fixture(local_id):
    spec = SERIES[local_id]
    months = []
    for offset in range(12):
        end = 2025 * 12 + 9 + offset
        center = end - (local_id == "UK_UNEMPLOYMENT")
        year, month = divmod(center, 12)
        month += 1
        stamp = f"{year} {calendar.month_abbr[month].upper()}"
        label = stamp
        if local_id == "UK_UNEMPLOYMENT":
            start_year, start_month = divmod(center - 1, 12)
            _, end_month = divmod(center + 1, 12)
            label = (
                f"{start_year} {calendar.month_abbr[start_month + 1].upper()}-"
                f"{calendar.month_abbr[end_month + 1].upper()}"
            )
        months.append(
            dict(
                date=stamp,
                label=label,
                value=str(3 + offset / 10),
                year=str(year),
                month=calendar.month_name[month],
                quarter="",
                sourceDataset=spec["dataset"],
                updateDate="2026-11-17T00:00:00.000Z",
            )
        )
    description = dict(
        title=spec["title"],
        cdid=spec["code"],
        datasetId=spec["dataset"],
        datasetUri=spec["dataset_uri"],
        unit=spec["official_unit"],
        releaseDate="2026-11-17T00:00:00.000Z",
        date=months[-1]["date"],
        number=months[-1]["value"],
    )
    if local_id == "UK_UNEMPLOYMENT":
        description.update(
            monthLabelStyle="three month average", keyNote="UK: Aged 16 and over\n"
        )
    if local_id == "UK_WAGES":
        description["keyNote"] = "Year on year 3 months average"
    return dict(
        type="timeseries",
        uri=spec["path"],
        description=description,
        months=months,
        years=[{"date": "2025", "value": "999"}],
        quarters=[{"date": "2026 Q3", "value": "999"}],
    )


def parse(data, local_id="UK_GDP_MONTHLY", url=None, as_of=AS_OF):
    return decode(
        json.dumps(data).encode(),
        local_id,
        url or "https://www.ons.gov.uk" + SERIES[local_id]["path"] + "/data",
        as_of,
    )


class HeatmapOnsTests(unittest.TestCase):
    def test_native_months_and_definition_are_deterministic(self):
        for local_id in SERIES:
            with self.subTest(local_id=local_id):
                data = fixture(local_id)
                rows = parse(data, local_id)
                self.assertEqual(len(rows), 12)
                self.assertEqual(rows, parse(data, local_id))
                self.assertEqual(rows[-1]["period"], "2026-09")
                self.assertEqual(rows[-1]["value"], 4.1)
                self.assertEqual(rows[-1]["verified_at"], "2026-12-11")
                self.assertNotIn("source_artifact", rows[-1])
                self.assertIn("subject to ONS revisions", rows[-1]["definition"])
                self.assertTrue(all(row["value"] != 999 for row in rows))

    def test_middle_month_and_cross_year_unemployment_use_the_period_end(self):
        rows = parse(fixture("UK_UNEMPLOYMENT"), "UK_UNEMPLOYMENT")
        january = next(row for row in rows if row["period"] == "2026-01")
        self.assertIn("2025 NOV-JAN", january["definition"])
        self.assertIn("2026 JUL-SEP", rows[-1]["definition"])
        self.assertEqual(rows[-1]["period"], "2026-09")

    def test_wrong_series_metadata_is_rejected(self):
        for field, value in [
            ("title", "Annual wage level"),
            ("cdid", "KAI7"),
            ("datasetId", "EMP"),
            ("datasetUri", "/wrong"),
            ("unit", "%"),
        ]:
            data = fixture("UK_GDP_MONTHLY")
            data["description"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse(data)
        data = fixture("UK_GDP_MONTHLY")
        data["uri"] = "/wrong"
        with self.assertRaises(ValueError):
            parse(data)

    def test_unknown_or_redirected_sources_are_rejected(self):
        data = fixture("UK_GDP_MONTHLY")
        for url in [
            "https://example.com/data",
            "https://www.ons.gov.uk/wrong/data",
            "http://www.ons.gov.uk" + SERIES["UK_GDP_MONTHLY"]["path"] + "/data",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse(data, url=url)

    def test_wrong_period_labels_and_month_metadata_are_rejected(self):
        for local_id in SERIES:
            data = fixture(local_id)
            data["months"][-1]["label"] = "2026 AUG"
            with self.subTest(local_id=local_id), self.assertRaises(ValueError):
                parse(data, local_id)
        for field, value in [
            ("year", "2025"),
            ("sourceDataset", "EMP"),
            ("quarter", "Q3"),
        ]:
            data = fixture("UK_GDP_MONTHLY")
            data["months"][-1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse(data)

    def test_future_versions_and_unavailable_snapshots_are_rejected(self):
        data = fixture("UK_GDP_MONTHLY")
        data["description"]["releaseDate"] = "2026-12-12T00:00:00.000Z"
        with self.assertRaises(ValueError):
            parse(data)
        for as_of in [date(2026, 8, 1), date(2027, 2, 1)]:
            with self.subTest(as_of=as_of), self.assertRaises(ValueError):
                parse(fixture("UK_GDP_MONTHLY"), as_of=as_of)
        data = fixture("UK_GDP_MONTHLY")
        data["description"]["releaseDate"] = "2026-08-01T00:00:00.000Z"
        with self.assertRaisesRegex(ValueError, "future"):
            parse(data, as_of=date(2026, 8, 1))

    def test_missing_nonfinite_gapped_and_duplicate_history_is_rejected(self):
        for value in [None, "", "NaN", "Infinity", True]:
            data = fixture("UK_GDP_MONTHLY")
            data["months"][-2]["value"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse(data)
        data = fixture("UK_GDP_MONTHLY")
        del data["months"][-2]
        with self.assertRaises(ValueError):
            parse(data)
        data = fixture("UK_GDP_MONTHLY")
        oldest = copy.deepcopy(data["months"][0])
        oldest.update(date="2025 SEP", label="2025 SEP", month="September")
        data["months"].insert(0, oldest)
        del data["months"][-2]
        with self.assertRaisesRegex(ValueError, "not continuous"):
            parse(data)
        # Keep twelve observations but move the penultimate period backwards.
        data = fixture("UK_GDP_MONTHLY")
        data["months"][-2] = copy.deepcopy(data["months"][0])
        with self.assertRaises(ValueError):
            parse(data)

    def test_latest_summary_must_match_actual_months(self):
        for field, value in [("date", "2026 AUG"), ("number", "99")]:
            data = fixture("UK_GDP_MONTHLY")
            data["description"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse(data)

    def test_malformed_containers_are_rejected_as_decode_failures(self):
        for data in [
            [],
            {"description": []},
            {**fixture("UK_GDP_MONTHLY"), "months": [None]},
        ]:
            with self.subTest(data_type=type(data)), self.assertRaises(ValueError):
                parse(data)

    @patch(
        "backend.official_data.heatmap_ons.retain_response",
        return_value="data/official_sources/raw_test.json",
    )
    @patch("backend.official_data.heatmap_ons.requests.get")
    def test_capture_retains_sources_and_continues_after_a_source_failure(
        self, get, retain
    ):
        responses = []
        for local_id, spec in SERIES.items():
            response = Mock()
            response.url = "https://www.ons.gov.uk" + spec["path"] + "/data"
            response.content = json.dumps(fixture(local_id)).encode()
            responses.append(response)
        responses[0].raise_for_status.side_effect = requests.HTTPError("503")
        get.side_effect = responses
        rows, failures = capture(AS_OF)
        self.assertEqual(len(rows), 24)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["series_id"], "UK_GDP_MONTHLY")
        self.assertEqual(retain.call_count, 2)
        self.assertTrue(
            all(row["source_artifact"].endswith("raw_test.json") for row in rows)
        )


if __name__ == "__main__":
    unittest.main()
