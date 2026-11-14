"""Observed-date cumulative P&L, with ledger boundary valuation kept intact."""

import math
from collections import defaultdict


def cumulative_points(rows, start, end, total, ledgers=()):
    from backend.workspace.position_executions import period_flow

    by_day = defaultdict(list)
    ledger_ids = {item["position_id"] for item in ledgers}
    for row in rows:
        if start <= row["pnl_date"] <= end:
            by_day[row["pnl_date"]].append(row)
    dates = set(by_day)
    for item in ledgers:
        dates.update(q["date"] for q in item["quotes"] if start <= q["date"] <= end)
        dates.update(
            r["executed_at"][:10]
            for r in item["executions"]
            if start <= r["executed_at"][:10] <= end
        )
        dates.add(end)
    values = {}
    parts = defaultdict(list)
    result = []
    for day in sorted(dates):
        daily = by_day.get(day, [])
        for row in daily:
            pid = row["position_id"]
            if pid not in ledger_ids:
                parts[pid].append(row["price_pnl"])
                values[pid] = math.fsum(parts[pid])
        for item in ledgers:
            value = period_flow(item["executions"], item["quotes"], start, day)
            values[item["position_id"]] = value["price_pnl"] if value else None
        present = [v for v in values.values() if v is not None]
        result.append(
            dict(
                date=day,
                value=math.fsum(present) if present else None,
                daily_pnl=math.fsum(r["price_pnl"] for r in daily) if daily else None,
                observed=len({r["position_id"] for r in daily}),
                available=len(present),
                total=total,
            )
        )
    return result
