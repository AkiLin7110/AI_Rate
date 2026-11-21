"""Kangaroo-event AUD 1W vs 1M calendar spread backtest."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.market import aud_issuance_flow as flow
from backend.market import aud_kangaroo_calendar as cal

NIM_CSV = (
    "Issuer Name,Pricing Date,Settle Date,Amt Issued,Crncy,Cntry of Risk\n"
    "KfW,11/03/2025,11/10/2025,2.5B,AUD,DE\n"
    'Asian Development Bank,2025-08-12,2025-08-19,"1,500MM",AUD,SNAT\n'
    "Westpac,11/04/2025,11/11/2025,2B,AUD,AU\n"
    "EIB,13/02/2025,20/02/2025,900000000,AUD,SNAT\n"
    "Apple,11/05/2025,11/12/2025,1B,USD,US\n"
)


def weekdays(start, count):
    day, result = start, []
    while len(result) < count:
        if day.weekday() < 5:
            result.append(day.isoformat())
        day += timedelta(days=1)
    return result


def rows_with(z_values, start=date(2025, 3, 3)):
    return [
        dict(date=day, p1w=-1.0, p1m=-4.0, implied_pct=4.0, value=0.0, z=z)
        for day, z in zip(weekdays(start, len(z_values)), z_values)
    ]


PARAMS = dict(cal.DEFAULTS)


class KangarooCalendarTests(unittest.TestCase):
    def test_amount_and_date_parsing(self):
        self.assertEqual(cal.parse_amount_mn("1.5B"), 1500)
        self.assertEqual(cal.parse_amount_mn("A$1,500MM"), 1500)
        self.assertEqual(cal.parse_amount_mn("1500000000"), 1500)
        self.assertEqual(cal.parse_amount_mn("750"), 750)
        self.assertIsNone(cal.parse_amount_mn("#N/A"))
        self.assertEqual(cal.parse_date("11/03/2025"), "2025-11-03")
        self.assertEqual(cal.parse_date("13/02/2025"), "2025-02-13")
        self.assertEqual(cal.parse_date("03-Nov-2025"), "2025-11-03")
        with self.assertRaises(ValueError):
            cal.parse_amount_mn("about a billion")

    def test_nim_export_keeps_only_non_australian_aud_deals(self):
        deals, skipped = cal.parse_deals(NIM_CSV)
        self.assertEqual(skipped, 2)
        self.assertEqual(
            [d["issuer"] for d in deals], ["KfW", "Asian Development Bank", "EIB"]
        )
        self.assertEqual(deals[0]["settlement_date"], "2025-11-10")
        self.assertEqual([d["amount_aud_mn"] for d in deals], [2500, 1500, 900])
        with self.assertRaises(ValueError):
            cal.parse_deals("Issuer,Coupon\nKfW,4\n")
        with self.assertRaises(ValueError):
            cal.parse_deals(
                "Issuer,Pricing Date,Settle Date,Amount\nKfW,2025-11-10,2025-11-03,1B\n"
            )

    def test_long_calendar_gains_when_1w_implied_rate_rises(self):
        entry = dict(p1w=-1.0, p1m=-4.0)
        self.assertAlmostEqual(cal.calendar_mtm_pips(entry, entry, 0), 0)
        # A higher AUD 1W rate means more negative 1W points for AUD/USD.
        richer = dict(p1w=-1.5, p1m=-4.0)
        self.assertGreater(
            cal.calendar_mtm_pips(entry, richer, 3),
            cal.calendar_mtm_pips(entry, entry, 3),
        )
        # Implied rate inverts CIP: fair points at 4.5% AUD / 4.0% USD give 4.5%.
        spot = 0.65
        fair = spot * (1 + 0.04 * 7 / 360) / (1 + 0.045 * 7 / 365)
        self.assertAlmostEqual(
            cal.implied_aud_rate_pct(spot, (fair - spot) / cal.PIP, 4.0, 7),
            4.5,
            places=9,
        )

    def test_entry_waits_for_z_between_pricing_and_settlement_then_converges(self):
        rows = rows_with([0.0, -0.5, -1.6, -1.0, 0.1, 0.0, 0.0, 0.0, 0.0])
        event = dict(
            pricing_date=rows[0]["date"],
            settlement_date=rows[3]["date"],
            issuer="KfW",
            amount_aud_mn=2000,
        )
        result = cal.run_events(rows, [event], PARAMS)
        trade = result["trades"][0]
        self.assertEqual(trade["entry_date"], rows[2]["date"])
        self.assertEqual(trade["exit_date"], rows[4]["date"])
        self.assertEqual(trade["reason"], "Z 收斂")
        self.assertEqual(trade["held_bd"], 2)
        self.assertAlmostEqual(
            trade["pnl_pips"], trade["gross_pips"] - PARAMS["cost_pips"]
        )
        self.assertAlmostEqual(trade["pnl_usd"], trade["pnl_pips"] * 1e-4 * 100e6)

    def test_time_stop_one_week_cap_and_skips(self):
        # Monday entry, settlement Friday: settlement + 2bd would pass the 1W leg.
        rows = rows_with([-2.0, -1.8, -1.7, -1.6, -1.6, -1.6, -1.6, -1.6, -1.6, -1.6])
        events = [
            dict(
                pricing_date=rows[0]["date"],
                settlement_date=rows[4]["date"],
                issuer="A",
                amount_aud_mn=2000,
            ),
            dict(
                pricing_date=rows[1]["date"],
                settlement_date=rows[2]["date"],
                issuer="B",
                amount_aud_mn=2000,
            ),
        ]
        result = cal.run_events(rows, events, PARAMS)
        trade = result["trades"][0]
        held_days = (
            date.fromisoformat(trade["exit_date"])
            - date.fromisoformat(trade["entry_date"])
        ).days
        self.assertLessEqual(held_days, 6)
        self.assertEqual(trade["reason"], "1W 到期前平倉")
        self.assertEqual(result["skipped"]["in_position"], 1)
        quiet = cal.run_events(rows_with([0.0] * 6), events[:1], PARAMS)
        self.assertEqual(quiet["skipped"]["no_trigger"], 1)

    def test_parameters_are_validated(self):
        self.assertEqual(
            cal.clean_params({"z_mode": "spread", "z_window": "20"})["z_window"], 20
        )
        for bad in (
            {"z_mode": "level"},
            {"z_entry": "1"},
            {"cost_pips": "x"},
            {"z_window": "5"},
        ):
            with self.assertRaises(ValueError):
                cal.clean_params(bad)

    def test_import_and_snapshot_round_trip(self):
        days = weekdays(date(2025, 1, 1), 260)

        def series(value):
            return {day: value + (i % 7) * 0.01 for i, day in enumerate(days)}

        bloomberg = {
            "AUD Curncy": series(0.65),
            "AUD1W Curncy": {
                day: -1.0 - (2.0 if day == "2025-11-04" else 0) for day in days
            },
            "AUD1M Curncy": series(-4.0),
            "USOSFR1Z Curncy": series(4.0),
            "USOSFRA Curncy": series(4.1),
            "ADSO1Z Curncy": series(4.4),
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(flow, "DATABASE_DIR", Path(folder)):
                first = cal.import_deals(NIM_CSV, "nim.csv")
                again = cal.import_deals(NIM_CSV, "nim.csv")
                with patch.object(
                    flow,
                    "load_observations",
                    return_value=dict(bis={}, bloomberg=bloomberg),
                ):
                    report = cal.snapshot({"z_window": "20"})
                    spread = cal.snapshot({"z_window": "20", "z_mode": "spread"})
                    calendar = cal.snapshot({"z_window": "20", "z_mode": "calendar"})
        self.assertEqual((first["imported"], again["total"]), (3, 3))
        self.assertEqual(report["deals"]["qualifying"], 2)
        self.assertEqual(report["strategy"]["events"], 2)
        self.assertIn("metrics", report["control"])
        self.assertEqual(report["series"]["last"], days[-1])
        self.assertEqual(spread["params"]["z_mode"], "spread")
        self.assertIsNotNone(calendar["series"]["latest_z"])

    def test_bloomberg_capture_keeps_is_kangaroo_aud_bonds_and_shrinks_batches(self):
        bonds = {
            "COA": dict(
                SECURITY_DES="KFW 4 01/16/30",
                ISSUER="KFW",
                IS_KANGAROO="Y",
                CRNCY="AUD",
                AMT_ISSUED="3000000000",
                ANNOUNCE_DT="2025-01-08",
                FIRST_SETTLE_DT="2025-01-16",
            ),
            "COB": dict(
                SECURITY_DES="ACGB 2 11/21/28",
                IS_KANGAROO="N",
                CRNCY="AUD",
                AMT_ISSUED="4e10",
                ANNOUNCE_DT="2017-02-21",
            ),
            "COC": dict(
                SECURITY_DES="EIB USD",
                IS_KANGAROO="Y",
                CRNCY="USD",
                AMT_ISSUED="1e9",
                ANNOUNCE_DT="2024-01-01",
            ),
            "COD": dict(
                SECURITY_DES="NIB FRN",
                ISSUER="NIB",
                IS_KANGAROO="Y",
                CRNCY="AUD",
                AMT_ISSUED="500000000",
                ANNOUNCE_DT="2024-05-02",
                FIRST_SETTLE_DT="2024-05-09",
            ),
        }
        calls = dict(batches=[], flaky=1)

        def fetch(securities, fields):
            if securities in (["BACM0 Index"], ["BAFRN0 Index"]):
                ids = (
                    ["COA", "COB"]
                    if securities[0] == "BACM0 Index"
                    else ["COB", "COC", "COD"]
                )
                return [
                    dict(
                        security=securities[0],
                        fields=dict(INDX_MEMBERS=[{"Member": i} for i in ids]),
                        invalid=[],
                    )
                ]
            if len(securities) > 2:
                raise ValueError(
                    "Bloomberg request exceeds the Windows command-line limit"
                )
            if calls["flaky"]:
                calls["flaky"] -= 1
                raise RuntimeError("bridge dropped this payload")
            calls["batches"].append(list(securities))
            return [
                dict(security=s, fields=bonds[s.split("/")[-1]], invalid=[])
                for s in securities
            ]

        with tempfile.TemporaryDirectory() as folder:
            with (
                patch.object(flow, "DATABASE_DIR", Path(folder)),
                patch.object(cal.time, "sleep"),
            ):
                cal.import_deals(NIM_CSV, "nim.csv")
                summary = cal.capture_bloomberg_deals(fetch)
                again = cal.capture_bloomberg_deals(fetch)
                deals = cal.load_deals()
                with patch.object(
                    flow, "load_observations", return_value=dict(bis={}, bloomberg={})
                ):
                    only = cal.snapshot({"deal_source": "bloomberg"})
        self.assertEqual(
            summary,
            dict(members={"BACM0 Index": 2, "BAFRN0 Index": 3}, bonds=4, kangaroo=2),
        )
        self.assertEqual(again["kangaroo"], 2)
        self.assertTrue(all(len(batch) <= 2 for batch in calls["batches"]))
        sourced = [
            d for d in deals if d["source_file"].startswith(cal.BLOOMBERG_SOURCE)
        ]
        self.assertEqual(len(sourced), 2)
        self.assertEqual(len(deals), 5)
        kfw = next(d for d in sourced if d["issuer"].startswith("KFW"))
        self.assertEqual(
            (kfw["pricing_date"], kfw["settlement_date"], kfw["amount_aud_mn"]),
            ("2025-01-08", "2025-01-16", 3000),
        )
        self.assertEqual((only["deals"]["total"], only["deals"]["qualifying"]), (2, 1))
        self.assertEqual(only["deals"]["by_year"]["2025"], dict(deals=1, qualifying=1))
        with self.assertRaises(ValueError):
            cal.clean_params({"deal_source": "nim"})


if __name__ == "__main__":
    unittest.main()
