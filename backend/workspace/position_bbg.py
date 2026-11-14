"""BBG quote-driven, explicitly sized price P&L estimates, separate from cash ledger."""

import hashlib
import json
import math
import os
import re
import threading
from collections import defaultdict
from datetime import date, timedelta

from backend.market.bloomberg_client import (
    _historical_rows,
    connection_status,
    create_job,
)
from backend.market.bloomberg_client import (
    update_job as _update_job,
)
from backend.storage.sqlite_store import (
    SHARED_DB,
    connect,
    list_positions,
    new_id,
    utc_now,
)
from backend.workspace.position_pnl import (
    CurrencyUnavailable,
    groups,
    history_start,
    parse_day,
    period_starts,
    today_taipei,
    totals,
)

LOCK = threading.Lock()
SETTING_KEYS = ("model", "ticker", "field", "effective_from", "dv01", "multiplier")


def update_job(job_id, status, progress, message, result=None):
    _update_job(
        job_id, status, progress, message, {**(result or {}), "owner_pid": os.getpid()}
    )


def settings(payload):
    model = str(payload.get("bbg_model") or "")
    if not model:
        return {}
    if model not in {"price_per_100", "yield_dv01", "future_points"}:
        raise ValueError("請選擇有效的 BBG 估值方式")
    ticker = str(payload.get("bbg_ticker") or "").strip()
    if not ticker or len(ticker) > 150 or any(ord(c) < 32 for c in ticker):
        raise ValueError("請填寫實際 BBG 商品代碼，含市場後綴")
    field = payload.get("bbg_field") or "PX_LAST"
    if field not in {"PX_LAST", "YLD_YTM_MID"} or (
        model != "yield_dv01" and field != "PX_LAST"
    ):
        raise ValueError("價格估值使用 PX_LAST；利率估值可用 PX_LAST 或 YLD_YTM_MID")
    effective = parse_day(payload.get("bbg_effective_from")).isoformat()
    if model == "price_per_100" and (
        not ticker.upper().endswith((" GOVT", " CORP"))
        or re.match(r"^GT(?:[A-Z]{2,4})?\d+(?:Y)? GOVT$", ticker.upper())
    ):
        raise ValueError("債券價格估值須填實際券號（Govt／Corp），不能用通用基準代碼")
    if model == "future_points" and not re.fullmatch(
        r"[A-Z0-9]+[FGHJKMNQUVXZ]\d{1,4} COMDTY", ticker.upper()
    ):
        raise ValueError("期貨須填實際到期合約，例如 TYZ6 Comdty；不使用連續合約")
    result = dict(model=model, ticker=ticker, field=field, effective_from=effective)
    for key, required_model in [
        ("dv01", "yield_dv01"),
        ("multiplier", "future_points"),
    ]:
        if model == required_model:
            try:
                value = float(payload.get("bbg_" + key) or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("請填寫正數部位 DV01／合約乘數") from exc
            if not math.isfinite(value) or value <= 0:
                raise ValueError("請填寫正數部位 DV01／合約乘數")
            result[key] = value
    return result


def spec_for(position):
    if position.get("deleted_at"):
        raise ValueError("此部位已刪除，請先復原")
    details = position.get("details")
    cfg = details.get("bbg_valuation") if isinstance(details, dict) else None
    ledger = details.get("execution_ledger") if isinstance(details, dict) else False
    if position.get("status") == "closed" and not ledger:
        raise ValueError(
            "已關閉；BBG 固定規模估算不回放已平倉部位，請另登錄實際每日損益"
        )
    if not cfg:
        raise ValueError("待設定 BBG 代碼與估值方式")
    if not isinstance(cfg, dict):
        raise ValueError("BBG 估值設定格式無效，請重新設定")
    cfg = settings({"bbg_" + k: v for k, v in cfg.items()})

    def number(key, positive=False):
        value = float(position.get(key) or 0)
        if not math.isfinite(value) or (positive and value <= 0):
            raise ValueError("待填實際本金／數量與成交價格")
        return value

    direction = number("direction")
    if direction not in {-1, 1}:
        raise ValueError("方向須為 1 或 -1")
    trade_date = parse_day(position.get("trade_date")).isoformat()
    if cfg["effective_from"] < trade_date:
        raise ValueError("規模適用起日不可早於交易日")
    entry = number("entry_price", cfg["model"] != "yield_dv01")
    currency = str(position.get("currency") or "").strip().upper()
    if not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("待填部位幣別")
    asset = position.get("asset_class")
    if (
        asset == "fx_swap"
        or (cfg["model"] == "price_per_100" and asset not in {"bond", "cash"})
        or (cfg["model"] == "future_points" and asset != "future")
    ):
        raise ValueError("此商品不適用所選估值方式；FX Swap 需完整現金流估值")
    scale = (
        number("notional", True) / 100
        if cfg["model"] == "price_per_100"
        else (
            cfg["dv01"] * 100
            if cfg["model"] == "yield_dv01"
            else number("quantity", True) * cfg["multiplier"]
        )
    )
    execution_items = None
    if ledger:
        from backend.workspace.position_executions import records

        if "_executions" in position:
            execution_items = [r for r in position["_executions"] if not r["voided_at"]]
        else:
            with connect(SHARED_DB) as conn:
                execution_items = records(conn, position["id"])
        if not execution_items or cfg["model"] != "yield_dv01":
            raise ValueError("逐批利率成交資料缺失或估值方式不符")
    return dict(
        **cfg,
        **({"executions": execution_items} if execution_items else {}),
        position_id=position["id"],
        currency=currency,
        direction=direction,
        entry=entry,
        trade_date=trade_date,
        scale=scale,
    )


def fingerprint(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def flows(spec, quotes, as_of):
    if spec.get("executions"):
        from backend.workspace.position_executions import quote_flows

        return quote_flows(spec["executions"], quotes, as_of)
    observations = sorted(
        {
            r["date"]: float(r["value"])
            for r in quotes
            if r["date"] <= as_of and math.isfinite(float(r["value"]))
        }.items()
    )
    results = []
    previous = None
    for stamp, value in observations:
        if stamp < spec["effective_from"] or stamp < spec["trade_date"]:
            previous = (stamp, value)
            continue
        baseline = (
            spec["entry"]
            if stamp == spec["trade_date"]
            else (
                previous[1]
                if previous
                and previous[0] >= spec["trade_date"]
                and (date.fromisoformat(stamp) - date.fromisoformat(previous[0])).days
                <= 7
                else None
            )
        )
        if baseline is not None:
            pnl = (
                (value - baseline)
                * spec["direction"]
                * spec["scale"]
                * (-1 if spec["model"] == "yield_dv01" else 1)
            )
            results.append(
                dict(pnl_date=stamp, price_pnl=pnl, value=value, baseline=baseline)
            )
        previous = (stamp, value)
    return results


def summary(as_of=None, currency=None, trade_sheet_id=None, *, positions_snapshot=None):
    as_of = as_of or today_taipei().isoformat()
    day = parse_day(as_of)
    monday = (day - timedelta(days=day.weekday())).isoformat()
    recent_start = (day - timedelta(days=day.weekday(), weeks=12)).isoformat()
    start = history_start(day).isoformat()
    starts = period_starts(day)
    positions = [
        p
        for p in (
            list_positions(None) if positions_snapshot is None else positions_snapshot
        )
        if not p.get("deleted_at")
        and (not trade_sheet_id or p.get("linked_trade_sheet_id") == trade_sheet_id)
    ]
    currencies = sorted(
        {
            str(p.get("currency") or "").strip().upper()
            for p in positions
            if re.fullmatch("[A-Za-z]{3}", str(p.get("currency") or "").strip())
        }
    )
    currency = currency or (
        "USD" if "USD" in currencies else next(iter(currencies), "")
    )
    if currency and currency not in currencies:
        raise CurrencyUnavailable("此範圍沒有所選幣別")
    positions = [
        p for p in positions if str(p.get("currency") or "").strip().upper() == currency
    ]
    rows, details = [], []
    ledger_ids = set()
    curve_ledgers = []
    ledger_periods = {period: [] for period in starts}
    ledger_months = defaultdict(list)
    ledger_weeks = defaultdict(list)
    with connect(SHARED_DB) as conn:
        active_jobs = conn.execute(
            "SELECT * FROM refresh_jobs WHERE mode='position_pnl' AND status IN ('queued','running') ORDER BY created_at DESC,rowid DESC"
        ).fetchall()
        last_job = None
        for pending in active_jobs:
            if json.loads(pending["result_json"]).get("owner_pid") != os.getpid():
                conn.execute(
                    "UPDATE refresh_jobs SET status='failed',message=? WHERE id=?",
                    ("服務已重新啟動，請重新更新 BBG 損益", pending["id"]),
                )
            elif last_job is None:
                last_job = dict(pending)
        if last_job is None:
            latest = conn.execute(
                "SELECT * FROM refresh_jobs WHERE mode='position_pnl' ORDER BY created_at DESC,rowid DESC LIMIT 1"
            ).fetchone()
            last_job = dict(latest) if latest else None
        for position in positions:
            detail = dict(
                position_id=position["id"],
                ticker=position["ticker"],
                country=position["country"],
                status="missing",
                message="",
                daily=None,
                weekly=None,
                monthly=None,
                yearly=None,
                last_date=None,
                source_time=None,
            )
            try:
                spec = spec_for(position)
                detail["bbg_ticker"] = spec["ticker"]
                detail["model"] = spec["model"]
                caches = conn.execute(
                    "SELECT * FROM position_bbg_valuations WHERE position_id=? AND config_hash=? ORDER BY rowid",
                    (position["id"], fingerprint(spec)),
                ).fetchall()
                if not caches and not spec.get("executions"):
                    raise ValueError("尚無本設定的 BBG 行情，請連線並更新")
                merged = {}
                for cache in caches:
                    if cache["error"]:
                        continue
                    for quote in json.loads(cache["quotes_json"]):
                        if quote["date"] <= as_of:
                            merged[quote["date"]] = {
                                **quote,
                                "source_time": cache["source_time"],
                            }
                quotes = list(merged.values())
                if (
                    not quotes
                    and caches
                    and caches[-1]["error"]
                    and not spec.get("executions")
                ):
                    raise ValueError(caches[-1]["error"])
                detail["last_date"] = max((q["date"] for q in quotes), default=None)
                detail["source_time"] = (
                    merged[detail["last_date"]]["source_time"]
                    if detail["last_date"]
                    else None
                )
                estimates = flows(spec, quotes, as_of)
                current = []
                for flow in estimates:
                    if flow["pnl_date"] < start:
                        continue
                    row = dict(
                        position_id=position["id"],
                        ticker=position["ticker"],
                        country=position["country"],
                        asset_class=position["asset_class"],
                        book=position["book"],
                        currency=currency,
                        carry=0,
                        other=0,
                        **flow,
                    )
                    row.setdefault("realized", 0)
                    row.setdefault("unrealized_change", flow["price_pnl"])
                    row.setdefault("fees", 0)
                    rows.append(row)
                    current.append(row)
                daily = [r["price_pnl"] for r in current if r["pnl_date"] == as_of]
                weekly = [r["price_pnl"] for r in current if r["pnl_date"] >= monday]
                if spec.get("executions"):
                    from backend.workspace.position_executions import marked_state

                    marked = marked_state(spec["executions"], quotes, as_of)
                    detail["lifetime"] = marked["net_pnl"] if marked else None
                detail.update(
                    daily=math.fsum(daily) if daily else None,
                    weekly=math.fsum(weekly) if weekly else None,
                    monthly=(
                        math.fsum(
                            r["price_pnl"]
                            for r in current
                            if r["pnl_date"] >= starts["month"]
                        )
                        if any(r["pnl_date"] >= starts["month"] for r in current)
                        else None
                    ),
                    yearly=(
                        math.fsum(
                            r["price_pnl"]
                            for r in current
                            if r["pnl_date"] >= starts["year"]
                        )
                        if any(r["pnl_date"] >= starts["year"] for r in current)
                        else None
                    ),
                    status="ok" if daily else "missing",
                    message=(
                        (
                            "逐批利率回放，含已登錄成本、未含 carry"
                            if spec.get("executions")
                            else "BBG 行情變動估算"
                        )
                        if daily
                        else "所選日缺少當日或前一筆有效報價；未補值"
                    ),
                )
                if spec.get("executions"):
                    from backend.workspace.position_executions import period_flow

                    ledger_ids.add(position["id"])
                    curve_ledgers.append(
                        dict(
                            position_id=position["id"],
                            executions=spec["executions"],
                            quotes=quotes,
                        )
                    )
                    metadata = {
                        key: position[key]
                        for key in (
                            "ticker",
                            "country",
                            "asset_class",
                            "book",
                            "currency",
                        )
                    }
                    metadata["position_id"] = position["id"]
                    for period, begin in starts.items():
                        value = period_flow(spec["executions"], quotes, begin, as_of)
                        detail[
                            {
                                "day": "daily",
                                "week": "weekly",
                                "month": "monthly",
                                "year": "yearly",
                            }[period]
                        ] = (
                            value["price_pnl"] if value else None
                        )
                        if value:
                            ledger_periods[period].append({**metadata, **value})
                    week_begin = date.fromisoformat(recent_start)
                    while week_begin <= day:
                        week_end = min(day, week_begin + timedelta(days=6)).isoformat()
                        value = period_flow(
                            spec["executions"], quotes, week_begin.isoformat(), week_end
                        )
                        if value:
                            ledger_weeks[week_begin.isoformat()].append(
                                {**metadata, **value}
                            )
                        week_begin += timedelta(days=7)
                    for month in range(1, day.month + 1):
                        begin = date(day.year, month, 1)
                        next_month = (
                            date(day.year + 1, 1, 1)
                            if month == 12
                            else date(day.year, month + 1, 1)
                        )
                        end = min(day, next_month - timedelta(days=1)).isoformat()
                        value = period_flow(
                            spec["executions"], quotes, begin.isoformat(), end
                        )
                        if value:
                            ledger_months[begin.isoformat()].append(
                                {**metadata, **value}
                            )
                if caches and caches[-1]["error"]:
                    detail["message"] += (
                        "；最近擷取失敗，目前顯示已儲存行情：" + caches[-1]["error"]
                    )
            except (ValueError, TypeError, KeyError) as exc:
                detail["message"] = str(exc)
            details.append(detail)
    period_rows = {
        key: [
            r
            for r in rows
            if r["position_id"] not in ledger_ids and r["pnl_date"] >= stamp
        ]
        + ledger_periods[key]
        for key, stamp in starts.items()
    }
    monthly = defaultdict(list)
    for row in rows:
        if row["position_id"] not in ledger_ids and row["pnl_date"] >= starts["year"]:
            monthly[row["pnl_date"][:7] + "-01"].append(row)
    for month, values in ledger_months.items():
        monthly[month].extend(values)
    monthly.setdefault(starts["month"], [])
    daily, weekly = defaultdict(list), defaultdict(list)
    for row in rows:
        if row["pnl_date"] < recent_start:
            continue
        daily[row["pnl_date"]].append(row)
        stamp = date.fromisoformat(row["pnl_date"])
        if row["position_id"] not in ledger_ids:
            weekly[(stamp - timedelta(days=stamp.weekday())).isoformat()].append(row)
    for week, values in ledger_weeks.items():
        weekly[week].extend(values)
    daily.setdefault(as_of, [])
    weekly.setdefault(monday, [])

    def total(items):
        result = totals(items)
        return {k: v for k, v in result.items() if k != "components"}

    from backend.workspace.position_performance import cumulative_points

    curve = cumulative_points(
        rows, starts["year"], as_of, len(positions), curve_ledgers
    )
    return dict(
        cumulative=curve,
        latest_data_date=max(
            (d["last_date"] for d in details if d["last_date"]), default=None
        ),
        as_of=as_of,
        week_start=monday,
        month_start=starts["month"],
        year_start=starts["year"],
        currency=currency,
        currencies=currencies,
        source="bloomberg",
        last_job=last_job,
        day=total(period_rows["day"]),
        week=total(period_rows["week"]),
        month=total(period_rows["month"]),
        year=total(period_rows["year"]),
        positions=details,
        missing_count=sum(d["daily"] is None for d in details),
        daily=[
            dict(date=d, **total(items))
            for d, items in sorted(daily.items(), reverse=True)
        ],
        weekly=[
            dict(date=d, **total(items))
            for d, items in sorted(weekly.items(), reverse=True)
        ],
        monthly=[
            dict(date=d, **total(items))
            for d, items in sorted(monthly.items(), reverse=True)
        ],
        yearly=[dict(date=starts["year"], **total(period_rows["year"]))],
        composition={
            period: {
                field: [
                    {key: value for key, value in group.items() if key != "components"}
                    for group in groups(items, field)
                ]
                for field in ("ticker", "country", "asset_class", "book")
            }
            for period, items in period_rows.items()
        },
    )


def run_refresh(job_id, payload):
    if not LOCK.acquire(blocking=False):
        update_job(job_id, "blocked", 1, "另一筆 BBG 部位損益更新正在進行")
        return
    try:
        as_of = payload.get("as_of") or today_taipei().isoformat()
        day = parse_day(as_of)
        positions = [
            p
            for p in list_positions(None)
            if not payload.get("trade_sheet_id")
            or p.get("linked_trade_sheet_id") == payload["trade_sheet_id"]
        ]
        specs = []
        issues = []
        for position in positions:
            try:
                specs.append(spec_for(position))
            except (ValueError, TypeError) as exc:
                issues.append(dict(position_id=position["id"], message=str(exc)))
        update_job(job_id, "running", 0, "正在確認 Bloomberg 連線")
        connection = connection_status(force=True)
        if not connection.get("connected"):
            update_job(
                job_id,
                "offline",
                1,
                connection.get("message") or "Bloomberg 未連線",
                dict(connection=connection, issues=issues),
            )
            return
        if not specs:
            update_job(
                job_id,
                "partial",
                1,
                "Bloomberg 已連線；請先補上部位的 BBG 估值設定",
                dict(connection=connection, issues=issues),
            )
            return
        earliest = min(
            [history_start(day).isoformat()]
            + [
                s["executions"][0]["executed_at"][:10]
                for s in specs
                if s.get("executions")
            ]
        )
        start = (date.fromisoformat(earliest) - timedelta(days=14)).isoformat()
        batches = defaultdict(list)
        for spec in specs:
            batches[spec["field"]].append(spec)
        completed = 0
        update_job(job_id, "running", 0.02, "Bloomberg 已連線，正在擷取部位行情")
        for field, group in batches.items():
            for offset in range(0, len(group), 8):
                batch = group[offset : offset + 8]
                tickers = list(dict.fromkeys(s["ticker"] for s in batch))
                fetched = {}
                errors = {}
                try:
                    quotes = _historical_rows(
                        tickers, field, start, as_of, trading_days_only=True
                    )
                    for quote in quotes:
                        fetched.setdefault(quote["ticker"].upper(), []).append(quote)
                except Exception as exc:
                    if len(tickers) == 1:
                        errors[tickers[0].upper()] = str(exc)
                    else:
                        for ticker in tickers:
                            try:
                                fetched[ticker.upper()] = _historical_rows(
                                    [ticker],
                                    field,
                                    start,
                                    as_of,
                                    trading_days_only=True,
                                )
                            except Exception as single:
                                errors[ticker.upper()] = str(single)
                with connect(SHARED_DB) as conn:
                    if not conn.in_transaction:
                        conn.execute("BEGIN IMMEDIATE")
                    for spec in batch:
                        if not conn.execute(
                            "SELECT 1 FROM positions WHERE id=? AND deleted_at IS NULL",
                            (spec["position_id"],),
                        ).fetchone():
                            issues.append(
                                dict(
                                    position_id=spec["position_id"],
                                    message="部位已刪除，略過本次行情寫入",
                                )
                            )
                            completed += 1
                            continue
                        quotes = fetched.get(spec["ticker"].upper(), [])
                        valid = []
                        for q in quotes:
                            try:
                                value = float(q["value"])
                                stamp = date.fromisoformat(q["date"]).isoformat()
                                if (
                                    q["ticker"].upper() == spec["ticker"].upper()
                                    and start <= stamp <= as_of
                                    and math.isfinite(value)
                                ):
                                    valid.append(dict(date=stamp, value=value))
                            except (TypeError, ValueError, KeyError):
                                continue
                        error = errors.get(spec["ticker"].upper()) or (
                            "" if valid else "BBG 未回傳有效行情"
                        )
                        conn.execute(
                            "INSERT INTO position_bbg_valuations VALUES(?,?,?,?,?,?,?)",
                            (
                                new_id("bbgpos"),
                                spec["position_id"],
                                fingerprint(spec),
                                json.dumps(spec),
                                json.dumps(valid),
                                utc_now(),
                                error,
                            ),
                        )
                        if error:
                            issues.append(
                                dict(position_id=spec["position_id"], message=error)
                            )
                        completed += 1
                update_job(
                    job_id,
                    "running",
                    0.02 + 0.98 * completed / len(specs),
                    f"已更新 {completed}/{len(specs)} 筆部位",
                    dict(issues=issues),
                )
        update_job(
            job_id,
            "partial" if issues else "success",
            1,
            "BBG 部位行情更新完成",
            dict(connection=connection, issues=issues),
        )
    except Exception as exc:
        update_job(job_id, "failed", 1, str(exc))
    finally:
        LOCK.release()


def start_refresh(payload):
    parse_day(payload.get("as_of") or today_taipei().isoformat())
    job_id = create_job("position_pnl")
    update_job(job_id, "queued", 0, "等待連接 Bloomberg")
    return job_id
