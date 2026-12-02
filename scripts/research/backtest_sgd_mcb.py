"""Supplement the frozen factor study with dated SGD SORA curve inputs.

Research model only. No orders, prior artifact edits or automatic qualification
of actual execution, historical point-in-time prices, CSA terms or causality.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market.fx_swap_event_study import bh_adjust, local_basis_bp
from backend.market.fx_swap_factors import FAMILIES, features, rows, signal_dates
from backend.market.fx_swap_sgd_curve import SgdCurveMarket, digest, load_archive
from backend.settings import ROOT, SOURCE_ROOT
from scripts.research.backtest_fx_swap_factors import (
    PERIODS,
    SCENARIOS,
    bootstrap_tests,
    evaluate,
    export,
    market_from_archive,
    train_direction,
)
from scripts.research.run_fx_swap_study import backtest_snapshot


def validate_old_results(path):
    result = json.loads(path.read_text())
    for name, value in result["inputs_sha256"].items():
        if digest(Path(name)) != value:
            raise ValueError("Original input differs: " + name)
    for name, value in result["code_sha256"].items():
        if digest(SOURCE_ROOT / name) != value:
            raise ValueError("Original code differs: " + name)
    for row in result["files"]:
        if digest(path.parent / row["file"]) != row["sha256"]:
            raise ValueError("Original factor output differs: " + row["file"])
    return result


def baseline_results(old, daily_path):
    daily = defaultdict(list)
    for row in rows(daily_path):
        if (
            row["period"] != "training"
            and row["spread_multiplier"] == "1"
            and row["stub_shift_bp"] == "0"
        ):
            daily[row["period"], row["strategy"]].append(
                dict(
                    day=row["day"],
                    net_nav_usd=(
                        float(row["net_nav_usd"]) if row["net_nav_usd"] else None
                    ),
                )
            )
    result = defaultdict(dict)
    for summary in old["summary"]:
        if summary["spread_multiplier"] == 1 and summary["stub_shift_bp"] == 0:
            key = summary["period"], summary["strategy"]
            result[key[0]][key[1]] = dict(summary=summary, daily=daily[key])
    return result


def run(directory, evidence, curves, original, output):
    frozen, reason = backtest_snapshot(directory / "report.json")
    if frozen is None:
        raise ValueError("Original monetary snapshot invalid: " + str(reason))
    old = validate_old_results(original)
    book, manifest = load_archive(curves)
    data, _ = features(directory, evidence)
    current = [r for r in data if r["pair"] == "USD/SGD"]
    if {r["day"] for r in current} != set(book.nodes):
        raise ValueError(
            "SGD curve must cover every requested banking day; no sample pruning"
        )
    base = market_from_archive(directory)
    market = SgdCurveMarket(base.quotes, base.date_overrides, book)
    matched = []
    for row in current:
        near, far, source = market.dates("USD/SGD", row["day"])
        interval = book.interval(row["day"], near, far)
        matched.append(
            dict(
                day=row["day"],
                near=near,
                far=far,
                date_source=source,
                curve_1W_rate_pct=interval["simple_rate"] * 100,
                near_df=interval["near"]["df"],
                far_df=interval["far"]["df"],
                actual_days=interval["days"],
                day_count="ACT/365F",
                near_interpolated=interval["near"]["interpolated"],
                far_interpolated=interval["far"]["interpolated"],
                source="YCSW0527 Index current-vintage historical analytics",
            )
        )
        diagnostic = dict(local_funding_basis_bp=None, basis_gap=None)
        try:
            context = market.context("USD/SGD", row["day"])
            diagnostic["local_funding_basis_bp"] = local_basis_bp(
                "USD/SGD",
                context["spot"],
                (context["points_bid"] + context["points_ask"]) / 2,
                context["usd_rate"] * 100,
                interval["simple_rate"] * 100,
                near,
                far,
            )
        except ValueError as exc:
            diagnostic["basis_gap"] = str(exc)
        matched[-1].update(diagnostic)
    export(output / "matched-rates.csv", matched)
    family = next(r for r in FAMILIES if r["id"] == "SGD_MCB")
    signals = signal_dates(family, current, None)
    plus = evaluate(market, family, signals, 1, "2020-01-01", "2023-12-31")
    minus = evaluate(market, family, signals, -1, "2020-01-01", "2023-12-31")
    training = train_direction(plus, minus)
    groups = {
        name: []
        for name in (
            "summary",
            "trades",
            "daily",
            "monthly",
            "contracts",
            "ledger",
            "gaps",
            "skipped",
        )
    }

    def append(result, context):
        groups["summary"].append(dict(context, **result["summary"]))
        for name in ("trades", "daily", "contracts", "ledger", "gaps", "skipped"):
            groups[name].extend(dict(context, **row) for row in result[name])
        months = defaultdict(list)
        for row in result["daily"]:
            months[row["day"][:7]].append(row)
        for month, values in months.items():
            groups["monthly"].append(
                dict(
                    context,
                    month=month,
                    net_pnl_usd=(
                        sum(r["net_daily_pnl_usd"] for r in values)
                        if all(r["net_daily_pnl_usd"] is not None for r in values)
                        else None
                    ),
                )
            )
        summary = result["summary"]
        if (
            summary["complete_nav"]
            and not summary["open_trades"]
            and not summary["blocked_after_entry"]
        ):
            if abs(summary["total_net_pnl_usd"] - summary["closed_net_pnl_usd"]) > 1e-5:
                raise ValueError("SGD NAV/closed-trade reconciliation failed")

    for direction, result in ((1, plus), (-1, minus)):
        append(
            result,
            dict(
                strategy="SGD_MCB",
                period="training",
                direction=direction,
                spread_multiplier=1,
                stub_shift_bp=0,
            ),
        )
    joint = baseline_results(old, original.parent / "daily.csv")
    if training["direction"] is not None:
        for period, start, end in PERIODS:
            for spread, shift in SCENARIOS:
                result = evaluate(
                    market,
                    family,
                    signals,
                    training["direction"],
                    start,
                    end,
                    spread,
                    shift,
                )
                append(
                    result,
                    dict(
                        strategy="SGD_MCB",
                        period=period,
                        direction=training["direction"],
                        spread_multiplier=spread,
                        stub_shift_bp=shift,
                    ),
                )
                if spread == 1 and shift == 0:
                    joint[period]["SGD_MCB"] = result
    tests = [
        dict(period=period, **row)
        for period, results in joint.items()
        for row in bootstrap_tests(results)
    ]
    estimated = [r for r in tests if r["status"] == "estimated"]
    for row, q in zip(
        estimated, bh_adjust([r["p_positive"] for r in estimated]), strict=True
    ):
        row["fdr_q"] = q
    reasons = []
    if not training["train_edge_positive"]:
        reasons.append("no_positive_complete_training_edge")
    for period, _, _ in PERIODS:
        base_result = next(
            (
                r
                for r in groups["summary"]
                if r["period"] == period
                and r["spread_multiplier"] == 1
                and r["stub_shift_bp"] == 0
            ),
            None,
        )
        test = next(
            (
                r
                for r in estimated
                if r["period"] == period and r["strategy"] == "SGD_MCB"
            ),
            None,
        )
        if (
            base_result is None
            or not base_result["complete_nav"]
            or base_result["rejected_entries"]
            or base_result["blocked_after_entry"]
            or base_result["closed_trades"] < 8
            or base_result["total_net_pnl_usd"] <= 0
        ):
            reasons.append(period + ":incomplete_sparse_or_nonpositive_net")
        if test is None or test["fdr_q"] > 0.05 or test["ci95_mean_daily_usd"][0] <= 0:
            reasons.append(period + ":bootstrap_FDR_not_passed")
    stresses = [r for r in groups["summary"] if r["period"] != "training"]
    if len(stresses) != 18 or any(
        r["total_net_pnl_usd"] is None or r["total_net_pnl_usd"] <= 0 for r in stresses
    ):
        reasons.append("not_positive_in_all_fixed_cost_stresses")
    for name, content in groups.items():
        export(output / (name + ".csv"), content)
    export(output / "joint-bootstrap.csv", tests)
    direction = training["direction"]
    return dict(
        created_at_taipei=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        training=training,
        direction_role=(
            "positive_training_edge_candidate"
            if training["train_edge_positive"]
            else "diagnostic_only_no_positive_training_edge"
        ),
        summary=groups["summary"],
        tests=tests,
        model_opportunity_passed=not reasons,
        reasons=reasons,
        selected_cashflows=(
            dict(
                near_receive="USD",
                near_deliver="SGD",
                far_receive="SGD",
                far_deliver="USD",
            )
            if direction == 1
            else (
                dict(
                    near_receive="SGD",
                    near_deliver="USD",
                    far_receive="USD",
                    far_deliver="SGD",
                )
                if direction == -1
                else None
            )
        ),
        curve_coverage=dict(
            dates=len(book.nodes),
            first=min(book.nodes),
            last=max(book.nodes),
            near_far_interpolated=sum(
                r["near_interpolated"] or r["far_interpolated"] for r in matched
            ),
        ),
        assumptions=dict(
            horizon=5,
            notional_usd=1e6,
            capital_usd=1e7,
            training="2020-2023",
            later_periods=PERIODS,
            quote_fill="none",
            dealer_fill="assumed_full_bid_ask",
            costs="swap_points_bid_ask_only;funding_and_roll_already_in_cash_accounts",
            curve_scope=manifest["historical_scope"],
            funding_model="matched_1W_curve_rate_used_as_flat_cash_and_discount_proxy_not_full_CSA_valuation",
            MCB_calendar="14_calendar_day_rule_2008_08_28_anchor_not_verified_period_archive",
            selection="original_rule_no_new_threshold_or_test_direction_refit",
            FDR_family="joint_8_base_plus_2_EUR_increments_per_period_if_SGD_training_complete",
            out_of_sample="exploratory_already_seen_later_data",
            actual_execution_verified=False,
            actual_CSA_verified=False,
            causal_verified=False,
        ),
        original_report_sha256=frozen["source_report_sha256"],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, default=ROOT / "docs/research/fx-swap-five-pairs"
    )
    parser.add_argument(
        "--evidence",
        type=Path,
        default=SOURCE_ROOT / ".runtime/logs/fx-factor-opportunities/evidence",
    )
    parser.add_argument(
        "--curves", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-sgd1w/history"
    )
    parser.add_argument(
        "--original",
        type=Path,
        default=SOURCE_ROOT
        / ".runtime/logs/fx-factor-opportunities/results/results.json",
    )
    parser.add_argument(
        "--output", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-sgd1w/results"
    )
    args = parser.parse_args(argv)
    if not args.output.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error("Outputs must remain in .runtime")
    args.output.mkdir(parents=True, exist_ok=True)
    inputs = [args.original, args.curves / "manifest.json"]
    before = {str(p): digest(p) for p in inputs}
    code = {
        name: digest(SOURCE_ROOT / name)
        for name in (
            "backend/market/fx_swap_sgd_curve.py",
            "backend/market/fx_swap_curves.py",
            "backend/market/fx_swap_verification.py",
            "scripts/research/backtest_sgd_mcb.py",
        )
    }
    result = run(args.directory, args.evidence, args.curves, args.original, args.output)
    if before != {str(p): digest(p) for p in inputs}:
        raise ValueError("Inputs changed during SGD run")
    validate_old_results(args.original)
    load_archive(args.curves)
    if code != {name: digest(SOURCE_ROOT / name) for name in code}:
        raise ValueError("Source code changed during SGD run")
    result.update(
        inputs_sha256=before,
        code_sha256=code,
        files=[dict(file=p.name, sha256=digest(p)) for p in args.output.glob("*.csv")],
        packages={
            name: importlib.metadata.version(name) for name in ("numpy", "QuantLib")
        },
    )
    (args.output / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    )
    print(
        json.dumps(
            dict(
                output=str(args.output),
                training=result["training"],
                passed=result["model_opportunity_passed"],
                reasons=result["reasons"],
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
