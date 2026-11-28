"""AUD close-availability scenarios must not invent tranches or FX direction."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from backend.market import fx_swap_aud_events as aud
from backend.market import fx_swap_research_data as data
from scripts.research import verify_fx_swap as cli
from scripts.research.run_fx_swap_study import present_gates, render_aud_method
from tests.unit.backend.test_fx_swap_report_gates import source_report


def row(
    source="bloomberg:/buid/A", announce="2026-01-02", issue="2026-01-09", amount=1000
):
    return dict(
        source_file=source,
        pricing_date=announce,
        settlement_date=issue,
        amount_aud_mn=amount,
        issuer="Fixture issuer",
        imported_at="2026-11-28T20:00:00+00:00",
    )


def source_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE kangaroo_deals (pricing_date TEXT, settlement_date TEXT, issuer TEXT, amount_aud_mn REAL, source_file TEXT, imported_at TEXT)"
        )
        r = row()
        conn.execute(
            "INSERT INTO kangaroo_deals VALUES (?,?,?,?,?,?)",
            [
                r[k]
                for k in (
                    "pricing_date",
                    "settlement_date",
                    "issuer",
                    "amount_aud_mn",
                    "source_file",
                    "imported_at",
                )
            ],
        )


class AudIssueEventsTests(unittest.TestCase):
    def test_policy_is_explicit_assumption_and_never_proves_historical_time(self):
        self.assertFalse(aud.availability_policy(None)["enabled"])
        receipt = dict(
            enabled=True,
            source="user_request",
            assumption="issue_day_close_available",
            confirmed_at="2026-11-29T01:00:00+08:00",
        )
        for change in (
            dict(source="inferred"),
            dict(confirmed_at="2026-11-29T01:00:00"),
            dict(assumption="all_day_known"),
        ):
            with self.assertRaises(ValueError):
                aud.availability_policy(dict(receipt, **change))
        p = aud.availability_policy(receipt)
        self.assertIsNone(p["exact_close_time"])
        for key in (
            "historical_known_at_verified",
            "complete_issuance_universe",
            "tranche_amounts_verified",
            "fx_conversion_verified",
        ):
            self.assertFalse(p[key])

    def test_issue_day_close_uses_next_quote_and_keeps_announcement_not_pricing(self):
        r = aud.prepare_events(
            [row()], ["2026-01-09", "2026-01-12", "2026-01-13"], "source.json"
        )
        event, security = r["events"][0], r["security_events"][0]
        self.assertEqual(event["event_date"], "2026-01-09")
        self.assertEqual(event["available_date"], "2026-01-09")
        self.assertEqual(event["entry_quote_date"], "2026-01-12")
        self.assertEqual(security["announcement_date"], "2026-01-02")
        self.assertIsNone(security["pricing_date"])
        self.assertIsNone(event["historical_tranche_amount_aud_mn"])
        self.assertIsNone(event["signed_fx_flow_aud_mn"])

    def test_current_amount_changes_and_duplicates_do_not_create_reopenings(self):
        days = ["2026-01-09", "2026-01-12"]
        before = aud.prepare_events([row(amount=1000)], days, "source.json")
        after = aud.prepare_events([row(amount=1500)], days, "source.json")
        self.assertEqual(before["events"], after["events"])
        duplicates = aud.prepare_events(
            [row(amount=1000), row(amount=1500)], days, "source.json"
        )
        self.assertEqual(len(duplicates["events"]), 1)
        self.assertEqual(duplicates["events"][0]["securities"], 1)
        self.assertEqual(duplicates["audit"]["collapsed_duplicate_snapshot_rows"], 1)
        conflict = aud.prepare_events(
            [row(), row(issue="2026-01-12")], days, "source.json"
        )
        self.assertEqual(conflict["events"], [])
        self.assertEqual(
            conflict["gaps"][0]["reason"],
            "conflicting_security_dates_not_a_reopening_history",
        )

    def test_multiple_securities_and_dates_mapping_to_one_quote_are_binary(self):
        rows = [row(), row(source="bloomberg:/buid/B", issue="2026-01-10")]
        r = aud.prepare_events(rows, ["2026-01-09", "2026-01-12"], "source.json")
        self.assertEqual(len(r["events"]), 1)
        self.assertEqual(r["events"][0]["value"], 1)
        self.assertEqual(r["events"][0]["securities"], 2)
        self.assertEqual(
            r["events"][0]["constituent_issue_dates"], ["2026-01-09", "2026-01-10"]
        )
        self.assertEqual(r["events"][0]["available_date"], "2026-01-10")

    def test_pre_sample_and_future_issues_are_not_shifted_or_backfilled(self):
        rows = [
            row(issue="2026-01-08"),
            row(source="bloomberg:/buid/B", issue="2026-01-14"),
        ]
        r = aud.prepare_events(rows, ["2026-01-09", "2026-01-12"], "source.json")
        self.assertEqual(r["events"], [])
        self.assertEqual(
            {g["reason"] for g in r["gaps"]},
            {
                "pre_sample_issue_not_shifted_to_first_quote",
                "no_quote_after_issue_close",
            },
        )
        empty = aud.prepare_events([row()], [], "source.json")
        self.assertEqual(empty["gaps"][0]["reason"], "no_AUD_quotes")

    def test_missing_dates_do_not_fallback_to_announcement_and_manual_semantics_stay_unknown(
        self,
    ):
        for change in (
            dict(settlement_date=None),
            dict(settlement_date="bad"),
            dict(settlement_date="2026-01-01"),
        ):
            r = aud.prepare_events(
                [dict(row(), **change)], ["2026-01-09", "2026-01-12"], "source.json"
            )
            self.assertEqual(r["events"], [])
            self.assertEqual(r["gaps"][0]["reason"], "missing_or_invalid_issue_date")
        r = aud.prepare_events(
            [row(source="manual.csv")], ["2026-01-09", "2026-01-12"], "source.json"
        )
        self.assertEqual(r["gaps"][0]["reason"], "legacy_date_semantics_unverified")

    def test_capture_is_read_only_and_source_and_policy_tampering_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.sqlite3"
            source_database(source)
            before = source.read_bytes()
            quotes = {
                ("AUD CURNCY", "PX_LAST"): {"2026-01-09": 0.65, "2026-01-12": 0.66}
            }
            result = aud.capture(root / "receipts", source, quotes)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(
                aud.summary(aud.load_evidence(root / "receipts"))["binary_events"], 1
            )
            raw = root / "receipts" / result["source_file"]
            raw.write_bytes(raw.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                aud.load_evidence(root / "receipts")
            aud.capture(root / "receipts", source, quotes)
            p = root / "receipts/aud-assumption.json"
            p.write_text(json.dumps(dict(enabled=False)))
            with self.assertRaisesRegex(ValueError, "assumption changed"):
                aud.load_evidence(root / "receipts")

    def test_cli_exports_importable_events_updates_original_page_and_preserves_statistics(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, db = root / "aud.sqlite3", root / "quotes.sqlite3"
            source_database(source)
            with data.connect(db) as conn:
                conn.executemany(
                    "INSERT INTO quotes VALUES (?,?,?,?,?)",
                    [
                        ("AUD CURNCY", "PX_LAST", day, 0.65, "fixture")
                        for day in ("2026-01-09", "2026-01-12")
                    ],
                )
            output, receipts = root / "report", root / "receipts"
            output.mkdir()
            report = source_report()
            report["gates"].append(
                dict(item="AUD 發債事件可得時間", status="blocked", reason="known-at")
            )
            (output / "report.json").write_text(json.dumps(report))
            before = (output / "report.json").read_bytes()
            common = [
                "--receipts",
                str(receipts),
                "--output",
                str(output),
                "--database",
                str(db),
            ]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli.main(["aud", *common, "--aud-database", str(source)]), 0
                )
                self.assertEqual(cli.main(["report", *common]), 0)
            self.assertEqual((output / "report.json").read_bytes(), before)
            snapshot = json.loads((output / "verification.json").read_text())
            self.assertIn(
                "發債日收盤假設", present_gates(report, snapshot)[-1]["status"]
            )
            self.assertIn("FIRST_SETTLE_DT", render_aud_method(snapshot))
            for file in ("report.html", "verification.html"):
                self.assertIn("id='aud-issuance'", (output / file).read_text())
            self.assertFalse(snapshot["data_verified"])
            self.assertFalse(snapshot["net_trade_established"])
            self.assertFalse(snapshot["causal_explanation_established"])
            with sqlite3.connect(db) as conn:
                self.assertEqual(
                    conn.execute("select count(*) from events").fetchone()[0], 0
                )
            imported = root / "imported.sqlite3"
            self.assertEqual(
                data.import_csv(imported, output / "aud-events.csv", "events"), 1
            )
