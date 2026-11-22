"""AUD/USD 1W vs 1M calendar spread backtest, replicating FX Swap_AUD strategy 1.

The desk package ``FX SWAP/FX Swap_AUD`` (trades_strategy1.csv, report
"1. 1W/1M 日曆價差均值回歸") was reverse-engineered and is reproduced exactly
here: on its own data file all 55 trades and the summary (70.9%, A$12,696,
PF 4.32, MDD A$1,557, 4.5 days, Sharpe 3.83) match.

Rules (all from that package)
- Daily rows: every weekday from the start date, values forward-filled.
- Implied rate (their formula, kept as is):
    i(d) = ((F / S) * (1 + SOFR_ON * d / 360) - 1) * 365 / d,  F = S + pts / 1e4
  with SOFR overnight for both legs, d = 7 (AUD1W) and 30 (AUD1M).
  spread = (i(7) - i(30)) * 100 bp. For AUD/USD the true AUD rate uses S / F,
  so this spread moves opposite to the real AUD 1W-1M funding spread.
- z = (spread - mean) / sample sd over the last 20 rows including today.
- Entry at the close: z <= -1.5 LONG, z >= +1.5 SHORT (one position at a time;
  the next entry is checked from the row after an exit).
- Exit on later rows, in this order: STOP if z moves past -3 (LONG) / +3
  (SHORT); REVERT once z >= -0.2 (LONG) / <= +0.2 (SHORT); TIME after 6 rows;
  an open trade is closed at the last row.
- net bp = direction * (exit spread - entry spread) - 0.8;
  P&L A$ = net bp * 1e-4 * notional (A$20m) * 7 / 365.
- Sharpe = mean / population sd of trade P&L * sqrt(252 / average hold rows);
  return on margin uses 10% of notional.

Optional Kangaroo filter (the package's checklist, not part of its backtest):
entries only on days inside a qualifying deal's pricing-to-settlement window.

Deals: NIM <GO> screens have no Bloomberg API request, so the same Kangaroo
classification is read from bond reference data instead: members of the
Bloomberg AusBond Composite (fixed) and Credit FRN indices with IS_KANGAROO=Y
and AUD currency, dated by ANNOUNCE_DT and FIRST_SETTLE_DT. Limits: only bonds
still in the indices (matured deals are missing) and AMT_ISSUED includes later
taps. A CSV saved from a NIM/BSRCH export can be imported with ``import_deals``.
"""

from __future__ import annotations

import csv
import io
import math
import re
import statistics
import sys
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

from backend.market import aud_issuance_flow as flow

SERIES_KEYS = ("AUD Curncy", "AUD1W Curncy", "AUD1M Curncy", "SOFRRATE Index")
DEFAULTS = dict(
    start="2024-01-01",
    end="",
    z_window=20,
    z_entry=1.5,
    z_exit=0.2,
    z_stop=3.0,
    max_hold=6,
    cost_bp=0.8,
    notional_aud_mn=20,
    sides="both",
    min_size_bn=1.5,
    default_settle_bd=3,
    deal_source="all",
    add_step_z=0.5,
    add_fraction=1.0,
    max_multiple=2.0,
    reduce_z=0.75,
    reduce_fraction=0.5,
)
RANGES = dict(
    z_window=(5, 250),
    z_entry=(0.1, 5.0),
    z_exit=(0.0, 3.0),
    z_stop=(0.5, 20.0),
    max_hold=(1, 60),
    cost_bp=(0.0, 50.0),
    notional_aud_mn=(1, 10000),
    min_size_bn=(0.0, 20.0),
    default_settle_bd=(0, 10),
    add_step_z=(0.1, 10.0),
    add_fraction=(0.0, 5.0),
    max_multiple=(1.0, 10.0),
    reduce_z=(0.0, 5.0),
    reduce_fraction=(0.0, 1.0),
)
INTEGER_PARAMS = {"z_window", "max_hold", "default_settle_bd"}
CHOICES = dict(
    sides=("both", "long", "short"),
    deal_source=("all", "bloomberg", "csv"),
)
DEAL_SOURCES = {
    "all": "全部",
    "bloomberg": "Bloomberg（IS_KANGAROO）",
    "csv": "CSV 匯入",
}
COLUMN_HINTS = {
    "pricing_date": ("pricing date", "price date", "launch date", "pricing", "定價"),
    "settlement_date": ("settle", "issue date", "交割", "發行日"),
    "amount": ("amount", "amt", "size", "issued", "發行量", "金額"),
    "issuer": ("issuer", "company", "name", "ticker", "發行人"),
    "currency": ("currency", "crncy", "ccy", "幣別"),
    "country": ("country", "cntry", "國家"),
}


KANGAROO_INDICES = ("BACM0 Index", "BAFRN0 Index")
DEAL_FIELDS = [
    "SECURITY_DES",
    "ISSUER",
    "IS_KANGAROO",
    "CRNCY",
    "AMT_ISSUED",
    "ANNOUNCE_DT",
    "FIRST_SETTLE_DT",
]
BLOOMBERG_SOURCE = "bloomberg:"
_capture_lock = threading.Lock()
_capture_state: dict = {"running": False}


# --------------------------------------------------------------------------- #
# Deal import
# --------------------------------------------------------------------------- #


def _ensure_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS kangaroo_deals (
            pricing_date TEXT NOT NULL,
            settlement_date TEXT,
            issuer TEXT NOT NULL,
            amount_aud_mn REAL NOT NULL,
            source_file TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            PRIMARY KEY (pricing_date, issuer, amount_aud_mn)
        )""")


def parse_date(text: str) -> str | None:
    value = (text or "").strip()
    if not value or value.upper() in ("N.A.", "#N/A", "NA", "-"):
        return None
    for pattern in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d-%b-%y",
        "%b %d %Y",
    ):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            pass
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", value)
    if match:
        first, second, year = (int(part) for part in match.groups())
        year += 2000 if year < 100 else 0
        # Bloomberg terminals export mm/dd/yyyy; fall back to dd/mm when invalid.
        month, day = (first, second) if first <= 12 else (second, first)
        return date(year, month, day).isoformat()
    raise ValueError(f"無法辨識日期：{value}")


def parse_amount_mn(text: str) -> float | None:
    raw = (
        (text or "")
        .strip()
        .upper()
        .replace(",", "")
        .replace("A$", "")
        .replace("AUD", "")
    )
    raw = raw.replace("$", "").strip()
    if not raw or raw in ("N.A.", "#N/A", "-"):
        return None
    match = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*(BN|B|MMM|MM|MN|M|K)?", raw)
    if not match:
        raise ValueError(f"無法辨識金額：{text}")
    number, unit = float(match.group(1)), match.group(2)
    if unit in ("BN", "B", "MMM"):
        return number * 1000
    if unit in ("MM", "MN", "M"):
        return number
    if unit == "K":
        return number / 1000
    # Plain numbers: whole dollars when large, otherwise already millions.
    return number / 1e6 if number >= 1e5 else number


def _match_columns(header: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    lowered = [column.strip().lower() for column in header]
    for field, hints in COLUMN_HINTS.items():
        for hint in hints:
            index = next((i for i, name in enumerate(lowered) if hint in name), None)
            if index is not None and index not in found.values():
                found[field] = index
                break
    missing = {"pricing_date", "amount", "issuer"} - set(found)
    if missing:
        raise ValueError("CSV 缺少欄位：" + "、".join(sorted(missing)))
    return found


def parse_deals(text: str) -> tuple[list[dict], int]:
    """Return (Kangaroo deals in AUD, rows skipped as non-AUD or Australian)."""
    rows = [
        row
        for row in csv.reader(io.StringIO(text.lstrip("﻿")))
        if any(cell.strip() for cell in row)
    ]
    if len(rows) < 2:
        raise ValueError("CSV 沒有交易資料")
    columns = _match_columns(rows[0])
    deals, skipped = [], 0
    for line, row in enumerate(rows[1:], start=2):
        cell = lambda field: (
            row[columns[field]]
            if field in columns and columns[field] < len(row)
            else ""
        )  # noqa: E731
        currency = cell("currency").strip().upper()
        country = cell("country").strip().upper()
        if (currency and currency != "AUD") or country in ("AU", "AUSTRALIA"):
            skipped += 1
            continue
        try:
            pricing = parse_date(cell("pricing_date"))
            amount = parse_amount_mn(cell("amount"))
            settlement = (
                parse_date(cell("settlement_date"))
                if "settlement_date" in columns
                else None
            )
        except ValueError as exc:
            raise ValueError(f"第 {line} 列：{exc}") from None
        if pricing is None or amount is None:
            skipped += 1
            continue
        if settlement and settlement < pricing:
            raise ValueError(f"第 {line} 列：交割日早於定價日")
        deals.append(
            dict(
                pricing_date=pricing,
                settlement_date=settlement,
                issuer=cell("issuer").strip() or "(未填)",
                amount_aud_mn=amount,
            )
        )
    if not deals:
        raise ValueError("CSV 中沒有可用的 AUD Kangaroo 交易")
    return deals, skipped


def import_deals(
    text: str, source_file: str, replace: bool = False, path: Path | None = None
) -> dict:
    deals, skipped = parse_deals(text)
    received = flow._utc_now()
    with closing(flow._connect(path)) as conn, conn:
        _ensure_table(conn)
        if replace:
            conn.execute("DELETE FROM kangaroo_deals")
        conn.executemany(
            "INSERT OR REPLACE INTO kangaroo_deals VALUES (?,?,?,?,?,?)",
            [
                (
                    d["pricing_date"],
                    d["settlement_date"],
                    d["issuer"],
                    d["amount_aud_mn"],
                    source_file[:200],
                    received,
                )
                for d in deals
            ],
        )
        total = conn.execute("SELECT COUNT(*) FROM kangaroo_deals").fetchone()[0]
    return dict(imported=len(deals), skipped=skipped, total=total)


def _reference(fetch, securities: list[str], fields: list[str]) -> list[dict]:
    """Retry with a reordered request: the Parallels bridge can reject one
    specific encoded payload every time, while the same data in another order
    goes through. Rows are keyed by security, so order does not matter."""
    last: Exception | None = None
    for attempt in range(4):
        shift = attempt % max(len(securities), 1)
        ordered = securities[shift:] + securities[:shift]
        try:
            return fetch(ordered, fields if attempt % 2 == 0 else fields[::-1])
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001 - the Parallels bridge is flaky
            last = exc
            time.sleep(1)
    raise RuntimeError(str(last).splitlines()[0][:200])


def bloomberg_kangaroo_deals(fetch=None) -> tuple[list[dict], dict]:
    """Kangaroo AUD bonds from AusBond index members' reference data."""
    if fetch is None:
        from backend.market.bloomberg_client import _reference_rows as fetch
    ids: set[str] = set()
    members_by_index = {}
    for index in KANGAROO_INDICES:
        row = _reference(fetch, [index], ["INDX_MEMBERS"])[0]
        members = row["fields"].get("INDX_MEMBERS") or []
        found = {str(next(iter(m.values()))) for m in members if m}
        members_by_index[index] = len(found)
        ids |= found
    if not ids:
        raise ValueError("Bloomberg 沒有回傳 AusBond 指數成分")
    ordered, bonds, batch, start = sorted(ids), [], 40, 0
    while start < len(ordered):
        chunk = ordered[start : start + batch]
        try:
            bonds += _reference(fetch, ["/buid/" + x for x in chunk], DEAL_FIELDS)
        except ValueError as exc:
            if "command-line" in str(exc) and batch > 1:
                batch //= 2
                continue
            raise
        start += len(chunk)
    deals = []
    for bond in bonds:
        fields = bond.get("fields", {})
        if fields.get("IS_KANGAROO") != "Y" or fields.get("CRNCY") != "AUD":
            continue
        try:
            pricing = parse_date(fields.get("ANNOUNCE_DT", ""))
            settlement = parse_date(fields.get("FIRST_SETTLE_DT", ""))
            amount = float(fields["AMT_ISSUED"]) / 1e6
        except (KeyError, TypeError, ValueError):
            continue
        if pricing is None:
            continue
        deals.append(
            dict(
                pricing_date=pricing,
                settlement_date=settlement,
                issuer=f"{fields.get('SECURITY_DES', '')}｜{fields.get('ISSUER', '')}",
                amount_aud_mn=amount,
                source_file=BLOOMBERG_SOURCE + bond["security"],
            )
        )
    return deals, dict(members=members_by_index, bonds=len(bonds), kangaroo=len(deals))


def capture_bloomberg_deals(fetch=None, path: Path | None = None) -> dict:
    deals, summary = bloomberg_kangaroo_deals(fetch)
    received = flow._utc_now()
    with closing(flow._connect(path)) as conn, conn:
        _ensure_table(conn)
        conn.execute(
            "DELETE FROM kangaroo_deals WHERE source_file LIKE ?",
            (BLOOMBERG_SOURCE + "%",),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO kangaroo_deals VALUES (?,?,?,?,?,?)",
            [
                (
                    d["pricing_date"],
                    d["settlement_date"],
                    d["issuer"],
                    d["amount_aud_mn"],
                    d["source_file"],
                    received,
                )
                for d in deals
            ],
        )
    return summary


def start_deal_capture() -> dict:
    with _capture_lock:
        if _capture_state.get("running"):
            return dict(_capture_state)
        _capture_state.clear()
        _capture_state.update(running=True, started_at=flow._utc_now())

    def work() -> None:
        try:
            result = dict(summary=capture_bloomberg_deals())
        except Exception as exc:  # noqa: BLE001 - reported to the page
            result = dict(error=str(exc)[:200])
        with _capture_lock:
            _capture_state.update(running=False, finished_at=flow._utc_now(), **result)

    threading.Thread(target=work, daemon=True).start()
    return dict(_capture_state)


def deal_capture_status() -> dict:
    with _capture_lock:
        return dict(_capture_state)


def load_deals(path: Path | None = None) -> list[dict]:
    target = path or flow.database_path()
    if not target.exists():
        return []
    with closing(flow._connect(target)) as conn:
        _ensure_table(conn)
        return [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM kangaroo_deals ORDER BY pricing_date, issuer"
            )
        ]


# --------------------------------------------------------------------------- #
# Backtest (FX Swap_AUD strategy 1)
# --------------------------------------------------------------------------- #


def desk_implied_pct(spot: float, points: float, sofr_pct: float, days: int) -> float:
    """The package's implied rate: F/S, SOFR overnight, ACT/360 USD, x365/d."""
    forward = spot + points / 1e4
    return ((forward / spot) * (1 + sofr_pct / 100 * days / 360) - 1) * 365 / days * 100


def daily_rows(series: dict, start: str, end: str, z_window: int) -> list[dict]:
    """Weekday rows from ``start``, forward-filled only from values on/after it."""
    observed = [
        {day: value for day, value in series.get(key, {}).items() if day >= start}
        for key in SERIES_KEYS
    ]
    if not all(observed):
        return []
    # SOFR publishes a day late; like the package, carry it into the last FX date.
    last_day = min(max(values) for values in observed[:3])
    if end:
        last_day = min(last_day, end)
    rows, carried = [], [None] * len(SERIES_KEYS)
    day = date.fromisoformat(start)
    while day.isoformat() <= last_day:
        key = day.isoformat()
        if day.weekday() < 5:
            for index, values in enumerate(observed):
                if key in values:
                    carried[index] = values[key]
            if None not in carried:
                spot, p1w, p1m, sofr = carried
                spread = (
                    desk_implied_pct(spot, p1w, sofr, 7)
                    - desk_implied_pct(spot, p1m, sofr, 30)
                ) * 100
                rows.append(dict(date=key, spread=spread, z=None))
        day += timedelta(days=1)
    for index, row in enumerate(rows):
        if index + 1 >= z_window:
            window = [r["spread"] for r in rows[index + 1 - z_window : index + 1]]
            sd = statistics.stdev(window)
            row["z"] = (row["spread"] - statistics.fmean(window)) / sd if sd else None
    return rows


def deal_windows(deals: list[dict], rows: list[dict], settle_bd: int) -> set[str]:
    """Row dates covered by any deal's pricing-to-settlement window."""
    dates = [row["date"] for row in rows]
    covered: set[str] = set()
    for deal in deals:
        start = next(
            (i for i, day in enumerate(dates) if day >= deal["pricing_date"]), None
        )
        if start is None:
            continue
        if deal.get("settlement_date"):
            stop = next(
                (i for i, day in enumerate(dates) if day >= deal["settlement_date"]),
                len(dates) - 1,
            )
        else:
            stop = min(start + settle_bd, len(dates) - 1)
        covered.update(dates[start : stop + 1])
    return covered


def run_desk(
    rows: list[dict], params: dict, allowed: set[str] | None = None
) -> list[dict]:
    entry_z, exit_z, stop_z = params["z_entry"], params["z_exit"], params["z_stop"]
    sides = params["sides"]
    trades, i = [], 0
    while i < len(rows):
        z = rows[i]["z"]
        direction = (
            1
            if z is not None and z <= -entry_z
            else -1 if z is not None and z >= entry_z else 0
        )
        if (
            direction == 0
            or (sides == "long" and direction < 0)
            or (sides == "short" and direction > 0)
            or (allowed is not None and rows[i]["date"] not in allowed)
        ):
            i += 1
            continue
        j, reason = i, None
        while j + 1 < len(rows):
            j += 1
            zj = rows[j]["z"]
            if zj is not None and direction * zj <= -stop_z:
                reason = "STOP"
                break
            if zj is not None and direction * zj >= -exit_z:
                reason = "REVERT"
                break
            if j - i >= params["max_hold"]:
                reason = "TIME"
                break
        if reason is None:
            if j == i:
                break
            reason = "TIME"
        net = direction * (rows[j]["spread"] - rows[i]["spread"]) - params["cost_bp"]
        trades.append(
            dict(
                entry_date=rows[i]["date"],
                exit_date=rows[j]["date"],
                direction="LONG" if direction > 0 else "SHORT",
                entry_z=rows[i]["z"],
                exit_z=rows[j]["z"],
                entry_spread=rows[i]["spread"],
                exit_spread=rows[j]["spread"],
                hold_days=j - i,
                net_bps=net,
                pnl_aud=net * 1e-4 * params["notional_aud_mn"] * 1e6 * 7 / 365,
                exit_reason=reason,
            )
        )
        i = j + 1
    return trades


def desk_metrics(trades: list[dict], rows: list[dict], notional_aud_mn: float) -> dict:
    pnl = [trade["pnl_aud"] for trade in trades]
    wins = [value for value in pnl if value > 0]
    losses = [value for value in pnl if value <= 0]
    cumulative = peak = drawdown = 0.0
    for value in pnl:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = min(drawdown, cumulative - peak)
    hold = statistics.fmean(t["hold_days"] for t in trades) if trades else None
    sd = statistics.pstdev(pnl) if len(pnl) > 1 else 0
    years = len(rows) / 252 if rows else None
    reasons: dict[str, int] = {}
    for trade in trades:
        reasons[trade["exit_reason"]] = reasons.get(trade["exit_reason"], 0) + 1
    return dict(
        trades=len(pnl),
        long=sum(t["direction"] == "LONG" for t in trades),
        short=sum(t["direction"] == "SHORT" for t in trades),
        win_rate=len(wins) / len(pnl) * 100 if pnl else None,
        total_pnl=sum(pnl),
        max_drawdown=-drawdown,
        profit_factor=(sum(wins) / -sum(losses)) if losses and sum(losses) else None,
        avg_hold=hold,
        sharpe=(
            (statistics.fmean(pnl) / sd * math.sqrt(252 / hold))
            if sd and hold
            else None
        ),
        ann_return_on_margin_pct=(
            sum(pnl) / (notional_aud_mn * 1e6 * 0.1) / years * 100 if years else None
        ),
        reasons=reasons,
    )


def simulate_capital(
    rows: list[dict], trades: list[dict], params: dict, adjust: bool = True
) -> dict:
    """Capital path for the same trades, optionally scaling in and out.

    Entries, exits and their order come from ``run_desk`` unchanged. While a
    trade is open (rows after entry, before exit), at the close:
    - reduce: once z recovers to within ``reduce_z`` on the trade's side,
      close ``reduce_fraction`` of every tranche and realise that part;
    - add: otherwise, each time z stretches another ``add_step_z`` beyond the
      entry z, add ``add_fraction`` x initial capital, up to ``max_multiple``
      x initial; no adds after a reduction.
    Each tranche pays the round-trip cost when it is opened and earns
    direction x spread change x 1e-4 x capital x 7/365, as in the desk rule.
    Without adjustments the result equals the desk trades exactly.
    """
    index = {row["date"]: k for k, row in enumerate(rows)}
    base = params["notional_aud_mn"] * 1e6
    ceiling = base * params["max_multiple"]
    scale = 1e-4 * 7 / 365
    cost = params["cost_bp"]
    equity = [0.0] * len(rows)
    realized, filled, out = 0.0, 0, []
    for trade in trades:
        i, j = index[trade["entry_date"]], index[trade["exit_date"]]
        side = 1 if trade["direction"] == "LONG" else -1
        for k in range(filled, i):
            equity[k] = realized
        entry = rows[i]
        tranches = [
            dict(
                date=entry["date"],
                kind="initial",
                capital=base,
                spread=entry["spread"],
                z=entry["z"],
            )
        ]
        open_lots = [[entry["spread"], base]]
        booked = -cost * base * scale
        adds, reduced, peak = 0, False, base

        def mark(k: int) -> float:
            spread = rows[k]["spread"]
            return sum(side * (spread - s) * c for s, c in open_lots) * scale

        equity[i] = realized + booked
        for k in range(i + 1, j):
            z = rows[k]["z"]
            if adjust and z is not None:
                invested = sum(c for _, c in open_lots)
                if (
                    params["reduce_fraction"] > 0
                    and not reduced
                    and side * z >= -params["reduce_z"]
                ):
                    part = params["reduce_fraction"]
                    booked += part * mark(k)
                    open_lots = [[s, c * (1 - part)] for s, c in open_lots]
                    reduced = True
                    tranches.append(
                        dict(
                            date=rows[k]["date"],
                            kind="reduce",
                            capital=-part * invested,
                            spread=rows[k]["spread"],
                            z=z,
                        )
                    )
                elif (
                    params["add_fraction"] > 0
                    and not reduced
                    and entry["z"] is not None
                    and side * z
                    <= -(abs(entry["z"]) + params["add_step_z"] * (adds + 1))
                    and invested < ceiling - 1e-6
                ):
                    amount = min(base * params["add_fraction"], ceiling - invested)
                    open_lots.append([rows[k]["spread"], amount])
                    booked -= cost * amount * scale
                    adds += 1
                    peak = max(peak, invested + amount)
                    tranches.append(
                        dict(
                            date=rows[k]["date"],
                            kind="add",
                            capital=amount,
                            spread=rows[k]["spread"],
                            z=z,
                        )
                    )
            equity[k] = realized + booked + mark(k)
        closing_capital = sum(c for _, c in open_lots)
        booked += mark(j)
        realized += booked
        equity[j] = realized
        filled = j + 1
        out.append(
            dict(
                entry_date=trade["entry_date"],
                exit_date=trade["exit_date"],
                direction=trade["direction"],
                exit_reason=trade["exit_reason"],
                hold_days=trade["hold_days"],
                tranches=tranches,
                closing_capital=closing_capital,
                peak_capital=peak,
                net_pnl=booked,
                return_pct=booked / peak * 100,
                desk_pnl=trade["pnl_aud"],
            )
        )
    for k in range(filled, len(rows)):
        equity[k] = realized
    top = drawdown = 0.0
    for value in equity:
        top = max(top, value)
        drawdown = max(drawdown, top - value)
    return dict(
        net_pnl=realized,
        max_drawdown=drawdown,
        add_count=sum(t["kind"] == "add" for x in out for t in x["tranches"]),
        reduce_count=sum(t["kind"] == "reduce" for x in out for t in x["tranches"]),
        stop_count=sum(x["exit_reason"] == "STOP" for x in out),
        peak_capital=max((x["peak_capital"] for x in out), default=0.0),
        trades=out,
        equity=equity,
    )


def capital_view(rows: list[dict], trades: list[dict], params: dict) -> dict:
    adjusted = simulate_capital(rows, trades, params)
    plain = simulate_capital(rows, trades, params, adjust=False)
    chart = [
        dict(
            date=row["date"],
            spread=row["spread"],
            z=row["z"],
            with_adjust=adjusted["equity"][k],
            without_adjust=plain["equity"][k],
        )
        for k, row in enumerate(rows)
    ]
    for scenario in (adjusted, plain):
        del scenario["equity"]
    return dict(with_adjust=adjusted, without_adjust=plain, chart=chart)


def clean_params(params: dict | None) -> dict:
    merged = dict(DEFAULTS)
    raw_params = params or {}
    for key, (low, high) in RANGES.items():
        raw = raw_params.get(key)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必須是數字") from None
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key} 必須介於 {low:g} 與 {high:g}")
        merged[key] = int(value) if key in INTEGER_PARAMS else value
    for key, options in CHOICES.items():
        raw = raw_params.get(key)
        if raw not in (None, ""):
            if raw not in options:
                raise ValueError(f"{key} 必須是 " + "、".join(options))
            merged[key] = raw
    for key in ("start", "end"):
        raw = raw_params.get(key)
        if raw not in (None, ""):
            try:
                merged[key] = date.fromisoformat(str(raw)).isoformat()
            except ValueError:
                raise ValueError(f"{key} 必須是 YYYY-MM-DD") from None
    if merged["z_exit"] >= merged["z_entry"] or merged["z_stop"] <= merged["z_entry"]:
        raise ValueError("必須滿足 平倉 Z < 進場 Z < 停損 Z")
    if merged["reduce_fraction"] > 0 and not (
        merged["z_exit"] < merged["reduce_z"] < merged["z_entry"]
    ):
        raise ValueError("減碼時必須滿足 平倉 Z < 減碼 Z < 進場 Z")
    return merged


def backtest(
    series: dict, deals: list[dict], params: dict, kangaroo: bool = False
) -> dict:
    rows = daily_rows(series, params["start"], params["end"], params["z_window"])
    qualifying = [
        d for d in deals if d["amount_aud_mn"] >= params["min_size_bn"] * 1000
    ]
    allowed = (
        deal_windows(qualifying, rows, params["default_settle_bd"])
        if kangaroo
        else None
    )
    trades = run_desk(rows, params, allowed)
    latest = rows[-1] if rows else None
    return dict(
        rows=len(rows),
        first=rows[0]["date"] if rows else None,
        last=latest["date"] if latest else None,
        latest_spread=latest["spread"] if latest else None,
        latest_z=latest["z"] if latest else None,
        qualifying_deals=len(qualifying),
        window_days=len(allowed) if allowed is not None else None,
        metrics=desk_metrics(trades, rows, params["notional_aud_mn"]),
        trades=trades,
        capital=capital_view(rows, trades, params),
    )


def snapshot(params: dict | None = None, path: Path | None = None) -> dict:
    settings = clean_params(params)
    stored = load_deals(path)
    from_bloomberg = [
        d for d in stored if d["source_file"].startswith(BLOOMBERG_SOURCE)
    ]
    deals = {
        "all": stored,
        "bloomberg": from_bloomberg,
        "csv": [d for d in stored if not d["source_file"].startswith(BLOOMBERG_SOURCE)],
    }[settings["deal_source"]]
    series = flow.load_observations(path)["bloomberg"]
    result = backtest(series, deals, settings)
    filtered = backtest(series, deals, settings, kangaroo=True)
    qualifying = [
        d for d in deals if d["amount_aud_mn"] >= settings["min_size_bn"] * 1000
    ]
    return dict(
        params=settings,
        result=result,
        kangaroo=filtered,
        deals=dict(
            total=len(deals),
            qualifying=len(qualifying),
            first=deals[0]["pricing_date"] if deals else None,
            last=deals[-1]["pricing_date"] if deals else None,
            largest=sorted(deals, key=lambda d: -d["amount_aud_mn"])[:5],
            from_bloomberg=len(from_bloomberg),
            from_csv=len(stored) - len(from_bloomberg),
            by_year={
                year: dict(
                    deals=sum(d["pricing_date"][:4] == year for d in deals),
                    qualifying=sum(d["pricing_date"][:4] == year for d in qualifying),
                )
                for year in sorted({d["pricing_date"][:4] for d in deals})
            },
            capture=deal_capture_status(),
        ),
        deal_sources=DEAL_SOURCES,
    )


def reference_series(folder: Path) -> dict:
    """Load the FX Swap_AUD package's aud_historical_data.csv as series."""
    series: dict[str, dict[str, float]] = {key: {} for key in SERIES_KEYS}
    with open(folder / "aud_historical_data.csv", encoding="utf-8-sig") as handle:
        for record in csv.DictReader(handle):
            for key in SERIES_KEYS:
                if record.get(key, "") != "":
                    series[key][record["date"]] = float(record[key])
    return series


def compare_reference(folder: Path) -> dict:
    """Run the default rules on the package's data and compare with its trades."""
    settings = clean_params({})
    trades = run_desk(
        daily_rows(reference_series(folder), settings["start"], "", 20), settings
    )
    with open(folder / "trades_strategy1.csv", encoding="utf-8-sig") as handle:
        expected = list(csv.DictReader(handle))
    matched = sum(
        1
        for mine, theirs in zip(trades, expected)
        if (
            mine["entry_date"],
            mine["exit_date"],
            mine["direction"],
            mine["exit_reason"],
        )
        == (
            theirs["entry_date"],
            theirs["exit_date"],
            theirs["direction"],
            theirs["exit_reason"],
        )
        and abs(mine["pnl_aud"] - float(theirs["pnl_aud"])) < 1e-6
    )
    return dict(matched=matched, ours=len(trades), theirs=len(expected))


def main(argv: Iterable[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if args and args[0] == "capture":
        print(capture_bloomberg_deals())
        return 0
    if len(args) >= 2 and args[0] == "import":
        source = Path(args[1])
        result = import_deals(
            source.read_text(encoding="utf-8-sig"),
            source.name,
            replace="--replace" in args,
        )
        print(result)
        return 0
    if len(args) >= 2 and args[0] == "compare":
        print(compare_reference(Path(args[1])))
        return 0
    if args and args[0] == "report":
        report = snapshot(dict(arg.split("=", 1) for arg in args[1:] if "=" in arg))
        print(dict(params=report["params"], metrics=report["result"]["metrics"]))
        return 0
    print(
        "usage: aud_kangaroo_calendar capture | import <file.csv> [--replace] | "
        "compare <FX Swap_AUD folder> | report [key=value ...]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
