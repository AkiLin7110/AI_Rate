"""Separate, retrospective trigger diagnostics; never changes the frozen study.

All estimated effects are conditional associations, not surprises or trade PnL.
Current-vintage operation files and publication-rule proxies cannot establish
historical execution information or identify an exogenous central-bank shock.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import importlib.metadata
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market.fx_swap_event_study import (
    _ql_date,
    bh_adjust,
    date_hac_fit,
    estimate_contrast,
    joint_calendar,
)
from backend.settings import ROOT, SOURCE_ROOT

CONTROLS = ("d_local_ois", "d_usd_ois", "dollar_return", "vix", "usd_cash_spread")
NUMBERS = (*CONTROLS, "basis", "local_ois", "month_turn", "quarter_turn", "year_turn")
BUCKETS = ("ordinary", "quarter_ex_year", "year_end")
HORIZONS = (1, 3, 5, 10)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value):
    if value in (None, ""):
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite input")
    return result


def bucket(row):
    return (
        "year_end"
        if row["year_turn"]
        else (
            "quarter_ex_year"
            if row["quarter_turn"]
            else "ordinary" if row["month_turn"] else "none"
        )
    )


def load_panel(path):
    rows, seen = [], set()
    for raw in csv_rows(path):
        key = raw["pair"], raw["tenor"], raw["day"]
        if key in seen:
            raise ValueError("Duplicate panel date")
        seen.add(key)
        row = dict(raw, **{k: number(raw[k]) for k in NUMBERS})
        row["bucket"] = bucket(row)
        rows.append(row)
    return rows


def responses(panel, horizon, tenor="1W"):
    """Exact joint-bank target; no next-observation or forward-filled outcome."""
    import QuantLib as ql

    groups = defaultdict(dict)
    for row in panel:
        if row["tenor"] == tenor:
            groups[row["pair"]][row["day"]] = row
    result = []
    for pair, mapping in groups.items():
        cal = joint_calendar(pair)
        for day, row in sorted(mapping.items()):
            if not cal.isBusinessDay(_ql_date(day)):
                continue
            end = cal.advance(_ql_date(day), horizon, ql.Days).ISO()
            past = cal.advance(_ql_date(day), -horizon, ql.Days).ISO()
            if end not in mapping or any(row[k] is None for k in CONTROLS):
                continue
            result.append(
                dict(
                    row,
                    end_day=end,
                    outcome=mapping[end]["basis"] - row["basis"],
                    past_change=(
                        row["basis"] - mapping[past]["basis"]
                        if past in mapping
                        else None
                    ),
                )
            )
    return sorted(result, key=lambda r: (r["day"], r["pair"]))


def episodes(rows, feature):
    """Count nonzero runs separately by currency, never pooled quote rows."""
    total = 0
    for pair in {r["pair"] for r in rows}:
        previous = False
        for row in sorted(
            (r for r in rows if r["pair"] == pair), key=lambda r: r["day"]
        ):
            current = bool(row.get(feature, 0))
            if feature in ("month_turn", "month_pre", "month_post"):
                current = current and row.get("bucket") == "ordinary"
            total += current and not previous
            previous = current
    return total


def regression(rows, features, label, *, contrasts=(), controls=CONTROLS, lag=10):
    """Explicit full-rank events; add only identifiable nuisance controls."""
    import numpy as np

    selected = [
        r for r in rows if all(r.get(k) is not None for k in (*features, *controls))
    ]
    if not selected:
        return [dict(model=label, status="blocked", reason="No complete observations")]
    pairs = sorted({r["pair"] for r in selected})
    names = [f"intercept:{p}" for p in pairs] + list(features)
    x = np.asarray(
        [
            [int(r["pair"] == p) for p in pairs] + [r[k] for k in features]
            for r in selected
        ],
        dtype=float,
    )
    if np.linalg.matrix_rank(x) != len(names):
        return [
            dict(
                model=label,
                status="blocked",
                reason="Event design not identifiable",
                rows=len(selected),
            )
        ]
    used_controls = []
    for key in controls:
        column = np.asarray([r[key] for r in selected], dtype=float)
        sd = column.std()
        if sd < 1e-10:
            continue
        candidate = np.column_stack((x, (column - column.mean()) / sd))
        if np.linalg.matrix_rank(candidate) == len(names) + 1:
            x = candidate
            names.append(key)
            used_controls.append(key)
    dates = sorted({r[k] for r in selected for k in ("day", "end_day")})
    indexes = {day: i for i, day in enumerate(dates)}
    lag = max(lag, max(indexes[r["end_day"]] - indexes[r["day"]] for r in selected))
    try:
        fit = date_hac_fit(
            x, [r["outcome"] for r in selected], [r["day"] for r in selected], lag
        )
    except ValueError as exc:
        return [dict(model=label, status="blocked", reason=str(exc))]
    output = []
    for name, weights in [(k, {k: 1}) for k in features] + list(contrasts):
        estimate = estimate_contrast(fit, [weights.get(k, 0) for k in names])
        count = min(episodes(selected, k) for k in weights)
        output.append(
            dict(
                model=label,
                feature=name,
                status="estimated",
                **estimate,
                event_episodes=count,
                sufficient_episodes=count >= 8,
                rows=len(selected),
                independent_dates=fit["dates"],
                hac_lag=lag,
                first=selected[0]["day"],
                last=selected[-1]["day"],
                controls=used_controls,
                association_only=True,
            )
        )
    return output


def split_rows(rows, split):
    if split == "train":
        return [r for r in rows if r["end_day"] <= "2023-12-31"]
    if split == "later":
        return [r for r in rows if r["day"] >= "2024-01-01"]
    return rows


def eur_buckets(rows, horizon):
    pairs = sorted({r["pair"] for r in rows})
    features = [f"{pair}:{kind}" for pair in pairs for kind in BUCKETS]
    for row in rows:
        row.update(
            {
                key: int(row["pair"] == pair and row["bucket"] == kind)
                for pair in pairs
                for kind in BUCKETS
                for key in [f"{pair}:{kind}"]
            }
        )
    contrasts = [
        (f"EUR:{kind}-ordinary", {f"EUR/USD:{kind}": 1, "EUR/USD:ordinary": -1})
        for kind in ("quarter_ex_year", "year_end")
    ]
    output = []
    for split in ("all", "train", "later"):
        fitted = regression(
            split_rows(rows, split),
            features,
            f"EUR_bucket_h{horizon}_{split}",
            contrasts=contrasts,
        )
        output.extend(
            r
            for r in fitted
            if r["status"] != "estimated" or r["feature"].startswith("EUR")
        )
    return output


def gbp_regimes(rows, horizon):
    rows = [dict(r) for r in rows if r["pair"] == "GBP/USD"]
    output = []
    for year in range(2020, 2027):
        for half in (None, 1, 2):
            start = f"{year}-{'01' if half != 2 else '07'}-01"
            end = f"{year}-{'06-30' if half == 1 else '12-31'}"
            selected = [r for r in rows if start <= r["day"] and r["end_day"] <= end]
            output.extend(
                regression(
                    selected,
                    ["month_turn"],
                    f"GBP_h{horizon}_{year}_{half or 'year'}",
                    controls=(*CONTROLS, "quarter_turn", "year_turn"),
                )
            )
    for scenario in (
        "all",
        "exclude_LDI",
        "exclude_COVID",
        "with_sonia_spread",
        "APF_window_no_cash",
        "with_APF_cash",
    ):
        selected = [
            dict(r)
            for r in rows
            if not (
                scenario == "exclude_LDI"
                and r["day"] <= "2022-10-31"
                and r["end_day"] >= "2022-09-01"
                or scenario == "exclude_COVID"
                and r["day"] <= "2020-03-31"
                and r["end_day"] >= "2020-03-01"
            )
        ]
        for r in selected:
            r.update(
                month_pre=r["month_turn"] * (r["day"] < "2024-01-01"),
                month_post=r["month_turn"] * (r["day"] >= "2024-01-01"),
                post=int(r["day"] >= "2024-01-01"),
            )
            r["quarter_post"] = r["quarter_turn"] * r["post"]
            r["year_post"] = r["year_turn"] * r["post"]
        selected = [r for r in selected if not r["day"] < "2024-01-01" <= r["end_day"]]
        controls = (
            *CONTROLS,
            "quarter_turn",
            "year_turn",
            "post",
            "quarter_post",
            "year_post",
        )
        if scenario == "with_sonia_spread":
            controls += ("known_sonia_minus_bankrate_bp",)
        if scenario in ("with_APF_cash", "APF_window_no_cash"):
            if scenario == "with_APF_cash":
                controls += ("boe_cash_bn",)
            selected = [r for r in selected if "2022-11-01" <= r["day"] <= "2026-09-17"]
        output.extend(
            regression(
                selected,
                ["month_pre", "month_post"],
                f"GBP_regime_h{horizon}_{scenario}",
                contrasts=[("post-minus-pre", {"month_post": 1, "month_pre": -1})],
                controls=controls,
            )
        )
    return output


def mapped_pulses(rows, events, date_key, value_key, *, publication=False):
    dates = sorted({r["day"] for r in rows})
    if not dates:
        return {}, dict(aligned_events=0, missing=len(events))
    pulses = defaultdict(float)
    missing = aligned = 0
    for event in events:
        value = number(event.get(value_key))
        day = event.get(date_key, "")[:10]
        if not day or value is None:
            missing += 1
            continue
        # Dates before this sample never migrate into its first observation.
        if day < dates[0] or day > dates[-1]:
            continue
        target = next((d for d in dates if d > day or (publication and d == day)), None)
        if target:
            pulses[target] += value
            aligned += 1
    return dict(pulses), dict(aligned_events=aligned, missing=missing)


def alignment_rows(panel, pair, tenor="1W"):
    """Event date cannot depend on availability of future outcome/controls."""
    cal = joint_calendar(pair)
    return [
        r
        for r in panel
        if r["pair"] == pair
        and r["tenor"] == tenor
        and cal.isBusinessDay(_ql_date(r["day"]))
    ]


def known_srf_cash_events(events):
    return [
        dict(
            row,
            effective_known_cash_day=max(
                row["cash_date"], row["conservative_available_at"][:10]
            ),
        )
        for row in events
    ]


def covered_event_days(rows, known, unknown):
    def targets(days):
        return set(
            mapped_pulses(
                rows,
                [dict(day=d, value=1) for d in days],
                "day",
                "value",
                publication=True,
            )[0]
        )

    return targets(known) - targets(unknown)


def sgd_calendar_features(row):
    """Rule-derived MCB phase, not a verified historical period archive."""
    import QuantLib as ql

    day = date.fromisoformat(row["day"])
    phase = (day - date(2008, 8, 28)).days % 14
    sg, us = ql.Singapore(), ql.UnitedStates(ql.UnitedStates.Settlement)
    near, far = date.fromisoformat(row["near"]), date.fromisoformat(row["far"])
    days = [near + timedelta(days=i) for i in range((far - near).days)]
    return dict(
        **{f"weekday_{i}": int(day.weekday() == i) for i in range(1, 5)},
        mcb_last2=int(phase >= 12),
        mcb_shift7_placebo=int((phase + 7) % 14 >= 12),
        sg_holiday_weekdays=sum(
            d.weekday() < 5 and not sg.isBusinessDay(_ql_date(d.isoformat()))
            for d in days
        ),
        us_holiday_weekdays=sum(
            d.weekday() < 5 and not us.isBusinessDay(_ql_date(d.isoformat()))
            for d in days
        ),
        contract_calendar_days=(far - near).days,
        calendar_month_last5=int(
            day.day >= calendar.monthrange(day.year, day.month)[1] - 4
        ),
    )


def srf_coverage(directory):
    """Parse explicit zeros and unknown allocations from the archived source."""
    from backend.market.fx_swap_nzd import publication_proxy, source_date, source_number
    from backend.official_data.workbook_reader import cells

    receipt = json.loads((directory / "evidence/nzd-evidence.json").read_text())
    item = next(r for r in receipt["source_files"] if r["series"] == "d12")
    path = directory / "evidence" / item["file"]
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != item["sha256"]:
        raise ValueError("SRF source hash mismatch")
    table = cells(content, "Standing Repurchase Facility")
    if table[3].get("D") != "Total Sucessful Bids":
        raise ValueError("Unexpected SRF allocation header")
    known, unknown = set(), set()
    public_known, public_unknown = set(), set()
    unknown_rows = 0
    for index, raw in table.items():
        if index < 5 or not raw.get("A"):
            continue
        trade = source_date(raw["A"])
        amount = source_number(raw.get("D"))
        if not raw.get("F") or not raw.get("G"):
            raise ValueError("Cannot establish SRF cash-date coverage")
        available = publication_proxy(trade, "daily")["conservative_available_at"][:10]
        unknown_rows += amount is None
        for key in ("F", "G"):
            day = source_date(raw[key]).isoformat()
            (known if amount is not None else unknown).add(day)
            (public_known if amount is not None else public_unknown).add(
                max(day, available)
            )
    return dict(
        known_cash_dates=sorted(known - unknown),
        unknown_cash_dates=sorted(unknown),
        known_public_cash_dates=sorted(public_known - public_unknown),
        unknown_public_cash_dates=sorted(public_unknown),
        unknown_allocations=unknown_rows,
        source_file=str(path),
        source_sha256=item["sha256"],
    )


def event_models(rows, pair, pulses, label, horizon, *, binary=False):
    import QuantLib as ql

    selected = [dict(r) for r in rows if r["pair"] == pair]
    cal = joint_calendar(pair)
    for row in selected:
        past = cal.advance(_ql_date(row["day"]), -5, ql.Days).ISO()
        future = cal.advance(_ql_date(row["day"]), 5, ql.Days).ISO()
        for key, day in (
            ("event", row["day"]),
            ("event_lag5", past),
            ("event_lead5", future),
        ):
            row[key] = (
                int(bool(pulses.get(day))) if binary else pulses.get(day, 0) / 1000
            )
        row["event_x_turn"] = row["event"] * row["month_turn"]
    features = ["event", "event_lag5", "event_lead5"]
    interaction_identifiable = len({r["event_x_turn"] for r in selected}) > 1
    if interaction_identifiable:
        features.append("event_x_turn")
    output = regression(
        selected,
        features,
        f"{label}_h{horizon}",
        controls=(*CONTROLS, "month_turn", "quarter_turn", "year_turn"),
    )
    if not interaction_identifiable:
        output.append(
            dict(
                model=f"{label}_h{horizon}",
                feature="event_x_turn",
                status="blocked",
                reason="No varying event-by-turn overlap; main event still estimated separately",
            )
        )
    overlap = dict(
        pair=pair,
        label=label,
        aligned_days=len(pulses),
        observed_event_days=sum(bool(r["event"]) for r in selected),
        in_turn=sum(bool(r["event"]) and bool(r["month_turn"]) for r in selected),
        turn_days=sum(bool(r["month_turn"]) for r in selected),
        observed_days=len(selected),
        units="binary" if binary else "per_1bn_local_cash_proxy",
        signed_flow_identified=not binary,
        complete_system_net_flow=False,
    )
    return output, overlap


def nzd_monthly_accounting(panel, monthly):
    """Contemporaneous monthly accounting diagnostic, never a daily signal."""
    groups = defaultdict(list)
    for row in panel:
        if row["pair"] == "NZD/USD" and row["tenor"] == "1W":
            groups[row["day"][:7]].append(row)
    months = {r["period"]: r for r in monthly}
    means = {
        key: sum(r["basis"] for r in rows) / len(rows) for key, rows in groups.items()
    }
    observations = []
    for period, rows in sorted(groups.items()):
        year, month = map(int, period.split("-"))
        prior = f"{year - (month == 1):04d}-{12 if month == 1 else month - 1:02d}"
        if period not in months or prior not in months or prior not in means:
            continue
        current, old = months[period], months[prior]
        if (
            any(
                number(current.get(k)) is None
                for k in (
                    "net_fx_and_basis_swaps_m",
                    "cash_after_public_transactions_m",
                )
            )
            or number(old.get("closing_cash_m")) is None
        ):
            continue
        row = dict(
            pair="NZD/USD",
            day=max(r["day"] for r in rows),
            outcome=means[period] - means[prior],
            net_fx_bn=number(current["net_fx_and_basis_swaps_m"]) / 1000,
            public_cash_bn=(
                number(current["cash_after_public_transactions_m"])
                - number(old["closing_cash_m"])
            )
            / 1000,
            requires_review=current["cross_source_month_requires_review"] == "True",
        )
        row["end_day"] = row["day"]
        for key in CONTROLS:
            values = [r[key] for r in rows if r[key] is not None]
            row[key] = sum(values) / len(values) if values else None
        observations.append(row)
    result = []
    for label, rows in (
        ("all", observations),
        (
            "exclude_review_months",
            [r for r in observations if not r["requires_review"]],
        ),
    ):
        result.extend(
            regression(
                rows,
                ["net_fx_bn"],
                f"NZD_D10_monthly_accounting_{label}",
                controls=(*CONTROLS, "public_cash_bn"),
                lag=3,
            )
        )
    for row in result:
        if row["status"] == "estimated":
            row.update(
                event_episodes=None,
                sufficient_episodes=None,
                monthly_observations=row["independent_dates"],
                support_kind="monthly_accounting_not_calendar_event_episodes",
            )
    return result


def sonia_controls(rows, path):
    import QuantLib as ql

    if not path.is_file():
        return dict(status="unavailable")
    values = json.loads(path.read_text())
    sonia, rates = dict(values["IUDSOIA"]), dict(values["IUDBEDR"])
    london = ql.UnitedKingdom(ql.UnitedKingdom.Settlement)
    known = []
    for day, value in sorted(sonia.items()):
        # Public database is free one business day after first publication,
        # itself one day after effective date; use next-day midnight buffer.
        available = london.advance(_ql_date(day), 3, ql.Days).ISO()
        rate_day = max((d for d in rates if d <= day), default=None)
        if rate_day:
            known.append((available, (value - rates[rate_day]) * 100))
    matched = 0
    for row in rows:
        prior = [(day, value) for day, value in known if day <= row["day"]]
        if (
            prior
            and (date.fromisoformat(row["day"]) - date.fromisoformat(prior[-1][0])).days
            <= 7
        ):
            row["known_sonia_minus_bankrate_bp"] = prior[-1][1]
            matched += 1
        else:
            row["known_sonia_minus_bankrate_bp"] = None
    return dict(
        status="rule_proxy_not_verified_historical_publication",
        rows=matched,
        benchmark="SONIA_fixing_not_1W_OIS_or_GC_repo",
        conservative_public_lag_bank_days=3,
    )


def analyze(directory, sonia_path):
    panel = load_panel(directory / "panel.csv")
    aud = csv_rows(directory / "aud-events.csv")
    srf = csv_rows(directory / "nzd-srf-principal.csv")
    coverage = srf_coverage(directory)
    monthly = csv_rows(directory / "nzd-monthly.csv")
    operations = csv_rows(directory / "local-operation-daily.csv")
    results, overlaps = [], []
    sonia_status = None
    for horizon in HORIZONS:
        rows = responses(panel, horizon)
        sonia_status = sonia_controls(rows, sonia_path)
        boe = {
            r["cash_date"]: number(r["net_covered_cashflow_m"]) / 1000
            for r in operations
            if r["pair"] == "GBP/USD" and r["net_covered_cashflow_m"]
        }
        for row in rows:
            row["boe_cash_bn"] = boe.get(row["day"], 0)
        results.extend(eur_buckets(rows, horizon))
        results.extend(gbp_regimes(rows, horizon))
        aud_rows = alignment_rows(panel, "AUD/USD")
        pulses, audit = mapped_pulses(aud_rows, aud, "available_date", "value")
        fitted, overlap = event_models(
            rows, "AUD/USD", pulses, "AUD_issue_binary", horizon, binary=True
        )
        results.extend(fitted)
        overlaps.append(dict(overlap, horizon=horizon, mapping=audit))
        nzd_rows = alignment_rows(panel, "NZD/USD")
        # Net cash across both legs on the actual cash date, then map that day's
        # signed net to the next eligible bank observation for retrospective use.
        net = defaultdict(float)
        for r in srf:
            net[r["cash_date"]] += number(r["principal_cashflow_proxy_m"])
        retrospective = [dict(day=d, value=v) for d, v in net.items()]
        for label, events, day_key, value_key, publication in (
            ("NZD_SRF_cash_retrospective", retrospective, "day", "value", True),
            (
                "NZD_SRF_publication_proxy",
                known_srf_cash_events(srf),
                "effective_known_cash_day",
                "principal_cashflow_proxy_m",
                True,
            ),
            (
                "NZD_D10_publication_proxy",
                monthly,
                "conservative_available_at",
                "net_fx_and_basis_swaps_m",
                True,
            ),
        ):
            pulses, audit = mapped_pulses(
                nzd_rows, events, day_key, value_key, publication=publication
            )
            scoped = rows
            if "SRF" in label:
                import QuantLib as ql

                key = (
                    "known_public_cash_dates"
                    if "publication" in label
                    else "known_cash_dates"
                )
                unknown_key = (
                    "unknown_public_cash_dates"
                    if "publication" in label
                    else "unknown_cash_dates"
                )
                allowed = covered_event_days(
                    nzd_rows, coverage[key], coverage[unknown_key]
                )
                cal = joint_calendar("NZD/USD")
                scoped = [
                    r
                    for r in rows
                    if r["pair"] == "NZD/USD"
                    and all(
                        cal.advance(_ql_date(r["day"]), offset, ql.Days).ISO()
                        in allowed
                        for offset in (-5, 0, 5)
                    )
                ]
            fitted, overlap = event_models(scoped, "NZD/USD", pulses, label, horizon)
            results.extend(fitted)
            overlaps.append(dict(overlap, horizon=horizon, mapping=audit))
            if label == "NZD_D10_publication_proxy":
                for split in ("train", "later"):
                    fitted, _ = event_models(
                        split_rows(rows, split),
                        "NZD/USD",
                        pulses,
                        f"{label}_{split}",
                        horizon,
                    )
                    results.extend(fitted)
        # SGD lacks a verified 1W node; 1M is an explicitly separate operation
        # sensitivity, never relabelled as a qualified 1W/month-turn regression.
        sgd = [r for r in responses(panel, horizon, "1M") if r["pair"] == "USD/SGD"]
        cash = [
            r
            for r in operations
            if r["pair"] == "USD/SGD" and r["after_as_of"] == "False"
        ]
        pulses, audit = mapped_pulses(
            alignment_rows(panel, "USD/SGD", "1M"),
            cash,
            "cash_date",
            "net_covered_cashflow_m",
        )
        # month_turn is constant in 1M; do not fit a collinear interaction.
        for row in sgd:
            row["mas_cash_bn"] = pulses.get(row["day"], 0) / 1000
            row.update(sgd_calendar_features(row))
        for phase in ("mcb_last2", "mcb_shift7_placebo"):
            results.extend(
                regression(
                    sgd,
                    [
                        "mas_cash_bn",
                        "sg_holiday_weekdays",
                        "us_holiday_weekdays",
                        phase,
                    ],
                    f"SGD_1M_only_h{horizon}_{phase}",
                    controls=(
                        *CONTROLS,
                        "year_turn",
                        "contract_calendar_days",
                        "calendar_month_last5",
                        "weekday_1",
                        "weekday_2",
                        "weekday_3",
                        "weekday_4",
                    ),
                )
            )
        overlaps.append(
            dict(
                pair="USD/SGD",
                label="MAS_bills_1M_only",
                horizon=horizon,
                aligned_days=len(pulses),
                mapping=audit,
                curve_1W_qualified=False,
            )
        )
    results.extend(nzd_monthly_accounting(panel, monthly))
    estimated = [r for r in results if r["status"] == "estimated"]
    for row, q in zip(estimated, bh_adjust([r["p"] for r in estimated]), strict=True):
        row["fdr_q"] = q
    return dict(
        created_at_taipei=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        scope="posthoc_conditional_association_not_causal_not_trade_PnL",
        source_report_sha256=hashlib.sha256(
            (directory / "report.json").read_bytes()
        ).hexdigest(),
        horizons=list(HORIZONS),
        tenor_primary="1W",
        results=results,
        overlaps=overlaps,
        multiple_testing=dict(
            method="BH",
            estimated_tests=len(estimated),
            family="all_reported_new_trigger_diagnostic_coefficients_and_contrasts",
        ),
        sonia=sonia_status,
        srf_coverage=coverage,
        limitations=[
            "Historical value dates and short OIS remain models; no new execution or CSA verification",
            "Candidate families and annual/half-year timing are retrospective; no exact structural break claimed",
            "AUD universe incomplete; issue close is assumed; no signed FX hedge flow or hedge ratio",
            "NZD SRF is repo principal not FX; sparse observations are not full-system operation history",
            "NZD D10 is monthly signed accounting, never split into daily settlement operations",
            "SGD 1M cash/tenor-length sensitivity cannot replace missing qualified 1W curve",
            "MCB cycle derives from 2008-08-28 official transition anchor assuming no unrecorded phase reset; not verified period archive",
            "Holiday calendar is current QuantLib reconstruction; SGD 1M controls include actual calendar tenor days and local/USD weekday closures",
            "GC gilt repo and actual LDI hedge/margin flows unavailable; US TGCR not substituted",
        ],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, default=ROOT / "docs/research/fx-swap-five-pairs"
    )
    parser.add_argument(
        "--sonia",
        type=Path,
        default=SOURCE_ROOT
        / ".runtime/logs/fx-trigger-analysis/evidence/boe-sonia-bankrate.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=SOURCE_ROOT / ".runtime/logs/fx-trigger-analysis/trigger-analysis.json",
    )
    args = parser.parse_args(argv)
    if not args.output.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error("Research outputs must remain in ignored .runtime")
    inputs = [
        args.directory / name
        for name in (
            "report.json",
            "panel.csv",
            "aud-events.csv",
            "nzd-srf-principal.csv",
            "nzd-monthly.csv",
            "local-operation-daily.csv",
        )
    ]
    if args.sonia.is_file():
        inputs.append(args.sonia)
    receipt_path = args.directory / "evidence/nzd-evidence.json"
    receipt = json.loads(receipt_path.read_text())
    inputs.append(receipt_path)
    inputs.extend(
        args.directory / "evidence" / row["file"]
        for row in receipt["source_files"]
        if row["series"] == "d12"
    )
    before = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs
    }
    result = analyze(args.directory, args.sonia)
    after = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs
    }
    if before != after:
        raise ValueError("Inputs changed while analysis was running")
    result.update(
        inputs_sha256=before,
        inputs_unchanged=True,
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        dependency_code_sha256={
            name: hashlib.sha256((SOURCE_ROOT / name).read_bytes()).hexdigest()
            for name in (
                "backend/market/fx_swap_event_study.py",
                "backend/market/fx_swap_nzd.py",
                "backend/official_data/workbook_reader.py",
            )
        },
        packages={
            name: importlib.metadata.version(name)
            for name in ("numpy", "scipy", "QuantLib")
        },
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    print(
        json.dumps(
            dict(
                output=str(args.output),
                tests=result["multiple_testing"]["estimated_tests"],
                inputs_unchanged=True,
            )
        )
    )


if __name__ == "__main__":
    main()
