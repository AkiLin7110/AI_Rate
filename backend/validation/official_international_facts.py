"""Reviewed international-politics dataset with field-level official provenance."""

import json

from backend.storage.sqlite_store import ROOT


def verified_international():
    data = json.loads(
        (ROOT / "config/verified_international.json").read_text(encoding="utf-8")
    )
    if not data.get("verified_at") or not data.get("methodology"):
        raise ValueError("international dataset is missing its review metadata")
    records = [
        *data["themes"],
        *data["calendar"],
        *data["reserves"],
        *data["interventions"],
    ]
    records.extend(data["iran"]["facts"])
    records.append(data["climate"])
    for row in records:
        if not row.get("verified_at"):
            raise ValueError("international record is missing verified_at")
        urls = [row.get("source_url", "")] + [
            source.get("url", "") for source in row.get("sources", [])
        ]
        if not any(url.startswith("https://") for url in urls):
            raise ValueError("international record is missing an official https source")
    return data
