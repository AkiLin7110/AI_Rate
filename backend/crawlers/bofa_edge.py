"""BofA-only Edge session bridge. No Edge profile or password database is read."""

from __future__ import annotations

import hmac
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from backend.crawlers.sync_state import CrawlFailure

SESSION_ENDPOINT = "/api/crawler/bofa/edge-session"
EXTENSION_ORIGIN = "chrome-extension://kidcciggidahjblaahncmhgkhbppbama"
COOKIE_HOSTS = frozenset(
    {
        "ml.com",
        "markets.ml.com",
        "fedsso.ml.com",
        "research1.ml.com",
        "baml.com",
        "rsch.baml.com",
    }
)


def _request_path(root):
    return Path(root) / "state/edge-request.json"


def _read_request(root):
    try:
        return json.loads(_request_path(root).read_text())
    except (OSError, ValueError):
        return {}


def _write_request(root, value):
    path = _request_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle)
    temporary.chmod(0o600)
    temporary.replace(path)


def receive_edge_cookies(root, payload, *, busy=False):
    """Only the waiting worker's single-use request may import during a job."""
    request = _read_request(root)
    request_id = payload.get("request_id") if isinstance(payload, dict) else None
    pending = (
        request.get("status") == "pending" and request.get("expires", 0) > time.time()
    )
    if request_id is not None:
        if (
            not isinstance(request_id, str)
            or not re.fullmatch(r"[a-f0-9]{48}", request_id)
            or not pending
            or not hmac.compare_digest(request_id, request.get("id", ""))
        ):
            raise ValueError("BofA 自動登入請求已失效，請重新執行更新")
    elif busy or pending:
        raise RuntimeError("研報更新執行中，請完成後再匯入 Edge 登入狀態")
    if isinstance(payload, dict) and payload.get("action") == "ready":
        if request_id is None:
            raise ValueError("BofA 自動登入請求已失效，請重新執行更新")
        return {"status": "ready"}
    result = save_edge_cookies(root, payload)
    if request_id is not None:
        _write_request(
            root, {**request, "status": "completed", "count": result["count"]}
        )
    return result


def request_edge_session(root, mode="snapshot", timeout=None):
    """Ask the installed extension on demand; never access the Edge profile."""
    if mode not in {"snapshot", "refresh"}:
        raise ValueError("不支援的 BofA 登入模式")
    timeout = timeout if timeout is not None else (15 if mode == "snapshot" else 75)
    request_id = secrets.token_hex(24)
    _write_request(
        root, dict(id=request_id, status="pending", expires=time.time() + timeout)
    )
    try:
        subprocess.Popen(
            [
                edge_launch_options()["executable_path"],
                f"{EXTENSION_ORIGIN}/connect.html#request={request_id}&mode={mode}",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = _read_request(root)
            if value.get("id") == request_id and value.get("status") == "completed":
                return
            time.sleep(0.2)
        raise CrawlFailure("auth_required")
    finally:
        if _read_request(root).get("id") == request_id:
            _request_path(root).unlink(missing_ok=True)


def edge_launch_options():
    if sys.platform == "darwin":
        candidates = [
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
        ]
    elif sys.platform == "win32":
        candidates = [
            Path(os.environ.get(key, "")) / "Microsoft/Edge/Application/msedge.exe"
            for key in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")
            if os.environ.get(key)
        ]
    else:
        candidates = [
            Path(path)
            for name in ("microsoft-edge", "microsoft-edge-stable")
            if (path := shutil.which(name))
        ]
    for candidate in candidates:
        if candidate.is_file():
            return {"executable_path": str(candidate)}
    raise CrawlFailure("browser_error")


def save_edge_cookies(root, payload):
    """Validate and atomically save only BofA cookies; never echo secret input."""
    raw = payload.get("cookies") if isinstance(payload, dict) else None
    if not isinstance(raw, list) or not 1 <= len(raw) <= 250:
        raise ValueError("BofA Cookie 資料必須為 1 至 250 筆")
    cookies = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Cookie 格式不正確")
        domain = entry.get("domain", "")
        if (
            not isinstance(domain, str)
            or domain.lstrip(".").lower() not in COOKIE_HOSTS
        ):
            raise ValueError("僅接受 BofA 研究與登入網域 Cookie")
        name, value, path = (
            entry.get("name"),
            entry.get("value"),
            entry.get("path", "/"),
        )
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(value, str)
            or len(value) > 65536
            or any(ord(c) < 32 for c in name + value)
        ):
            raise ValueError("Cookie 名稱或內容格式不正確")
        if not isinstance(path, str) or not path.startswith("/") or len(path) > 2048:
            raise ValueError("Cookie 路徑不正確")
        expires = entry.get("expirationDate", entry.get("expires", -1))
        if (
            isinstance(expires, bool)
            or not isinstance(expires, (int, float))
            or not math.isfinite(expires)
        ):
            raise ValueError("Cookie 到期時間不正確")
        if expires != -1 and expires <= time.time():
            continue
        same_site = {
            "no_restriction": "None",
            "unspecified": "Lax",
            "lax": "Lax",
            "strict": "Strict",
            "None": "None",
            "Lax": "Lax",
            "Strict": "Strict",
        }.get(entry.get("sameSite", "unspecified"))
        if not same_site or any(
            not isinstance(entry.get(key, False), bool)
            for key in ("httpOnly", "secure")
        ):
            raise ValueError("Cookie 屬性不正確")
        cookie = dict(
            name=name,
            value=value,
            domain=domain.lower(),
            path=path,
            expires=expires,
            secure=entry.get("secure", False),
            httpOnly=entry.get("httpOnly", False),
            sameSite=same_site,
        )
        cookies[(domain.lower(), path, name)] = cookie
    if not cookies:
        raise ValueError("沒有尚未到期的 BofA Cookie，請先在 Edge 登入")
    path = Path(root) / "state/browser-state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(dict(cookies=list(cookies.values()), origins=[]), handle)
    temporary.chmod(0o600)
    temporary.replace(path)
    return {
        "status": "success",
        "count": len(cookies),
        "message": "已保存 Edge 的 BofA Cookie；請執行更新驗證登入及下載。",
    }
