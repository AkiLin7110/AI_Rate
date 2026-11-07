"""Derived yield baskets and transparent historical reference levels.

Values stay in percentage points for the shared simulation engine. Display and
attribution convert differences to bp only at the presentation boundary.
"""

import itertools

CURVES = ((2, 5), (2, 10), (5, 10), (5, 30), (10, 30))


def basket_history(item, history):
    legs = item.get("legs", [])
    if not legs:
        return history(item["country"], item["series_id"])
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
                value=a["value"] - b["value"],
                source=a["source"],
                sources=sorted({a["source"], b["source"]}),
                leg_values=[a["value"], b["value"]],
            )
        )
    return rows


def derived_instruments(items, history):
    # Canonical yield instruments avoid combining duplicate legacy quote families.
    bases = [x for x in items if x["series_id"].startswith("PRODUCT_")]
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
            countries=sorted({a["country"], b["country"]}),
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
