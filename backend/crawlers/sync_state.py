"""Portable crawler progress and safe, machine-readable failure details."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.settings import SHARED_DB


def safe_url(value):
    try:
        parsed = urlsplit(str(value))
        allowed = {"doc", "pubid", "docid", "page", "pagesize"}
        query = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() in allowed]
        host = parsed.hostname or ""
        if parsed.port:
            host += f":{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, urlencode(query), ""))
    except ValueError:
        return ""


def safe_text(value):
    value = re.sub(
        r"(?im)\b(authorization|proxy-authorization|cookie|set-cookie)\s*[:=][^\r\n]*",
        r"\1=[REDACTED]",
        str(value),
    )
    value = re.sub(r"https?://[^\s<>\"']+", lambda m: safe_url(m[0]), str(value))
    return re.sub(
        r"(?i)(password|cookie|authorization|token|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        value,
    )[:2000]
