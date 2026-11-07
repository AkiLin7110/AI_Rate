"""Read-only yield strategy research, normalized to one unit of DV01 (bp P&L)."""

from __future__ import annotations

import csv
import io
import math
import statistics
from datetime import date

from backend.market.relative_value import (
    basket_history,
    derived_instruments,
    normal_profile,
)
from backend.storage.sqlite_store import COUNTRIES, COUNTRY_DIR, connect


def _valid_points(rows):
    points = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["observation_date"]).isoformat()
            value = float(row["value"])
            if math.isfinite(value) and -100 <= value <= 1000:
                points[day] = {**dict(row), "observation_date": day, "value": value}
        except (ValueError, TypeError, KeyError):
            continue
    return [points[day] for day in sorted(points)]


def _history(country, series_id):
    with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
        rows = conn.execute(
            """SELECT observation_date,value,source FROM observations
               WHERE series_id=? AND value IS NOT NULL
                 AND COALESCE(source_run_id,'') NOT LIKE 'seed%'
                 AND LOWER(source) IN ('bloomberg', 'official')
               ORDER BY observation_date""",
            (series_id,),
        ).fetchall()
    return _valid_points(rows)


def catalog():
    items = []
    histories = {}

    def history(country, series_id):
        key = (country, series_id)
        if key not in histories:
            histories[key] = _history(country, series_id)
        return histories[key]

    for country in COUNTRIES:
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            rows = conn.execute(
                """SELECT series_id,country,name,ticker,tenor,asset_class,unit
                   FROM instruments WHERE active=1 AND unit='pct'
                   AND asset_class IN ('cash','bond','irs') ORDER BY name"""
            ).fetchall()
        for row in rows:
            points = history(country, row["series_id"])
            items.append(
                dict(
                    **dict(row),
                    kind="yield",
                    display_unit="pct",
                    countries=[country],
                    points=len(points),
                    first_date=points[0]["observation_date"] if points else None,
                    last_date=points[-1]["observation_date"] if points else None,
                )
            )
    return [*items, *derived_instruments(items, history)]


def _number(payload, name, default, low, high, integer=False):
    raw = payload.get(name, default)
    try:
        value = float(raw)
    except (ValueError, TypeError):
        raise ValueError(f"{name} 必須是數字") from None
    if (
        isinstance(raw, bool)
        or not math.isfinite(value)
        or not low <= value <= high
        or (integer and not value.is_integer())
    ):
        raise ValueError(f"{name} 必須介於 {low} 與 {high} 之間")
    return int(value) if integer else value


def parameters(payload):
    if not isinstance(payload, dict):
        raise ValueError("回測參數必須是物件")
    try:
        start = date.fromisoformat(payload.get("start_date", ""))
        end = date.fromisoformat(payload.get("end_date", ""))
    except (ValueError, TypeError):
        raise ValueError("請輸入有效的開始與結束日期") from None
    if start > end or (end - start).days > 365 * 30:
        raise ValueError("日期必須先後正確，且期間不可超過 30 年")
    strategy = payload.get("strategy", "momentum")
    if strategy not in ("momentum", "mean_reversion"):
        raise ValueError("不支援的回測策略")
    country = payload.get("country", "US")
    if country not in (*COUNTRIES, "all"):
        raise ValueError("不支援的國家")
    kind = payload.get("kind", "yield")
    if kind not in ("yield", "cross_country", "curve", "all"):
        raise ValueError("不支援的商品類別")
    return dict(
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        country=country,
        strategy=strategy,
        kind=kind,
        normal_lookback=_number(payload, "normal_lookback", 60, 2, 2520, True),
        lookback=_number(payload, "lookback", 20, 2, 252, True),
        holding_period=_number(payload, "holding_period", 5, 1, 252, True),
        threshold_bp=_number(payload, "threshold_bp", 5, 0.01, 1000),
        cost_bp=_number(payload, "cost_bp", 1, 0, 100),
    )


def csv_history(text):
    if not isinstance(text, str) or len(text) > 2_000_000:
        raise ValueError("CSV 必須是文字且不可超過 2 MB")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames != ["date", "value"]:
        raise ValueError("CSV 標頭必須是 date,value；利率單位為百分比，例如 4.25")
    rows = []
    seen = set()
    for index, row in enumerate(reader, 2):
        try:
            day = date.fromisoformat(row["date"]).isoformat()
            value = float(row["value"])
            if (
                not math.isfinite(value)
                or not -100 <= value <= 1000
                or day in seen
                or None in row
            ):
                raise ValueError()
        except (TypeError, ValueError, KeyError):
            raise ValueError(
                f"CSV 第 {index} 行日期或數值無效（利率須介於 -100% 與 1000%），或日期重複"
            ) from None
        seen.add(day)
        rows.append(dict(observation_date=day, value=value, source="user_csv"))
        if len(rows) > 20000:
            raise ValueError("CSV 不可超過 20,000 筆行情")
    if not rows:
        raise ValueError("CSV 沒有行情")
    return _valid_points(rows)


def _signal(points, index, p):
    if index < p["lookback"]:
        return 0, 0.0
    value = points[index]["value"]
    if p["strategy"] == "momentum":
        delta = (value - points[index - p["lookback"]]["value"]) * 100
        direction = -1 if delta > 0 else 1
    else:
        mean = statistics.fmean(
            row["value"] for row in points[index - p["lookback"] : index]
        )
        delta = (value - mean) * 100
        direction = 1 if delta > 0 else -1
    triggered = abs(delta) >= p["threshold_bp"] or math.isclose(
        abs(delta), p["threshold_bp"], rel_tol=1e-10, abs_tol=1e-10
    )
    return (direction if triggered else 0), delta


def simulate(points, p):
    points = [x for x in points if x["observation_date"] <= p["end_date"]]
    in_range = [
        i for i, x in enumerate(points) if x["observation_date"] >= p["start_date"]
    ]
    daily = {i: 0.0 for i in in_range}
    trades = []
    i = max(p["lookback"], in_range[0] if in_range else len(points))
    while i < len(points) - 1:
        direction, delta = _signal(points, i, p)
        if not direction:
            i += 1
            continue
        entry = i + 1
        target = entry + p["holding_period"]
        mark = min(target, len(points) - 1)
        closed = target < len(points)
        gross = direction * (points[entry]["value"] - points[mark]["value"]) * 100
        cost = p["cost_bp"] if closed else p["cost_bp"] / 2
        daily[entry] -= p["cost_bp"] / 2
        for j in range(entry + 1, mark + 1):
            daily[j] += direction * (points[j - 1]["value"] - points[j]["value"]) * 100
        if closed:
            daily[mark] -= p["cost_bp"] / 2
        trades.append(
            dict(
                signal_date=points[i]["observation_date"],
                entry_date=points[entry]["observation_date"],
                mark_date=points[mark]["observation_date"],
                direction=direction,
                signal_bp=delta,
                entry_yield=points[entry]["value"],
                mark_yield=points[mark]["value"],
                status="closed" if closed else "open",
                gross_bp=gross,
                cost_bp=cost,
                net_bp=gross - cost,
            )
        )
        i = mark
        if not closed:
            break
    equity = []
    cumulative = peak = drawdown = 0.0
    for index, pnl in daily.items():
        cumulative += pnl
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
        equity.append(dict(date=points[index]["observation_date"], net_bp=cumulative))
    closed_trades = [t for t in trades if t["status"] == "closed"]
    signal = None
    if points and in_range and len(points) > p["lookback"]:
        direction, delta = _signal(points, len(points) - 1, p)
        if direction:
            signal = dict(
                date=points[-1]["observation_date"],
                direction=direction,
                signal_bp=delta,
                yield_pct=points[-1]["value"],
                age_days=(
                    date.fromisoformat(p["end_date"])
                    - date.fromisoformat(points[-1]["observation_date"])
                ).days,
            )
    enough = bool(in_range) and len(points) - 1 > max(p["lookback"], in_range[0])
    return dict(
        status="ok" if enough else "insufficient_data",
        observation_count=len(in_range),
        warmup_count=len(points) - len(in_range),
        first_date=points[in_range[0]]["observation_date"] if in_range else None,
        last_date=points[-1]["observation_date"] if in_range else None,
        sources=sorted({s for x in points for s in x.get("sources", [x["source"]])}),
        net_bp=cumulative,
        realized_bp=sum(t["net_bp"] for t in closed_trades),
        max_drawdown_bp=drawdown,
        closed_count=len(closed_trades),
        open_count=len(trades) - len(closed_trades),
        win_rate=(
            (sum(t["net_bp"] > 0 for t in closed_trades) / len(closed_trades))
            if closed_trades
            else None
        ),
        average_trade_bp=(
            statistics.fmean(t["net_bp"] for t in closed_trades)
            if closed_trades
            else None
        ),
        signal=signal,
        trades=trades,
        equity=equity,
    )


def run_backtest(payload):
    p = parameters(payload)
    items = [
        x
        for x in catalog()
        if (p["country"] == "all" or p["country"] in x.get("countries", [x["country"]]))
        and (p["kind"] == "all" or x.get("kind", "yield") == p["kind"])
    ]
    selected = payload.get("series_id", "all")
    if selected != "all":
        items = [x for x in items if x["series_id"] == selected]
    if not items:
        raise ValueError("沒有符合條件的商品")
    csv_text = payload.get("csv_text", "")
    override = None
    if csv_text:
        if len(items) != 1 or selected == "all":
            raise ValueError("貼入 CSV 時請先選擇單一商品")
        if items[0].get("legs"):
            raise ValueError("利差與 Curve 必須使用兩腿已儲存行情，不支援 CSV 覆寫")
        override = csv_history(csv_text)
    results = []
    histories = {}

    def history(country, series_id):
        key = (country, series_id)
        if key not in histories:
            histories[key] = _history(country, series_id)
        return histories[key]

    for item in items:
        points = override if override is not None else basket_history(item, history)
        results.append(
            dict(
                instrument=item,
                normal=normal_profile(points, item, p),
                **simulate(points, p),
            )
        )
    results.sort(key=lambda r: (r["status"] == "ok", r["net_bp"]), reverse=True)
    return dict(parameters=p, results=results)
