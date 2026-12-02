"""Dated SORA curve identity, no-fill capture and funded SGD model contracts."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import base64
import gzip
import json
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock

from backend.market import fx_swap_backtest as bt
from backend.market.fx_swap_factors import FAMILIES
from backend.market.fx_swap_sgd_curve import (
    SECURITY,
    SgdCurveBook,
    SgdCurveMarket,
    dated_receipt,
    decode_batch,
    digest,
    load_archive,
    verified_nodes,
    verify_identity,
)
from scripts.research.backtest_fx_swap_factors import evaluate
from scripts.research.capture_sgd_curve import capture
from tests.unit.backend.test_fx_swap_backtest import quotes


def identity():
    return dict(
        ok=True,
        version=1,
        rows=[
            dict(
                security=SECURITY,
                fields=dict(
                    NAME="SGD OIS SORA", CRNCY="SGD", SECURITY_TYP="Yield Curve"
                ),
            )
        ],
    )


def nodes(day="2024-01-08", rate=0.03):
    anchor = date.fromisoformat(day)
    return [
        dict(
            security=SECURITY,
            curve_date=day,
            date=(anchor + timedelta(days=n)).isoformat(),
            term=f"{n}D",
            discount_factor=math.exp(-rate * n / 365),
            zero_rate=rate,
        )
        for n in (1, 40)
    ]


def messages(day):
    values = nodes(day)
    fields = []
    for row in values:
        fields.append(
            'INTEREST_RATE_CURVE_ANALYTICS = {\n TERM = "'
            + row["term"]
            + '"\n DATE = '
            + row["date"]
            + "\n ZERO RATE = "
            + str(row["zero_rate"])
            + "\n DISCOUNT FACTOR = "
            + str(row["discount_factor"])
            + "\n}"
        )
    return [
        'ReferenceDataResponse = {\n security = "'
        + SECURITY
        + '"\n'
        + "\n".join(fields)
        + "\n}"
    ]


def encoded(records):
    return dict(
        ok=True,
        version=1,
        body_gzip_base64=base64.b64encode(
            gzip.compress(json.dumps(records).encode())
        ).decode(),
    )


def fake_execute(operation, **params):
    if operation == "reference":
        return identity()
    if operation == "curve_history":
        return encoded([dict(day=d, messages=messages(d)) for d in params["days"]])
    raise AssertionError(operation)


class SgdCurveTests(unittest.TestCase):
    def test_identity_requires_sgd_sora_and_successful_native_response(self):
        receipt = dict(status="ok", response=identity())
        self.assertEqual(verify_identity(receipt)["CRNCY"], "SGD")
        receipt["response"]["rows"][0]["fields"]["NAME"] = "SGD SOR"
        with self.assertRaises(ValueError):
            verify_identity(receipt)
        with self.assertRaises(ValueError):
            verify_identity(dict(status="error"))

    def test_batch_rejects_wrong_order_missing_duplicate_and_scalar_dates(self):
        records = [
            dict(day="2024-01-08", messages=[]),
            dict(day="2024-01-09", messages=[]),
        ]
        self.assertEqual(
            decode_batch(encoded(records), ["2024-01-08", "2024-01-09"]), records
        )
        for data, expected in [
            (records[::-1], ["2024-01-08", "2024-01-09"]),
            (records[:1], ["2024-01-08", "2024-01-09"]),
            (records[:1] * 2, ["2024-01-08"] * 2),
            (records[0], ["2024-01-08"]),
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_batch(encoded(data), expected)

    def test_native_historical_anchor_must_match_the_requested_date(self):
        receipt = dated_receipt("2024-01-08", messages("2024-01-08"))
        self.assertEqual(len(verified_nodes(receipt)), 2)
        with self.assertRaises(ValueError):
            verified_nodes(dated_receipt("2024-01-09", messages("2024-01-08")))
        with self.assertRaises(ValueError):
            verified_nodes(dated_receipt("2024-01-08", []))

    def test_exact_interval_uses_actual_days_and_365_not_zero_rate_or_30_days(self):
        book = SgdCurveBook(nodes())
        result = book.interval("2024-01-08", "2024-01-10", "2024-01-19")
        expected = math.expm1(0.03 * 9 / 365) * 365 / 9
        self.assertAlmostEqual(result["simple_rate"], expected, places=12)
        self.assertEqual(result["days"], 9)
        self.assertTrue(result["far"]["interpolated"])

    def test_negative_rates_allowed_missing_dates_extrapolation_and_conflicts_rejected(
        self,
    ):
        book = SgdCurveBook(nodes(rate=-0.01))
        self.assertLess(
            book.interval("2024-01-08", "2024-01-10", "2024-01-17")["simple_rate"], 0
        )
        for day, near, far in [
            ("2024-01-09", "2024-01-10", "2024-01-17"),
            ("2024-01-08", "2024-01-10", "2024-04-17"),
        ]:
            with self.assertRaises(ValueError):
                book.interval(day, near, far)
        bad = nodes()
        bad.append(dict(bad[-1], discount_factor=0.9))
        with self.assertRaises(ValueError):
            SgdCurveBook(bad)
        bad = nodes()
        bad[0]["date"] = "2024-01-10"
        with self.assertRaises(ValueError):
            SgdCurveBook(bad)

    def test_market_never_falls_back_to_available_sgd_1m_and_preserves_other_currencies(
        self,
    ):
        market = SgdCurveMarket(quotes(rate=99), {}, SgdCurveBook(nodes()))
        rate, source, tenor = market.rate("SGD", "2024-01-08")
        self.assertLess(rate, 0.04)
        self.assertIn("near/far DF", source)
        self.assertEqual(tenor, "1W_curve_DF")
        self.assertEqual(market.rate("USD", "2024-01-08")[0], 0.99)
        with self.assertRaises(bt.MarketGap):
            market.rate("SGD", "2024-01-09")

    def test_dated_vendor_override_is_used_in_rate_matching(self):
        override = {("USD/SGD", "2024-01-08", "1W"): ("2024-01-11", "2024-01-22")}
        market = SgdCurveMarket(quotes(), override, SgdCurveBook(nodes()))
        self.assertAlmostEqual(
            market.rate("SGD", "2024-01-08")[0], math.expm1(0.03 * 11 / 365) * 365 / 11
        )

    def test_funded_sgd_base_direction_and_nav_reconcile_under_curve_inputs(self):
        days = bt.banking_days(bt.calendar_for(["USD/SGD"]), "2024-01-01", "2024-01-31")
        book = SgdCurveBook([n for d in days for n in nodes(d, 0)])
        market = SgdCurveMarket(quotes(), {}, book)
        family = next(r for r in FAMILIES if r["id"] == "SGD_MCB")
        result = evaluate(market, family, ["2024-01-08"], 1, "2024-01-01", "2024-01-31")
        self.assertEqual(result["summary"]["closed_trades"], 1)
        self.assertAlmostEqual(
            result["summary"]["total_net_pnl_usd"],
            result["trades"][0]["net_pnl_usd"],
            places=6,
        )
        self.assertEqual(
            result["contracts"][0]["direction"], "buy_base_near_sell_base_far"
        )
        self.assertGreater(result["contracts"][0]["near_base"], 0)
        self.assertLess(result["contracts"][0]["near_quote"], 0)


class SgdCaptureTests(unittest.TestCase):
    def test_resume_rejects_modified_native_response_before_new_requests(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            capture(root, "2024-01-08", "2024-01-08", execute=fake_execute)
            path = root / "curves/2024-01-08.json.gz"
            receipt = json.loads(gzip.decompress(path.read_bytes()))
            receipt["response"]["messages"][0] += "\nChanged native response"
            path.write_bytes(gzip.compress(json.dumps(receipt).encode()))
            never = Mock(side_effect=AssertionError("Must reject corrupt cache"))
            with self.assertRaisesRegex(ValueError, "response hash differs"):
                capture(root, "2024-01-08", "2024-01-08", execute=never)
            never.assert_not_called()

    def test_capture_resume_and_hash_validation_never_refetches_or_fills(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = capture(root, "2024-01-08", "2024-01-09", execute=fake_execute)
            self.assertEqual(len(manifest["requested_dates"]), 2)
            book, _ = load_archive(root)
            self.assertEqual(set(book.nodes), {"2024-01-08", "2024-01-09"})
            before = digest(root / "nodes.csv")
            never = Mock(side_effect=AssertionError("Cached days must not be queried"))
            capture(root, "2024-01-08", "2024-01-09", execute=never)
            never.assert_not_called()
            self.assertEqual(before, digest(root / "nodes.csv"))
            (root / "nodes.csv").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "hash differs"):
                load_archive(root)

    def test_transport_retry_changes_nonce_only_and_retains_failure_receipt(self):
        calls = []

        def execute(operation, **params):
            if operation == "curve_history":
                calls.append(params)
                if len(calls) == 1:
                    raise RuntimeError("Transient transport failure")
            return fake_execute(operation, **params)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            capture(root, "2024-01-08", "2024-01-09", execute=execute)
            self.assertEqual(calls[0]["days"], calls[1]["days"])
            self.assertNotEqual(calls[0]["request_nonce"], calls[1]["request_nonce"])
            self.assertEqual(len(list(root.glob("failed-batch-*.json"))), 1)

    def test_missing_native_curve_stays_failed_and_is_not_cached_as_success(self):
        def execute(operation, **params):
            return (
                identity()
                if operation == "reference"
                else encoded([dict(day=d, messages=[]) for d in params["days"]])
            )

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(ValueError):
                capture(root, "2024-01-08", "2024-01-08", execute=execute)
            self.assertFalse((root / "manifest.json").exists())
            self.assertFalse((root / "curves/2024-01-08.json.gz").exists())
            self.assertTrue((root / "failed-date-2024-01-08.json.gz").exists())

    def test_invalid_batch_and_empty_banking_period_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            for kwargs in [
                dict(batch_size=0),
                dict(start="2024-01-06", end="2024-01-07"),
            ]:
                with self.assertRaises(ValueError):
                    capture(Path(temporary), execute=fake_execute, **kwargs)
