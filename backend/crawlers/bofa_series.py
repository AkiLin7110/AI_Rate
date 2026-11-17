"""The two explicitly requested BofA publications, independent of browser IO."""

import re
from urllib.parse import parse_qs, urlencode, urlsplit

SERIES = {"Liquid Insight": "fx_swap", "Global FX Weekly": "forex"}
HOME_URL = "https://markets.ml.com/researchlibrary/global-fx-strategy"


def series_name(title):
    value = re.sub(r"\s+", " ", str(title or "")).strip()
    for name in SERIES:
        if re.match(r"^" + re.escape(name) + r"(?:$|\s*[:：|–—-]\s*)", value, re.I):
            return name
    return ""


def report_identity(url):
    parsed = urlsplit(str(url or ""))
    if parsed.hostname not in {"rsch.baml.com", "research1.ml.com"}:
        return ""
    if parsed.path.rstrip("/").lower() not in {"/report", "/r", "/c"}:
        return ""
    return parse_qs(parsed.query).get("q", [""])[0]


def public_report_url(url):
    """Keep only the report identifier; never publish email/access signatures."""
    identity = report_identity(url)
    return (
        "https://rsch.baml.com/report?" + urlencode({"q": identity}) if identity else ""
    )
