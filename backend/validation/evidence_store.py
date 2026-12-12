"""Retain the bytes actually read from an official numeric source."""

import hashlib
from urllib.parse import urlparse

from backend.storage.sqlite_store import ROOT


def retain_response(response):
    response.raise_for_status()
    host = urlparse(response.url).netloc
    if host not in {
        "api.bls.gov",
        "ec.europa.eu",
        "www.ons.gov.uk",
        "www.bea.gov",
        "www.census.gov",
        "www.federalreserve.gov",
    }:
        raise ValueError("Unexpected primary-source response origin")
    digest = hashlib.sha256(response.content).hexdigest()
    content_type = response.headers.get("Content-Type", "")
    extension = (
        ".json"
        if "json" in content_type
        else ".html" if "html" in content_type else ".bin"
    )
    path = ROOT / "data/official_sources" / ("raw_" + digest + extension)
    path.write_bytes(response.content)
    return str(path.relative_to(ROOT))


def retain_employment_receipt(items):
    """BLS dates are download dates. Identical bytes can belong to several runs."""
    import json

    content = json.dumps(items, sort_keys=True).encode()
    digest = hashlib.sha256(content).hexdigest()
    path = ROOT / "data/official_sources" / f"employment_receipt_{digest}.json"
    if not path.exists():
        path.write_bytes(content)
