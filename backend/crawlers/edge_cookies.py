"""Broker-scoped cookie validation and local-only bridge routing."""

import json
import math
import os
import time
from pathlib import Path


def save_cookies(root, payload, *, hosts, label):
    """Validate and atomically save only the configured broker cookies; never echo secret input."""
    raw = payload.get("cookies") if isinstance(payload, dict) else None
    if not isinstance(raw, list) or not 1 <= len(raw) <= 250:
        raise ValueError(f"{label} Cookie 資料必須為 1 至 250 筆")
    cookies = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Cookie 格式不正確")
        domain = entry.get("domain", "")
        if not isinstance(domain, str) or domain.lstrip(".").lower() not in hosts:
            raise ValueError(f"僅接受 {label} 研究與登入網域 Cookie")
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
        raise ValueError(f"沒有尚未到期的 {label} Cookie，請先在 Edge 登入")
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
        "message": f"已保存 Edge 的 {label} Cookie；請執行更新驗證登入及下載。",
    }


def bridge_config(path):
    from backend.crawlers import bnp_session, bofa_edge, citi_session, sc_session

    for broker, label, module in [
        ("bofa", "BofA", bofa_edge),
        ("citi", "Citi", citi_session),
        ("bnp", "BNP", bnp_session),
        ("sc", "渣打", sc_session),
    ]:
        if path == module.SESSION_ENDPOINT:
            return dict(
                broker=broker,
                label=label,
                origin=module.EXTENSION_ORIGIN,
            )
    return None
