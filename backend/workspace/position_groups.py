"""Stable curve membership and currency-separated P&L projections."""

import json
import math
from collections import defaultdict

from backend.storage.sqlite_store import SHARED_DB, connect, decode_row, new_id, utc_now
from backend.workspace.position_pnl import net, parse_day, period_starts, today_taipei


def validate_membership(conn, existing, group_id, payload):
    if (
        group_id
        and not conn.execute(
            "SELECT 1 FROM position_groups WHERE id=?", (group_id,)
        ).fetchone()
    ):
        raise ValueError("組合編號不存在，請先建立組合")
    if existing and existing["group_id"] and existing["group_id"] != group_id:
        raise ValueError("已歸屬組合的部位不可改組；新一輪交易請建立新部位")
    if existing:
        details = json.loads(existing["details_json"] or "{}")
        if details.get("execution_ledger"):
            if "status" in payload and payload["status"] != existing["status"]:
                raise ValueError("已有逐批成交，請透過減碼／平倉成交變更持倉狀態")
            for field in ("direction", "currency", "trade_date"):
                if field in payload and str(payload[field]) != str(existing[field]):
                    # Numeric direction may arrive as a string from the editor.
                    if (
                        field == "direction"
                        and float(payload[field]) == existing[field]
                    ):
                        continue
                    raise ValueError("已有逐批成交，不可改動方向、幣別或起日")
            cfg = (payload.get("details") or {}).get(
                "bbg_valuation", details.get("bbg_valuation")
            ) or {}
            if cfg.get("model") != "yield_dv01":
                raise ValueError("已有逐批利率成交，不可改為其他估值方式")


def create(conn, payload):
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 120:
        raise ValueError("請填寫最多 120 字的組合名稱")
    ids = payload.get("position_ids") or []
    if (
        not isinstance(ids, list)
        or any(not isinstance(i, str) for i in ids)
        or len(ids) > 100
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("請選擇不重複的部位，最多 100 腿")
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    for pid in ids:
        p = conn.execute(
            "SELECT group_id FROM positions WHERE id=? AND deleted_at IS NULL", (pid,)
        ).fetchone()
        if p is None or p["group_id"]:
            raise ValueError("部位不存在或已歸屬其他組合，請重新載入")
    gid = new_id("curve")
    group = dict(
        id=gid,
        group_code="CURVE-"
        + today_taipei().strftime("%Y%m%d")
        + "-"
        + gid.split("_")[1].upper(),
        name=name,
        linked_trade_sheet_id=payload.get("linked_trade_sheet_id"),
        created_at=utc_now(),
    )
    conn.execute(
        """INSERT INTO position_groups(id,group_code,name,linked_trade_sheet_id,created_at)
        VALUES(:id,:group_code,:name,:linked_trade_sheet_id,:created_at)""",
        group,
    )
    for pid in ids:
        conn.execute(
            "UPDATE positions SET group_id=?,updated_at=? WHERE id=?",
            (gid, utc_now(), pid),
        )
    return group


def overview(as_of=None, source="bloomberg", trade_sheet_id=None):
    from backend.workspace import position_bbg
    from backend.workspace.position_executions import records, replay
    from backend.workspace.workspace_projection import manual_record

    as_of = as_of or today_taipei().isoformat()
    starts = {**period_starts(parse_day(as_of)), "lifetime": "0001-01-01"}
    if source not in ("manual", "bloomberg"):
        raise ValueError("請選擇人工帳本或 BBG 估算")
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN")
        groups = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM position_groups ORDER BY created_at DESC,id"
            )
        ]
        positions = [
            decode_row(dict(r))
            for r in conn.execute("SELECT * FROM positions WHERE deleted_at IS NULL")
        ]
        if trade_sheet_id:
            positions = [
                p for p in positions if p.get("linked_trade_sheet_id") == trade_sheet_id
            ]
            visible = {p["group_id"] for p in positions}
            groups = [g for g in groups if g["id"] in visible]
        entries = defaultdict(list)
        for r in conn.execute(
            "SELECT * FROM position_pnl_entries WHERE pnl_date<=?", (as_of,)
        ):
            entries[r["position_id"]].append(dict(r))
        for p in positions:
            p["_executions"] = records(conn, p["id"], include_void=True)
    bbg = {}
    bbg_summaries = {}
    if source == "bloomberg":
        for currency in {p["currency"] for p in positions}:
            summary = position_bbg.summary(
                as_of, currency, trade_sheet_id, positions_snapshot=positions
            )
            bbg_summaries[currency] = summary
            bbg.update({d["position_id"]: d for d in summary["positions"]})

    def project_leg(p):
        leg = manual_record("positions", p)
        batches = p["_executions"]
        active = [
            r for r in batches if not r["voided_at"] and r["executed_at"][:10] <= as_of
        ]
        leg["executions"] = batches
        leg["execution_state"] = replay(active) if active else None
        currencies = {p["currency"]} | (
            {r["currency"] for r in entries[p["id"]]} if source == "manual" else set()
        )
        by_currency = {}
        for currency in currencies:
            values = {}
            for period, begin in starts.items():
                if source == "manual":
                    rows = [
                        r
                        for r in entries[p["id"]]
                        if r["pnl_date"] >= begin and r["currency"] == currency
                    ]
                    values[period] = math.fsum(net(r) for r in rows) if rows else None
                else:
                    key = {
                        "day": "daily",
                        "week": "weekly",
                        "month": "monthly",
                        "year": "yearly",
                        "lifetime": "lifetime",
                    }[period]
                    values[period] = bbg.get(p["id"], {}).get(key)
            by_currency[currency] = values
        leg["pnl_by_currency"] = by_currency
        leg["pnl"] = by_currency[p["currency"]]
        leg["pnl_message"] = (
            bbg.get(p["id"], {}).get("message", "")
            if source == "bloomberg"
            else "人工帳本已登錄金額"
        )
        if active:
            leg["status"] = (
                "closed" if leg["execution_state"]["remaining_dv01"] == 0 else "active"
            )
        return leg

    def amounts_for(legs):
        amounts = []
        for currency in sorted({c for p in legs for c in p["pnl_by_currency"]}):
            native = [p for p in legs if currency in p["pnl_by_currency"]]
            metrics = {}
            for period in starts:
                present = [
                    p["pnl_by_currency"][currency][period]
                    for p in native
                    if p["pnl_by_currency"][currency][period] is not None
                ]
                metrics[period] = dict(
                    value=math.fsum(present) if present else None,
                    available=len(present),
                    total=len(native),
                )
            amounts.append(dict(currency=currency, metrics=metrics))
        return amounts

    all_legs = [project_leg(p) for p in positions]
    result = []
    for group in groups:
        legs = [p for p in all_legs if p["group_id"] == group["id"]]
        amounts = amounts_for(legs)
        closed = sum(p["status"] == "closed" for p in legs)
        result.append(
            dict(
                **group,
                legs=legs,
                amounts=amounts,
                status=(
                    "empty"
                    if not legs
                    else (
                        "closed"
                        if closed == len(legs)
                        else "partial" if closed else "active"
                    )
                ),
            )
        )
    from backend.workspace.position_performance import cumulative_points

    overview_amounts = amounts_for(all_legs)
    group_names = {g["id"]: g["name"] for g in groups}
    for amount in overview_amounts:
        currency = amount["currency"]
        native = [p for p in all_legs if currency in p["pnl_by_currency"]]
        amount["contributors"] = [
            dict(
                position_id=p["id"],
                ticker=p["ticker"],
                asset_class=p["asset_class"],
                book=p["book"],
                external_position_id=p["external_position_id"],
                direction=p["direction"],
                status=p["status"],
                group_name=group_names.get(p["group_id"]),
                values=p["pnl_by_currency"][currency],
            )
            for p in native
        ]
        if source == "bloomberg":
            summary = bbg_summaries.get(currency, {})
            curve = summary.get("cumulative", [])
            amount["latest_data_date"] = summary.get("latest_data_date")
        else:
            flows = [
                dict(position_id=p["id"], pnl_date=r["pnl_date"], price_pnl=net(r))
                for p in native
                for r in entries[p["id"]]
                if r["currency"] == currency
            ]
            curve = cumulative_points(flows, starts["year"], as_of, len(native))
            amount["latest_data_date"] = max(
                (r["pnl_date"] for r in flows), default=None
            )
        amount["cumulative"] = curve
        amount["latest_daily"] = next(
            (point for point in reversed(curve) if point["daily_pnl"] is not None), None
        )
    return dict(
        as_of=as_of,
        source=source,
        items=result,
        overview=dict(
            position_count=len(all_legs),
            active_count=sum(p["status"] != "closed" for p in all_legs),
            closed_count=sum(p["status"] == "closed" for p in all_legs),
            period_starts={k: v for k, v in starts.items() if k != "lifetime"},
            amounts=overview_amounts,
        ),
    )
