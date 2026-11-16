"""Derived yield baskets and transparent historical reference levels.

Values stay in percentage points for the shared simulation engine. Display and
attribution convert differences to bp only at the presentation boundary.
"""

import itertools
import statistics
from datetime import date

from backend.market.backtest_metrics import is_points, is_return, level_factor

CURVES = ((2, 5), (2, 10), (5, 10), (5, 30), (10, 30))


def basket_history(item, history):
    legs = item.get("legs", [])
    if not legs:
        return [
            x
            for x in history(item["country"], item["series_id"])
            if not is_return(item) or x["value"] > 0
        ]
    left, right = [history(leg["country"], leg["series_id"]) for leg in legs]
    right_by_date = {row["observation_date"]: row for row in right}
    rows = []
    for a in left:
        b = right_by_date.get(a["observation_date"])
        if b is None:
            continue
        rows.append(
            dict(
                observation_date=a["observation_date"],
                value=(a["value"] - b["value"])
                * (100 if item.get("unit") == "bp" else 1),
                source=a["source"],
                sources=sorted({a["source"], b["source"]}),
                leg_values=[a["value"], b["value"]],
                received_at=max(a.get("received_at", ""), b.get("received_at", "")),
                source_run_id=" / ".join(x.get("source_run_id", "") for x in (a, b)),
            )
        )
    return rows


def derived_instruments(items, history):
    # Canonical yield instruments avoid combining duplicate legacy quote families.
    bases = [
        x
        for x in items
        if x["series_id"].startswith("PRODUCT_")
        and x.get("asset_class") in ("cash", "bond", "irs")
        and x.get("unit", "pct") == "pct"
    ]
    derived = []
    for a, b in itertools.combinations(bases, 2):
        if a["asset_class"] != b["asset_class"]:
            continue
        if a["country"] != b["country"] and a["tenor"] == b["tenor"]:
            # Keep A-B deterministic regardless of catalog/database ordering.
            a, b = sorted((a, b), key=lambda x: (x["country"], x["series_id"]))
            kind = "cross_country"
            name = f'{a["name"]} − {b["name"]}'
        elif a["country"] == b["country"]:
            if not all(x["tenor"].endswith("Y") for x in (a, b)):
                continue
            short, long = sorted((a, b), key=lambda x: int(x["tenor"][:-1]))
            if (int(short["tenor"][:-1]), int(long["tenor"][:-1])) not in CURVES:
                continue
            a, b = long, short
            kind = "curve"
            name = f'{a["country"]} {b["tenor"][:-1]}s{a["tenor"][:-1]}s {a["asset_class"].upper()} Curve'
        else:
            continue
        legs = [
            {key: x[key] for key in ("country", "series_id", "name", "ticker", "tenor")}
            for x in (a, b)
        ]
        item = dict(
            series_id=f'{kind}:{a["series_id"]}:{b["series_id"]}',
            country=a["country"],
            countries=sorted(
                set(a.get("markets", [a["country"]]))
                | set(b.get("markets", [b["country"]]))
            ),
            name=name,
            ticker=f'{a["ticker"]} − {b["ticker"]}',
            tenor=(
                a["tenor"] if kind == "cross_country" else f'{b["tenor"]}/{a["tenor"]}'
            ),
            asset_class=a["asset_class"],
            unit="pct",
            display_unit="bp",
            kind=kind,
            legs=legs,
            formula=f'{a["name"]} − {b["name"]}',
        )
        rows = basket_history(item, history)
        derived.append(
            dict(
                **item,
                points=len(rows),
                first_date=rows[0]["observation_date"] if rows else None,
                last_date=rows[-1]["observation_date"] if rows else None,
            )
        )
    return derived


def normal_profile(points, item, parameters):
    rows = [x for x in points if x["observation_date"] <= parameters["end_date"]]
    window = parameters.get("normal_lookback", 60)
    reference = rows[-window - 1 : -1]
    current = rows[-1] if rows else None
    available = (
        current is not None and current["observation_date"] >= parameters["start_date"]
    )
    profile = dict(
        status="ok" if available and len(reference) == window else "insufficient_data",
        required_count=window,
        sample_count=len(reference),
        as_of=current["observation_date"] if available else None,
        age_days=(
            (
                date.fromisoformat(parameters["end_date"])
                - date.fromisoformat(current["observation_date"])
            ).days
            if available
            else None
        ),
        first_date=reference[0]["observation_date"] if reference else None,
        last_date=reference[-1]["observation_date"] if reference else None,
        current_value=current["value"] if available else None,
        mean=None,
        lower=None,
        upper=None,
        deviation_bp=None,
        deviation_value=None,
        deviation_unit=(
            "points" if is_points(item) else "%" if is_return(item) else "bp"
        ),
        z_score=None,
        percentile=None,
        contributions=[],
        history=[],
    )
    if profile["status"] != "ok":
        return profile
    values = [x["value"] for x in reference]
    mean = statistics.fmean(values)
    std = statistics.stdev(values)
    deviation = current["value"] - mean
    profile.update(
        mean=mean,
        lower=mean - std,
        upper=mean + std,
        deviation_bp=(
            deviation / mean * 10000
            if is_return(item)
            else deviation * level_factor(item)
        ),
        deviation_value=(
            deviation / mean * 100
            if is_return(item)
            else deviation * level_factor(item)
        ),
        z_score=deviation / std if std > 1e-12 else None,
        percentile=100 * sum(x <= current["value"] for x in values) / len(values),
        history=[
            dict(date=x["observation_date"], value=x["value"])
            for x in [*reference, current]
        ],
    )
    legs = item.get("legs") or [item]
    for index, leg in enumerate(legs):
        weight = 1 if index == 0 else -1
        leg_values = [
            x["leg_values"][index] if item.get("legs") else x["value"]
            for x in reference
        ]
        leg_mean = statistics.fmean(leg_values)
        leg_current = (
            current["leg_values"][index] if item.get("legs") else current["value"]
        )
        profile["contributions"].append(
            dict(
                name=leg.get("name", leg["series_id"]),
                weight=weight,
                current_pct=leg_current,
                mean_pct=leg_mean,
                unit="pct" if item.get("legs") else item.get("unit", "pct"),
                current_value=leg_current,
                mean_value=leg_mean,
                contribution_bp=weight
                * (leg_current - leg_mean)
                * (
                    100
                    if item.get("legs")
                    else 10000 / mean if is_return(item) else level_factor(item)
                ),
            )
        )
    return profile
