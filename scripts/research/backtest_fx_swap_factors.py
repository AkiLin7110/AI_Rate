"""Frozen-rule macro-factor opportunity screen, using funded dated FX cashflows.

Research only: prior discoveries used later data; not pristine out of sample.
No orders, no live-trade recommendation, no mutation of old backtest artifacts.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market import fx_swap_backtest as bt
from backend.market.fx_swap_event_study import bh_adjust
from backend.market.fx_swap_factors import (
    FAMILIES,
    features,
    rows,
    signal_dates,
    threshold,
)
from backend.settings import ROOT, SOURCE_ROOT
from scripts.research.run_fx_swap_study import backtest_snapshot

PERIODS = (
    ("discovery_2024_2025", "2024-01-01", "2025-12-31"),
    ("later_diagnostic_2026", "2026-01-01", "2026-11-26"),
)
SCENARIOS = tuple((spread, shift) for spread in (1, 2, 3) for shift in (0, -25, 25))


def export(path, data):
    fields = list(dict.fromkeys(k for row in data for k in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in data:
            writer.writerow(
                {
                    k: (
                        json.dumps(v, ensure_ascii=False)
                        if isinstance(v, (dict, list))
                        else v
                    )
                    for k, v in row.items()
                }
            )


def market_from_archive(directory):
    quotes = defaultdict(dict)
    for row in rows(directory / "backtest-input-quotes.csv"):
        quotes[row["ticker"], row["field"]][row["day"]] = float(row["value"])
    overrides = {
        (r["pair"], r["day"], r["tenor"]): (r["near"], r["far"])
        for r in rows(directory / "backtest-date-overrides.csv")
    }
    return bt.ModelMarket(quotes, overrides)


def eligible_entries(pair, candidates, start, end, horizon=5):
    cal = bt.calendar_for([pair])
    output, busy_until, skipped = [], None, []
    for day in candidates:
        if not start <= day <= end:
            continue
        exit_day = bt.advance(cal, day, horizon)
        if exit_day > end:
            skipped.append(
                dict(
                    day=day,
                    reason="planned_exit_crosses_period_boundary",
                    planned_exit=exit_day,
                )
            )
        elif busy_until is not None and day <= busy_until:
            skipped.append(dict(day=day, reason="one_open_position_per_strategy"))
        else:
            output.append((day, exit_day))
            busy_until = exit_day
    return output, skipped


def evaluate(market, family, candidates, direction, start, end, spread=1, shift=0):
    pair, name = family["pair"], family["id"]
    days = bt.banking_days(bt.calendar_for([pair]), start, end)
    entries, skipped = eligible_entries(pair, candidates, start, end)
    trades, paths, contracts, ledger, gaps = [], {}, [], [], []
    spec = dict(
        strategy=name,
        legs=[(pair, direction)],
        direction_source="2020_2023_common_completed_net_cashflow_comparison_only",
        role="post_selection_macro_factor_exploration",
    )
    for index, (entry, exit_day) in enumerate(entries):
        trade_id = f"{name}_{start[:4]}_d{direction}_s{spread}_b{shift}_{index:04d}"
        trade, path, books, failures = bt.simulate_trade(
            market, spec, entry, exit_day, days, 1e6, spread, shift, trade_id
        )
        trades.append(trade)
        paths[trade_id] = path
        gaps.extend(failures)
        for book in books:
            contracts.extend(dict(trade_id=trade_id, **row) for row in book.contracts)
            ledger.extend(
                dict(trade_id=trade_id, pair=pair, **row) for row in book.ledger
            )
    realized_net = realized_gross = 0.0
    daily = []
    for day in days:
        active = [
            r
            for r in trades
            if r["status"] != "rejected_at_entry"
            and r["entry"] <= day
            and (
                r["status"] == "blocked_after_entry"
                or day <= (r["realized_exit"] or end)
            )
        ]
        marks = [paths[r["trade_id"]].get(day) for r in active]
        valid = all(m is not None for m in marks)
        daily.append(
            dict(
                day=day,
                net_nav_usd=(
                    1e7 + realized_net + sum(m["net_pnl_usd"] for m in marks)
                    if valid
                    else None
                ),
                gross_nav_usd=(
                    1e7 + realized_gross + sum(m["gross_pnl_usd"] for m in marks)
                    if valid
                    else None
                ),
                active_trades=len(active),
                reference_notional_usd=sum(r["reference_notional_usd"] for r in active),
                funded_debt_usd=(
                    sum(m["funded_debt_usd"] for m in marks) if valid else None
                ),
            )
        )
        for trade in active:
            if (
                trade["status"] == "closed_model_closeout"
                and trade["realized_exit"] == day
            ):
                realized_net += trade["net_pnl_usd"]
                realized_gross += trade["gross_pnl_usd"]
    previous_net = previous_gross = 1e7
    for row in daily:
        for prefix, previous in (("net", previous_net), ("gross", previous_gross)):
            nav = row[prefix + "_nav_usd"]
            row[prefix + "_daily_pnl_usd"] = (
                nav - previous if nav is not None and previous is not None else None
            )
        previous_net, previous_gross = row["net_nav_usd"], row["gross_nav_usd"]
    return dict(
        summary=bt.portfolio_metrics(daily, trades, 1e7),
        daily=daily,
        trades=trades,
        contracts=contracts,
        ledger=ledger,
        gaps=gaps,
        skipped=skipped,
    )


def train_direction(plus, minus, minimum=8):
    a, b = plus["trades"], minus["trades"]
    if [r["entry"] for r in a] != [r["entry"] for r in b]:
        raise ValueError("Training direction samples differ")
    complete = [
        (x, y)
        for x, y in zip(a, b, strict=True)
        if x["status"] == y["status"] == "closed_model_closeout"
    ]
    symmetry = all(
        abs(x["gross_pnl_usd"] + y["gross_pnl_usd"]) < 0.01
        and x["net_pnl_usd"] + y["net_pnl_usd"] <= 0.01
        for x, y in complete
    )
    if not symmetry:
        raise ValueError("Direction/funding symmetry or spread-cost invariant failed")
    means = (
        [
            statistics.mean(x["net_pnl_usd"] for x, _ in complete),
            statistics.mean(y["net_pnl_usd"] for _, y in complete),
        ]
        if complete
        else [None, None]
    )
    direction = (
        (1 if means[0] >= means[1] else -1)
        if len(complete) >= minimum and len(complete) == len(a)
        else None
    )
    return dict(
        direction=direction,
        completed_common_trades=len(complete),
        candidate_signals=len(a),
        plus_mean_net_usd=means[0],
        minus_mean_net_usd=means[1],
        train_edge_positive=direction is not None and max(means) > 0,
        status=(
            "ready" if direction is not None else "insufficient_or_incomplete_training"
        ),
        symmetry_passed=symmetry,
    )


def bootstrap_tests(baseline, repetitions=999, block=20):
    import numpy as np

    valid = {
        k: v for k, v in baseline.items() if v["summary"]["complete_nav"] and v["daily"]
    }
    if not valid:
        return []
    common = sorted(
        set.intersection(*[{r["day"] for r in v["daily"]} for v in valid.values()])
    )
    labels, changes = [], []
    for key, value in valid.items():
        lookup = {r["day"]: r["net_nav_usd"] for r in value["daily"]}
        nav = [1e7] + [lookup[d] for d in common]
        labels.append(key)
        changes.append(np.diff(nav))
    if len(common) < 2 * block:
        return [dict(status="blocked", reason="insufficient_common_dates")]
    for filtered in ("EUR_USD_stress", "EUR_relative_liquidity"):
        if filtered in labels and "EUR_ordinary" in labels:
            changes.append(
                changes[labels.index(filtered)] - changes[labels.index("EUR_ordinary")]
            )
            labels.append(filtered + "-minus-baseline")
    values = np.asarray(changes).T
    observed = values.mean(axis=0)
    rng = np.random.default_rng(7110)
    draws = []
    for _ in range(repetitions):
        indexes = []
        while len(indexes) < len(common):
            start = int(rng.integers(0, len(common) - block + 1))
            indexes.extend(range(start, start + block))
        draws.append(values[indexes[: len(common)]].mean(axis=0))
    draws = np.asarray(draws)
    results = []
    for index, key in enumerate(labels):
        null = draws[:, index] - observed[index]
        p = float((1 + (null >= observed[index]).sum()) / (repetitions + 1))
        results.append(
            dict(
                strategy=key,
                status="estimated",
                mean_common_bank_period_pnl_usd=float(observed[index]),
                ci95_mean_daily_usd=np.quantile(
                    draws[:, index], [0.025, 0.975]
                ).tolist(),
                p_positive=p,
                common_dates=len(common),
                common_first=common[0],
                common_last=common[-1],
                block=block,
                draws=repetitions,
                method="joint_20_common_bank_date_block_centered_null_one_sided_exploratory",
            )
        )
    return results


def run(directory, evidence, output):
    frozen, reason = backtest_snapshot(directory / "report.json")
    if frozen is None:
        raise ValueError("Frozen monetary inputs invalid: " + str(reason))
    data, book = features(directory, evidence)
    export(output / "factors.csv", data)
    market = market_from_archive(directory)
    (
        summaries,
        trainings,
        all_trades,
        all_daily,
        contracts,
        ledger,
        gaps,
        skipped,
        tests,
    ) = ([], [], [], [], [], [], [], [], [])
    coverage = {
        series: dict(
            rows=len(values),
            first=min(r.observation_date for r in values),
            last=max(r.observation_date for r in values),
            timing=sorted({r.timing for r in values}),
        )
        for series, values in book.rows.items()
    }
    baselines = defaultdict(dict)
    for family in FAMILIES:
        current = [r for r in data if r["pair"] == family["pair"]]
        cut = threshold(family, current)
        signals = signal_dates(family, current, cut)
        factor_coverage = sum(
            family["factor"] is None or r.get(family["factor"]) is not None
            for r in current
        )
        info = dict(
            family,
            cutoff=cut,
            factor_days=factor_coverage,
            calendar_days=len(current),
            raw_signal_count=len(signals),
        )
        if (
            not all(r["qualified_1W_curve"] for r in current)
            or family["factor"]
            and cut is None
        ):
            trainings.append(
                dict(
                    info,
                    status="blocked",
                    reason=(
                        "missing_qualified_1W_curve"
                        if family["pair"] == "USD/SGD"
                        else "missing_training_factor"
                    ),
                )
            )
            continue
        plus = evaluate(market, family, signals, 1, "2020-01-01", "2023-12-31")
        minus = evaluate(market, family, signals, -1, "2020-01-01", "2023-12-31")
        training = train_direction(plus, minus)
        trainings.append(dict(info, **training))
        for direction, result in ((1, plus), (-1, minus)):
            for kind, target in (("trades", all_trades), ("daily", all_daily)):
                target.extend(
                    dict(
                        r,
                        strategy=family["id"],
                        period="training",
                        direction=direction,
                        spread_multiplier=1,
                        stub_shift_bp=0,
                    )
                    for r in result[kind]
                )
        if training["direction"] is None:
            continue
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
                context = dict(
                    strategy=family["id"],
                    period=period,
                    direction=training["direction"],
                    spread_multiplier=spread,
                    stub_shift_bp=shift,
                )
                summaries.append(
                    dict(
                        context,
                        train_edge_positive=training["train_edge_positive"],
                        **result["summary"],
                    )
                )
                for kind, target in (
                    ("trades", all_trades),
                    ("daily", all_daily),
                    ("contracts", contracts),
                    ("ledger", ledger),
                    ("gaps", gaps),
                    ("skipped", skipped),
                ):
                    target.extend(dict(context, **r) for r in result[kind])
                if spread == 1 and shift == 0:
                    baselines[period][family["id"]] = result
                print(
                    json.dumps(
                        dict(
                            context,
                            net=result["summary"]["total_net_pnl_usd"],
                            trades=result["summary"]["closed_trades"],
                        )
                    ),
                    flush=True,
                )
    for period, results in baselines.items():
        tests.extend(dict(period=period, **r) for r in bootstrap_tests(results))
    estimated = [r for r in tests if r["status"] == "estimated"]
    for row, q in zip(
        estimated, bh_adjust([r["p_positive"] for r in estimated]), strict=True
    ):
        row["fdr_q"] = q
    candidates = []
    for training in trainings:
        key = training["id"]
        reasons = []
        own = [r for r in summaries if r["strategy"] == key]
        if training["status"] != "ready":
            reasons.append(training.get("reason", training["status"]))
        if not training.get("train_edge_positive"):
            reasons.append("no_positive_training_edge")
        for period, _, _ in PERIODS:
            base = next(
                (
                    r
                    for r in own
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
                    if r["strategy"] == key and r["period"] == period
                ),
                None,
            )
            if (
                base is None
                or not base["complete_nav"]
                or base["rejected_entries"]
                or base["blocked_after_entry"]
            ):
                reasons.append(period + ":incomplete")
            elif base["closed_trades"] < 8:
                reasons.append(period + ":fewer_than_8_closed_trades")
            elif base["total_net_pnl_usd"] <= 0:
                reasons.append(period + ":nonpositive_net_PnL")
            if (
                test is None
                or test["fdr_q"] > 0.05
                or test["ci95_mean_daily_usd"][0] <= 0
            ):
                reasons.append(period + ":bootstrap_FDR_not_passed")
        if any(
            r["total_net_pnl_usd"] is None or r["total_net_pnl_usd"] <= 0 for r in own
        ):
            reasons.append("not_positive_in_all_spread_and_stub_stresses")
        if key in ("EUR_USD_stress", "EUR_relative_liquidity"):
            increments = [
                r for r in estimated if r["strategy"] == key + "-minus-baseline"
            ]
            if len(increments) != 2 or any(
                r["fdr_q"] > 0.05 or r["ci95_mean_daily_usd"][0] <= 0
                for r in increments
            ):
                reasons.append("factor_increment_not_proven")
        if key == "AUD_issue":
            reasons.append("partial_surviving_issuance_universe_no_signed_FX_hedges")
        candidates.append(
            dict(
                strategy=key,
                model_opportunity_passed=not reasons,
                reasons=reasons,
                actual_execution_verified=False,
            )
        )
    monthly = defaultdict(list)
    for row in all_daily:
        monthly[
            (
                row["strategy"],
                row["period"],
                row["direction"],
                row["spread_multiplier"],
                row["stub_shift_bp"],
                row["day"][:7],
            )
        ].append(row)
    monthly_rows = []
    for (
        strategy,
        period,
        direction,
        spread,
        shift,
        month,
    ), daily_rows in monthly.items():
        monthly_rows.append(
            dict(
                strategy=strategy,
                period=period,
                direction=direction,
                spread_multiplier=spread,
                stub_shift_bp=shift,
                month=month,
                net_pnl_usd=(
                    sum(r["net_daily_pnl_usd"] for r in daily_rows)
                    if all(r["net_daily_pnl_usd"] is not None for r in daily_rows)
                    else None
                ),
                gross_pnl_usd=(
                    sum(r["gross_daily_pnl_usd"] for r in daily_rows)
                    if all(r["gross_daily_pnl_usd"] is not None for r in daily_rows)
                    else None
                ),
            )
        )
    for name, content in [
        ("monthly", monthly_rows),
        ("summary", summaries),
        ("training", trainings),
        ("trades", all_trades),
        ("daily", all_daily),
        ("contracts", contracts),
        ("ledger", ledger),
        ("gaps", gaps),
        ("skipped", skipped),
        ("bootstrap", tests),
    ]:
        export(output / (name + ".csv"), content)
    return dict(
        created_at_taipei=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        families=list(FAMILIES),
        training=trainings,
        summary=summaries,
        tests=tests,
        candidates=candidates,
        coverage=coverage,
        assumptions=dict(
            horizon=5,
            train="2020-2023",
            discovery="2024-2025",
            later="2026_already_seen_not_pristine_OOS",
            capital_usd=1e7,
            notional_usd=1e6,
            costs="swap_points_bid_ask_only;funding_and_roll_in_cashflows;spot_extra_fees_capital_IM_excluded",
            timing="current_vintage_conservative_release_rules_not_verified_point_in_time",
            one_open_position=True,
            period_boundary="omit_entry_if_planned_exit_exceeds_period",
            scenarios=list(SCENARIOS),
            factor_selection="fixed_8_families_train_quantiles_and_two_directions_only;no_test_refit",
            signal_clock="daily_close_assumed_next_available_snapshot_no_intraday_quote_timestamps",
            no_orders=True,
        ),
        gaps=dict(
            gbp_market_GC_repo_rate="unavailable_BoE_STR_quantity_is_different",
            aud_net_offshore_and_actual_super_hedges="unavailable;binary_partial_issuance_only",
            nzd_net_offshore_minus_kauri="not_acquired;D10_net_FX_accounting_not_a_substitute",
            sgd_qualified_1W_curve="unavailable_no_1M_replacement",
        ),
        source_report_sha256=frozen["source_report_sha256"],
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
        "--output",
        type=Path,
        default=SOURCE_ROOT / ".runtime/logs/fx-factor-opportunities/results",
    )
    args = parser.parse_args(argv)
    if not args.output.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error("Outputs must remain ignored")
    args.output.mkdir(parents=True, exist_ok=True)
    inputs = [
        args.directory / n
        for n in (
            "backtest.json",
            "report.json",
            "backtest-input-quotes.csv",
            "backtest-date-overrides.csv",
            "panel.csv",
            "nzd-daily.csv",
            "nzd-monthly.csv",
            "aud-events.csv",
            "boe-sales-operations.csv",
            "mas-bills.csv",
        )
    ]
    inputs += [
        args.evidence / n
        for n in (
            "official-factors.csv",
            "normalized-inputs.json",
            "boe-sonia-bankrate.json",
        )
    ]
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    result = run(args.directory, args.evidence, args.output)
    assert before == {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs
    }, "Inputs changed during run"
    result.update(
        inputs_sha256=before,
        inputs_unchanged=True,
        code_sha256={
            n: hashlib.sha256((SOURCE_ROOT / n).read_bytes()).hexdigest()
            for n in (
                "backend/market/fx_swap_factors.py",
                "scripts/research/backtest_fx_swap_factors.py",
                "scripts/research/build_fx_swap_factor_inputs.py",
            )
        },
        packages={n: importlib.metadata.version(n) for n in ("numpy", "QuantLib")},
    )
    result["files"] = [
        dict(file=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        for p in args.output.glob("*.csv")
    ]
    (args.output / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    )
    print(
        json.dumps(
            dict(
                output=str(args.output),
                passed=sum(r["model_opportunity_passed"] for r in result["candidates"]),
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
