from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.market import bloomberg_client as client
from backend.market import umich_monthly as monthly
from backend.validation.bloomberg_macro import MICHIGAN
from backend.validation.data_audit import build_data_quality_report
from backend.workspace.workspace_projection import project
from scripts.source_review.retire_umich_ytd import retire


class MichiganMonthlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = next(
            p.read_bytes()
            for p in monthly.FOLDER.glob("umich_bbg_*.json")
            if monthly._day(json.loads(p.read_bytes())["received_at"]).isoformat()
            == "2026-12-13"
        )

    def test_two_histories_and_reference_must_agree(self):
        values = monthly.validate(json.loads(self.payload))
        self.assertEqual(len(values), 60)
        self.assertEqual((min(values), max(values)), ("2022-01", "2026-12"))
        monthly._check_preliminary(values)
        for field in (
            "frequency",
            "ticker",
            "gap",
            "duplicate",
            "fill",
            "quote",
            "figi",
            "future",
            "stale",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = json.loads(self.payload)
                reference = data["reference"]["fields"]
                if field == "frequency":
                    reference["INDX_FREQ"] = "Annual"
                elif field == "ticker":
                    data["ticker_rows"][0]["ticker"] = "OTHER Index"
                elif field == "gap":
                    data["ticker_rows"].pop(20)
                elif field == "duplicate":
                    data["figi_rows"].append(data["figi_rows"][0])
                elif field == "fill":
                    data["trading_days_only"] = False
                elif field == "quote":
                    reference["PX_LAST"] = float(reference["PX_LAST"]) + 1
                elif field == "figi":
                    data["figi_rows"][0]["value"] += 1
                elif field == "future":
                    data["received_at"] = "2026-11-20T00:00:00Z"
                elif field == "stale":
                    data["received_at"] = "2027-02-01T00:00:00Z"
                monthly.validate(data)

    def test_receipt_required_for_each_month(self):
        payload = json.loads(self.payload)
        period = "2026-12"
        row = dict(
            series_id=monthly.SID,
            reference_period=period,
            release_vintage="2026-12-13",
            received_at=payload["received_at"],
            value=monthly.validate(payload)[period],
            unit="%",
            source=monthly.SOURCE,
            source_url=monthly.SURVEY_LINK,
        )
        key = (monthly.SID, period, "2026-12-13")
        check = monthly.reviews([row])[key]
        self.assertEqual((check["status"], check["source_flags"]), ("verified", "初值"))
        for field, bad in [
            ("value", row["value"] + 1),
            ("unit", "YTD"),
            ("source_url", ""),
            ("source", "unrelated"),
        ]:
            self.assertEqual(
                monthly.reviews([{**row, field: bad}])[key]["status"], "mismatch"
            )
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(monthly, "FOLDER", Path(directory)),
        ):
            self.assertEqual(monthly.reviews([row]), {})
            (Path(directory) / Path(check["source_artifact"]).name).write_bytes(
                self.payload + b" "
            )
            self.assertEqual(monthly.reviews([row]), {})

    def test_capture_replays_without_inserting_duplicates(self):
        payload = json.loads(self.payload)
        with (
            patch.object(monthly, "utc_now", return_value=payload["received_at"]),
            patch.object(
                client, "_reference_rows", return_value=[payload["reference"]]
            ),
            patch.object(
                client,
                "_historical_rows",
                side_effect=[payload["ticker_rows"], payload["figi_rows"]],
            ) as get,
            patch.object(monthly, "publish", return_value={"rows": 0}) as publish,
        ):
            monthly.capture()
            publish.assert_called_once_with(payload)
            self.assertEqual(
                [c.args[0] for c in get.call_args_list],
                [[monthly.TICKER], [monthly.ALIAS]],
            )
            for call in get.call_args_list:
                self.assertTrue(call.kwargs["trading_days_only"])
                self.assertEqual(call.args[-1], "2026-12-31")
        page = (monthly.FOLDER / monthly.DEC_PAGE).read_bytes()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(monthly, "COUNTRY_DIR", Path(directory)),
            patch.object(monthly, "FOLDER", Path(directory)),
        ):
            (monthly.FOLDER / monthly.DEC_PAGE).write_bytes(page)
            with monthly.connect(monthly.COUNTRY_DIR / "market_us.sqlite3") as db:
                db.execute("""CREATE TABLE macro_release_vintages(
                    series_id,reference_period,release_vintage,value,unit,source,source_url,received_at,
                    PRIMARY KEY(series_id,reference_period,release_vintage))""")
            self.assertEqual(monthly.publish(payload)["rows"], 60)
            self.assertEqual(monthly.publish(payload)["rows"], 0)
            later = {**payload, "received_at": "2026-12-18T15:01:00Z"}
            self.assertEqual(monthly.publish(later)["rows"], 1)
            with self.assertRaisesRegex(ValueError, "Conflicting Michigan vintage"):
                monthly.publish(payload)
        self.assertEqual(retire(), 0)

    def test_refresh_scope_and_failures(self):
        with (
            patch.object(client, "connection_status", return_value={"connected": True}),
            patch.object(client, "get_country_instruments", return_value=[]),
            patch.object(client, "update_job") as job,
            patch.object(
                monthly, "capture", side_effect=ValueError("bad quote")
            ) as capture,
        ):
            for opts in (
                {"countries": ["UK"]},
                {"countries": ["US"], "dataset": "products"},
                {"include_macro": False},
            ):
                client.run_refresh("test", opts)
                capture.assert_not_called()
            client.run_refresh("test", {"countries": ["US"]})
            capture.assert_called_once()
            self.assertEqual(job.call_args.args[1], "partial")
            self.assertEqual(job.call_args.args[-1]["batches"][0]["status"], "failed")

    def test_only_months_projected_annual_medians_retained(self):
        audit = build_data_quality_report()
        annual = [
            r["period"]
            for r in audit["observation_inventory"]
            if r["series_id"] == MICHIGAN
        ]
        self.assertEqual(sorted(annual), ["2022", "2023", "2024", "2025"])
        cards = project(audit, {"items": []})["series"]
        (card,) = [c for c in cards if c["series_id"] in (monthly.SID, MICHIGAN)]
        history = card["history"]
        self.assertGreaterEqual(len(history), 60)
        self.assertEqual(len(history), len({r["period"] for r in history}))
        self.assertTrue(all("YTD" not in r["period"] for r in history))
        for row in history[-2:]:
            self.assertEqual(row["verification_kind"], "bloomberg")
            self.assertEqual(row["source_url"], monthly.SURVEY_LINK)
            self.assertTrue(row["reference_url"])
