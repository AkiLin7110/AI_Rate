"""Check event timestamps, data provenance and host routing without a Terminal."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from backend.market import surprise_moves as moves

RELEASE = datetime(2025, 1, 2, 13, 30, tzinfo=timezone.utc)
LOCAL = "2025-01-02T21:30"


def bar(minute, value, ticker="USGG2YR Index"):
    stamp = RELEASE + timedelta(minutes=minute)
    return dict(
        index=0, ticker=ticker, time=stamp.replace(tzinfo=None).isoformat(), close=value
    )


class SurpriseMoves(unittest.TestCase):
    def test_exact_minute_close_in_utc_and_policy_proxy(self):
        rows = [
            bar(-6, 4.01),
            bar(-5, 4.99),
            bar(4, 4.0),
            bar(5, 4.99),
            bar(29, 4.01),
            bar(119, 4.015),
            bar(-6, 3.9, "USOSFR1 Curncy"),
            bar(4, 3.925, "USOSFR1 Curncy"),
            bar(4, 5, "USGG10YR Index"),
        ]
        with patch.object(moves, "_bars", return_value=rows) as bars:
            result = moves.fetch_moves("US", LOCAL)
        bars.assert_called_once_with(
            [
                dict(
                    tickers=["USGG2YR Index", "USGG10YR Index", "USOSFR1 Curncy"],
                    start="2025-01-02T13:24:00",
                    end="2025-01-02T15:30:00",
                )
            ],
        )
        self.assertEqual(result["two5"], -1)
        self.assertEqual(result["two30"], 0)
        self.assertEqual(result["two120"], 0.5)
        self.assertIsNone(result["ten5"])
        self.assertIn("SOFR OIS 1Y", result["policyLabel"])
        self.assertEqual(result["policy5"], 2.5)
        self.assertEqual(len(result["sources"]), 2)
        self.assertIn("USGG2YR Index", result["sources"][0])

    def test_no_look_ahead_or_interpolation(self):
        rows = [bar(-6, 4.0), bar(4, 4.01), bar(29, 4.09)]
        with (
            patch.object(moves, "datetime", wraps=datetime) as clock,
            patch.object(moves, "_bars", return_value=rows) as bars,
        ):
            clock.now.return_value = RELEASE + timedelta(minutes=4, seconds=59)
            with self.assertRaises(ValueError):
                moves.fetch_moves("US", LOCAL)
            bars.assert_not_called()
            clock.now.return_value = RELEASE + timedelta(minutes=29, seconds=59)
            result = moves.fetch_moves("US", LOCAL)
            self.assertEqual(bars.call_args.args[0][0]["end"], "2025-01-02T13:35:00")
            self.assertIsNone(result["two30"])
            self.assertEqual(result["two5"], 1)
            bars.return_value = [bar(-6, 4), bar(3, 4), bar(5, 4)]
            with self.assertRaises(RuntimeError):
                moves.fetch_moves("US", LOCAL)

    def test_catalogue_and_bad_rows(self):
        self.assertEqual(moves._instruments("IT")["two"]["ticker"], "GBTPGR2 Index")
        self.assertEqual(moves._instruments("EA")["ten"]["ticker"], "EUSA10 Curncy")
        self.assertNotIn("policy", moves._instruments("EA"))
        with self.assertRaises(ValueError):
            moves.fetch_moves("Unknown", LOCAL)
        for bad in (bar(4, True), bar(4, float("nan")), bar(4, 4, "other"), bar(-6, 5)):
            with (
                self.subTest(row=bad),
                patch.object(moves, "_bars", return_value=[bar(-6, 4), bad]),
                self.assertRaises(ValueError),
            ):
                moves.fetch_moves("US", LOCAL)

    def test_test_environment_skips_all_probes(self):
        with (
            patch.dict(os.environ, {"RATES_TESTING": "1"}),
            patch.object(moves.bloomberg_client, "connection_status") as status,
        ):
            with self.assertRaises(RuntimeError):
                moves.fetch_moves("US", LOCAL)
            status.assert_not_called()

    def test_virtual_machine_and_ssh_routes(self):
        rows = [bar(-6, 4), bar(4, 4.02)]
        for transport in ("parallels", "ssh"):
            with (
                self.subTest(transport=transport),
                patch.dict(os.environ, {"RATES_TESTING": "0"}),
                patch.object(
                    moves.bloomberg_client,
                    "connection_status",
                    return_value=dict(connected=True, transport=transport),
                ),
                patch.object(moves.bloomberg_ssh, "configuration", return_value="ssh"),
                patch.object(
                    moves.bloomberg_parallels, "configuration", return_value="parallels"
                ),
                patch.object(
                    moves.bloomberg_parallels,
                    "_execute",
                    return_value=dict(rows=rows, completed=3),
                ) as run,
            ):
                self.assertEqual(moves.fetch_moves("US", LOCAL)["two5"], 2)
                self.assertEqual(run.call_args.args, ("surprise_moves", transport))
                self.assertEqual(
                    run.call_args.kwargs["windows"][0]["start"], "2025-01-02T13:24:00"
                )

    def test_native_session_combines_partial_responses_and_stops(self):
        api = MagicMock()
        session = api.Session.return_value
        events = []
        for kind, offset in ((api.Event.PARTIAL_RESPONSE, -6), (api.Event.RESPONSE, 4)):
            event, message, point = MagicMock(), MagicMock(), MagicMock()
            event.eventType.return_value = kind
            event.__iter__.return_value = [message]
            message.hasElement.return_value = False
            correlation = MagicMock()
            correlation.value.return_value = 1
            message.correlationIds.return_value = [correlation]
            bars = message.getElement.return_value.getElement.return_value
            bars.values.return_value = [point]
            point.getElementAsDatetime.return_value = RELEASE + timedelta(
                minutes=offset
            )
            point.getElementAsFloat.return_value = 4
            events.append(event)
        session.nextEvent.side_effect = events
        with patch.dict(sys.modules, {"blpapi": api}):
            rows = moves._windows_bars(
                [
                    dict(
                        tickers=["USGG2YR Index"],
                        start="2025-01-02T13:24:00",
                        end="2025-01-02T13:35:00",
                    )
                ],
            )
        self.assertEqual(len(rows), 2)
        session.stop.assert_called_once()

    def test_distinct_events_share_one_batch_and_preserve_missing_and_zero(self):
        keys = [("US", LOCAL), ("US", "2025-01-03T21:30"), ("FR", LOCAL)]
        rows = [
            dict(bar(1444, 3.05), index=1),
            bar(-6, 4),
            dict(bar(1434, 3), index=1),
            bar(4, 4),
        ]
        with patch.object(moves, "_bars", return_value=rows) as get:
            data = moves.fetch_batch([keys[0], *keys])
        get.assert_called_once()
        self.assertEqual(len(get.call_args.args[0]), 3)
        self.assertEqual(data[keys[0]]["two5"], 0)
        self.assertEqual(data[keys[1]]["two5"], 5)
        self.assertEqual(data[keys[2]], {})
        self.assertEqual(moves.fetch_batch([]), {})

    def test_batch_partitions_and_rejects_unavailable_or_invalid_events(self):
        keys = [
            ("US", (RELEASE + timedelta(days=n)).strftime("%Y-%m-%dT21:30"))
            for n in range(moves.BATCH_SIZE + 2)
        ]
        with patch.object(moves, "_bars", return_value=[]) as get:
            self.assertEqual(moves.fetch_batch(keys), dict.fromkeys(keys, {}))
            self.assertEqual(
                [len(c.args[0]) for c in get.call_args_list], [moves.BATCH_SIZE, 2]
            )
            get.reset_mock()
            for invalid in [
                ("US", "2026-01-01"),
                ("US", "2099-01-01T21:30"),
                ("XXX", LOCAL),
            ]:
                with self.assertRaises(ValueError):
                    moves.fetch_batch([keys[0], invalid])
            get.assert_not_called()
            get.side_effect = RuntimeError("unavailable")
            with self.assertRaises(RuntimeError):
                moves.fetch_batch(keys[:2])

    def test_guest_handles_partial_batches_in_order(self):
        n = moves._GUEST_BATCH_SIZE
        windows = [dict(tickers=["USGG2YR Index", "USGG10YR Index"])] * (n + 1)
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(
                moves.bloomberg_client,
                "connection_status",
                return_value=dict(connected=True, transport="parallels"),
            ),
            patch.object(
                moves.bloomberg_parallels,
                "_execute",
                side_effect=[
                    dict(rows=[], completed=n * 2),
                    dict(rows=[bar(-6, 3)], completed=2),
                ],
            ) as request,
        ):
            self.assertEqual(moves._bars(windows), [dict(bar(-6, 3), index=n)])
            self.assertEqual(request.call_count, 2)
            request.side_effect = None
            for bad in (
                {"completed": 1, "rows": []},
                {"completed": 2, "rows": [{"index": 1}]},
                {"completed": 2},
            ):
                request.return_value = bad
                with self.assertRaises((RuntimeError, ValueError)):
                    moves._bars(windows[:1])

    def test_parallels_loader_handles_mixed_markets_at_guest_cap(self):
        markets = ("US", "UK", "EA", "FR", "IT", "ES", "DE")
        keys = [
            (
                markets[i % len(markets)],
                (RELEASE + timedelta(days=17 * i, minutes=41 * i)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
            )
            for i in range(moves._GUEST_BATCH_SIZE)
        ]
        n = sum(len(moves._instruments(market)) for market, _ in keys)
        body = 'RATES_BBG_JSON:{"version":1,"ok":true,"rows":[],"completed":%d}' % n
        bridge = moves.bloomberg_parallels
        with (
            patch.dict(os.environ, {"RATES_TESTING": "0"}),
            patch.object(
                moves.bloomberg_client,
                "connection_status",
                return_value=dict(connected=True, transport="parallels"),
            ),
            patch.object(bridge.shutil, "which", return_value="prlctl"),
            patch.object(
                bridge.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, body.encode(), b""),
            ) as run,
        ):
            self.assertEqual(moves.fetch_batch(keys), dict.fromkeys(keys, {}))
            self.assertLess(len(run.call_args.args[0][-1]), 4000)
