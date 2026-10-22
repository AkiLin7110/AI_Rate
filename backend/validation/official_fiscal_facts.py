"""Manually reviewed fiscal facts, without inheriting legacy proxies."""

import json
import math
from urllib.parse import urlsplit

from backend.storage.sqlite_store import ROOT

OFFICIAL_HOSTS = {
    "www.cbo.gov",
    "www.ons.gov.uk",
    "ec.europa.eu",
    "commission.europa.eu",
    "taxation-customs.ec.europa.eu",
    "www.treasurydirect.gov",
    "www.irs.gov",
    "www.congress.gov",
    "www.dmo.gov.uk",
    "www.gov.uk",
    "www.parliament.uk",
    "www.deutsche-finanzagentur.de",
    "www.gtai.de",
    "www.bundestag.de",
    "www.aft.gouv.fr",
    "www.economie.gouv.fr",
    "www.assemblee-nationale.fr",
    "www.dt.mef.gov.it",
    "www.investinitaly.gov.it",
    "www.senato.it",
    "www.tesoro.es",
    "sede.agenciatributaria.gob.es",
    "constitucion.congreso.es",
    "www.consilium.europa.eu",
}


def _source(row):
    parsed = urlsplit(row.get("source_url", ""))
    return (
        parsed.scheme == "https"
        and parsed.hostname in OFFICIAL_HOSTS
        and not parsed.username
        and not parsed.password
        and row.get("source_name")
    )


def validate_fiscal(data):
    if not data.get("verified_at") or not data.get("methodology"):
        raise ValueError("fiscal review metadata is missing")
    if set(data.get("markets", {})) != {"US", "UK", "EA", "DE", "FR", "IT", "ES"}:
        raise ValueError("fiscal review must cover all workspace countries")
    inventory = data.get("legacy_inventory", [])
    if not inventory or len({r.get("title") for r in inventory}) != len(inventory):
        raise ValueError("fiscal inventory is missing or duplicated")
    for row in inventory:
        if row.get("status") not in {
            "partial",
            "pending",
            "analysis",
            "moved",
        } or not row.get("detail"):
            raise ValueError("fiscal inventory cannot claim blanket completion")
    for row in data.get("corrections", []):
        if not _source(row) or not row.get("detail"):
            raise ValueError("fiscal correction is missing primary evidence")
    if not data.get("corrections"):
        raise ValueError("fiscal review must retain correction evidence")
    for code, market in data["markets"].items():
        metrics = market.get("metrics", [])
        if not metrics or len({r.get("id") for r in metrics}) != len(metrics):
            raise ValueError(f"{code} fiscal metrics are missing or duplicated")
        for row in metrics:
            value = row.get("value")
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{code} fiscal metric is not finite")
            if not all(
                row.get(k)
                for k in ("id", "label", "unit", "period", "scope", "vintage")
            ) or not _source(row):
                raise ValueError(f"{code} fiscal metric lacks scoped evidence")
            if row.get("kind") not in {"actual", "provisional"}:
                raise ValueError(
                    f"{code} forecasts cannot enter the actual fiscal snapshot"
                )
        facts = market.get("facts", [])
        if {r.get("section") for r in facts} != {
            "tax",
            "funding",
            "budget",
        } or not market.get("pending"):
            raise ValueError(f"{code} fiscal review is missing content or boundaries")
        for row in facts:
            if not all(
                row.get(k) for k in ("title", "detail", "scope", "period")
            ) or not _source(row):
                raise ValueError(f"{code} fiscal fact lacks scoped evidence")
            if row.get("status") not in {"verified", "source_only"}:
                raise ValueError(f"{code} fiscal fact has an invalid review status")
    return data


def verified_fiscal():
    data = json.loads(
        (ROOT / "config/verified_fiscal.json").read_text(encoding="utf-8")
    )
    return validate_fiscal(data)
