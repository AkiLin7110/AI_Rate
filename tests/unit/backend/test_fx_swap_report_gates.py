"""Report evidence must match the calculation and never rewrite its statistics."""

from tests.support.database_sandbox import ensure_test_database

ensure_test_database()

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.research import run_fx_swap_study as report
from scripts.research import verify_fx_swap as verification


def source_report():
    return dict(
        created_at_taipei="2026-11-28T10:00:00+08:00",
        requested_start="2020-01-01",
        requested_end="2026-11-26",
        study=dict(results=[], currency_contrasts=[]),
        summary=[],
        panel_coverage=[],
        replicated_candidates=[],
        panel_audit=dict(model_dates=24382),
        gates=[
            dict(
                item="歷史 near/far value dates", status="blocked", reason="model dates"
            ),
            dict(
                item="同到期 OIS／CSA 折現曲線",
                status="model_only",
                reason="approximation",
            ),
        ],
        methodology=[],
        performance=dict(net_pnl=None),
    )


class GateReportTests(unittest.TestCase):
    def write_snapshot(self, root):
        payload = source_report()
        source = root / "report.json"
        source.write_text(json.dumps(payload))
        snapshot = dict(
            source_report_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            created_at="2026-11-28T11:00:00+08:00",
            date_comparison=dict(
                errors=[],
                rows=[
                    dict(
                        pair="EUR/USD",
                        day="2026-06-26",
                        tenor="1W",
                        near="2026-06-30",
                        far="2026-07-07",
                        matches_model=True,
                    ),
                    dict(
                        pair="EUR/USD",
                        day="2026-11-27",
                        tenor="1M",
                        near="2026-12-01",
                        far="2027-01-04",
                        matches_model=True,
                    ),
                ],
            ),
            curve_samples=dict(rows=[dict(security="synthetic-only")]),
            contract_status=dict(
                isda_signed=True, csa_signed=True, csa_terms_verified=False
            ),
        )
        (root / "verification.json").write_text(json.dumps(snapshot))
        return payload, source.read_bytes()

    def test_matched_evidence_updates_same_section_and_preserves_calculation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload, before = self.write_snapshot(root)
            original = json.dumps(payload)
            report.render_report(payload, root / "report.html")
            text = (root / "report.html").read_text()
            self.assertIn("id='verification-gates'", text)
            self.assertIn("已核對2組", text)
            self.assertIn("已簽署；估值條款待核實", text)
            self.assertIn("2026/11/28 11:00（台北）", text)
            self.assertIn("=C2-B2", text)
            self.assertIn("<td>34</td>", text)
            self.assertIn("<td>7</td>", text)
            self.assertIn("並非當年成交存檔", text)
            self.assertEqual((root / "report.json").read_bytes(), before)
            self.assertEqual(json.dumps(payload), original)
            view = json.loads((root / "report.view.json").read_text())
            self.assertFalse(view["calculation_recomputed"])
            self.assertEqual(
                view["source_report_sha256"], hashlib.sha256(before).hexdigest()
            )

    def test_stale_or_invalid_evidence_does_not_promote_status_or_examples(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload, _ = self.write_snapshot(root)
            with (root / "report.json").open("a") as stream:
                stream.write("\n")
            report.render_report(payload, root / "report.html")
            text = (root / "report.html").read_text()
            self.assertIn("版本不一致", text)
            self.assertNotIn("已核對2組", text)
            self.assertNotIn("已簽署；估值條款待核實", text)
            self.assertNotIn("<td>34</td>", text)
            (root / "verification.json").write_text("invalid json")
            report.render_report(payload, root / "report.html")
            self.assertIn("核實回條無法核對", (root / "report.html").read_text())

    def test_verification_command_refreshes_original_page_without_reanalysis(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "report.json"
            source.write_text(json.dumps(source_report()))
            before = source.read_bytes()
            with (
                patch.object(
                    report.study,
                    "event_study",
                    side_effect=AssertionError("No reanalysis"),
                ),
                redirect_stdout(io.StringIO()),
            ):
                result = verification.main(
                    [
                        "report",
                        "--output",
                        str(root),
                        "--database",
                        str(root / "quotes.sqlite3"),
                        "--receipts",
                        str(root / "receipts"),
                    ]
                )
            self.assertEqual(result, 0)
            self.assertTrue((root / "report.html").is_file())
            self.assertTrue((root / "verification.html").is_file())
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(
                report.gate_snapshot(source)[0]["source_report_sha256"],
                hashlib.sha256(before).hexdigest(),
            )


if __name__ == "__main__":
    unittest.main()
