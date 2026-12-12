"""Receipt-backed daily curve nodes, retaining each node's own calendar."""

from datetime import datetime, timedelta, timezone

from backend.market.product_reactions import (
    load_product_histories,
    observation_history,
    product_instruments,
)


def curve_nodes():
    today = datetime.now(timezone(timedelta(hours=8))).date()
    history = load_product_histories(since=(today - timedelta(days=210)).isoformat())
    items = []
    for item in product_instruments():
        if item["asset_class"] not in {"cash", "irs"} or item["unit"] != "pct":
            continue
        points = observation_history(item, history.get(item["series_id"], []), today)
        items.append(
            {
                **item,
                "history": [{"date": p["date"], "value": p["value"]} for p in points],
            }
        )
    return {"items": items, "asOf": today.isoformat()}
