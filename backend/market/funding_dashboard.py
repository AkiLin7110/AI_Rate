"""Read the desk's six-currency funding snapshot without running its updater.

Market data stays outside Git. Prefer the portable data directory, with the
original FX SWAP delivery folder as a compatibility fallback. GET never starts
Bloomberg or executes code from the delivery folder.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path

from backend.settings import DATABASE_DIR, SOURCE_ROOT

CURRENCIES = ("USD", "EUR", "JPY", "CAD", "GBP", "CHF")
FILENAME = "funding_dashboard_data.json"
SOURCE_HINT = (
    "請將 Funding Dashboard 更新程式產生的 funding_dashboard_data.json 放在 "
    "data/funding_dashboard/ 或 FX SWAP/Funding_Dashboard/，再按重新讀取。"
)


def _number(value, *, minimum=None, maximum=None):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("指標數值必須是數字或 null")
    if not math.isfinite(value):
        raise ValueError("指標數值必須是有限數")
    if minimum is not None and value < minimum:
        raise ValueError("指標數值低於有效範圍")
    if maximum is not None and value > maximum:
        raise ValueError("指標數值超過有效範圍")
    return value


def _row(raw):
    if not isinstance(raw, dict):
        raise ValueError("指標列格式錯誤")
    row = {}
    for field in ("category", "indicator", "source"):
        value = raw.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"指標缺少 {field}")
        row[field] = value
    decimals = raw.get("decimals", 2)
    if type(decimals) is not int or not 0 <= decimals <= 6:
        raise ValueError("小數位數須為 0 至 6 的整數")
    row["decimals"] = decimals
    last_date = raw.get("last_date")
    if last_date not in (None, "", "N/A"):
        date.fromisoformat(last_date)
    row["last_date"] = last_date if last_date not in ("", "N/A") else None
    for field in ("today", "m1", "m3", "y1"):
        row[field] = _number(raw.get(field))
    if row["today"] is not None and not row["last_date"]:
        raise ValueError("有數值的指標缺少觀測日期")
    # pct_rank is a min/max range position; emp_pct is an empirical percentile.
    # Do not relabel the former as the latter when older exports lack emp_pct.
    row["pct_rank"] = _number(raw.get("pct_rank"), minimum=0, maximum=1)
    row["emp_pct"] = _number(raw.get("emp_pct"), minimum=0, maximum=100)
    direction = raw.get("direction")
    row["direction"] = direction if direction in ("high_tight", "high_loose") else None
    signal = raw.get("signal_type")
    assessed = row["today"] is not None and row["direction"] is not None
    row["signal_type"] = (
        signal
        if assessed and signal in ("tight", "loose", "neutral")
        else "unavailable"
    )
    row["signal_text"] = {
        "tight": "偏緊",
        "loose": "偏鬆",
        "neutral": "中性",
        "unavailable": "未評估",
    }[row["signal_type"]]
    return row


def snapshot(paths: tuple[Path, ...] | None = None):
    paths = (
        paths
        if paths is not None
        else (
            DATABASE_DIR / "funding_dashboard" / FILENAME,
            SOURCE_ROOT / "FX SWAP" / "Funding_Dashboard" / FILENAME,
        )
    )
    result = dict(
        status="unavailable",
        updated_at=None,
        source_file=None,
        currencies={},
        reason=SOURCE_HINT,
    )
    source = next((path for path in paths if path.is_file()), None)
    if source is None:
        return result
    result["source_file"] = (
        "data/funding_dashboard/" + FILENAME
        if source.parent.name == "funding_dashboard"
        else "FX SWAP/Funding_Dashboard/" + FILENAME
    )
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
        updated_at = payload["updated_at"]
        if not isinstance(updated_at, str):
            raise ValueError("缺少來源更新時間")
        datetime.fromisoformat(updated_at)
        raw = payload["currencies"]
        if not isinstance(raw, dict):
            raise ValueError("幣別資料格式錯誤")
        currencies = {}
        for currency in CURRENCIES:
            rows = raw.get(currency, [])
            if not isinstance(rows, list):
                raise ValueError(f"{currency} 指標清單格式錯誤")
            currencies[currency] = [_row(row) for row in rows]
        if not any(currencies.values()):
            raise ValueError("沒有可呈現的資金指標")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        result["reason"] = f"Funding Dashboard 來源無法讀取：{exc}。{SOURCE_HINT}"
        return result
    result.update(
        status="ready",
        updated_at=updated_at,
        currencies=currencies,
        reason=None,
    )
    return result
