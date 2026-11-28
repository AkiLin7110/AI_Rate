"""Evidence scope, native errors and financed-ledger boundaries."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from backend.market import fx_swap_verification as verify


class LedgerTests(unittest.TestCase):
    def record(self):
        return dict(
            trade_id="synthetic-only",
            pair="EUR/USD",
            near_date="2026-01-02",
            far_date="2026-04-02",
            valuation_at="2026-04-01T16:00:00+00:00",
            market_available_at="2026-04-01T15:59:00+00:00",
            spot=1,
            base_cash=102,
            quote_cash=-104,
            far_base=-102,
            far_quote=104,
            base_df=1,
            quote_df=1,
            curve_maturity_date="2026-04-02",
            curve_valuation_date="2026-04-01",
            costs_quote=0,
            **{
                k: "synthetic-fixture"
                for k in (
                    "execution_source",
                    "csa_source",
                    "curve_source",
                    "funding_source",
                    "cost_source",
                )
            },
        )

    def test_financed_cip_package_and_costs_never_imply_verified_execution(self):
        r = self.record()
        marked = verify.ledger_mark(r)
        self.assertEqual(marked["net_pv_quote"], 0)
        self.assertEqual(marked["report_currency"], "USD")
        self.assertFalse(marked["execution_verified"])
        self.assertFalse(marked["profitable_strategy_established"])
        self.assertEqual(verify.ledger_mark(dict(r, costs_quote=2))["net_pv_quote"], -2)

    def test_missing_cash_or_cost_evidence_stays_null(self):
        for key in ("base_cash", "costs_quote", "cost_source", "pair"):
            r = self.record()
            del r[key]
            result = verify.ledger_mark(r)
            self.assertIsNone(result["net_pv_quote"])
            self.assertIn(key, result["missing"])

    def test_future_unknown_timezone_and_settled_or_unfunded_ledgers_rejected(self):
        for change in [
            dict(market_available_at="2026-04-01T16:01:00+00:00"),
            dict(valuation_at="2026-04-01T16:00:00"),
            dict(near_date="2026-04-02"),
            dict(far_date="2026-04-01"),
            dict(base_df=float("nan")),
            dict(pair="USD/JPY"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify.ledger_mark(dict(self.record(), **change))


@unittest.skipUnless(
    importlib.util.find_spec("QuantLib"), "Optional QuantLib is absent"
)
class DateEvidenceTests(unittest.TestCase):
    def receipt(self, day="2026-06-29"):
        return dict(
            operation="reference_override",
            parameters=dict(
                overrides=[dict(fieldId="REFERENCE_DATE", value=day.replace("-", ""))]
            ),
            response=dict(
                rows=[
                    dict(
                        security="EUR Curncy",
                        fields=dict(SETTLE_DT="2026-07-01"),
                        errors=[],
                    ),
                    dict(
                        security="EUR1W Curncy",
                        fields=dict(SETTLE_DT="2026-07-08"),
                        errors=[],
                    ),
                ]
            ),
        )

    def test_historical_reference_calculation_is_not_archive_or_complete_universe(self):
        rows, errors = verify.date_rows(self.receipt(), "2026-06-29")
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 14)
        self.assertFalse(rows[0]["archived_historical"])
        self.assertTrue(rows[0]["matches_model"])

    def test_current_or_different_override_and_duplicate_response_rejected(self):
        receipt = self.receipt()
        with self.assertRaises(ValueError):
            verify.date_rows(receipt, "2026-06-30")
        receipt["parameters"]["overrides"] = []
        with self.assertRaises(ValueError):
            verify.date_rows(receipt, "2026-06-29")
        receipt = self.receipt()
        receipt["response"]["rows"].append(receipt["response"]["rows"][0])
        with self.assertRaises(ValueError):
            verify.date_rows(receipt, "2026-06-29")

    def test_native_error_cannot_pass_even_when_it_contains_a_date(self):
        receipt = self.receipt()
        receipt["response"]["rows"][1]["errors"] = ["NOT_APPLICABLE_TO_HIST_DATA"]
        rows, errors = verify.date_rows(receipt, "2026-06-29")
        self.assertFalse(rows)
        self.assertEqual(len(errors), 15)


class ReceiptTests(unittest.TestCase):
    def test_historical_curve_nodes_allow_negative_rates_and_df_above_one(self):
        receipt = dict(
            operation="reference_override",
            parameters=dict(
                securities=["YCSW0514 Index"],
                fields=["INTEREST_RATE_CURVE_ANALYTICS"],
                overrides=[dict(fieldId="REFERENCE_DATE", value="20200316")],
            ),
            response=dict(messages=["""security = "YCSW0514 Index"
fieldData = {
 INTEREST_RATE_CURVE_ANALYTICS = {
 TERM = "1D"
 DATE = 2020-03-17
 ZERO RATE = -0.005
 DISCOUNT FACTOR = 1.0001
 }
}"""]),
        )
        rows = verify.curve_nodes(receipt)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["discount_factor"], 1.0001)
        receipt["response"]["messages"][0] = receipt["response"]["messages"][0].replace(
            "2020-03-17", "2026-03-17"
        )
        with self.assertRaisesRegex(ValueError, "override"):
            verify.curve_nodes(receipt)

    def test_retry_and_resume_preserve_parameters_and_failed_attempts(self):
        calls = []

        def execute(operation, config, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("transport timeout")
            return dict(ok=True, messages=["native response"], rows=[])

        params = dict(
            securities=["EUR Curncy"],
            fields=["SETTLE_DT"],
            overrides=[dict(fieldId="REFERENCE_DATE", value="20200316")],
        )
        with tempfile.TemporaryDirectory() as folder:
            r = verify.capture_request(
                Path(folder), "test", "reference_override", params, execute
            )
            verify.capture_request(
                Path(folder), "test", "reference_override", params, execute
            )
            self.assertEqual(len(calls), 2)
            self.assertEqual([a["transport"] for a in r["attempts"]], ["error", "ok"])
            for c in calls:
                self.assertEqual(c["overrides"], params["overrides"])

    def test_empty_evidence_does_not_claim_verified_data_or_returns(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            r = verify.build_verification(root / "quotes.sqlite3", root, {})
            self.assertFalse(r["data_verified"])
            self.assertFalse(r["net_trade_established"])
            self.assertFalse(r["causal_explanation_established"])
            self.assertIsNone(r["net_pnl"])
            self.assertTrue(all(row["data_status"] == "未核實" for row in r["matrix"]))
            (root / "internal-records.json").write_text(
                json.dumps(dict(user_reported_absent=True))
            )
            second = verify.build_verification(root / "quotes.sqlite3", root, {})
            costs = next(row for row in second["matrix"] if row["item"] == "成交與成本")
            self.assertIn("使用者尚無可提供", costs["evidence"])
            self.assertTrue(second["evidence_artifacts"][0]["sha256"])

    def test_signed_contracts_do_not_imply_verified_terms_execution_or_profit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            signed = dict(
                isda_signed=True,
                csa_signed=True,
                source="user_confirmation",
                csa_terms_verified=False,
            )
            (root / "contract-status.json").write_text(json.dumps(signed))
            report = verify.build_verification(root / "quotes.sqlite3", root, {})
            row = next(r for r in report["matrix"] if r["item"] == "ISDA／CSA")
            self.assertEqual(row["data_status"], "已確認簽署；條款待核實")
            self.assertEqual(report["contract_status"], signed)
            self.assertFalse(report["data_verified"])
            self.assertFalse(report["net_trade_established"])
            self.assertFalse(report["causal_explanation_established"])
            self.assertIsNone(report["net_pnl"])


if __name__ == "__main__":
    unittest.main()
