"""Reviewed central-bank institutional facts from first-party sources."""

import json

from backend.storage.sqlite_store import ROOT


def verified_central_banks():
    data = json.loads(
        (ROOT / "config/verified_central_banks.json").read_text(encoding="utf-8")
    )
    if not data.get("verified_at") or not data.get("methodology"):
        raise ValueError("central-bank dataset is missing review metadata")
    for code, bank in data.get("banks", {}).items():
        for section in ("mandate", "governance"):
            url = bank.get(section, {}).get("source_url", "")
            if not url.startswith("https://"):
                raise ValueError(f"{code} {section} is missing an official source")
        for section in ("operations", "balance_sheet"):
            sources = bank.get(section, {}).get("sources", [])
            if not sources or not all(
                row.get("url", "").startswith("https://") for row in sources
            ):
                raise ValueError(f"{code} {section} is missing official sources")
    return data
