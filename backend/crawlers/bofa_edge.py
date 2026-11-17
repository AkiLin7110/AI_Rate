"""BofA-only Edge session bridge. No Edge profile or password database is read."""

from __future__ import annotations

import json
import math
import os
import shutil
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
