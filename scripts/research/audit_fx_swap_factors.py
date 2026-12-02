"""Read-only integrity and independent financial reconciliation of factor outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from backend.market.fx_swap_factors import rows
from backend.settings import SOURCE_ROOT
from scripts.research.backtest_fx_swap_factors import PERIODS
from scripts.research.run_fx_swap_study import backtest_snapshot


def context(row):
    return tuple(
        str(row[k])
        for k in (
            "strategy",
            "period",
            "direction",
            "spread_multiplier",
            "stub_shift_bp",
        )
    )


def audit(root):
    result = json.loads((root / "results.json").read_text())
    counts = defaultdict(int)

    def check(condition, name):
        if not condition:
            raise ValueError("Factor output audit failed: " + name)
        counts[name] += 1

    def close(a, b, name, tolerance=1e-5):
        check(abs(float(a) - float(b)) <= tolerance, name)

    for name, digest in result["inputs_sha256"].items():
        check(
            hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, "input_hash"
        )
    for name, digest in result["code_sha256"].items():
        check(
            hashlib.sha256((SOURCE_ROOT / name).read_bytes()).hexdigest() == digest,
            "code_hash",
        )
    for row in result["files"]:
        check(
            hashlib.sha256((root / row["file"]).read_bytes()).hexdigest()
            == row["sha256"],
            "output_hash",
        )
    report = next(
        Path(p) for p in result["inputs_sha256"] if Path(p).name == "report.json"
    )
    snapshot, reason = backtest_snapshot(report)
    check(snapshot is not None, "old_backtest_snapshot:" + str(reason))
    check(
        snapshot["source_report_sha256"] == result["source_report_sha256"],
        "old_report_hash",
    )
    for row in rows(root / "factors.csv"):
        for observations in json.loads(row["proofs"]).values():
            for proof in observations:
                check(
                    proof["observation_date"] <= proof["available_date"] <= row["day"],
                    "no_future_factor",
                )
        if row["pair"] == "USD/SGD":
            check(row["qualified_1W_curve"] == "False", "SGD_no_curve_substitution")
    grouped = {}
    for filename in ("trades", "daily", "monthly"):
        groups = defaultdict(list)
        for row in rows(root / (filename + ".csv")):
            groups[context(row)].append(row)
        grouped[filename] = groups
    periods = {name: (start, end) for name, start, end in PERIODS}
    periods["training"] = ("2020-01-01", "2023-12-31")
    for key, trades in grouped["trades"].items():
        start, end = periods[key[1]]
        for row in trades:
            check(
                start <= row["entry"] <= row["planned_exit"] <= end, "period_boundary"
            )
            check(row["status"] == "closed_model_closeout", "complete_trade")
            close(
                float(row["gross_pnl_usd"]) - float(row["spread_drag_usd"]),
                row["net_pnl_usd"],
                "gross_cost_net",
            )
    summaries = {context(r): r for r in result["summary"]}
    for key, daily in grouped["daily"].items():
        previous = peak = 1e7
        returns, drawdown = [], 0.0
        for row in daily:
            nav = float(row["net_nav_usd"])
            close(nav - previous, row["net_daily_pnl_usd"], "daily_NAV_difference")
            returns.append(nav / previous - 1)
            peak = max(peak, nav)
            drawdown = min(drawdown, nav / peak - 1)
            previous = nav
        pnl = previous - 1e7
        close(
            pnl,
            sum(float(t["net_pnl_usd"]) for t in grouped["trades"].get(key, [])),
            "NAV_closed_trades",
        )
        close(
            pnl,
            sum(float(m["net_pnl_usd"]) for m in grouped["monthly"].get(key, [])),
            "monthly_NAV",
        )
        if key in summaries:
            summary = summaries[key]
            close(pnl, summary["total_net_pnl_usd"], "summary_NAV")
            close(drawdown * 100, summary["max_drawdown_pct"], "independent_MDD", 1e-10)
            sd = statistics.stdev(returns)
            if sd:
                close(
                    statistics.mean(returns) / sd * math.sqrt(252),
                    summary["daily_nav_sharpe_252"],
                    "independent_Sharpe",
                    1e-10,
                )
            else:
                check(
                    summary["daily_nav_sharpe_252"] is None, "zero_variance_Sharpe_null"
                )
    stresses = defaultdict(list)
    for row in result["summary"]:
        stresses[row["strategy"], row["period"]].append(row)
    for values in stresses.values():
        check(len(values) == 9, "all_fixed_stresses")
        masks = []
        for row in values:
            trades = grouped["trades"].get(context(row), [])
            masks.append([(t["entry"], t["planned_exit"]) for t in trades])
        check(all(m == masks[0] for m in masks), "stress_same_signal_mask")
        for shift in (0, -25, 25):
            values_by_spread = sorted(
                (r for r in values if r["stub_shift_bp"] == shift),
                key=lambda r: r["spread_multiplier"],
            )
            net = [r["total_net_pnl_usd"] for r in values_by_spread]
            check(
                all(a >= b - 1e-5 for a, b in zip(net, net[1:])),
                "wider_spread_no_improved_net",
            )
    check(len(result["candidates"]) == 8, "all_eight_families_accounted")
    return dict(
        status="passed",
        checks=dict(counts),
        qualified_model_opportunities=sum(
            r["model_opportunity_passed"] for r in result["candidates"]
        ),
        scope="model_integrity_only_not_actual_execution_or_causality",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory",
        type=Path,
        default=SOURCE_ROOT / ".runtime/logs/fx-factor-opportunities/results",
    )
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.directory), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
