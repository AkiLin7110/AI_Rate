"""Kangaroo-event AUD/USD 1W vs 1M calendar spread backtest.

Rule (user specification, 2026-11-22)
- Signal: a Kangaroo deal of at least A$1.5bn prices (Bloomberg NIM <GO>) and,
  between pricing and settlement, the AUD 1W FX-implied rate z-score falls to
  -1.5 or below -> Long Calendar Spread: Buy/Sell AUD 1W vs Sell/Buy AUD 1M.
- Exit: |z| <= 0.2 (convergence) or, at the latest, 2 business days after
  settlement. The 1W leg must not mature while the position is open.

Economics: Buy/Sell 1W borrows AUD for a week and Sell/Buy 1M lends it for a
month, i.e. a forward-start AUD loan from 1W to 1M. It gains when the 1W
implied AUD rate rises relative to 1M - the reversal after Kangaroo issuers
stop selling AUD through the swap. Marked to market with the exit day's
forward-point curve interpolated to the remaining broken dates.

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
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

from backend.market import aud_issuance_flow as flow

PIP = 1e-4
DEFAULTS = dict(
    min_size_bn=1.5,
    z_entry=-1.5,
    z_exit=0.2,
    z_window=60,
    z_mode="rate",
    deal_source="all",
    hold_after_settle_bd=2,
    default_settle_bd=3,
    cost_pips=0.2,
    notional_aud_mn=100,
)
RANGES = dict(
    min_size_bn=(0.0, 20.0),
    z_entry=(-5.0, 0.0),
    z_exit=(0.0, 2.0),
    z_window=(10, 250),
    hold_after_settle_bd=(0, 5),
    default_settle_bd=(0, 10),
    cost_pips=(0.0, 10.0),
    notional_aud_mn=(1, 10000),
)
INTEGER_PARAMS = {"z_window", "hold_after_settle_bd", "default_settle_bd"}
DEAL_SOURCES = {
    "all": "全部",
    "bloomberg": "Bloomberg（IS_KANGAROO）",
    "csv": "CSV 匯入",
}
Z_MODES = {
    "rate": "1W FX-implied AUD 利率",
    "spread": "1W FX-implied AUD 利率 − AONIA 1W OIS",
    "calendar": "1W − 1M FX-implied AUD 利率（與部位損益同一曲線段）",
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
# Backtest
# --------------------------------------------------------------------------- #


def implied_aud_rate_pct(spot: float, pips: float, usd_pct: float, days: int) -> float:
    forward = spot + pips * PIP
    growth = (spot / forward) * (1 + usd_pct / 100 * days / 360)
    return (growth - 1) / (days / 365) * 100


def _points_at(days: float, p1w: float, p1m: float) -> float:
    """Forward points for a broken date, linear between spot(0), 1W(7), 1M(30)."""
    if days <= 7:
        return p1w * days / 7
    return p1w + (p1m - p1w) * (days - 7) / 23


def calendar_mtm_pips(entry: dict, exit_: dict, held_days: int) -> float:
    """Value of Buy/Sell 1W + Sell/Buy 1M per unit AUD, in pips."""
    locked = entry["p1w"] - entry["p1m"]
    current = _points_at(7 - held_days, exit_["p1w"], exit_["p1m"]) - _points_at(
        30 - held_days, exit_["p1w"], exit_["p1m"]
    )
    return locked - current


def daily_series(bloomberg: dict, z_mode: str, z_window: int) -> list[dict]:
    spot = bloomberg.get("AUD Curncy", {})
    p1w, p1m = bloomberg.get("AUD1W Curncy", {}), bloomberg.get("AUD1M Curncy", {})
    usd1w, aud1w = bloomberg.get("USOSFR1Z Curncy", {}), bloomberg.get(
        "ADSO1Z Curncy", {}
    )
    usd1m = bloomberg.get("USOSFRA Curncy", {})
    extra = {"spread": [aud1w], "calendar": [usd1m]}.get(z_mode, [])
    needed = [spot, p1w, p1m, usd1w, *extra]
    days = (
        sorted(set.intersection(*(set(series) for series in needed)))
        if all(needed)
        else []
    )
    rows, history = [], []
    for day in days:
        rate = implied_aud_rate_pct(spot[day], p1w[day], usd1w[day], 7)
        if z_mode == "rate":
            value = rate
        elif z_mode == "spread":
            value = (rate - aud1w[day]) * 100
        else:
            month = implied_aud_rate_pct(spot[day], p1m[day], usd1m[day], 30)
            value = (rate - month) * 100
        z = None
        if len(history) >= z_window:
            window = history[-z_window:]
            sd = statistics.pstdev(window)
            z = (value - statistics.fmean(window)) / sd if sd else None
        rows.append(
            dict(
                date=day, p1w=p1w[day], p1m=p1m[day], implied_pct=rate, value=value, z=z
            )
        )
        history.append(value)
    return rows


def _index_on_or_after(rows: list[dict], day: str) -> int | None:
    return next((i for i, row in enumerate(rows) if row["date"] >= day), None)


def run_events(rows: list[dict], events: list[dict], params: dict) -> dict:
    """Trade each event window; one position at a time."""
    trades, skipped = [], dict(no_data=0, no_trigger=0, in_position=0)
    busy_until = ""
    for event in events:
        start = _index_on_or_after(rows, event["pricing_date"])
        if start is None:
            skipped["no_data"] += 1
            continue
        if event.get("settlement_date"):
            settle = _index_on_or_after(rows, event["settlement_date"])
            settle = len(rows) - 1 if settle is None else settle
        else:
            settle = min(start + params["default_settle_bd"], len(rows) - 1)
        entry_index = next(
            (
                i
                for i in range(start, settle + 1)
                if rows[i]["z"] is not None and rows[i]["z"] <= params["z_entry"]
            ),
            None,
        )
        if entry_index is None:
            skipped["no_trigger"] += 1
            continue
        if rows[entry_index]["date"] <= busy_until:
            skipped["in_position"] += 1
            continue
        entry = rows[entry_index]
        entry_day = date.fromisoformat(entry["date"])
        planned = min(settle + params["hold_after_settle_bd"], len(rows) - 1)
        stop = planned
        # Close before the 1W leg matures (7 calendar days after entry).
        while (
            stop > entry_index
            and (date.fromisoformat(rows[stop]["date"]) - entry_day).days > 6
        ):
            stop -= 1
        if stop <= entry_index:
            skipped["no_data"] += 1
            continue
        exit_index = stop
        reason = "交割後到期" if stop == planned else "1W 到期前平倉"
        for i in range(entry_index + 1, stop + 1):
            if rows[i]["z"] is not None and abs(rows[i]["z"]) <= params["z_exit"]:
                exit_index, reason = i, "Z 收斂"
                break
        exit_ = rows[exit_index]
        held = (date.fromisoformat(exit_["date"]) - entry_day).days
        gross = calendar_mtm_pips(entry, exit_, held)
        pnl = gross - params["cost_pips"]
        trades.append(
            dict(
                pricing_date=event["pricing_date"],
                issuer=event.get("issuer", ""),
                amount_aud_mn=event.get("amount_aud_mn"),
                entry_date=entry["date"],
                entry_z=entry["z"],
                entry_implied_pct=entry["implied_pct"],
                exit_date=exit_["date"],
                exit_z=exit_["z"],
                exit_implied_pct=exit_["implied_pct"],
                held_bd=exit_index - entry_index,
                reason=reason,
                gross_pips=gross,
                pnl_pips=pnl,
                pnl_usd=pnl * PIP * params["notional_aud_mn"] * 1e6,
            )
        )
        busy_until = exit_["date"]
    return dict(
        metrics=_metrics(trades), trades=trades, skipped=skipped, events=len(events)
    )


def _metrics(trades: list[dict]) -> dict:
    pnl = [trade["pnl_pips"] for trade in trades]
    cumulative, peak, drawdown = 0.0, 0.0, 0.0
    for value in pnl:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = min(drawdown, cumulative - peak)
    sd = statistics.stdev(pnl) if len(pnl) > 1 else None
    mean = statistics.fmean(pnl) if pnl else None
    reasons: dict[str, int] = {}
    for trade in trades:
        reasons[trade["reason"]] = reasons.get(trade["reason"], 0) + 1
    return dict(
        trades=len(pnl),
        hit_rate=(sum(value > 0 for value in pnl) / len(pnl)) if pnl else None,
        total_pips=sum(pnl),
        total_gross_pips=sum(trade["gross_pips"] for trade in trades),
        avg_pips=mean,
        t_stat=(mean / sd * math.sqrt(len(pnl))) if sd else None,
        max_drawdown_pips=drawdown,
        total_usd=sum(trade["pnl_usd"] for trade in trades),
        avg_hold_bd=(
            statistics.fmean(trade["held_bd"] for trade in trades) if trades else None
        ),
        reasons=reasons,
    )


def clean_params(params: dict | None) -> dict:
    merged = dict(DEFAULTS)
    for key, (low, high) in RANGES.items():
        raw = (params or {}).get(key)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必須是數字") from None
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key} 必須介於 {low:g} 與 {high:g}")
        merged[key] = int(value) if key in INTEGER_PARAMS else value
    source = (params or {}).get("deal_source")
    if source not in (None, ""):
        if source not in DEAL_SOURCES:
            raise ValueError("deal_source 必須是 all、bloomberg 或 csv")
        merged["deal_source"] = source
    mode = (params or {}).get("z_mode")
    if mode not in (None, ""):
        if mode not in Z_MODES:
            raise ValueError("z_mode 必須是 rate、spread 或 calendar")
        merged["z_mode"] = mode
    return merged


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
    bloomberg = flow.load_observations(path)["bloomberg"]
    rows = daily_series(bloomberg, settings["z_mode"], settings["z_window"])
    qualifying = [
        deal
        for deal in deals
        if deal["amount_aud_mn"] >= settings["min_size_bn"] * 1000
    ]
    strategy = run_events(rows, qualifying, settings)
    # Control: the same z entry/exit rules without the Kangaroo condition.
    control_events = []
    for row in rows:
        if row["z"] is not None and row["z"] <= settings["z_entry"]:
            control_events.append(
                dict(
                    pricing_date=row["date"], issuer="（僅 z 訊號）", amount_aud_mn=None
                )
            )
    control = run_events(rows, control_events, settings)
    latest = rows[-1] if rows else None
    return dict(
        params=settings,
        z_modes=Z_MODES,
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
        series=dict(
            first=rows[0]["date"] if rows else None,
            last=latest["date"] if latest else None,
            latest_z=latest["z"] if latest else None,
            latest_implied_pct=latest["implied_pct"] if latest else None,
        ),
        strategy=strategy,
        control=dict(
            metrics=control["metrics"],
            events=control["events"],
            skipped=control["skipped"],
        ),
    )


def main(argv: Iterable[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if len(args) >= 2 and args[0] == "import":
        source = Path(args[1])
        result = import_deals(
            source.read_text(encoding="utf-8-sig"),
            source.name,
            replace="--replace" in args,
        )
        print(result)
        return 0
    if args and args[0] == "capture":
        print(capture_bloomberg_deals())
        return 0
    if args and args[0] == "report":
        report = snapshot(dict(arg.split("=", 1) for arg in args[1:] if "=" in arg))
        print(
            dict(
                deals=report["deals"]["qualifying"],
                strategy=report["strategy"]["metrics"],
                control=report["control"]["metrics"],
            )
        )
        return 0
    print(
        "usage: aud_kangaroo_calendar capture | import <file.csv> [--replace] | report [key=value ...]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
