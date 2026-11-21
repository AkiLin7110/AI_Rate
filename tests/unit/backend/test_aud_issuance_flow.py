"""AUD offshore-funding vs Kangaroo flow factor (FX Swap research 4.2)."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.market import aud_issuance_flow as flow

HEADER = (
    "FREQ,ISSUER_RES,ISSUER_NAT,ISSUER_BUS_IMM,ISSUER_BUS_ULT,MARKET,ISSUE_TYPE,"
    "ISSUE_CUR_GROUP,ISSUE_CUR,ISSUE_OR_MAT,ISSUE_RE_MAT,ISSUE_RATE,ISSUE_RISK,"
    "ISSUE_COL,MEASURE,DECIMALS,UNIT_MEASURE,UNIT_MULT,COLLECTION,TIME_FORMAT,"
    "TIME_PERIOD,OBS_VALUE,OBS_STATUS,OBS_PRE_BREAK,OBS_CONF\n"
)


def bis_csv(key, values, unit="USD"):
    dims = ",".join(key.split("."))
    lines = [f"{dims},0,{unit},6,,,{period},{value},A,,F\n" for period, value in values]
    return (HEADER + "".join(lines)).encode()


def quarters(count, start=2017):
    return [f"{start + index // 4}-Q{index % 4 + 1}" for index in range(count)]


def weekdays(start, end):
    day, result = start, []
    while day <= end:
        if day.weekday() < 5:
            result.append(day.isoformat())
        day += timedelta(days=1)
    return result


class AudIssuanceFlowTests(unittest.TestCase):
    def test_bis_parser_keeps_only_the_requested_series_in_usd_millions(self):
        key = flow.BIS_SERIES["kangaroo_gross"]
        rows = flow.parse_bis_csv(
            bis_csv(
                key,
                [(q, 100 + i) for i, q in enumerate(quarters(9))]
                + [("2019-Q2", "NaN")],
            ),
            key,
        )
        self.assertEqual(rows[0], ("2017-Q1", 100.0))
        self.assertEqual(len(rows), 9)
        with self.assertRaises(ValueError):
            flow.parse_bis_csv(
                bis_csv(
                    flow.BIS_SERIES["bank_offshore_gross"],
                    [(q, 1) for q in quarters(9)],
                ),
                key,
            )
        with self.assertRaises(ValueError):
            flow.parse_bis_csv(
                bis_csv(key, [(q, 1) for q in quarters(9)], unit="EUR"), key
            )
        with self.assertRaises(ValueError):
            flow.parse_bis_csv(bis_csv(key, [(q, 1) for q in quarters(3)]), key)

    def test_implied_basis_is_zero_at_cip_and_rises_when_points_fall(self):
        spot, usd, aud, days = 0.65, 4.0, 4.5, 90
        fair = spot * (1 + usd / 100 * days / 360) / (1 + aud / 100 * days / 365)
        fair_pips = (fair - spot) / flow.PIP
        self.assertAlmostEqual(
            flow.implied_aud_basis_bp(spot, fair_pips, usd, aud, days), 0, places=6
        )
        # Lower AUD/USD points = higher FX-implied AUD funding (report p.2 direction).
        self.assertGreater(
            flow.implied_aud_basis_bp(spot, fair_pips - 5, usd, aud, days), 0
        )
        # The report's AUD/USD teaching case: 0.6500, 4.00% / 4.50%, 90D -> -7.05 points.
        self.assertAlmostEqual(fair_pips, -7.05, places=2)

    def test_factor_uses_prior_quarters_only_and_publication_lag(self):
        periods = quarters(10)
        bank = {q: 100.0 for q in periods}
        bank[periods[-1]] = 200.0
        kangaroo = {q: 40.0 + (i % 2) for i, q in enumerate(periods)}
        table = flow.factor_table(
            dict(bank_offshore_gross=bank, kangaroo_gross=kangaroo),
            window=8,
            lag_days=120,
        )
        self.assertTrue(all(row["z"] is None for row in table[:8]))
        last = table[-1]
        self.assertEqual(last["net_flow"], 200.0 - kangaroo[periods[-1]])
        self.assertGreater(last["z"], 10)
        self.assertEqual(last["quarter_end"], "2019-06-30")
        self.assertEqual(
            last["available_from"],
            (date(2019, 6, 30) + timedelta(days=120)).isoformat(),
        )
        # Changing a later quarter must not move an earlier z-score.
        bank_changed = dict(bank, **{periods[-1]: -500.0})
        again = flow.factor_table(
            dict(bank_offshore_gross=bank_changed, kangaroo_gross=kangaroo), 8, 120
        )
        self.assertEqual(again[8]["z"], table[8]["z"])

    def test_backtest_enters_after_release_and_charges_cost(self):
        factors = [
            dict(
                quarter="2020-Q1",
                quarter_end="2020-03-31",
                available_from="2020-07-29",
                net_flow=10,
                z=1.5,
            ),
            dict(
                quarter="2020-Q2",
                quarter_end="2020-06-30",
                available_from="2020-10-28",
                net_flow=-10,
                z=-1.5,
            ),
            dict(
                quarter="2020-Q3",
                quarter_end="2020-09-30",
                available_from="2021-01-28",
                net_flow=0,
                z=0.2,
            ),
            dict(
                quarter="2020-Q4",
                quarter_end="2020-12-31",
                available_from="2021-04-30",
                net_flow=0,
                z=0.1,
            ),
        ]
        days = weekdays(date(2020, 1, 1), date(2021, 6, 30))
        # Basis rises until late October, then falls.
        points = [
            (
                day,
                (i if day <= "2020-10-28" else 2 * days.index("2020-10-28") - i) * 0.1,
            )
            for i, day in enumerate(days)
        ]
        result = flow.backtest_tenor(factors, points, threshold=1.0, cost_bp=0.5)
        trades = result["trades"]
        self.assertEqual([t["direction"] for t in trades], ["做多 basis", "做空 basis"])
        self.assertGreaterEqual(trades[0]["entry_date"], "2020-07-29")
        self.assertEqual(trades[0]["exit_date"], "2020-10-28")
        self.assertAlmostEqual(trades[0]["pnl_bp"], trades[0]["change_bp"] - 0.5)
        self.assertGreater(trades[1]["pnl_bp"], 0)
        self.assertEqual(result["metrics"]["trades"], 2)
        self.assertEqual(result["metrics"]["hit_rate"], 1.0)
        self.assertEqual(result["predictive_n"], 3)

    def test_parameters_are_validated(self):
        self.assertEqual(
            flow._clean_params({"threshold": "0.5", "window": "12"})["window"], 12
        )
        for bad in (
            {"threshold": "9"},
            {"cost_bp": "x"},
            {"window": "2"},
            {"lag_days": "nan"},
        ):
            with self.assertRaises(ValueError):
                flow._clean_params(bad)

    def test_capture_and_snapshot_round_trip_without_network(self):
        periods = quarters(16, start=2018)

        def fetch_bis(url):
            for name, key in flow.BIS_SERIES.items():
                if key in url:
                    base = 500.0 if name.startswith("bank") else 200.0
                    return bis_csv(
                        key, [(q, base + (i % 3) * 50) for i, q in enumerate(periods)]
                    )
            raise AssertionError(url)

        days = weekdays(date(2018, 1, 1), date(2022, 6, 30))

        def fetch_bbg(ticker, start, end):
            if ticker == "ADBS5 Curncy":
                raise RuntimeError("securityError")
            value = {"AUD Curncy": 0.7}.get(
                ticker, -10.0 if ticker.startswith("AUD") else 2.0
            )
            return [
                dict(date=day, value=value + i * 0.0001) for i, day in enumerate(days)
            ]

        with tempfile.TemporaryDirectory() as folder:
            with patch.object(flow, "DATABASE_DIR", Path(folder)):
                self.assertEqual(
                    flow.capture_bis(fetch_bis)["kangaroo_gross"]["latest"], "2021-Q4"
                )
                summary = flow.capture_bloomberg("2022-06-30", fetch_bbg)
                self.assertIn("error", summary["ADBS5 Curncy"])
                report = flow.snapshot({"window": "4"})
            with closing(sqlite3.connect(Path(folder) / flow.DATABASE_NAME)) as conn:
                errors = conn.execute(
                    "SELECT COUNT(*) FROM captures WHERE status='error'"
                ).fetchone()[0]
        self.assertEqual(errors, 1)
        self.assertEqual(len(report["factors"]), 16)
        self.assertIn("3M", report["results"])
        self.assertNotIn("CCS 5Y", report["results"])
        # SOFR-era CCS is a separate tenor, never spliced onto LIBOR history.
        self.assertIn("SOFR CCS 5Y", report["results"])
        self.assertIn("CCS 1Y", report["results"])
        self.assertEqual(flow.CCS_TENORS["SOFR CCS 5Y"], "ADBSQQ5 Curncy")
        self.assertTrue(report["factors"][-1]["basis"]["3M"] is not None)
        self.assertEqual(report["params"]["window"], 4)


if __name__ == "__main__":
    unittest.main()
