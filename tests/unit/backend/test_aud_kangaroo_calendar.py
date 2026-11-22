"""AUD 1W vs 1M calendar spread backtest replicating FX Swap_AUD strategy 1."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import csv
import math
import random
import statistics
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


def rows_with(z_values, spreads=None, start=date(2025, 3, 3)):
    spreads = spreads or [0.0] * len(z_values)
    return [
        dict(date=day, spread=spread, z=z)
        for day, z, spread in zip(weekdays(start, len(z_values)), z_values, spreads)
    ]


def market(days, spot=0.65, p1w=-1.0, p1m=-4.0, sofr=4.0):
    return {
        "AUD Curncy": {d: spot for d in days},
        "AUD1W Curncy": {d: p1w + (i % 5) * 0.1 for i, d in enumerate(days)},
        "AUD1M Curncy": {d: p1m for d in days},
        "SOFRRATE Index": {d: sofr for d in days},
    }


PARAMS = cal.clean_params({})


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

    def test_spread_uses_the_package_formula_and_sign(self):
        # 2024-02-28 row of the package's data and trade log: -10.830085208104201 bp.
        spread = (
            cal.desk_implied_pct(0.6496, 1.38, 5.31, 7)
            - cal.desk_implied_pct(0.6496, 6.47, 5.31, 30)
        ) * 100
        self.assertAlmostEqual(spread, -10.830085208104201, places=9)
        # F/S: more positive points read as a higher "implied" rate, the opposite
        # of the true AUD rate for AUD/USD (S/F).
        self.assertGreater(
            cal.desk_implied_pct(0.65, 2.0, 4.0, 7),
            cal.desk_implied_pct(0.65, 1.0, 4.0, 7),
        )

    def test_daily_rows_weekdays_forward_fill_start_cutoff_and_z(self):
        days = weekdays(date(2025, 1, 1), 30)
        series = market(days)
        series["SOFRRATE Index"]["2024-12-31"] = 9.0  # before start: never carried
        del series["SOFRRATE Index"][days[0]]
        del series["AUD1W Curncy"][days[5]]  # holiday gap: carried forward
        del series["SOFRRATE Index"][days[-1]]  # SOFR lags a day at the end
        rows = cal.daily_rows(series, days[0], "", 20)
        self.assertEqual(rows[0]["date"], days[1])
        self.assertEqual(rows[-1]["date"], days[-1])
        self.assertEqual(len(rows), 29)
        window = [r["spread"] for r in rows[:20]]
        expected = (rows[19]["spread"] - statistics.fmean(window)) / statistics.stdev(
            window
        )
        self.assertIsNone(rows[18]["z"])
        self.assertAlmostEqual(rows[19]["z"], expected)
        self.assertEqual(len(cal.daily_rows(series, days[0], days[10], 5)), 10)

    def test_entry_exit_order_and_pnl_follow_the_package(self):
        z = [
            -1.6,
            -1.0,
            -0.1,
            0.0,
            1.7,
            2.5,
            3.1,
            0.0,
            -1.5,
            -1.4,
            -1.3,
            -1.2,
            -1.1,
            -1.0,
            -0.9,
            -2.0,
            -1.8,
        ]
        spreads = [float(i) for i in range(len(z))]
        rows = rows_with(z, spreads)
        trades = cal.run_desk(rows, PARAMS)
        self.assertEqual(
            [(t["direction"], t["hold_days"], t["exit_reason"]) for t in trades],
            [
                ("LONG", 2, "REVERT"),
                ("SHORT", 2, "STOP"),
                ("LONG", 6, "TIME"),
                ("LONG", 1, "TIME"),
            ],
        )
        first, short = trades[0], trades[1]
        self.assertAlmostEqual(first["net_bps"], (2.0 - 0.0) - 0.8)
        self.assertAlmostEqual(short["net_bps"], -(6.0 - 4.0) - 0.8)
        self.assertAlmostEqual(
            first["pnl_aud"], first["net_bps"] * 1e-4 * 20e6 * 7 / 365
        )
        # The entry after a stop is checked from the next row, not the exit row.
        self.assertEqual(trades[2]["entry_date"], rows[8]["date"])
        self.assertEqual(
            [t["direction"] for t in cal.run_desk(rows, dict(PARAMS, sides="short"))],
            ["SHORT"],
        )
        allowed = {rows[4]["date"]}
        self.assertEqual(len(cal.run_desk(rows, PARAMS, allowed)), 1)

    def test_metrics_match_package_definitions(self):
        trades = [
            dict(pnl_aud=p, hold_days=h, direction=d, exit_reason=r)
            for p, h, d, r in (
                (100, 2, "LONG", "REVERT"),
                (-50, 6, "SHORT", "TIME"),
                (200, 4, "LONG", "REVERT"),
            )
        ]
        rows = [{}] * 252
        m = cal.desk_metrics(trades, rows, 20)
        self.assertEqual((m["trades"], m["long"], m["short"]), (3, 2, 1))
        self.assertAlmostEqual(m["win_rate"], 200 / 3)
        self.assertAlmostEqual(m["profit_factor"], 6.0)
        self.assertAlmostEqual(m["max_drawdown"], 50)
        pnl = [100, -50, 200]
        self.assertAlmostEqual(
            m["sharpe"],
            statistics.fmean(pnl) / statistics.pstdev(pnl) * math.sqrt(252 / 4),
        )
        self.assertAlmostEqual(m["ann_return_on_margin_pct"], 250 / 2e6 * 100)
        self.assertEqual(m["reasons"], {"REVERT": 2, "TIME": 1})

    def test_parameters_are_validated(self):
        self.assertEqual(
            cal.clean_params({"z_window": "30", "start": "2018-01-02"})["z_window"], 30
        )
        for bad in (
            {"sides": "up"},
            {"z_entry": "x"},
            {"z_window": "2"},
            {"start": "2024/01/01"},
            {"z_exit": "2", "z_entry": "1.5"},
            {"z_stop": "1"},
            {"reduce_z": "0.1"},
            {"reduce_z": "1.6"},
            {"add_fraction": "-1"},
            {"max_multiple": "0.5"},
        ):
            with self.assertRaises(ValueError):
                cal.clean_params(bad)

    def test_snapshot_reports_original_and_kangaroo_filtered_results(self):
        days = weekdays(date(2024, 1, 1), 160)
        series = market(days)
        rng = random.Random(7)
        for day in days:
            series["AUD1W Curncy"][day] = -1.0 + rng.gauss(0, 1)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(flow, "DATABASE_DIR", Path(folder)):
                csv_text = (
                    "Issuer,Pricing Date,Settle Date,Amount\n"
                    f"KfW,{days[40]},{days[45]},2B\n"
                )
                cal.import_deals(csv_text, "deals.csv")
                with patch.object(
                    flow,
                    "load_observations",
                    return_value=dict(bis={}, bloomberg=series),
                ):
                    report = cal.snapshot({})
        base, filtered = report["result"], report["kangaroo"]
        self.assertGreater(base["metrics"]["trades"], filtered["metrics"]["trades"])
        self.assertEqual(filtered["qualifying_deals"], 1)
        self.assertEqual(filtered["window_days"], 6)
        self.assertTrue(
            all(days[40] <= t["entry_date"] <= days[45] for t in filtered["trades"])
        )
        self.assertEqual(report["params"]["cost_bp"], 0.8)
        for group in (base, filtered):
            capital = group["capital"]
            self.assertAlmostEqual(
                capital["without_adjust"]["net_pnl"], group["metrics"]["total_pnl"]
            )
            self.assertEqual(len(capital["chart"]), group["rows"])
            self.assertAlmostEqual(
                capital["chart"][-1]["with_adjust"], capital["with_adjust"]["net_pnl"]
            )

    def test_capital_scales_in_and_out_on_the_same_trades(self):
        unit = 1e-4 * 20e6 * 7 / 365
        # LONG at z -1.6, stretch to -2.2 (add), -2.4 (no second add: cap 2x),
        # recover to -0.5 (reduce half), REVERT at -0.1.
        rows = rows_with(
            [-1.6, -2.2, -2.4, -0.5, -0.1],
            spreads=[0.0, -2.0, -3.0, 1.0, 2.0],
        )
        trades = cal.run_desk(rows, PARAMS)
        self.assertEqual(len(trades), 1)
        plain = cal.simulate_capital(rows, trades, PARAMS, adjust=False)
        self.assertAlmostEqual(plain["net_pnl"], trades[0]["pnl_aud"])
        self.assertAlmostEqual(plain["net_pnl"], (2.0 - 0.8) * unit)
        result = cal.simulate_capital(rows, trades, PARAMS)
        kinds = [t["kind"] for t in result["trades"][0]["tranches"]]
        self.assertEqual(kinds, ["initial", "add", "reduce"])
        self.assertEqual(result["add_count"], 1)
        self.assertEqual(result["reduce_count"], 1)
        self.assertEqual(result["peak_capital"], 40e6)
        self.assertEqual(result["trades"][0]["closing_capital"], 20e6)
        # lot A (entry 0) and lot B (entry -2), 1x each; costs on both lots;
        # half realised at 1.0, the other half closed at 2.0.
        expected = (
            -0.8 * 2
            + 0.5 * ((1.0 - 0.0) + (1.0 + 2.0))
            + 0.5 * ((2.0 - 0.0) + (2.0 + 2.0))
        ) * unit
        self.assertAlmostEqual(result["net_pnl"], expected)
        self.assertAlmostEqual(result["equity"][-1], expected)
        # Day 3 marked to market: realised cost plus open lots at -3.0.
        self.assertAlmostEqual(
            result["equity"][2], (-1.6 + (-3.0 - 0.0) + (-3.0 + 2.0)) * unit
        )
        self.assertGreater(result["max_drawdown"], plain["max_drawdown"])
        disabled = cal.simulate_capital(
            rows, trades, dict(PARAMS, add_fraction=0, reduce_fraction=0)
        )
        self.assertAlmostEqual(disabled["net_pnl"], plain["net_pnl"])
        short_rows = rows_with([1.6, 2.2, 0.1], spreads=[0.0, 2.0, -1.0])
        short = cal.simulate_capital(
            short_rows, cal.run_desk(short_rows, PARAMS), PARAMS
        )
        self.assertEqual(short["add_count"], 1)
        self.assertAlmostEqual(
            short["net_pnl"], (-1.6 + (0.0 + 1.0) + (2.0 + 1.0)) * unit
        )

    def test_compare_reference_reads_the_package_files(self):
        days = weekdays(date(2024, 1, 1), 120)
        series = market(days)
        rng = random.Random(7)
        for day in days:
            series["AUD1W Curncy"][day] = -1.0 + rng.gauss(0, 1)
        trades = cal.run_desk(cal.daily_rows(series, "2024-01-01", "", 20), PARAMS)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with open(root / "aud_historical_data.csv", "w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["date", *cal.SERIES_KEYS])
                for day in days:
                    writer.writerow(
                        [day, *(series[key][day] for key in cal.SERIES_KEYS)]
                    )
            with open(root / "trades_strategy1.csv", "w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(trades[0]))
                writer.writeheader()
                writer.writerows(trades)
            result = cal.compare_reference(root)
        self.assertEqual(
            result, dict(matched=len(trades), ours=len(trades), theirs=len(trades))
        )
        self.assertGreater(len(trades), 3)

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
