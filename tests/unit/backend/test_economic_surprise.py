"""Economic release pairing and cache isolation. No Bloomberg calls."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import subprocess
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from backend.market import bloomberg_economic as bbg
from backend.market import economic_surprise as feed
from backend.storage.sqlite_store import SHARED_DB, connect, init_databases


def point(**overrides):
    return {
        "ticker": "NFP TCH Index",
        "stage": "",
        "date": "2026-10-31",
        "ECO_RELEASE_DT": 20261106.0,
        "ACTUAL_RELEASE": "1",
        "BN_SURVEY_MEDIAN": "0",
        "FIRST_REVISION": "-2",
        "FIRST_REVISION_DATE": "20261204",
        "BN_SURVEY_NUMBER_OBSERVATIONS": "5",
        "FORECAST_STANDARD_DEVIATION": "0",
        "PX_LAST": "99",
        **overrides,
    }


class Releases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_databases()

    def setUp(self):
        self.now = datetime(2026, 12, 13, 3, 0, tzinfo=bbg.TAIPEI)
        with connect(SHARED_DB) as conn:
            conn.execute("DELETE FROM bloomberg_surprise")
            conn.execute("DELETE FROM bloomberg_surprise_moves")
        refresh = patch.multiple(
            feed, _attempt=None, _refreshing=False, _message="", _missing=None
        )
        refresh.start()
        self.addCleanup(refresh.stop)

    def test_date_pairing_and_revisions_only_at_matching_release(self):
        second = point(date="2026-11-30", ECO_RELEASE_DT="20261204", ACTUAL_RELEASE="0")
        feed._save([second, point()], {}, self.now)
        a, b = feed.snapshot()["rows"]
        self.assertEqual(
            (a["actual"], a["consensus"], a["sd"], a["surveyCount"]), (1, 0, 0, 5)
        )
        self.assertEqual((b["previous"], b["revised"], b["actual"]), (1, -2, 0))
        self.assertEqual(b["releaseAt"], "2026-12-04")
        self.assertIsNone(b["consensusAt"])
        feed._save([point(FIRST_REVISION_DATE="20261207")], {}, self.now)
        self.assertIsNone(feed.snapshot()["rows"][1]["revised"])
        self.assertFalse(feed._consecutive("INJCJC Index", "2026-10-02", "2026-10-16"))

    def test_stages_and_upcoming_survey_do_not_share_actuals(self):
        p = point(ticker="ITCPEY Index", stage="P", ECO_RELEASE_DT="20261130")
        f = {**p, "stage": "F", "ECO_RELEASE_DT": "20261216", "BN_SURVEY_MEDIAN": "2"}
        feed._save([p, f], {}, self.now)
        rows = feed.snapshot()["rows"]
        self.assertEqual(len(rows), 2)
        final = next(row for row in rows if "終值" in row["indicator"])
        self.assertIsNone(final["actual"])
        self.assertIsNone(final["previous"])
        self.assertEqual(final["consensus"], 2)
        self.assertEqual(feed.snapshot()["covered"], 1)

    def test_unsupported_or_malformed_values_and_partial_coverage(self):
        bad = [
            point(ticker="not in catalog"),
            point(stage="F"),
            point(ECO_RELEASE_DT=20261131),
        ]
        self.assertFalse(feed._normalize(bad, {}, self.now))
        feed._save(
            [point(BN_SURVEY_LOW="nan", FORECAST_STANDARD_DEVIATION="-1")], {}, self.now
        )
        before = feed.snapshot()["rows"]
        self.assertIsNone(before[0]["low"])
        self.assertIsNone(before[0]["sd"])
        with self.assertRaises(ValueError):
            feed._save([point(), point(ACTUAL_RELEASE=4)], {}, self.now)
        with self.assertRaises(ValueError):
            feed._save([point(ACTUAL_RELEASE=None)], {}, self.now)
        self.assertEqual(before, feed.snapshot()["rows"])
        feed._save(
            [point(ACTUAL_RELEASE=None), point(ticker="USURTOT Index")], {}, self.now
        )
        self.assertEqual(
            next(r for r in feed.snapshot()["rows"] if r["ticker"] == "NFP TCH Index"),
            before[0],
        )

    def test_same_day_release_is_embargoed_before_clock(self):
        release = point(ECO_RELEASE_DT="20261213")
        clocks = {("NFP TCH Index", "2026-12-13"): "2026-12-13T21:30"}
        row = next(iter(feed._normalize([release], clocks, self.now).values()))
        self.assertIsNone(row["actual"])
        self.assertEqual(row["consensus"], 0)

    def test_clock_calibration_across_seasons_and_unknown_times(self):
        def schedule(*values):
            return [
                {
                    "security": "NFP TCH Index",
                    "fields": {
                        bbg.CALENDAR: [{"Release Dates & Times": v} for v in values]
                    },
                }
            ]

        winter = "2026/12/04 21:30:00"
        summer = "2026/07/02 20:30:00"
        self.assertEqual(
            bbg.release_times(schedule("2026/12/04 08:30:00", "2026/07/02 08:30:00")),
            {},
        )
        clocks = bbg.release_times(
            schedule(winter, summer, "2026/10/02", "2026/11/06 - 2026/11/07")
        )
        self.assertEqual(len(clocks), 2)
        self.assertEqual(clocks["NFP TCH Index", "2026-12-04"], "2026-12-04T21:30")

    def test_automatic_refresh_single_flight_and_offline_fallback(self):
        with patch.object(feed.threading, "Thread") as thread:
            self.assertTrue(feed.refresh({})["refreshing"])
            feed.refresh({"force": True})
            thread.assert_called_once()
        feed._save([point()], {}, self.now)
        with patch.object(feed, "fetch_releases", side_effect=ConnectionError()):
            feed._update()
        state = feed.snapshot()
        self.assertIn("未連線", state["message"])
        self.assertEqual(len(state["rows"]), 1)
        self.assertFalse(state["refreshing"])
        with patch.object(feed.threading, "Thread") as thread:
            feed.refresh({"force": False})
            thread.assert_not_called()
        for payload in (
            {"force": "true"},
            {"rows": []},
            {"csv": "test"},
            {"tickers": ["OTHER"]},
        ):
            with self.assertRaises(ValueError):
                feed.refresh(payload)
        with self.assertRaises(RuntimeError):
            bbg.fetch_releases(date.today())

    def test_intraday_requires_real_release_and_reuses_market_cache(self):
        now = datetime.now(bbg.TAIPEI)
        day = (now.date() - timedelta(days=10)).isoformat()
        stamp = day + "T21:30"
        ticker = "NFP TCH Index"
        request = dict(ticker=ticker, releaseAt=stamp)
        with self.assertRaises(ValueError):
            feed.event_moves(request)
        feed._save([point(ECO_RELEASE_DT=day, date=day)], {(ticker, day): stamp}, now)
        with patch(
            "backend.market.surprise_moves.fetch_moves",
            return_value={"two5": 0, "sources": ["2Y"]},
        ) as fetch:
            first = feed.event_moves(request)
            self.assertEqual(first["moves"]["two5"], 0)
            self.assertEqual(feed.event_moves(request), first)
            fetch.assert_called_once_with("US", stamp)
            self.assertEqual(feed.snapshot()["rows"][0]["two5"], 0)
            with self.assertRaises(ValueError):
                feed.event_moves({**request, "ticker": "UKRPCJYR Index"})

    def test_guest_limit_and_distinct_stage_groups(self):
        args = bbg.history_args(self.now.date())
        self.assertEqual(
            {(s, g["stage"]) for g in args["groups"] for s in g["securities"]},
            set(bbg.SERIES),
        )
        self.assertNotIn("PX_LAST", args["fields"])
        self.assertEqual(len(set(v[0] for v in bbg.SERIES.values())), 7)
        response = subprocess.CompletedProcess(
            [], 0, b'RATES_BBG_JSON:{"ok":true,"version":1,"rows":[]}', b""
        )
        with (
            patch.dict(bbg.os.environ, {"RATES_TESTING": "0"}),
            patch.object(bbg.bridge.shutil, "which", return_value="prlctl"),
            patch.object(bbg.bridge.subprocess, "run", return_value=response) as run,
        ):
            bbg.bridge._execute(
                "economic_history",
                bbg.bridge.configuration(),
                compact_worker=True,
                **args,
            )
            self.assertLess(len(run.call_args.args[0][-1]), 4000)
