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
BATCH_SIZE = 48
_GUEST_BATCH_SIZE = 16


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


def _windows_bars(windows):
    """One native session per batch. Match each response to its own ticker and date."""
    import blpapi

    session = blpapi.Session()
    rows = []
    try:
        if not session.start() or not session.openService("//blp/refdata"):
            raise RuntimeError("Bloomberg 尚未就緒")
        service = session.getService("//blp/refdata")
        pending = {}
        tasks = [(i, ticker) for i, w in enumerate(windows) for ticker in w["tickers"]]
        next_task = 0
        deadline = time.monotonic() + 75
        while next_task < len(tasks) or pending:
            if time.monotonic() >= deadline:
                raise RuntimeError("Bloomberg 分鐘行情查詢逾時")
            while next_task < len(tasks) and len(pending) < 8:
                index, ticker = tasks[next_task]
                next_task += 1
                request = service.createRequest("IntradayBarRequest")
                request.set("security", ticker)
                request.set("eventType", "TRADE")
                request.set("interval", 1)
                for key in ("start", "end"):
                    dt = datetime.fromisoformat(windows[index][key])
                    request.set(key + "DateTime", dt.replace(tzinfo=timezone.utc))
                pending[next_task] = index, ticker
                session.sendRequest(
                    request, correlationId=blpapi.CorrelationId(next_task)
                )
            event = session.nextEvent(500)
            kind = event.eventType()
            if kind == blpapi.Event.REQUEST_STATUS:
                raise RuntimeError("Bloomberg 分鐘行情查詢失敗")
            if kind not in (blpapi.Event.RESPONSE, blpapi.Event.PARTIAL_RESPONSE):
                continue
            for message in event:
                ids = message.correlationIds()
                if len(ids) != 1 or ids[0].value() not in pending:
                    raise RuntimeError("Bloomberg 分鐘回應識別碼不符")
                key = ids[0].value()
                index, ticker = pending[key]
                if message.hasElement("responseError"):
                    raise RuntimeError("Bloomberg 分鐘行情查詢失敗")
                bars = message.getElement("barData").getElement("barTickData")
                for bar in bars.values():
                    rows.append(
                        {
                            "index": index,
                            "ticker": ticker,
                            "time": bar.getElementAsDatetime("time").isoformat(),
                            "close": bar.getElementAsFloat("close"),
                        }
                    )
                if kind == blpapi.Event.RESPONSE:
                    del pending[key]
    finally:
        session.stop()
    return rows


def _bars(windows):
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("測試環境已停用 Bloomberg 連線")
    status = bloomberg_client.connection_status()
    if status.get("checking"):
        status = bloomberg_client.connection_status(force=True)
    if not status.get("connected"):
        raise RuntimeError("Bloomberg 未連線，暫無法讀取分鐘行情")
    transport = status.get("transport")
    if transport == "windows":
        return _windows_bars(windows)
    if transport not in ("ssh", "parallels"):
        raise RuntimeError("不支援的 Bloomberg 連線")
    config = (
        bloomberg_ssh if transport == "ssh" else bloomberg_parallels
    ).configuration()
    size = _GUEST_BATCH_SIZE if transport == "parallels" else BATCH_SIZE
    rows = []
    for offset in range(0, len(windows), size):
        batch = windows[offset : offset + size]
        result = bloomberg_parallels._execute(
            "surprise_moves",
            config,
            windows=batch,
            compact_worker=True,
            timeout_seconds=115,
        )
        if result.get("completed") != sum(
            len(w["tickers"]) for w in batch
        ) or not isinstance(result.get("rows"), list):
            raise RuntimeError("Bloomberg 分鐘回應不完整")
        for row in result["rows"]:
            if (
                not isinstance(row, dict)
                or type(row.get("index")) is not int
                or not 0 <= row["index"] < len(batch)
            ):
                raise ValueError("Bloomberg 分鐘行情序號錯誤")
            rows.append({**row, "index": row["index"] + offset})
    return rows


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
    return result if result["sources"] else {}


def fetch_batch(events: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """Map each unique market and Taipei timestamp to complete-window moves.

    An empty dictionary is a successful response with no matching bar pairs.
    Provider, entitlement and transport failures raise so callers can retry.
    """
    now = datetime.now(timezone.utc)
    fmt = "%Y-%m-%dT%H:%M"
    plan = {}
    for event in dict.fromkeys(events):
        market, release_at = event
        instruments = _instruments(market)
        local = datetime.strptime(release_at, fmt)
        if local.strftime(fmt) != release_at:
            raise ValueError("請提供精確至分鐘的台北公布時間")
        release = local.replace(tzinfo=_TAIPEI).astimezone(timezone.utc)
        ends = [release + m * _MINUTE for m in _WINDOWS if release + m * _MINUTE <= now]
        if not ends:
            raise ValueError("公布後尚未滿 5 分鐘")
        plan[event] = instruments, release, ends[-1]
    keys = list(plan)
    result = {}
    for offset in range(0, len(keys), BATCH_SIZE):
        batch = keys[offset : offset + BATCH_SIZE]
        windows = []
        for event in batch:
            instruments, release, end = plan[event]
            windows.append(
                {
                    "tickers": [item["ticker"] for item in instruments.values()],
                    "start": (release - 6 * _MINUTE).replace(tzinfo=None).isoformat(),
                    "end": end.replace(tzinfo=None).isoformat(),
                }
            )
        grouped = [[] for _ in batch]
        for row in _bars(windows):
            grouped[row["index"]].append(row)
        for event, rows in zip(batch, grouped):
            result[event] = _moves(*plan[event], rows)
    return result


def fetch_moves(market: str, release_at: str) -> dict:
    """Single-event interface for callers that require a populated result."""
    key = market, release_at
    result = fetch_batch([key])[key]
    if not result:
        raise RuntimeError("Bloomberg 缺少公布前 5 分鐘或對應事件窗的分鐘行情")
    return result
