"""Run Bloomberg's installed Windows .NET API from macOS.

Only JSON crosses the VM boundary. The Windows worker never opens a database,
needs no Python installation, and is sent in memory rather than via a share.
"""

from __future__ import annotations

import base64
import copy
import gzip
import json
import math
import os
import shutil
import subprocess
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from backend.market import bloomberg_ssh
from backend.settings import RUNTIME_DIR

_MARKER = "RATES_BBG_JSON:"
_DEFAULT_DLL = r"C:\blp\API\Office Tools\Bloomberglp.Blpapi.dll"
_WORKER = Path(__file__).with_name("bloomberg_worker.ps1")
_REFERENCE_WORKER = Path(__file__).with_name("bloomberg_reference_worker.ps1")
_VERIFICATION_WORKER = Path(__file__).with_name("bloomberg_verification_worker.ps1")
_CURVE_WORKER = Path(__file__).with_name("bloomberg_curve_worker.ps1")
_HISTORY_WORKERS = {
    "economic_history": Path(__file__).with_name("bloomberg_economic_worker.ps1"),
    "surprise_moves": Path(__file__).with_name("bloomberg_moves_worker.ps1"),
}
# Measured 2026-11-22: a guest command of ~4.3k characters never starts
# (prlctl exec hangs until timeout) while ~3.8k works, so fail fast below that.
_GUEST_COMMAND_LIMIT = 4000
_worker_lock = threading.Lock()
_status_lock = threading.Lock()
_status_cache: tuple[tuple[str, str], float, dict] | None = None
_probe_key: tuple[str, str] | None = None
_status_generation = 0


def configuration() -> dict[str, str]:
    path = RUNTIME_DIR / "bloomberg.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if not isinstance(data, dict):
        raise ValueError(".runtime/bloomberg.json must contain a JSON object")
    result = {
        "vm": os.environ.get("RATES_BLOOMBERG_VM", data.get("vm", "Windows 11")),
        "dll_path": os.environ.get(
            "RATES_BLOOMBERG_DLL", data.get("dll_path", _DEFAULT_DLL)
        ),
    }
    for key, value in result.items():
        if not isinstance(value, str) or not value.strip() or value.startswith("-"):
            raise ValueError(f"Invalid Bloomberg configuration: {key}")
    return result


def _execute(
    operation: str,
    config: dict,
    *,
    compact_worker: bool = False,
    timeout_seconds: int | None = None,
    **parameters: Any,
) -> dict:
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("Live Bloomberg access is disabled during automated tests")
    ssh = "ssh_host" in config
    payload = dict(
        operation=operation, dll_path=config.get("dll_path", _DEFAULT_DLL), **parameters
    )
    encoded_payload = base64.b64encode(json.dumps(payload).encode()).decode()
    worker = (
        _CURVE_WORKER
        if operation == "curve_history"
        else (
            _VERIFICATION_WORKER
            if operation
            in {"field_info", "field_search", "reference_override", "date_history"}
            else _REFERENCE_WORKER if operation == "reference" else _WORKER
        )
    )
    source = _HISTORY_WORKERS.get(operation, worker).read_text(encoding="utf-8")
    if compact_worker:
        # The research backfill needs more securities per request. Whole-line
        # comments/blank lines have no PowerShell semantics, but push the
        # compressed command into Parallels' empirically fragile ~3.9k range.
        source = "\n".join(
            line
            for line in source.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
    script = f"$payloadBase64='{encoded_payload}'\n" + source
    timeout = timeout_seconds or (45 if operation == "status" else 110)
    if not _worker_lock.acquire(timeout=10):
        raise RuntimeError("Bloomberg 正在處理其他請求，請稍後重試。")
    try:
        if ssh:
            result = bloomberg_ssh.run(script, config, timeout)
        else:
            result = _run_in_guest(script, config, timeout)
    except subprocess.TimeoutExpired as exc:
        target = "內網 Windows" if ssh else "Windows 虛擬機"
        raise RuntimeError(
            f"{target}／Bloomberg 回應逾時，請確認 Terminal 正常。"
        ) from exc
    finally:
        _worker_lock.release()
    output = result.stdout.decode("utf-8-sig", errors="replace")
    lines = [line for line in output.splitlines() if line.startswith(_MARKER)]
    if not lines:
        # Do not echo arbitrary shell output or the encoded command to the UI.
        if ssh:
            raise RuntimeError(
                "內網 Windows 未回傳 Bloomberg 資料，請確認 PowerShell 與 Terminal"
            )
        raise RuntimeError(
            f"無法從 Parallels 的 {config['vm']} 取得回應，請啟動 Windows、登入 Bloomberg，並確認 Parallels Tools 可用。"
        )
    try:
        response = json.loads(lines[-1][len(_MARKER) :])
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Windows 回傳的 Bloomberg 資料格式錯誤。") from exc
    if not isinstance(response, dict) or response.get("version") != 1:
        raise RuntimeError("Windows 回傳的 Bloomberg 協定版本錯誤。")
    if result.returncode or response.get("ok") is not True:
        raise RuntimeError(response.get("error") or "Bloomberg API request failed")
    return response


def _run_in_guest(
    script: str, config: dict, timeout: int
) -> subprocess.CompletedProcess:
    executable = shutil.which("prlctl")
    if not executable:
        raise RuntimeError("找不到 Parallels，請先安裝並啟動 Windows 與 Bloomberg。")
    compressed = base64.b64encode(gzip.compress(script.encode("utf-8"))).decode()
    # Parallels may invoke cmd.exe, whose limit is smaller than CreateProcess's.
    # Expand only our trusted worker code; user parameters remain base64 JSON.
    loader = (
        f"$m=[IO.MemoryStream]::new([Convert]::FromBase64String('{compressed}'));"
        "$g=[IO.Compression.GZipStream]::new($m,[IO.Compression.CompressionMode]::Decompress);"
        "$r=[IO.StreamReader]::new($g);& ([ScriptBlock]::Create($r.ReadToEnd()));$r.Dispose()"
    )
    # Keep the whole loader quoted when prlctl joins guest arguments. It contains
    # no double quotes or user text; the JSON is inside the compressed payload.
    quoted_loader = f'"{loader}"'
    if len(quoted_loader) > _GUEST_COMMAND_LIMIT:
        raise ValueError("Bloomberg request exceeds the Windows command-line limit")
    command = [
        executable,
        "exec",
        config["vm"],
        "--current-user",
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        # Background quote probes must not cover Terminal or steal news input.
        "-WindowStyle",
        "Hidden",
        "-Command",
        quoted_loader,
    ]
    return subprocess.run(command, capture_output=True, timeout=timeout)


def probe_ssh(*, verify_quote: bool) -> dict:
    result = dict(
        supported=True,
        connected=False,
        transport="ssh",
        packages={"dotnet": False},
        errors=[],
        checked_at=datetime.now(timezone.utc).isoformat(),
    )
    try:
        config = bloomberg_ssh.configuration()
        result.update(host=config["ssh_host"], port=config["ssh_port"])
        if verify_quote:
            response = _execute(
                "reference",
                config,
                timeout_seconds=25,
                securities=["USGG10YR Index"],
                fields=["PX_LAST"],
            )
            quote = next(
                (
                    row.get("fields", {}).get("PX_LAST")
                    for row in response.get("rows", [])
                    if row.get("security") == "USGG10YR Index"
                ),
                None,
            )
            if quote is None or not math.isfinite(float(quote)):
                raise RuntimeError("內網 Windows 已回應，但 Bloomberg 未回傳驗證報價")
        else:
            _execute("status", config, timeout_seconds=25)
        result.update(
            connected=True,
            packages={"dotnet": True},
            message="Bloomberg 已透過 SSH 連線至內網 Windows",
        )
    except (OSError, RuntimeError, ValueError) as exc:
        reason = " ".join(str(exc).split())
        if "CONNECTION_FAILURE" in reason:
            reason = "Bloomberg API 尚未就緒，請確認內網 Windows 的 Terminal 已登入"
        result.update(message=reason, errors=[reason])
    return result


def _probe_status(config: dict) -> dict:
    result = {
        "supported": True,
        "connected": False,
        "transport": "parallels",
        "vm": config["vm"],
        "host": "127.0.0.1",
        "port": 8194,
        "packages": {"dotnet": False},
        "checking": False,
    }
    try:
        # Even a small status payload can hang in prlctl with the full worker.
        # Keep the same SDK readiness checks, with less guest command overhead.
        _execute("status", config, compact_worker=True)
        result.update(
            connected=True,
            packages={"dotnet": True},
            message="Bloomberg 已透過 Parallels 連線",
            errors=[],
        )
    except (OSError, RuntimeError, ValueError) as exc:
        result.update(message=str(exc), errors=[str(exc)])
    result["checked_at"] = datetime.now(timezone.utc).isoformat()
    return result


def _refresh_status(config: dict, key: tuple[str, str], generation: int) -> None:
    global _status_cache, _probe_key
    try:
        result = _probe_status(config)
        with _status_lock:
            if generation == _status_generation:
                _status_cache = (key, time.monotonic(), result)
    finally:
        with _status_lock:
            if _probe_key == key and generation == _status_generation:
                _probe_key = None


def connection_status(*, force: bool = False) -> dict:
    global _status_cache, _probe_key, _status_generation
    pending = {
        "supported": True,
        "connected": False,
        "transport": "parallels",
        "host": "127.0.0.1",
        "port": 8194,
        "packages": {"dotnet": False},
        "checking": False,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    if os.environ.get("RATES_TESTING") == "1":
        return dict(
            pending,
            message="Live Bloomberg access is disabled during automated tests",
            errors=[],
        )
    try:
        config = configuration()
    except (OSError, ValueError) as exc:
        return dict(pending, message=str(exc), errors=[str(exc)])
    key = (config["vm"], config["dll_path"])
    if force:
        # Explicit probes invalidate older background results.
        with _status_lock:
            _status_generation += 1
            generation = _status_generation
            _probe_key = key
            _status_cache = None
        result = _probe_status(config)
        with _status_lock:
            if generation == _status_generation:
                _status_cache = (key, time.monotonic(), result)
                _probe_key = None
        return copy.deepcopy(result)
    with _status_lock:
        if (
            _status_cache is not None
            and _status_cache[0] == key
            and time.monotonic() - _status_cache[1] < 30
        ):
            return copy.deepcopy(_status_cache[2])
        if _probe_key != key:
            _status_generation += 1
            _probe_key = key
            threading.Thread(
                target=_refresh_status,
                args=(config, key, _status_generation),
                daemon=True,
            ).start()
    return dict(
        pending,
        vm=config["vm"],
        checking=True,
        message="正在確認 Parallels 的 Bloomberg 連線",
        errors=[],
    )


def historical_rows(
    tickers: list[str],
    field: str,
    start: str,
    end: str,
    *,
    trading_days_only: bool = False,
    config: dict | None = None,
) -> list[dict]:
    response = _execute(
        "history",
        configuration() if config is None else config,
        tickers=tickers,
        field=field,
        start=start,
        end=end,
        trading_days_only=trading_days_only,
    )
    rows = response.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Bloomberg returned no observations")
    expected = {ticker.upper() for ticker in tickers}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("ticker"), str):
            raise ValueError("Invalid Bloomberg observation")
        observation_date = date.fromisoformat(row["date"]).isoformat()
        if (
            not start <= observation_date <= end
            or row["ticker"].upper() not in expected
        ):
            raise ValueError("Bloomberg observation is outside the requested range")
        value = row.get("value")
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("Bloomberg returned a non-finite observation")
        seen.add(row["ticker"].upper())
    if seen != expected:
        raise ValueError("Bloomberg returned incomplete ticker coverage")
    return rows


def reference_rows(
    securities: list[str],
    fields: list[str],
    *,
    config: dict | None = None,
    overrides: dict[str, str] | None = None,
) -> list[dict]:
    """Static reference data: [{security, fields, invalid, error?}] per security."""
    response = _execute(
        "reference",
        configuration() if config is None else config,
        securities=securities,
        fields=fields,
        **(
            {"overrides": [{"fieldId": k, "value": v} for k, v in overrides.items()]}
            if overrides
            else {}
        ),
    )
    rows = response.get("rows")
    if not isinstance(rows, list):
        raise ValueError("Bloomberg returned no reference data")
    expected = {security.upper() for security in securities}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("security"), str)
            or row["security"].upper() not in expected
            or not isinstance(row.get("fields"), dict)
        ):
            raise ValueError("Invalid Bloomberg reference row")
        invalid = row.get("invalid") or []
        row["invalid"] = [invalid] if isinstance(invalid, str) else list(invalid)
    return rows
