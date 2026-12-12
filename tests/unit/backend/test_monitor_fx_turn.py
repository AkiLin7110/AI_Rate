"""Offline regression tests for FX swap year-end funding monitor."""

import unittest
from datetime import date, timedelta

from scripts.research import monitor_fx_turn as m


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.cfg = m.DEFAULTS.copy()
        self.day = date(2026, 12, 11)
        self.prices = {k: (1.1, 1.1) for k in m.FX}
        self.settle = {}
        for c in ("EUR", "CAD"):
            for term, offset in zip(("", *m.TENORS), (3, 10, 18, 24, 33)):
                self.settle[c + term + " Curncy"] = self.day + timedelta(days=offset)
            self.prices[c + "2W Curncy"] = (2, 3)
            self.prices[c + "3W Curncy"] = (6, 8)
        self.rates = {k: 0.03 for k in m.RATES}
        self.prices.update({k: (96, 96) for k in m.contracts(self.day)})
        self.fix = {self.day - timedelta(days=x): 0.04 for x in range(1, 16)}

    def market(self):
        return m.market_rows(self.day, self.prices, self.settle, self.rates, self.fix)[
            0
        ]

    def test_joint_turn_windows(self):
        eur = m.timing_sessions("EUR", 2024, "3W×1M")
        self.assertEqual(list(eur)[:3], ["2024-11-29", "2024-12-02", "2024-12-03"])
        cad = m.timing_sessions("CAD", 2025, "1W×1M")
        self.assertEqual(next(iter(cad)), "2025-11-28")
        self.assertEqual(cad["2025-11-28"][0], "2025-12-08")

    def test_turn_dates_reference_only(self):
        sessions = m.timing_sessions("EUR", 2026, "3W×1M")
        day = list(sessions)[1]
        near, far = sessions[day]
        row = dict(ccy="EUR", trade="3W×1M", near="3W", start=near, end=far, turn=True)
        snap = dict(asof=day, rows=[dict(near=""), row])
        history = [
            dict(ccy="EUR", trade=row["trade"], seq=i, n=n, fixed=f, rolling=r)
            for i, n, f, r in [(1, 6, 1, 2), (2, 6, 2, 1), (3, 5, 5, 5)]
        ]
        self.assertEqual(m.timing_table(snap, []), [])
        self.assertEqual(m.timing_table(dict(snap, asof="2025-12-01"), history), [])
        (result,) = m.timing_table(snap, history)
        self.assertEqual(result["fixed"]["target"], day)
        self.assertEqual(result["rolling"]["target"], next(iter(sessions)))
        self.assertEqual(result["current"]["seq"], 2)
        row["end"] = "2027-01-29"
        (mismatch,) = m.timing_table(snap, history)
        self.assertIsNone(mismatch["current"])
        self.assertEqual(mismatch["status"], "核對交割")

    def test_known_direct_results(self):
        for pair, s, d, loc, usd, p, be, pnl in [
            ("EUR", 1.1795, 7, 0.0193, 0.0384422, 4.58, 4.724402, -12.24265),
            ("CAD", 1.37865, 15, 0.0225065, 0.037593, -9.90, -9.601613, 21.64344),
        ]:
            row = dict(
                near="",
                ccy=pair,
                spot=s,
                days=d,
                wait=0,
                na=0,
                nb=0,
                bid=p,
                ask=p,
                local=loc * d / (360 if pair == "EUR" else 365),
                fixed=usd * d / 360,
                rolling=usd * d / 360,
            )
            x = m.value(row, self.cfg)
            self.assertAlmostEqual(x["fixed_be"], be, 5)
            self.assertAlmostEqual(x["fixed_net"], pnl, 4)
            self.assertEqual(x["fixed_net"], x["rolling_net"])
            self.assertAlmostEqual(
                m.value(dict(row, ask=be, bid=be), self.cfg)["fixed_net"], 0, 3
            )

    def test_two_sided_forward_and_reserve(self):
        for r in (r for r in self.market() if r["trade"] == "2W×3W"):
            self.assertEqual((r["bid"], r["ask"], r["days"], r["wait"]), (3, 6, 6, 15))
            a = m.value(r, self.cfg)
            self.assertEqual(a["points"], 3 if r["ccy"] == "EUR" else 6)
            self.assertAlmostEqual(
                a["notional"] * (a["m"] if r["ccy"] == "EUR" else 1), 1e6
            )
            self.assertEqual(self.cfg["reserve_bp"], 0)
            b = m.value(r, dict(self.cfg, reserve_bp=12))
            for name in ("fixed", "rolling"):
                self.assertAlmostEqual(a[name + "_net"] - b[name + "_net"], 50)
                self.assertAlmostEqual(
                    a[name + "_stress"] - b[name + "_stress"], 25 * 15 / 3.6
                )
                self.assertAlmostEqual(a[name + "_fee"], 30)
            self.assertAlmostEqual(b["fixed_fee"], 80)
            self.assertAlmostEqual(
                m.value(r, dict(self.cfg, roll_bp=13))["rolling_net"],
                a["rolling_net"] - 6 / 3.6,
            )
            self.assertEqual(m.signal(a, False), "僅參考")

    def test_reprice_history_leaves_archive_and_direct_swaps_unchanged(self):
        before = dict(self.cfg, reserve_bp=12)
        history = dict(
            fresh=False, cost=before, rows=[m.value(r, before) for r in self.market()]
        )
        changed = m.reprice_reserve(history, 0)
        self.assertEqual(history["cost"]["reserve_bp"], 12)
        self.assertEqual(changed["cost"]["reserve_bp"], 0)
        for prev, row in zip(history["rows"], changed["rows"]):
            self.assertAlmostEqual(
                row["fixed_net"] - prev["fixed_net"], row["wait"] * 12 / 3.6
            )
            if not row["near"]:
                self.assertAlmostEqual(row["rolling_stress"], prev["rolling_stress"])
            else:
                self.assertAlmostEqual(
                    abs(row["reverse_be"] - prev["reverse_be"]) * prev["pip"],
                    row["wait"] * 12 / 3.6,
                )

    def test_strip_and_compound(self):
        rates, months = m.project(self.day, self.fix, self.prices)
        self.assertEqual(months[0]["unknown"], 21)
        self.assertAlmostEqual(months[0]["forecast"], 0.04)
        self.assertAlmostEqual(
            m.compound(self.day, self.day + 3 * m.DAY, rates), 0.04 * 3 / 360
        )
        for mon in months:
            self.assertAlmostEqual(
                mon["known_sum"] + mon["forecast"] * mon["unknown"], 0.04 * mon["days"]
            )
        with self.assertRaises(ValueError):
            m.project(self.day, {}, self.prices)

    def test_only_matched_reversal(self):
        prev = m.value(
            next(r for r in self.market() if r["trade"] == "2W×3W"), self.cfg
        )
        history = [dict(asof="2026-12-11", rows=[prev], cost=self.cfg)]
        direct = dict(prev, near="", trade="1W", spot=prev["m"], ask=prev["points"] - 1)
        deal = m.exits([direct], history, self.cfg)[0]
        self.assertAlmostEqual(deal["exit_net"], prev["notional"] / 10000 - 15)
        for key in ("start", "end"):
            self.assertFalse(
                m.exits([{**direct, key: "2027-01-01"}], history, self.cfg)
            )

    def test_invalid_stale_and_nonturn(self):
        with self.assertRaises(ValueError):
            m.check_settings(dict(self.cfg, ticket=None))
        self.assertEqual(m.signal({"turn": False}, True), "未跨年")
        ok = dict(
            turn=True, fixed_net=1, rolling_net=2, fixed_stress=1, rolling_stress=-1
        )
        self.assertEqual(m.signal(ok, True), "固定詢價")
        self.assertEqual(m.signal(ok, False), "僅參考")
        self.prices["CAD1W Curncy"] = (1, -1)
        with self.assertRaises(ValueError):
            self.market()
