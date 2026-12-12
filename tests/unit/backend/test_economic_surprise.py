"""Economic release pairing and cache isolation. No Bloomberg calls."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import subprocess
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from backend.market import bloomberg_economic as bbg
from backend.market import economic_surprise as feed
from backend.market import surprise_cache as cache
from backend.market import surprise_moves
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
            conn.execute("DELETE FROM bloomberg_surprise_calendar")
        self.enterContext(
            patch.multiple(
                feed,
                _attempt=None,
                _refreshing=False,
                _message="",
                _missing=None,
                _working=False,
                _progress="",
            )
        )
        clock = self.enterContext(patch.object(feed, "datetime", wraps=datetime))
        clock.now.side_effect = lambda tz: self.now.astimezone(tz)
        for module in (feed, cache):
            self.enterContext(
                patch.object(
                    module,
                    "utc_now",
                    side_effect=lambda: self.now.astimezone(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                )
            )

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

    def test_monitor_disabled_in_tests_and_snapshot_read_only(self):
        feed._save(
            [point()], {("NFP TCH Index", "2026-11-06"): "2026-11-06T21:30"}, self.now
        )
        with (
            patch.object(feed.threading, "Thread") as thread,
            patch.object(feed, "fetch_releases") as releases,
            patch.object(surprise_moves, "fetch_batch") as quotes,
        ):
            feed.start_monitor()
            before = feed.snapshot()
            self.assertEqual(before, feed.snapshot())
            self.assertEqual(before["rows"][0]["moveStatus"], "pending")
            self.assertEqual(before["intraday"]["complete"], 0)
            self.assertIsNone(before["attemptedAt"])
            thread.assert_not_called()
            releases.assert_not_called()
            quotes.assert_not_called()
        with self.assertRaises(RuntimeError):
            bbg.fetch_releases(date.today())

    def test_only_a_due_release_triggers_refresh_and_failures_retry(self):
        today = "2026-12-13"
        stamp = today + "T21:30"
        scheduled = point(date="2026-11-30", ECO_RELEASE_DT=today)
        clocks = {("NFP TCH Index", today): stamp}
        data = [point(), scheduled]
        with (
            patch.object(
                feed,
                "fetch_releases",
                side_effect=[(data, clocks), ConnectionError(), (data, clocks)],
            ) as releases,
            patch.object(surprise_moves, "fetch_batch") as quotes,
        ):
            feed.cycle(self.now)  # initial calendar, still under embargo
            self.assertIsNone(feed.snapshot()["rows"][-1]["actual"])
            self.now = datetime.fromisoformat(stamp).replace(
                tzinfo=bbg.TAIPEI
            ) - timedelta(seconds=1)
            feed.cycle(self.now)
            releases.assert_called_once()
            self.now += timedelta(seconds=1)
            feed.cycle(self.now)
            state = feed.snapshot()
            self.assertIn("未連線", state["message"])
            self.assertEqual(len(state["rows"]), 2)
            self.assertFalse(state["refreshing"])
            self.now += timedelta(minutes=2)
            feed.cycle(self.now)
            self.assertEqual(feed.snapshot()["rows"][-1]["actual"], 1)
            feed.cycle(self.now)
            self.assertEqual(releases.call_count, 3)
            quotes.assert_not_called()

    def test_future_bds_clock_triggers_once_even_without_bdh_survey(self):
        day = "2026-12-15"
        stamp = day + "T21:30"
        clocks = {("NFP TCH Index", day): stamp}
        feed._save([point()], clocks, self.now)
        self.assertEqual(len(feed.snapshot()["rows"]), 1)
        self.now = datetime.fromisoformat(stamp).replace(tzinfo=bbg.TAIPEI)
        self.assertFalse(feed._due(self.now - timedelta(seconds=1)))
        self.assertTrue(feed._due(self.now))
        feed._save([point(date="2026-11-30", ECO_RELEASE_DT=day)], clocks, self.now)
        self.assertFalse(feed._due(self.now + timedelta(hours=1)))
        self.assertEqual(
            cache.pending(self.now + timedelta(hours=1)), {("US", stamp): 30}
        )

    def test_missing_bds_does_not_lift_an_existing_embargo(self):
        day = self.now.date().isoformat()
        stamp = day + "T21:30"
        feed._save([point()], {("NFP TCH Index", day): stamp}, self.now)
        feed._save(
            [point(), point(date="2026-11-30", ECO_RELEASE_DT=day)], {}, self.now
        )
        row = feed.snapshot()["rows"][-1]
        self.assertEqual(row["releaseAt"], stamp)
        self.assertIsNone(row["actual"])
        self.assertFalse(feed._due(self.now))
        self.assertTrue(feed._due(self.now.replace(hour=21, minute=30)))

    def test_unpublished_indicator_cannot_borrow_simultaneous_market_moves(self):
        stamp = "2026-11-06T21:30"
        event = "US", stamp
        rows = [point(), point(ticker="USURTOT Index", ACTUAL_RELEASE=None)]
        feed._save(rows, {(r["ticker"], stamp[:10]): stamp for r in rows}, self.now)
        cache.save_windows({event: 120}, {event: {"two5": 1, "sources": ["UST"]}})
        saved = {r["ticker"]: r for r in feed.snapshot()["rows"]}
        self.assertEqual(saved["NFP TCH Index"]["two5"], 1)
        upcoming = saved["USURTOT Index"]
        self.assertEqual(upcoming["moveStatus"], "upcoming")
        self.assertIsNone(upcoming["two5"])
        self.assertFalse(upcoming["moveSources"])

    def test_all_published_events_share_market_timestamp_even_over_120_days(self):
        day = "2026-07-02"
        stamp = day + "T20:30"
        rows = [
            point(ticker=ticker, date="2026-06-30", ECO_RELEASE_DT=day)
            for ticker in ("NFP TCH Index", "USURTOT Index", "UKRPCJYR Index")
        ]
        clocks = {(r["ticker"], day): stamp for r in rows}
        rows.append(point(ticker="GRIFPBUS Index"))  # no verified release time
        feed._save(rows, clocks, self.now)
        us, uk = ("US", stamp), ("UK", stamp)
        self.assertEqual(cache.pending(self.now), {us: 120, uk: 120})
        with patch.object(
            surprise_moves,
            "fetch_batch",
            return_value={us: {"two5": 0, "sources": ["2Y"]}, uk: {}},
        ) as fetch:
            self.assertEqual(feed.cycle(self.now, check_calendar=False), 0)
            self.assertEqual(cache.pending(self.now), {})
            feed.cycle(self.now + timedelta(days=1), check_calendar=False)
            fetch.assert_called_once()
            self.assertCountEqual(fetch.call_args.args[0], [us, uk])
        state = feed.snapshot()
        self.assertEqual(
            [state["intraday"][k] for k in ("total", "complete", "available")],
            [2, 2, 1],
        )
        for row in state["rows"]:
            if row["market"] == "US":
                self.assertEqual(row["two5"], 0)
                self.assertEqual(row["moveStatus"], "partial")
                self.assertEqual(row["moveSources"], ["2Y"])
            elif row["market"] == "UK":
                self.assertEqual(row["moveStatus"], "empty")
                self.assertIsNotNone(row["movesAt"])
            else:
                self.assertEqual(row["moveStatus"], "no_time")

    def test_new_windows_only_at_5_30_120_preserve_earlier_quotes(self):
        stamp = "2026-11-06T21:30"
        event = ("US", stamp)
        release = datetime.fromisoformat(stamp).replace(tzinfo=bbg.TAIPEI)
        self.now = release
        feed._save([point()], {("NFP TCH Index", stamp[:10]): stamp}, release)
        with (
            patch.object(feed, "fetch_releases") as releases,
            patch.object(
                surprise_moves,
                "fetch_batch",
                side_effect=[
                    {event: {"two5": 0, "ten5": 2, "two120": 999, "sources": ["UST"]}},
                    {
                        event: {
                            "two30": 3,
                            "ten30": 4,
                            "two5": None,
                            "policy30": -2,
                            "policyLabel": "SOFR",
                            "sources": ["UST", "SOFR"],
                        }
                    },
                    {event: {"two120": -5, "ten120": 6}},
                ],
            ) as fetch,
        ):
            for index, minutes in enumerate((5, 30, 120)):
                self.now = release + timedelta(minutes=minutes)
                feed.cycle(self.now - timedelta(seconds=1))
                self.assertEqual(fetch.call_count, index)
                self.assertEqual(cache.pending(self.now), {event: minutes})
                feed.cycle(self.now)
                feed.cycle(self.now)
                self.assertEqual(fetch.call_count, index + 1)
                row = feed.snapshot()["rows"][0]
                self.assertEqual(row["moveStatus"], "ready")
                self.assertEqual(row["two5"], 0)
                self.assertEqual(row["two120"], None if minutes < 120 else -5)
            releases.assert_not_called()
            self.assertEqual((row["policyLabel"], row["policy30"]), ("SOFR", -2))
            self.assertEqual(row["moveSources"], ["UST", "SOFR"])

    def test_failed_and_incomplete_batches_do_not_complete_the_event(self):
        stamp = "2026-11-06T21:30"
        event = ("US", stamp)
        feed._save([point()], {("NFP TCH Index", stamp[:10]): stamp}, self.now)
        with patch.object(
            surprise_moves,
            "fetch_batch",
            side_effect=[ConnectionError(), {}, {event: {}}],
        ) as fetch:
            for error in (ConnectionError, RuntimeError):
                with self.assertRaises(error):
                    feed.cycle(self.now, check_calendar=False)
                self.assertEqual(cache.pending(self.now), {event: 120})
                self.assertFalse(feed.snapshot()["refreshing"])
            feed.cycle(self.now, check_calendar=False)
            self.assertEqual(cache.pending(self.now), {})
            self.assertEqual(fetch.call_count, 3)

    def test_legacy_receipt_reuses_windows_already_closed_when_fetched(self):
        stamp = "2026-11-06T21:30"
        event = "US", stamp
        release = datetime.fromisoformat(stamp).replace(tzinfo=bbg.TAIPEI)
        feed._save([point()], {("NFP TCH Index", stamp[:10]): stamp}, self.now)
        with connect(SHARED_DB) as conn:
            conn.execute(
                """INSERT INTO bloomberg_surprise_moves
                   (market,release_at,payload,fetched_at) VALUES(?,?,?,?)""",
                (
                    *event,
                    '{"moves":{"two5":0},"sources":["UST"]}',
                    "2026-11-06T13:39:00Z",
                ),
            )
        self.assertEqual(cache.pending(release + timedelta(minutes=29)), {})
        self.assertEqual(cache.pending(release + timedelta(minutes=30)), {event: 30})
        self.assertEqual(cache.pending(self.now), {event: 120})
        cache.save_windows({event: 120}, {event: {"ten120": -1}})
        self.assertEqual(cache.save_windows({event: 30}, {event: {"two5": 3}}), 0)
        row = feed.snapshot()["rows"][0]
        self.assertEqual(
            (row["two5"], row["ten120"], row["moveSources"]), (0, -1, ["UST"])
        )
        self.assertEqual(cache.pending(self.now), {})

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
