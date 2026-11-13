"""Append-only rate executions and weighted-cost replay; separate from the P&L journal."""

import json
import math
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from backend.storage.sqlite_store import SHARED_DB, connect, new_id, utc_now
from backend.workspace.position_pnl import amount, parse_day


def records(conn, position_id, include_void=False):
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM position_executions WHERE position_id=? "
            + ("" if include_void else "AND voided_at IS NULL ")
            + "ORDER BY executed_at,rowid",
            (position_id,),
        )
    ]


def replay(items):
    size = Decimal(0)
    basis = realized = fees = 0.0
    events = []
    for row in items:
        delta, rate = Decimal(str(row["dv01"])), row["rate"]
        action = row["action"]
        if action in ("open", "add"):
            if (action == "open" and size > 0) or (action == "add" and size <= 0):
                raise ValueError("首批須為開倉；有剩餘部位才可加碼，已全平請建立新部位")
            if events and action == "open":
                raise ValueError("已全平請建立新部位與新組合")
            basis = (basis * float(size) + rate * float(delta)) / float(size + delta)
            size += delta
            gain = 0.0
        else:
            if size <= 0 or delta > size:
                raise ValueError("減碼／平倉 DV01 不可超過剩餘部位")
            if (action == "close" and delta != size) or (
                action == "reduce" and delta >= size
            ):
                raise ValueError("全數平倉請選平倉並填剩餘 DV01；減碼須保留部位")
            gain = -row["direction"] * (rate - basis) * 100 * float(delta)
            realized += gain
            size -= delta
        fees += row["fees"]
        if not all(
            math.isfinite(v) and abs(v) <= 1e15 for v in (size, basis, realized, fees)
        ):
            raise ValueError("成交規模或試算金額過大")
        events.append(
            dict(
                row,
                realized_pnl=round(gain, 8),
                remaining_dv01=round(float(size), 8),
                weighted_entry=basis,
            )
        )
    return dict(
        remaining_dv01=round(float(size), 8),
        weighted_entry=basis if size else None,
        entry_basis=basis if events else None,
        exit_rate=(
            events[-1]["rate"] if events and events[-1]["action"] == "close" else None
        ),
        realized_pnl=round(realized, 8),
        fees=round(fees, 8),
        events=events,
    )


def save(payload):
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        position = conn.execute(
            "SELECT * FROM positions WHERE id=? AND deleted_at IS NULL",
            (payload.get("position_id"),),
        ).fetchone()
        if not position:
            raise ValueError("找不到部位")
        cfg = json.loads(position["details_json"] or "{}").get("bbg_valuation") or {}
        if cfg.get("model") != "yield_dv01":
            raise ValueError("逐批利率成交適用利率 DV01 模式，請先設定部位")
        if position["direction"] not in (-1, 1):
            raise ValueError("請先設定有效方向")
        stamp = str(payload.get("executed_at") or "")
        try:
            when = datetime.fromisoformat(stamp)
            if when.tzinfo is not None or "T" not in stamp:
                raise ValueError()
            if when > datetime.now(ZoneInfo("Asia/Taipei")).replace(tzinfo=None):
                raise ValueError()
        except ValueError as exc:
            raise ValueError("成交時間須為台北時間且不可晚於現在") from exc
        parse_day(when.date().isoformat())
        if when.date().isoformat() < position["trade_date"]:
            raise ValueError("成交時間不可早於部位交易日期")
        action = payload.get("action")
        if action not in ("open", "add", "reduce", "close"):
            raise ValueError("請選擇開倉、加碼、減碼或平倉")
        rate, dv01, fees = (
            amount(payload.get(k, 0) if k == "fees" else payload.get(k))
            for k in ("rate", "dv01", "fees")
        )
        if dv01 < 1e-8 or Decimal(str(dv01)).as_tuple().exponent < -8 or fees < 0:
            raise ValueError(
                "每批 DV01 至少 0.00000001 且最多 8 位小數，成本須為非負數"
            )
        stamp = when.isoformat(timespec="seconds")
        previous = records(conn, position["id"])
        if previous and stamp < previous[-1]["executed_at"]:
            raise ValueError("請依成交時間順序登錄，較早成交需先核對後續批次")
        ref = str(payload.get("execution_ref") or new_id("fill")).strip()
        notes = str(payload.get("notes") or "").strip()
        if not ref or len(ref) > 120 or len(notes) > 2000:
            raise ValueError("成交編號最多 120 字，備註最多 2000 字")
        if conn.execute(
            "SELECT 1 FROM position_executions WHERE position_id=? AND execution_ref=?",
            (position["id"], ref),
        ).fetchone():
            raise ValueError("此成交編號已存在，請勿重複登錄")
        item = dict(
            id=new_id("exec"),
            position_id=position["id"],
            execution_ref=ref,
            executed_at=stamp,
            action=action,
            rate=rate,
            dv01=dv01,
            fees=fees,
            direction=position["direction"],
            currency=position["currency"],
            notes=notes,
            voided_at=None,
            created_at=utc_now(),
        )
        state = replay(previous + [item])
        conn.execute(
            """INSERT INTO position_executions
            (id,position_id,execution_ref,executed_at,action,rate,dv01,fees,direction,currency,notes,voided_at,created_at)
            VALUES(:id,:position_id,:execution_ref,:executed_at,:action,:rate,:dv01,:fees,:direction,:currency,:notes,:voided_at,:created_at)""",
            item,
        )
        sync_status(conn, position["id"], state)
        return dict(item=item, state=state)


def void(execution_id):
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        old = conn.execute(
            "SELECT * FROM position_executions WHERE id=?", (execution_id,)
        ).fetchone()
        if not old:
            raise ValueError("找不到成交紀錄")
        if not conn.execute(
            "SELECT 1 FROM positions WHERE id=? AND deleted_at IS NULL",
            (old["position_id"],),
        ).fetchone():
            raise ValueError("此部位已刪除，請先復原後再更正成交")
        state = replay(
            [r for r in records(conn, old["position_id"]) if r["id"] != execution_id]
        )
        conn.execute(
            "UPDATE position_executions SET voided_at=COALESCE(voided_at,?) WHERE id=?",
            (utc_now(), execution_id),
        )
        sync_status(conn, old["position_id"], state)
    return dict(voided=True)


def sync_status(conn, position_id, state):
    row = conn.execute(
        "SELECT status,details_json FROM positions WHERE id=?", (position_id,)
    ).fetchone()
    details = json.loads(row["details_json"] or "{}")
    details.setdefault("execution_original_status", row["status"])
    details["execution_ledger"] = bool(state["events"])
    status = (
        ("active" if state["remaining_dv01"] else "closed")
        if state["events"]
        else details["execution_original_status"]
    )
    conn.execute(
        "UPDATE positions SET status=?,details_json=?,updated_at=? WHERE id=?",
        (status, json.dumps(details, ensure_ascii=False), utc_now(), position_id),
    )


def marked_state(items, quotes, as_of):
    selected = [r for r in items if r["executed_at"][:10] <= as_of]
    state = replay(selected)
    if not selected:
        return None
    if not state["remaining_dv01"]:
        return dict(
            **state, unrealized_pnl=0.0, net_pnl=state["realized_pnl"] - state["fees"]
        )
    mark = next(
        (
            q["value"]
            for q in reversed(sorted(quotes, key=lambda q: q["date"]))
            if q["date"] == as_of
        ),
        None,
    )
    if mark is None:
        return dict(**state, unrealized_pnl=None, net_pnl=None)
    unrealized = (
        -selected[-1]["direction"]
        * (float(mark) - state["weighted_entry"])
        * 100
        * state["remaining_dv01"]
    )
    return dict(
        **state,
        unrealized_pnl=unrealized,
        net_pnl=state["realized_pnl"] + unrealized - state["fees"],
    )


def quote_flows(items, quotes, as_of):
    from datetime import date

    selected = [r for r in items if r["executed_at"][:10] <= as_of]
    if not selected:
        return []
    observations = {
        q["date"]: float(q["value"])
        for q in quotes
        if q["date"] <= as_of and math.isfinite(float(q["value"]))
    }
    first = selected[0]["executed_at"][:10]
    days = sorted(
        set(observations) | {r["executed_at"][:10] for r in selected} | {as_of}
    )
    previous = None
    result = []
    for day in days:
        if day < first:
            continue
        state = marked_state(selected, quotes, day)
        if state is None or state["net_pnl"] is None:
            previous = None
            continue
        baseline = previous
        if baseline is None and day == first:
            baseline = (
                day,
                dict(
                    realized_pnl=0,
                    unrealized_pnl=0,
                    fees=0,
                    net_pnl=0,
                    remaining_dv01=0,
                ),
            )
        if baseline and (
            (not baseline[1]["remaining_dv01"] and not state["remaining_dv01"])
            or (date.fromisoformat(day) - date.fromisoformat(baseline[0])).days <= 7
        ):
            realized = state["realized_pnl"] - baseline[1]["realized_pnl"]
            unrealized = state["unrealized_pnl"] - baseline[1]["unrealized_pnl"]
            fees = state["fees"] - baseline[1]["fees"]
            result.append(
                dict(
                    pnl_date=day,
                    price_pnl=realized + unrealized - fees,
                    realized=realized,
                    unrealized_change=unrealized,
                    fees=fees,
                    value=observations.get(day),
                    baseline=None,
                )
            )
        previous = (day, state)
    return result


def period_flow(items, quotes, begin, end):
    """Use known boundary equity; never turn missing daily marks into a zero period."""
    from datetime import date, timedelta

    selected = [r for r in items if r["executed_at"][:10] <= end]
    if not selected:
        return None

    def equity(day, allow_prior=False):
        if day < selected[0]["executed_at"][:10]:
            return dict(realized_pnl=0, unrealized_pnl=0, fees=0, net_pnl=0)
        value = marked_state(selected, quotes, day)
        if value["net_pnl"] is None and allow_prior:
            prior = [q for q in quotes if q["date"] <= day]
            if prior:
                mark = max(prior, key=lambda q: q["date"])
                latest_fill = max(
                    r["executed_at"][:10]
                    for r in selected
                    if r["executed_at"][:10] <= day
                )
                if (
                    latest_fill <= mark["date"]
                    and (
                        date.fromisoformat(day) - date.fromisoformat(mark["date"])
                    ).days
                    <= 7
                ):
                    value = marked_state(
                        selected, [dict(date=day, value=mark["value"])], day
                    )
        return value

    finish = equity(end, allow_prior=begin != end)
    start = equity(
        (date.fromisoformat(begin) - timedelta(days=1)).isoformat(), allow_prior=True
    )
    if finish["net_pnl"] is None or start["net_pnl"] is None:
        return None
    return dict(
        pnl_date=end,
        price_pnl=finish["net_pnl"] - start["net_pnl"],
        realized=finish["realized_pnl"] - start["realized_pnl"],
        unrealized_change=finish["unrealized_pnl"] - start["unrealized_pnl"],
        fees=finish["fees"] - start["fees"],
        carry=0,
        other=0,
    )
