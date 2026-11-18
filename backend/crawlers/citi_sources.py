"""Requested Citi feeds and canonical, account-free article identities."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

FX_URL = "https://www.citivelocity.com/fxcp/#/wire-quants"
RATES_URL = "https://www.citivelocity.com/cv2/go/RATES_OV"
SOURCES = {
    "fx_wire_quants": ("FX Wire / Quants", "fx", FX_URL),
    "global_desk_strategy": ("Global Desk Strategy", "bond", RATES_URL),
    "rates_weekly": ("Rates Weekly", "bond", RATES_URL),
}
HOSTS = frozenset(
    {"citivelocity.com", "www.citivelocity.com", "content.citivelocity.com"}
)


def public_url(value):
    try:
        parsed = urlsplit(str(value))
        if (
            parsed.scheme != "https"
            or parsed.hostname not in HOSTS
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            return ""
        base = "https://www.citivelocity.com"
        if parsed.hostname == "content.citivelocity.com":
            if parsed.path.startswith(
                "/contentmodelui/aknetpublic/cm/"
            ) and parsed.path.lower().endswith(".pdf"):
                return "https://content.citivelocity.com" + parsed.path
            return "https://content.citivelocity.com/"
        if parsed.path.rstrip("/") == "/fxcp":
            route = parsed.fragment
            if re.fullmatch(r"/wire/\d+", route) or route == "/wire-quants":
                return base + "/fxcp/#" + route
        if parsed.path == "/cvfxwire/rss/ViewArticle":
            identity = parse_qs(parsed.query).get("p", [""])[0]
            if re.fullmatch(r"\d+", identity):
                return base + "/fxcp/#/wire/" + identity
        if re.fullmatch(
            r"/cv2/smartlink/(?:commentary|research)/[A-Za-z0-9_-]+", parsed.path
        ):
            return base + parsed.path
        if parsed.path.startswith("/cv2/go/RATES_OV"):
            return base + "/cv2/go/RATES_OV"
        # Rendition/navigation blobs can encode user_id and channel details.
        return base + "/"
    except (ValueError, TypeError):
        return ""


def article_identity(value):
    clean = public_url(value)
    parsed = urlsplit(clean)
    if re.fullmatch(r"/wire/\d+", parsed.fragment):
        return "fxwire:" + parsed.fragment.rsplit("/", 1)[1]
    match = re.fullmatch(
        r"/cv2/smartlink/(commentary|research)/([A-Za-z0-9_-]+)", parsed.path
    )
    return ":".join(match.groups()) if match else ""


def classify(item):
    section = item.get("source_section")
    if section not in SOURCES or not article_identity(item.get("source_url", "")):
        raise ValueError(
            "Citi 僅收錄指定 FX 頁面及 Rates 的 Global Desk Strategy、Rates Weekly 區塊"
        )
    if section == "fx_wire_quants" and not article_identity(
        item["source_url"]
    ).startswith("fxwire:"):
        raise ValueError("Citi FX 原文來源與列表不符")
    if section != "fx_wire_quants" and article_identity(item["source_url"]).startswith(
        "fxwire:"
    ):
        raise ValueError("Citi 利率原文來源與列表不符")
    result = dict(
        item, asset_class=SOURCES[section][1], source_url=public_url(item["source_url"])
    )
    result["cadence"] = "weekly" if section == "rates_weekly" else ""
    return result
