"""Explicit daily native-currency P&L flows; never infer marks or FX quotes."""

import csv
import hashlib
import io
import json
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from backend.storage.sqlite_store import SHARED_DB, connect, utc_now

COMPONENTS = ("realized", "unrealized_change", "carry", "fees", "other")


class CurrencyUnavailable(ValueError):
    pass


def today_taipei():
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def parse_day(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value or "")):
        raise ValueError("日期須為 YYYY-MM-DD")
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("日期無效") from exc
    if day > today_taipei():
        raise ValueError("損益日期不可晚於今天（台北時間）")
    return day


def amount(value):
    try:
        result = Decimal(str(value).strip())
        if not result.is_finite() or abs(result) > Decimal("1e15"):
            raise ValueError("損益金額須為有限數值，且絕對值不超過 10^15")
        return float(result)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("請填寫有效的損益金額") from exc


def net(row):
    return math.fsum(row[k] * (-1 if k == "fees" else 1) for k in COMPONENTS)


def prepare_entry(payload, positions):
    position = next(
        (p for p in positions if p["id"] == payload.get("position_id")), None
    )
    if position is None:
        raise ValueError("找不到部位，請重新讀取持倉清單")
    day = parse_day(payload.get("pnl_date"))
    # No close date exists in legacy positions: accept explicit post-close flows.
    if position.get("trade_date") and day.isoformat() < position["trade_date"]:
        raise ValueError("損益日期不可早於部位交易日期")
    currency = str(position.get("currency") or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("請先在部位填入三碼幣別")
    if payload.get("currency") is not None and payload["currency"] != currency:
        raise ValueError("部位幣別已變更，請重新讀取後再登錄")
    values = {key: amount(payload.get(key, 0)) for key in COMPONENTS}
    if "realized" not in payload or "unrealized_change" not in payload:
        raise ValueError("請填寫本日已實現損益及未實現變動，無損益時請明確填 0")
    if values["fees"] < 0:
        raise ValueError("交易成本請填非負數，系統會自動扣除")
    notes = str(payload.get("notes") or "").strip()
    if len(notes) > 2000:
        raise ValueError("損益備註最多 2000 字")
    return dict(
        position_id=position["id"],
        pnl_date=day.isoformat(),
        currency=currency,
        notes=notes,
        **values,
    )


def positions_in(conn):
    return [
        dict(row)
        for row in conn.execute("SELECT * FROM positions WHERE deleted_at IS NULL")
    ]


def save_entries(conn, entries, source):
    now = utc_now()
    for entry in entries:
        old = conn.execute(
            "SELECT currency FROM position_pnl_entries WHERE position_id=? AND pnl_date=?",
            (entry["position_id"], entry["pnl_date"]),
        ).fetchone()
        if old and old["currency"] != entry["currency"]:
            raise ValueError(
                "此日損益已有不同幣別紀錄，請先核對部位幣別，避免改寫歷史金額"
            )
        conn.execute(
            """INSERT INTO position_pnl_entries
            (position_id,pnl_date,currency,realized,unrealized_change,carry,fees,other,notes,source,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(position_id,pnl_date) DO UPDATE SET
            realized=excluded.realized, unrealized_change=excluded.unrealized_change,
            carry=excluded.carry, fees=excluded.fees, other=excluded.other,
            notes=excluded.notes, source=excluded.source, updated_at=excluded.updated_at""",
            tuple(
                entry[k]
                for k in ("position_id", "pnl_date", "currency", *COMPONENTS, "notes")
            )
            + (source, now, now),
        )


def record_pnl(payload):
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        entry = prepare_entry(payload, positions_in(conn))
        save_entries(conn, [entry], "manual")
    return dict(item={**entry, "net_pnl": net(entry), "source": "manual"})


def import_pnl(payload):
    text = payload.get("csv_text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("請貼入每日損益 CSV")
    if not isinstance(payload.get("commit", False), bool):
        raise ValueError("commit 須為布林值")
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        positions = positions_in(conn)
        by_external = {p["external_position_id"]: p for p in positions}
        by_id = {p["id"]: p for p in positions}
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        required = {"external_position_id", "pnl_date", "realized", "unrealized_change"}
        if not required <= set(reader.fieldnames or []):
            raise ValueError(
                "CSV 須含 external_position_id,pnl_date,realized,unrealized_change"
            )
        entries, errors, seen = [], [], set()
        for index, raw in enumerate(reader, 2):
            if index > 1001:
                errors.append("每次最多匯入 1000 列")
                break
            try:
                position = by_external.get(
                    str(raw.get("external_position_id") or "").strip()
                )
                if position is None:
                    raise ValueError("外部部位編號不存在")
                entry = prepare_entry(
                    {
                        **raw,
                        **{k: raw.get(k) or 0 for k in COMPONENTS if k not in required},
                        "position_id": position["id"],
                    },
                    positions,
                )
                key = (entry["position_id"], entry["pnl_date"])
                if key in seen:
                    raise ValueError("同一部位與日期在 CSV 中重複")
                old = conn.execute(
                    "SELECT currency FROM position_pnl_entries WHERE position_id=? AND pnl_date=?",
                    key,
                ).fetchone()
                if old and old["currency"] != entry["currency"]:
                    raise ValueError("此日已有不同幣別損益，請核對部位幣別")
                seen.add(key)
                entries.append(entry)
            except ValueError as exc:
                errors.append(f"第 {index} 列：{exc}")
        if not entries and not errors:
            errors.append("CSV 沒有損益資料列")
        committed = payload.get("commit") is True and not errors
        preview_token = hashlib.sha256(
            json.dumps(entries, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        if committed:
            if payload.get("preview_token") != preview_token:
                raise ValueError("請重新預覽每日損益；部位或幣別資料可能已變更")
            save_entries(conn, entries, "csv")
    return dict(
        valid_count=len(entries),
        errors=errors,
        committed=committed,
        preview_token=preview_token,
        items=[
            {
                **r,
                "net_pnl": net(r),
                "external_position_id": by_id[r["position_id"]]["external_position_id"],
            }
            for r in entries[:10]
        ],
    )


def totals(rows):
    return dict(
        count=len(rows),
        position_count=len({r["position_id"] for r in rows}),
        net_pnl=math.fsum(net(r) for r in rows) if rows else None,
        components={
            key: (
                math.fsum(r[key] * (-1 if key == "fees" else 1) for r in rows)
                if rows
                else None
            )
            for key in COMPONENTS
        },
    )


def groups(rows, field):
    grouped = defaultdict(list)
    for row in rows:
        label = (
            f"{row['ticker']} · {row['country']} · {row['asset_class']}"
            if field == "ticker"
            else row[field]
        )
        grouped[label or "未分類"].append(row)
    return sorted(
        [dict(label=label, **totals(items)) for label, items in grouped.items()],
        key=lambda row: (-abs(row["net_pnl"]), row["label"]),
    )


def period_starts(day):
    return dict(
        day=day.isoformat(),
        week=(day - timedelta(days=day.weekday())).isoformat(),
        month=day.replace(day=1).isoformat(),
        year=day.replace(month=1, day=1).isoformat(),
    )


def history_start(day):
    """Read enough for YTD totals and the existing 12-week charts."""
    return min(
        day.replace(month=1, day=1), day - timedelta(days=day.weekday(), weeks=12)
    )


def summarize(entries, positions, as_of, currency=None, trade_sheet_id=None):
    day = parse_day(as_of)
    monday = day - timedelta(days=day.weekday())
    recent_start = monday - timedelta(weeks=12)
    start = history_start(day)
    starts = period_starts(day)
    selected = [
        p
        for p in positions
        if not p.get("deleted_at")
        and (not trade_sheet_id or p.get("linked_trade_sheet_id") == trade_sheet_id)
    ]
    position_ids = {p["id"] for p in selected}
    scoped = [
        r
        for r in entries
        if r["position_id"] in position_ids
        and start.isoformat() <= r["pnl_date"] <= as_of
    ]
    currencies = sorted(
        {r["currency"] for r in scoped}
        | {
            str(p.get("currency") or "").strip().upper()
            for p in selected
            if re.fullmatch(r"[A-Za-z]{3}", str(p.get("currency") or "").strip())
        }
    )
    currency = currency or (
        "USD" if "USD" in currencies else next(iter(currencies), "")
    )
    if currency and currency not in currencies:
        raise CurrencyUnavailable("此範圍沒有所選幣別")
    rows = [r for r in scoped if r["currency"] == currency]
    period_rows = {
        key: [r for r in rows if r["pnl_date"] >= stamp]
        for key, stamp in starts.items()
    }
    monthly_rows = defaultdict(list)
    for row in period_rows["year"]:
        monthly_rows[row["pnl_date"][:7] + "-01"].append(row)
    monthly_rows.setdefault(starts["month"], [])
    daily_rows, weekly_rows = defaultdict(list), defaultdict(list)
    for row in rows:
        if row["pnl_date"] < recent_start.isoformat():
            continue
        daily_rows[row["pnl_date"]].append(row)
        stamp = date.fromisoformat(row["pnl_date"])
        weekly_rows[(stamp - timedelta(days=stamp.weekday())).isoformat()].append(row)
    daily_rows.setdefault(as_of, [])
    weekly_rows.setdefault(monday.isoformat(), [])
    day_rows = daily_rows[as_of]
    week_rows = [r for r in rows if r["pnl_date"] >= monday.isoformat()]
    current = [
        p
        for p in selected
        if p.get("status") != "closed"
        and str(p.get("currency") or "").strip().upper() == currency
        and (p.get("trade_date") or "") <= as_of
    ]
    return dict(
        as_of=as_of,
        week_start=monday.isoformat(),
        history_start=start.isoformat(),
        month_start=starts["month"],
        year_start=starts["year"],
        currency=currency,
        currencies=currencies,
        source="user_input",
        day=totals(day_rows),
        week=totals(week_rows),
        month=totals(period_rows["month"]),
        year=totals(period_rows["year"]),
        missing_active_count=len(
            {p["id"] for p in current} - {r["position_id"] for r in day_rows}
        ),
        daily=[
            dict(date=d, **totals(items))
            for d, items in sorted(daily_rows.items(), reverse=True)
        ],
        weekly=[
            dict(
                start_date=d,
                end_date=min(
                    as_of, (date.fromisoformat(d) + timedelta(days=6)).isoformat()
                ),
                recorded_days=len({r["pnl_date"] for r in items}),
                **totals(items),
            )
            for d, items in sorted(weekly_rows.items(), reverse=True)
        ],
        monthly=[
            dict(date=d, **totals(items))
            for d, items in sorted(monthly_rows.items(), reverse=True)
        ],
        yearly=[dict(date=starts["year"], **totals(period_rows["year"]))],
        composition={
            key: {
                field: groups(period, field)
                for field in ("ticker", "country", "asset_class", "book")
            }
            for key, period in period_rows.items()
        },
        entries=[
            dict(row, net_pnl=net(row))
            for row in sorted(day_rows, key=lambda r: r["position_id"])
        ],
    )


def pnl_summary(as_of=None, currency=None, trade_sheet_id=None):
    as_of = today_taipei().isoformat() if as_of is None else as_of
    day = parse_day(as_of)
    start = history_start(day)
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN")
        positions = positions_in(conn)
        entries = [
            dict(row)
            for row in conn.execute(
                """SELECT e.*, p.ticker,p.country,p.asset_class,p.book,p.external_position_id
            FROM position_pnl_entries e JOIN positions p ON p.id=e.position_id
            WHERE p.deleted_at IS NULL AND e.pnl_date >= ? AND e.pnl_date <= ?""",
                (start.isoformat(), as_of),
            )
        ]
    return summarize(entries, positions, as_of, currency, trade_sheet_id)
