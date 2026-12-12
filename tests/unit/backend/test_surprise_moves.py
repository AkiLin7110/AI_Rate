"""Check event timestamps, data provenance and host routing without a Terminal."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from backend.market import surprise_moves as moves

RELEASE = datetime(2025, 1, 2, 13, 30, tzinfo=timezone.utc)
LOCAL = "2025-01-02T21:30"


def bar(minute, value, ticker="USGG2YR Index"):
    stamp = RELEASE + timedelta(minutes=minute)
    return dict(ticker=ticker, time=stamp.replace(tzinfo=None).isoformat(), close=value)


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
            ["USGG2YR Index", "USGG10YR Index", "USOSFR1 Curncy"],
            RELEASE - timedelta(minutes=6),
            RELEASE + timedelta(minutes=120),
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
            self.assertEqual(bars.call_args.args[2], RELEASE + timedelta(minutes=5))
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
                    moves.bloomberg_parallels, "_execute", return_value=dict(rows=rows)
                ) as run,
            ):
                self.assertEqual(moves.fetch_moves("US", LOCAL)["two5"], 2)
                self.assertEqual(run.call_args.args, ("surprise_moves", transport))
                self.assertEqual(run.call_args.kwargs["start"], "2025-01-02T13:24:00")

    def test_native_session_combines_partial_responses_and_stops(self):
        api = MagicMock()
        session = api.Session.return_value
        events = []
        for kind, offset in ((api.Event.PARTIAL_RESPONSE, -6), (api.Event.RESPONSE, 4)):
            event, message, point = MagicMock(), MagicMock(), MagicMock()
            event.eventType.return_value = kind
            event.__iter__.return_value = [message]
            message.hasElement.return_value = False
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
                ["USGG2YR Index"],
                RELEASE - timedelta(minutes=6),
                RELEASE + timedelta(minutes=5),
            )
        self.assertEqual(len(rows), 2)
        session.stop.assert_called_once()
