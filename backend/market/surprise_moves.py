"""Bloomberg one-minute rate changes around an economic release."""

import math
import os
import time
from datetime import datetime, timedelta, timezone

from backend.market import bloomberg_client, bloomberg_parallels, bloomberg_ssh
from backend.market.product_reactions import product_instruments

_TAIPEI = timezone(timedelta(hours=8))
_WINDOWS = (5, 30, 120)
_MINUTE = timedelta(minutes=1)


def _instruments(market: str) -> dict:
    """Use yield indices, not the legacy government bond prices."""
    eligible = [
        item
        for item in product_instruments()
        if item["country"] == market
        and item["unit"] == "pct"
        and item["field"] == "PX_LAST"
    ]
    rates = {
        item["tenor"]: item
        for item in eligible
        if item["asset_class"] == ("irs" if market == "EA" else "cash")
    }
    if not {"2Y", "10Y"} <= rates.keys():
        raise ValueError("無此市場的 Bloomberg 利率商品")
    result = {"two": rates["2Y"], "ten": rates["10Y"]}
    for item in eligible:
        if (
            item["asset_class"] == "irs"
            and item["tenor"] == "1Y"
            and "OIS" in item["name"]
        ):
            result["policy"] = item
    return result


def _windows_bars(tickers, start, end):
    import blpapi

    session = blpapi.Session()
    rows = []
    try:
        if not session.start() or not session.openService("//blp/refdata"):
            raise RuntimeError("Bloomberg 尚未就緒")
        service = session.getService("//blp/refdata")
        deadline = time.monotonic() + 30
        for ticker in tickers:
            request = service.createRequest("IntradayBarRequest")
            request.set("security", ticker)
            request.set("eventType", "TRADE")
            request.set("interval", 1)
            request.set("startDateTime", start)
            request.set("endDateTime", end)
            session.sendRequest(request)
            while time.monotonic() < deadline:
                event = session.nextEvent(500)
                kind = event.eventType()
                if kind == blpapi.Event.REQUEST_STATUS:
                    raise RuntimeError("Bloomberg 分鐘行情查詢失敗")
                if kind not in (blpapi.Event.RESPONSE, blpapi.Event.PARTIAL_RESPONSE):
                    continue
                for message in event:
                    if message.hasElement("responseError"):
                        continue
                    bars = message.getElement("barData").getElement("barTickData")
                    for bar in bars.values():
                        rows.append(
                            {
                                "ticker": ticker,
                                "time": bar.getElementAsDatetime("time").isoformat(),
                                "close": bar.getElementAsFloat("close"),
                            }
                        )
                if kind == blpapi.Event.RESPONSE:
                    break
            else:
                raise RuntimeError("Bloomberg 分鐘行情查詢逾時")
    finally:
        session.stop()
    return rows


def _bars(tickers, start, end):
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("測試環境已停用 Bloomberg 連線")
    status = bloomberg_client.connection_status()
    if status.get("checking"):
        status = bloomberg_client.connection_status(force=True)
    if not status.get("connected"):
        raise RuntimeError("Bloomberg 未連線，暫無法讀取分鐘行情")
    transport = status.get("transport")
    if transport == "windows":
        return _windows_bars(tickers, start, end)
    if transport not in ("ssh", "parallels"):
        raise RuntimeError("不支援的 Bloomberg 連線")
    config = bloomberg_ssh if transport == "ssh" else bloomberg_parallels
    result = bloomberg_parallels._execute(
        "surprise_moves",
        config.configuration(),
        tickers=tickers,
        start=start.replace(tzinfo=None).isoformat(),
        end=end.replace(tzinfo=None).isoformat(),
        compact_worker=True,
        timeout_seconds=65,
    )
    return result.get("rows")


def _moves(instruments, release, end, rows):
    if not isinstance(rows, list):
        raise ValueError("Bloomberg 分鐘資料格式錯誤")
    points = {item["ticker"]: {} for item in instruments.values()}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("ticker"), str)
            or row["ticker"] not in points
        ):
            raise ValueError("Bloomberg 分鐘商品錯誤")
        value = row.get("close")
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError("Bloomberg 分鐘報價錯誤")
        if not isinstance(row.get("time"), str) or "T" not in row["time"]:
            raise ValueError("Bloomberg 分鐘時間格式錯誤")
        stamp = datetime.fromisoformat(row["time"])
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        # Bars are stamped with their UTC start. Never use a partial minute,
        # a future quote, or a neighbouring minute in place of a missing bar.
        closed = stamp + _MINUTE
        if closed > end or closed < release - 5 * _MINUTE:
            continue
        series = points[row["ticker"]]
        if closed in series and series[closed] != value:
            raise ValueError("同一分鐘收到不同的 Bloomberg 收盤值")
        series[closed] = value
    result = {"sources": [], "policyLabel": None}
    for key, item in instruments.items():
        series = points[item["ticker"]]
        base = series.get(release - 5 * _MINUTE)
        for minutes in _WINDOWS:
            final = series.get(release + minutes * _MINUTE)
            result[f"{key}{minutes}"] = (
                None
                if base is None or final is None
                else round((final - base) * 100, 6)
            )
        if any(result[f"{key}{m}"] is not None for m in _WINDOWS):
            name = item["name"]
            if item["asset_class"] == "irs":
                name += " 隔夜指數交換" if key == "policy" else " 利率交換"
            result["sources"].append(f"{name} · {item['ticker']}")
            if key == "policy":
                result["policyLabel"] = item["name"]
    if not result["sources"]:
        raise RuntimeError("Bloomberg 缺少公布前 5 分鐘或對應事件窗的分鐘行情")
    return result


def fetch_moves(market: str, release_at: str) -> dict:
    """Return changes in bp relative to the last full bar at T minus 5 min."""
    instruments = _instruments(market)
    fmt = "%Y-%m-%dT%H:%M"
    local = datetime.strptime(release_at, fmt)
    if local.strftime(fmt) != release_at:
        raise ValueError("請提供精確至分鐘的台北公布時間")
    release = local.replace(tzinfo=_TAIPEI).astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    windows = [release + m * _MINUTE for m in _WINDOWS if release + m * _MINUTE <= now]
    if not windows:
        raise ValueError("公布後尚未滿 5 分鐘")
    tickers = [item["ticker"] for item in instruments.values()]
    rows = _bars(tickers, release - 6 * _MINUTE, windows[-1])
    return _moves(instruments, release, windows[-1], rows)
