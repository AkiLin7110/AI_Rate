"""Independently reconcile the saved SGD curve and funded MCB diagnostics."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path

from backend.market.fx_swap_factors import rows
from backend.market.fx_swap_sgd_curve import digest, load_archive, read_curve_receipt
from backend.settings import SOURCE_ROOT
from scripts.research.backtest_sgd_mcb import validate_old_results


def context(row):
    return tuple(
        str(row[k])
        for k in ("period", "direction", "spread_multiplier", "stub_shift_bp")
    )


def audit(directory, curves):
    result = json.loads((directory / "results.json").read_text())
    counts = defaultdict(int)

    def check(value, name):
        if not value:
            raise ValueError("SGD audit failed: " + name)
        counts[name] += 1

    def close(a, b, name, tolerance=1e-5):
        check(abs(float(a) - float(b)) <= tolerance, name)

    for name, value in result["inputs_sha256"].items():
        check(digest(Path(name)) == value, "input_hash")
    for name, value in result["code_sha256"].items():
        check(digest(SOURCE_ROOT / name) == value, "code_hash")
    for row in result["files"]:
        check(digest(directory / row["file"]) == row["sha256"], "output_hash")
    original = next(
        Path(p)
        for p in result["inputs_sha256"]
        if Path(p).parent.name == "results" and Path(p).name == "results.json"
    )
    validate_old_results(original)
    book, manifest = load_archive(curves)
    matched = rows(directory / "matched-rates.csv")
    check(
        {r["day"] for r in matched} == set(manifest["requested_dates"]),
        "complete_curve_dates",
    )
    for row in matched:
        native = read_curve_receipt(
            curves / "curves" / (row["day"] + ".json.gz"), row["day"]
        )
        near = {n["discount_factor"] for n in native if n["date"] == row["near"]}
        far = {n["discount_factor"] for n in native if n["date"] == row["far"]}
        check(len(near) == len(far) == 1, "exact_native_near_far_nodes")
        near_df, far_df = near.pop(), far.pop()
        days = (date.fromisoformat(row["far"]) - date.fromisoformat(row["near"])).days
        close(
            (near_df / far_df - 1) * 365 / days * 100,
            row["curve_1W_rate_pct"],
            "independent_rate_from_native_DF",
            1e-10,
        )
    direction = result["training"]["direction"]
    if direction in (1, -1):
        expected = (
            dict(
                near_receive="USD",
                near_deliver="SGD",
                far_receive="SGD",
                far_deliver="USD",
            )
            if direction == 1
            else dict(
                near_receive="SGD",
                near_deliver="USD",
                far_receive="USD",
                far_deliver="SGD",
            )
        )
        check(result["selected_cashflows"] == expected, "USD_SGD_direction_labels")
        for row in rows(directory / "contracts.csv"):
            check(
                row["base_currency"] == "USD" and row["quote_currency"] == "SGD",
                "USD_SGD_contract_currencies",
            )
            if row["period"] != "training":
                check(
                    float(row["near_base"]) * direction > 0
                    and float(row["near_quote"]) * direction < 0,
                    "diagnostic_near_cash_signs",
                )
    groups = {}
    for name in ("daily", "trades", "monthly"):
        grouped = defaultdict(list)
        for row in rows(directory / (name + ".csv")):
            grouped[context(row)].append(row)
        groups[name] = grouped
    summaries = {context(r): r for r in result["summary"]}
    for key, daily in groups["daily"].items():
        previous = peak = 1e7
        returns, mdd, month_ends = [], 0, {}
        for row in daily:
            nav = float(row["net_nav_usd"])
            close(nav - previous, row["net_daily_pnl_usd"], "daily_NAV_difference")
            returns.append(nav / previous - 1)
            peak = max(peak, nav)
            mdd = min(mdd, nav / peak - 1)
            previous = nav
            month_ends[row["day"][:7]] = nav
            check(int(row["active_trades"]) <= 1, "one_open_position")
        pnl = previous - 1e7
        trades = groups["trades"].get(key, [])
        check(
            all(t["status"] == "closed_model_closeout" for t in trades),
            "complete_trade_paths",
        )
        for trade in trades:
            close(
                float(trade["gross_pnl_usd"]) - float(trade["spread_drag_usd"]),
                trade["net_pnl_usd"],
                "gross_cost_net",
            )
        close(pnl, sum(float(t["net_pnl_usd"]) for t in trades), "NAV_closed_trades")
        close(pnl, summaries[key]["total_net_pnl_usd"], "summary_NAV")
        close(mdd * 100, summaries[key]["max_drawdown_pct"], "independent_MDD", 1e-10)
        sd = statistics.stdev(returns)
        if sd:
            close(
                statistics.mean(returns) / sd * math.sqrt(252),
                summaries[key]["daily_nav_sharpe_252"],
                "independent_Sharpe",
                1e-10,
            )
        monthly = {r["month"]: r for r in groups["monthly"][key]}
        previous = 1e7
        for month, nav in month_ends.items():
            close(
                nav - previous,
                monthly[month]["net_pnl_usd"],
                "monthly_end_NAV_difference",
            )
            previous = nav
    stresses = defaultdict(list)
    for row in result["summary"]:
        if row["period"] != "training":
            stresses[row["period"]].append(row)
    for values in stresses.values():
        check(len(values) == 9, "nine_fixed_stresses")
        masks = [
            [(t["entry"], t["planned_exit"]) for t in groups["trades"][context(r)]]
            for r in values
        ]
        check(all(m == masks[0] for m in masks), "same_signal_mask")
        for shift in (0, -25, 25):
            ordered = sorted(
                (r for r in values if r["stub_shift_bp"] == shift),
                key=lambda r: r["spread_multiplier"],
            )
            net = [r["total_net_pnl_usd"] for r in ordered]
            check(
                all(a >= b - 1e-5 for a, b in zip(net, net[1:])),
                "wider_spread_no_improved_net",
            )
    tests = [t for t in result["tests"] if t["status"] == "estimated"]
    check(len(tests) == 20, "twenty_joint_FDR_tests")
    order = sorted(range(len(tests)), key=lambda i: tests[i]["p_positive"])
    q = 1.0
    for rank in range(len(order), 0, -1):
        item = tests[order[rank - 1]]
        q = min(q, item["p_positive"] * len(order) / rank)
        close(q, item["fdr_q"], "independent_BH_FDR", 1e-12)
    if not result["training"]["train_edge_positive"]:
        check(
            not result["model_opportunity_passed"]
            and result["direction_role"] == "diagnostic_only_no_positive_training_edge",
            "negative_training_gate",
        )
    return dict(
        status="passed",
        counts=dict(counts),
        curves=len(book.nodes),
        scope="model_and_archive_integrity_only_not_execution_CSA_or_causality",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-sgd1w/results"
    )
    parser.add_argument(
        "--curves", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-sgd1w/history"
    )
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.directory, args.curves), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
