from __future__ import annotations

import hashlib
import json
import math
import os
import socket
import sys
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Tuple

from backend.market import bloomberg_ssh
from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    SHARED_DB,
    connect,
    get_country_instruments,
    new_id,
    utc_now,
)

_refresh_lock = threading.Lock()
_connection_lock = threading.Condition()
_reconnect_status: dict | None = None
_reconnect_time = 0.0
_connection_generation = 0
_active_transport: str | None = None


def _ssh_available() -> bool:
    return (
        sys.platform == "darwin"
        and os.environ.get("RATES_TESTING") != "1"
        and bloomberg_ssh.configured()
    )


def _begin_probe() -> tuple[int, dict]:
    global _reconnect_status, _reconnect_time, _connection_generation
    _connection_generation += 1
    _reconnect_status = {
        "supported": True,
        "connected": False,
        "checking": True,
        "message": "正在重新連接 Bloomberg",
        "ssh_available": _ssh_available(),
        "errors": [],
        "checked_at": utc_now(),
    }
    _reconnect_time = time.monotonic()
    return _connection_generation, dict(_reconnect_status)


def request_reconnect(source: str = "auto") -> dict:
    """Start one explicit connection check and return immediately."""
    if source not in ("auto", "ssh"):
        raise ValueError("無效的 Bloomberg 連線方式")
    if source == "ssh" and not _ssh_available():
        raise ValueError("請先設定內網 Windows 的 Bloomberg SSH 連線")
    with _connection_lock:
        if (
            _reconnect_status
            and _reconnect_status.get("checking")
            and time.monotonic() - _reconnect_time < 90
        ):
            return dict(_reconnect_status)
        generation, pending = _begin_probe()
    threading.Thread(
        target=_finish_reconnect,
        args=(generation, "127.0.0.1", 8194, source),
        daemon=True,
    ).start()
    return pending


def _finish_reconnect(
    generation: int | None = None,
    host: str = "127.0.0.1",
    port: int = 8194,
    source: str | None = None,
) -> dict:
    global _active_transport, _reconnect_status, _reconnect_time
    if generation is None:
        with _connection_lock:
            generation, _ = _begin_probe()
    try:
        result = _probe_routes(host, port, source)
    except Exception as exc:
        result = {
            "connected": False,
            "message": str(exc),
            "errors": [str(exc)],
            "checked_at": utc_now(),
        }
    result = dict(result, checking=False, ssh_available=_ssh_available())
    with _connection_lock:
        if generation == _connection_generation:
            if result.get("connected"):
                _active_transport = result.get("transport")
            _reconnect_status = result
            _reconnect_time = time.monotonic()
            _connection_lock.notify_all()
    return result


def _probe_routes(host: str, port: int, source: str | None) -> dict:
    if not _ssh_available():
        return _probe_connection_status(host, port, force=True)
    from backend.market import bloomberg_parallels

    active = _active_transport
    ssh_first = source == "ssh" or (source is None and active == "ssh")
    probes = [
        ("Parallels", lambda: _probe_connection_status(host, port, force=True)),
        (
            "內網 Windows",
            lambda: bloomberg_parallels.probe_ssh(verify_quote=active != "ssh"),
        ),
    ]
    if ssh_first:
        probes.reverse()
    errors = []
    for name, probe in probes:
        try:
            result = probe()
        except (OSError, RuntimeError, ValueError) as exc:
            result = dict(connected=False, message=str(exc))
        if result.get("connected"):
            if errors:
                result = dict(
                    result, message=f"{probes[0][0]} 未連線，{result['message']}"
                )
            return result
        errors.append(f"{name}：{result['message']}")
    return dict(
        supported=True,
        connected=False,
        checked_at=utc_now(),
        message="Bloomberg 未連線。" + "；".join(errors),
        errors=errors,
    )


def connection_status(
    host: str = "127.0.0.1", port: int = 8194, *, force: bool = False
) -> Dict[str, Any]:
    if force:
        with _connection_lock:
            if (
                _ssh_available()
                and _reconnect_status
                and _reconnect_status.get("checking")
            ):
                if _connection_lock.wait_for(
                    lambda: not _reconnect_status.get("checking"), timeout=95
                ):
                    return dict(_reconnect_status)
                return dict(_reconnect_status, message="Bloomberg 連線檢查逾時")
            generation, _ = _begin_probe()
        return _finish_reconnect(generation, host, port)
    with _connection_lock:
        if _reconnect_status and (
            _reconnect_status.get("checking") or time.monotonic() - _reconnect_time < 30
        ):
            return json.loads(json.dumps(_reconnect_status))
        if _ssh_available():
            generation, pending = _begin_probe()
            threading.Thread(
                target=_finish_reconnect, args=(generation,), daemon=True
            ).start()
            return pending
    return _probe_connection_status(host, port)


def _probe_connection_status(
    host: str = "127.0.0.1", port: int = 8194, *, force: bool = False
) -> Dict[str, Any]:
    if sys.platform == "darwin":
        from backend.market import bloomberg_parallels

        return bloomberg_parallels.connection_status(force=force)
    if sys.platform != "win32":
        return {
            "supported": False,
            "connected": False,
            "host": host,
            "port": port,
            "packages": {"blpapi": False, "xbbg": False},
            "message": "Bloomberg Desktop API requires Windows; saved data and other features remain available.",
            "errors": [],
            "checked_at": utc_now(),
        }
    installed = {"blpapi": False, "xbbg": False}
    if os.environ.get("RATES_TESTING") == "1":
        return {
            "supported": True,
            "connected": False,
            "transport": "windows",
            "host": host,
            "port": port,
            "packages": installed,
            "message": "Live Bloomberg access is disabled during automated tests",
            "errors": [],
            "checked_at": utc_now(),
        }
    errors: List[str] = []
    for module in installed:
        try:
            __import__(module)
            installed[module] = True
        except Exception as exc:
            errors.append(f"{module}: {exc}")
    connected = False
    session = None
    try:
        with socket.create_connection((host, port), timeout=0.75):
            pass
        if all(installed.values()):
            import blpapi

            options = blpapi.SessionOptions()
            options.setServerHost(host)
            options.setServerPort(port)
            options.setConnectTimeout(1000)
            options.setNumStartAttempts(1)
            session = blpapi.Session(options)
            connected = bool(session.start() and session.openService("//blp/refdata"))
            if not connected:
                errors.append(
                    "Bloomberg API session or reference-data service unavailable"
                )
    except Exception as exc:
        errors.append(str(exc))
    finally:
        if session is not None:
            try:
                session.stop()
            except Exception as exc:
                connected = False
                errors.append(f"Bloomberg session cleanup failed: {exc}")
    return {
        "supported": True,
        "transport": "windows",
        "connected": connected,
        "host": host,
        "port": port,
        "packages": installed,
        "message": (
            "Bloomberg Desktop API ready"
            if connected and all(installed.values())
            else "Bloomberg 未連線："
            + ("；".join(errors) or "請啟動 Windows 並登入 Bloomberg 後重新連線")
        ),
        "errors": errors,
        "checked_at": utc_now(),
    }


def _fingerprint(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _get_blp():
    if sys.platform != "win32":
        raise RuntimeError(
            "Bloomberg Desktop API data collection is supported only on Windows"
        )
    # xbbg 0.7.7 still inspects the legacy private Session/Service handles.
    # blpapi 3.26 stores these in CHandle, so expose read-only compatibility
    # properties without modifying either installed package.
    import blpapi  # type: ignore

    if not getattr(blpapi, "_rates_desk_xbbg_handle_compat", False):
        probe = blpapi.Session()
        try:
            probe_vars = vars(probe)
            uses_new_handle = (
                "_Session__handle" not in probe_vars
                and "_CHandle__handle" in probe_vars
            )
        finally:
            try:
                probe.stop()
            except Exception:
                pass

        if uses_new_handle:

            def legacy_handle(obj: Any):
                try:
                    handle = obj._handle()
                except Exception:
                    return None
                return getattr(handle, "value", handle)

            if not hasattr(blpapi.Session, "_Session__handle"):
                setattr(blpapi.Session, "_Session__handle", property(legacy_handle))
            if not hasattr(blpapi.Service, "_Service__handle"):
                setattr(blpapi.Service, "_Service__handle", property(legacy_handle))

        setattr(blpapi, "_rates_desk_xbbg_handle_compat", True)

    from xbbg import blp  # type: ignore

    return blp


def _transform(value: Any, transform: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if transform == "hundred_minus":
        return 100.0 - number
    if transform == "bp_to_pct":
        return number / 100.0
    if transform == "pct_to_bp":
        return number * 100.0
    return number


def _historical_rows(
    tickers: list[str],
    field: str,
    start: str,
    end: str,
    *,
    trading_days_only: bool = False,
) -> list[dict]:
    if sys.platform == "darwin":
        from backend.market.bloomberg_parallels import historical_rows

        if _active_transport == "ssh":
            return historical_rows(
                tickers,
                field,
                start,
                end,
                trading_days_only=trading_days_only,
                config=bloomberg_ssh.configuration(),
            )
        return historical_rows(
            tickers, field, start, end, trading_days_only=trading_days_only
        )
    fill_options = {} if trading_days_only else {"Days": "WEEKDAYS", "Fill": "P"}
    frame = _get_blp().bdh(
        tickers=tickers,
        flds=field,
        start_date=start.replace("-", ""),
        end_date=end.replace("-", ""),
        Per="DAYS",
        **fill_options,
    )
    if frame is None or frame.empty:
        raise ValueError("Bloomberg returned no observations")
    observations = []
    for index, row in frame.iterrows():
        observation_date = (
            index.strftime("%Y-%m-%d")
            if hasattr(index, "strftime")
            else str(index)[:10]
        )
        if hasattr(frame.columns, "nlevels") and frame.columns.nlevels > 1:
            values = {str(col[0]).upper(): row[col] for col in frame.columns}
        elif len(tickers) == 1:
            values = {tickers[0].upper(): row.iloc[0]}
        else:
            values = {str(col).upper(): row[col] for col in frame.columns}
        observations.extend(
            {"ticker": ticker, "date": observation_date, "value": value}
            for ticker, value in values.items()
        )
    return observations


BULK_REFERENCE_FIELDS = {"INDX_MEMBERS"}


def _reference_rows(securities: list[str], fields: list[str]) -> list[dict]:
    """Reference (BDP/BDS) data in the Parallels bridge's row shape."""
    if sys.platform == "darwin":
        from backend.market.bloomberg_parallels import reference_rows

        if _active_transport == "ssh":
            return reference_rows(
                securities, fields, config=bloomberg_ssh.configuration()
            )
        return reference_rows(securities, fields)
    blp = _get_blp()
    rows = {
        security: dict(security=security, fields={}, invalid=[])
        for security in securities
    }
    scalar = [field for field in fields if field not in BULK_REFERENCE_FIELDS]
    if scalar:
        frame = blp.bdp(tickers=securities, flds=scalar)
        columns = {str(column).upper(): column for column in frame.columns}
        for field in scalar:
            column = columns.get(field.upper())
            for security, row in rows.items():
                value = (
                    frame.at[security, column]
                    if column is not None and security in frame.index
                    else None
                )
                if value is None or (isinstance(value, float) and math.isnan(value)):
                    row["invalid"].append(field)
                else:
                    row["fields"][field] = str(value)
    for field in fields:
        if field not in BULK_REFERENCE_FIELDS:
            continue
        frame = blp.bds(tickers=securities, flds=field)
        for security, row in rows.items():
            part = frame.loc[[security]] if security in frame.index else None
            row["fields"][field] = (
                []
                if part is None
                else part.reset_index(drop=True).astype(str).to_dict("records")
            )
    return list(rows.values())


def _latest_observation(country: str, series_ids: Iterable[str]) -> str | None:
    ids = list(series_ids)
    if not ids:
        return None
    placeholders = ",".join("?" for _ in ids)
    with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
        rows = conn.execute(
            f"SELECT series_id,MAX(observation_date) AS max_date FROM observations WHERE series_id IN ({placeholders}) AND source='bloomberg' AND COALESCE(source_run_id,'') NOT LIKE 'seed%' GROUP BY series_id",
            ids,
        ).fetchall()
        return (
            min(row["max_date"] for row in rows) if len(rows) == len(set(ids)) else None
        )


def _record_ledger(
    request: Dict[str, Any], status: str, rows: int = 0, error: str | None = None
) -> None:
    fingerprint = _fingerprint(request)
    now = utc_now()
    with connect(SHARED_DB) as conn:
        existing = conn.execute(
            "SELECT id,created_at FROM fetch_ledger WHERE fingerprint=?", (fingerprint,)
        ).fetchone()
        ledger_id = existing["id"] if existing else new_id("fetch")
        created_at = existing["created_at"] if existing else now
        conn.execute(
            """INSERT INTO fetch_ledger(id,fingerprint,source,country,dataset,mode,start_date,end_date,status,attempt_date,
               rows_written,params_json,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(fingerprint) DO UPDATE SET status=excluded.status,attempt_date=excluded.attempt_date,
               rows_written=excluded.rows_written,error=excluded.error,updated_at=excluded.updated_at""",
            (
                ledger_id,
                fingerprint,
                "bloomberg",
                request.get("country"),
                request.get("dataset", "market"),
                request.get("mode", "incremental"),
                request.get("start"),
                request.get("end"),
                status,
                date.today().isoformat(),
                rows,
                json.dumps(request, ensure_ascii=False),
                error,
                created_at,
                now,
            ),
        )


def _request_allowed(
    request: Dict[str, Any], retry_failed: bool, refresh_cached: bool = False
) -> Tuple[bool, str]:
    fingerprint = _fingerprint(request)
    today = date.today().isoformat()
    with connect(SHARED_DB) as conn:
        row = conn.execute(
            "SELECT status,attempt_date,error FROM fetch_ledger WHERE fingerprint=?",
            (fingerprint,),
        ).fetchone()
    if not row:
        return True, "new"
    if row["status"] == "success" and not refresh_cached:
        return False, "cached"
    if row["status"] == "failed" and row["attempt_date"] == today and not retry_failed:
        return False, "blocked_after_failure"
    return True, "manual_retry"


def fetch_batch(
    country: str,
    items: List[Dict[str, Any]],
    mode: str,
    retry_failed: bool = False,
    start_override: str | None = None,
    end_override: str | None = None,
    refresh_cached: bool = False,
) -> Dict[str, Any]:
    today = date.today().isoformat()
    configured_start = (
        (date.today() - timedelta(days=200)).isoformat()
        if mode != "backfill"
        and all(
            i["series_id"].startswith(("PRODUCT_FXSWAP_", "PRODUCT_FXRATE_"))
            for i in items
        )
        else "2021-08-29"
    )
    latest = _latest_observation(country, [i["series_id"] for i in items])
    if start_override:
        start = start_override
    elif mode == "backfill":
        start = configured_start
    elif latest:
        start = (
            datetime.strptime(latest, "%Y-%m-%d").date() + timedelta(days=1)
        ).isoformat()
    else:
        start = configured_start
    request_end = end_override or today
    if start > request_end:
        return {"status": "current", "rows": 0, "country": country}
    request = {
        "dataset": f"{items[0]['asset_class']}:{items[0]['field']}",
        "mode": mode,
        "country": country,
        "tickers": sorted(i["ticker"] for i in items),
        "series_ids": sorted(i["series_id"] for i in items),
        "field": items[0]["field"],
        "start": start,
        "end": request_end,
    }
    allowed, reason = _request_allowed(request, retry_failed, refresh_cached)
    if not allowed:
        result = {"status": reason, "rows": 0, "country": country}
        if reason == "blocked_after_failure":
            with connect(SHARED_DB) as conn:
                previous = conn.execute(
                    "SELECT error FROM fetch_ledger WHERE fingerprint=?",
                    (_fingerprint(request),),
                ).fetchone()
            result.update(
                message=(previous["error"] if previous else None) or "上次擷取失敗",
                retryable=True,
                action="請手動重試失敗批次",
            )
        return result
    try:
        history_args = (
            [i["ticker"] for i in items],
            items[0]["field"],
            start,
            request_end,
        )
        try:
            observations = (
                _historical_rows(*history_args, trading_days_only=True)
                if all(i["series_id"].startswith("PRODUCT_") for i in items)
                else _historical_rows(*history_args)
            )
        except RuntimeError as original_error:
            first, last = date.fromisoformat(start), date.fromisoformat(request_end)
            if (
                not all(i["series_id"].startswith("PRODUCT_FXSWAP_") for i in items)
                or (last - first).days < 60
            ):
                raise
            # The live GBP 1M request failed at 200 days but all four 60-day
            # segments returned their complete history. Commit only after every
            # segment succeeds; never replace a failed segment with cached rows.
            observations = []
            days = (last - first).days + 1
            segments = (days + 59) // 60
            segment_days = (days + segments - 1) // segments
            try:
                while first <= last:
                    stop = min(first + timedelta(days=segment_days - 1), last)
                    segment_rows = _historical_rows(
                        history_args[0],
                        history_args[1],
                        first.isoformat(),
                        stop.isoformat(),
                        trading_days_only=True,
                    )
                    if not segment_rows:
                        raise ValueError(
                            "Bloomberg returned no observations for a segment"
                        )
                    observations.extend(segment_rows)
                    first = stop + timedelta(days=1)
            except (RuntimeError, ValueError) as segment_error:
                raise RuntimeError(
                    f"{original_error}；60 日分段重試失敗：{segment_error}"
                ) from segment_error
        if not observations:
            raise ValueError("Bloomberg returned no observations")
        ticker_map = {i["ticker"].upper(): i for i in items}
        valid_tickers = {
            str(point["ticker"]).upper()
            for point in observations
            if _transform(point["value"], "identity") is not None
        }
        if not set(ticker_map).issubset(valid_tickers):
            raise ValueError("Bloomberg returned incomplete ticker coverage")
        rows = 0
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            for observation in observations:
                ticker = str(observation["ticker"]).upper()
                observation_date = date.fromisoformat(observation["date"]).isoformat()
                if not start <= observation_date <= request_end:
                    raise ValueError(
                        "Bloomberg observation is outside the requested range"
                    )
                raw = observation["value"]
                if ticker in ticker_map:
                    item = ticker_map.get(ticker)
                    if not item:
                        continue
                    value = _transform(raw, item.get("transform", "identity"))
                    if value is None:
                        continue
                    conn.execute(
                        """INSERT INTO observations(series_id,observation_date,value,raw_value,source,source_run_id,received_at)
                           VALUES(?,?,?,?,?,?,?) ON CONFLICT(series_id,observation_date) DO UPDATE SET value=excluded.value,
                           raw_value=excluded.raw_value,source=excluded.source,source_run_id=excluded.source_run_id,received_at=excluded.received_at""",
                        (
                            item["series_id"],
                            observation_date,
                            value,
                            str(raw),
                            "bloomberg",
                            _fingerprint(request),
                            utc_now(),
                        ),
                    )
                    rows += 1
            if not rows:
                raise ValueError("Bloomberg returned no valid observations")
        _record_ledger(request, "success", rows=rows)
        return {
            "status": "success",
            "rows": rows,
            "country": country,
            "start": start,
            "end": request_end,
        }
    except Exception as exc:
        _record_ledger(request, "failed", error=str(exc))
        return {"status": "failed", "rows": 0, "country": country, "message": str(exc)}


def create_job(mode: str) -> str:
    job_id = new_id("job")
    now = utc_now()
    with connect(SHARED_DB) as conn:
        conn.execute(
            "INSERT INTO refresh_jobs(id,mode,status,progress,message,result_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (job_id, mode, "queued", 0, "Waiting", "{}", now, now),
        )
    return job_id


def update_job(
    job_id: str,
    status: str,
    progress: float,
    message: str,
    result: Dict[str, Any] | None = None,
) -> None:
    with connect(SHARED_DB) as conn:
        conn.execute(
            "UPDATE refresh_jobs SET status=?,progress=?,message=?,result_json=?,updated_at=? WHERE id=?",
            (
                status,
                progress,
                message,
                json.dumps(result or {}, ensure_ascii=False),
                utc_now(),
                job_id,
            ),
        )


def run_refresh(job_id: str, payload: Dict[str, Any]) -> None:
    if not _refresh_lock.acquire(blocking=False):
        update_job(job_id, "blocked", 0, "Another refresh is already running")
        return
    try:
        mode = payload.get("mode", "incremental")
        countries = [str(x).upper() for x in payload.get("countries", [])] or [
            "US",
            "UK",
            "EA",
            "DE",
            "FR",
            "IT",
            "ES",
        ]
        retry_failed = bool(payload.get("retry_failed"))
        status = connection_status(force=True)
        if not status["connected"]:
            update_job(
                job_id,
                "offline",
                0,
                "Bloomberg 未連線："
                + (
                    "；".join(status.get("errors", []))
                    or status.get("message")
                    or "請啟動並登入 Bloomberg 後重新連線"
                ),
                {"connection": status},
            )
            return
        items = [
            i
            for i in get_country_instruments()
            if i["active"] and i["country"] in countries
        ]
        products_only = payload.get("dataset") == "products"
        if products_only:
            items = [i for i in items if i["series_id"].startswith("PRODUCT_")]
            if payload.get("asset_class") == "fx_swap":
                items = [i for i in items if i["asset_class"] == "fx_swap"]
        groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        for item in items:
            groups.setdefault(
                (
                    item["country"],
                    item["asset_class"]
                    + (":products" if item["series_id"].startswith("PRODUCT_") else ""),
                    item["field"],
                ),
                [],
            ).append(item)
        batches = []
        for (country, _, _), group in groups.items():
            # Five FX tenors timed out together on the live Parallels bridge;
            # individual histories completed and let each tenor report progress.
            size = 1 if group[0]["series_id"].startswith("PRODUCT_FXSWAP_") else 8
            batches.extend(
                (country, group[offset : offset + size])
                for offset in range(0, len(group), size)
            )
        results = []
        for index, (country, group) in enumerate(batches, start=1):
            update_job(
                job_id,
                "running",
                (index - 1) / max(len(batches), 1),
                f"Fetching {country} {group[0]['asset_class']}",
            )
            result = fetch_batch(
                country,
                group,
                mode,
                retry_failed=retry_failed,
                refresh_cached=products_only,
                start_override=(
                    (date.today() - timedelta(days=200)).isoformat()
                    if products_only
                    else None
                ),
            )
            # A bad or unlicensed security must not hide the rest of its batch.
            if (
                products_only
                and result["status"] in ("failed", "blocked_after_failure")
                and len(group) > 1
            ):
                for item in group:
                    single = fetch_batch(
                        country,
                        [item],
                        mode,
                        retry_failed=retry_failed,
                        refresh_cached=True,
                        start_override=(date.today() - timedelta(days=200)).isoformat(),
                    )
                    results.append(dict(single, tickers=[item["ticker"]]))
            else:
                results.append(dict(result, tickers=[i["ticker"] for i in group]))
        if (
            "US" in countries
            and not products_only
            and payload.get("include_macro", True)
        ):
            from backend.market import umich_monthly

            update_job(job_id, "running", 0.99, "正在核對密西根大學一年期通膨預期")
            try:
                results.append(umich_monthly.capture())
            except Exception as exc:
                results.append(
                    dict(
                        country="US",
                        tickers=[umich_monthly.TICKER],
                        status="failed",
                        message=str(exc),
                        rows=0,
                    )
                )
        failed = [
            r for r in results if r["status"] in ("failed", "blocked_after_failure")
        ]
        final_status = "partial" if failed else "success"
        update_job(
            job_id,
            final_status,
            1.0,
            f"Completed {len(results)} batches",
            {"batches": results},
        )
    except Exception as exc:
        update_job(job_id, "failed", 1.0, str(exc))
    finally:
        _refresh_lock.release()
