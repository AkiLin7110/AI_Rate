"""Identify report-day exposure from explicit status and size, never P&L signs."""

import math
from collections import Counter, defaultdict
from datetime import date, timedelta

from backend.workspace.folder_pnl import murex_sheet


def number(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) else None


def maturity_date(value):
    if number(value) is not None and 1 <= value <= 2958465 and value == int(value):
        return (date(1899, 12, 30) + timedelta(days=value)).isoformat()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return None


def murex_holdings(sheets, stamp):
    name, rows, columns = murex_sheet(sheets)
    required = {
        "Trade Number",
        "Status",
        "Maturity",
        "Currency",
        "Typology",
        "Displayed label",
    }
    if not required <= columns.keys():
        return dict(available=False, message="原表缺少持倉辨識欄位", items=[])
    live = defaultdict(list)
    dead_count = unknown_count = 0
    for index, row in rows.items():
        trade = row.get(columns["Trade Number"])
        status = str(row.get(columns["Status"]) or "").strip().upper()
        # Hierarchy subtotals sometimes repeat a numeric trade ID in the same row.
        if status.startswith("TOTAL ") or str(trade).startswith("Total "):
            continue
        if number(trade) is not None and trade == int(trade):
            trade = str(int(trade))
        if not isinstance(trade, str) or not trade.strip().isdigit():
            continue
        if status == "DEAD":
            dead_count += 1
            continue
        entity = row.get(columns["Closing Entity"])
        book = row.get(columns["Portfolio"])
        if not entity or not book or str(book).startswith("Total "):
            unknown_count += 1
            continue
        maturity = maturity_date(row.get(columns["Maturity"]))
        state = "held" if maturity and maturity >= stamp else "review"
        reason = (
            "到期當日，待確認交割"
            if maturity == stamp
            else (
                "LIVE，尚未到期"
                if state == "held"
                else "已過表列到期日但仍為 LIVE" if maturity else "缺少有效到期日"
            )
        )
        if status != "LIVE":
            state = "unclassified"
            reason = f"原表狀態 {status or '未提供'}，尚未判定持有"
        key = f"{entity}/{book}/{trade}"
        live[key].append(
            dict(
                id=key,
                trade_number=trade,
                book=book,
                label=row.get(columns["Displayed label"]) or "未提供商品名稱",
                product=row.get(columns["Typology"]) or "未分類",
                currency=row.get(columns["Currency"]) or "未提供",
                maturity=maturity,
                state=state,
                reason=reason,
                status=status,
                daily_pnl_twd=number(row.get(columns["PL_TWD_DAILY"])),
                source_ref=f"{name}!{index}:{index}",
            )
        )
    items = []
    for records in live.values():
        item = records[0]
        if len(records) > 1:
            item = {
                **item,
                "state": "review",
                "reason": (
                    "同一交易有多筆 LIVE，需核對原表"
                    if all(r["status"] == "LIVE" for r in records)
                    else "同一交易有多筆狀態紀錄，需核對原表"
                ),
                "maturity": None,
                "daily_pnl_twd": None,
                "source_ref": "、".join(r["source_ref"] for r in records),
            }
        items.append(item)
    items.sort(
        key=lambda r: (
            r["book"],
            r["product"],
            r["maturity"] or "9999",
            r["trade_number"],
        )
    )
    held = [r for r in items if r["state"] == "held"]
    counts = Counter(r["product"] for r in held)
    return dict(
        available=True,
        items=items,
        held_count=len(held),
        review_count=sum(r["state"] == "review" for r in items),
        dead_count=dead_count,
        unknown_count=unknown_count + sum(r["state"] == "unclassified" for r in items),
        products=[
            dict(label=label, count=count) for label, count in sorted(counts.items())
        ],
    )


def bond_holdings(rows):
    items = []
    for row in rows:
        holding = row["holding"]
        size, bpv = number(holding["size"]), number(holding["bpv_usd"])
        state = (
            "held"
            if (size is not None and size != 0) or (bpv is not None and bpv != 0)
            else "flat" if size == 0 and bpv == 0 else "unknown"
        )
        items.append({**holding, "size": size, "bpv_usd": bpv, "state": state})
    return dict(
        available=bool(rows),
        items=items,
        held_count=sum(r["state"] == "held" for r in items),
        flat_count=sum(r["state"] == "flat" for r in items),
        unknown_count=sum(r["state"] == "unknown" for r in items),
    )
