"""Dated, source-scoped supplements to the preserved regional workspace snapshot."""

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from backend.settings import ROOT

MARKETS = {"US", "UK", "EA", "DE", "FR", "IT", "ES"}
DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "reference_data/regional-review-2026-12-12.json"
)


def _url(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Regional evidence must use a public HTTPS source")


def _evidence(record):
    for key in ("source_name", "source_url", "checked_at"):
        if not record.get(key):
            raise ValueError(f"Regional evidence lacks {key}")
    _url(record["source_url"])
    date.fromisoformat(record["checked_at"])
    if not record.get("evidence_ids"):
        raise ValueError("Regional observation lacks retained evidence references")


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Regional observations must be finite numbers")


def validate_regional_review(data):
    date.fromisoformat(data.get("checked_at", ""))
    if not data.get("methodology") or set(data.get("markets", {})) != MARKETS:
        raise ValueError(
            "Regional review must document methodology and all seven markets"
        )
    evidence = data.get("evidence", [])
    if not evidence or len({r["id"] for r in evidence}) != len(evidence):
        raise ValueError("Regional review evidence manifest is empty or duplicated")
    ids = {row["id"] for row in evidence}
    for row in evidence:
        if not re.fullmatch(r"[a-f0-9]{64}", row.get("sha256", "")) or not re.fullmatch(
            r"[a-zA-Z0-9_.-]+", row.get("file", "")
        ):
            raise ValueError(
                "Regional evidence has an invalid digest or local filename"
            )
        if row.get("kind") not in {"download", "web_review_notes"}:
            raise ValueError(
                "Regional evidence must distinguish source bytes from review notes"
            )
        _url(row["source_url"])
    for market in data["markets"].values():
        for company in market["companies"]:
            _evidence(company)
            _number(company.get("revenue"))
            if company["revenue"] < 0 or not all(
                company.get(k)
                for k in (
                    "name",
                    "headquarters",
                    "period",
                    "currency",
                    "unit",
                    "measure",
                    "scope",
                )
            ):
                raise ValueError("Company revenue lacks scope, period or units")
            if company.get("headquarters_source_url"):
                _url(company["headquarters_source_url"])
            if "gdp_contribution" in company or "revenue_gdp_ratio" in company:
                raise ValueError(
                    "Company revenue cannot be presented as GDP contribution"
                )
            components = company.get("components", [])
            for part in components:
                _number(part.get("value"))
            if components and (
                len({p["label"] for p in components}) != len(components)
                or abs(sum(p["value"] for p in components) - company["revenue"]) > 0.1
            ):
                raise ValueError("Company revenue components do not reconcile")
        for release in market["economics"]:
            _evidence(release)
            if not all(
                release.get(k)
                for k in ("id", "title", "unit", "scope", "geography", "period")
            ):
                raise ValueError(
                    "Regional economic release lacks definition or observations"
                )
            if not release.get("rows") and not release.get("missing_rows"):
                raise ValueError(
                    "Regional release has neither observations nor missing-value evidence"
                )
            rows = release["rows"]
            if len({r["code"] for r in rows}) != len(rows):
                raise ValueError(
                    "Regional economic release has duplicate geographic units"
                )
            for row in rows:
                if not row.get("code") or not row.get("name"):
                    raise ValueError("Regional observation lacks geographic identity")
                _number(row.get("value"))
            missing = release.get("missing_rows", [])
            if {r["code"] for r in rows} & {r["code"] for r in missing}:
                raise ValueError("Regional observation cannot be present and missing")
        politics = market["politics"]
        if len({r["code"] for r in politics}) != len(politics):
            raise ValueError("Political office review has duplicate units")
        for row in politics:
            _evidence(row)
            if not all(row.get(k) for k in ("code", "name", "office", "holder")):
                raise ValueError("Political observation lacks office or holder")
            if row.get("party") and not row.get("party_source_url"):
                raise ValueError("Political party requires its own supporting source")
            if row.get("party_source_url"):
                _url(row["party_source_url"])
            if row.get("party_basis", "party") not in {
                "party",
                "independent",
                "joint_holders",
                "parliamentary_group",
                "coalition",
                "election_party",
                "political_movement",
            }:
                raise ValueError(
                    "Political party evidence must distinguish personal affiliation and group"
                )
            for source in row.get("party_sources", []):
                _url(source["url"])
                if not source.get("name"):
                    raise ValueError("Party source must have a label")
        national = market.get("national")
        if national is not None:
            if not isinstance(national, dict) or not national:
                raise ValueError(
                    "National political context must be a non-empty object"
                )
            _evidence(national)
            if (
                not national.get("system")
                or not national.get("note")
                or not national.get("sources")
            ):
                raise ValueError("National political context lacks scope and sources")
            fields = {
                "structure": ("label", "value"),
                "leadership": ("office", "holder"),
                "governing": ("name", "role"),
                "opposition": ("name", "role"),
            }
            for section, required in fields.items():
                if not isinstance(national.get(section), list):
                    raise ValueError("National political context section is missing")
                for fact in national[section]:
                    if not all(fact.get(key) for key in required):
                        raise ValueError(
                            "National political context fact is incomplete"
                        )
                    _url(fact["source_url"])
            for source in national["sources"]:
                _url(source["url"])
                if not source.get("name"):
                    raise ValueError("National political source must have a label")
        for row in market["pending"]:
            if row.get("topic") not in {
                "equity",
                "companies",
                "economics",
                "politics",
            } or not row.get("detail"):
                raise ValueError("Pending regional evidence requires a scoped reason")
            if row.get("source_url"):
                _url(row["source_url"])
        if market.get("equity"):
            equity = market["equity"]
            _evidence(equity)
            sectors = equity.get("sectors", [])
            for row in sectors:
                _number(row.get("value"))
            if (
                not sectors
                or not equity.get("period")
                or equity.get("status") == "unverified"
                or any(not 0 <= row["value"] <= 100 for row in sectors)
                or len({r["label"] for r in sectors}) != len(sectors)
                or abs(sum(r["value"] for r in sectors) - 100) > 0.05
            ):
                raise ValueError(
                    "Reviewed equity must contain a complete, reconciled sector table"
                )
        records = [*market["companies"], *market["economics"], *market["politics"]]
        if market.get("equity"):
            records.append(market["equity"])
        if national:
            records.append(national)
        for record in records:
            if not set(record["evidence_ids"]) <= ids:
                raise ValueError("Regional observation references unknown evidence")
            source_urls = {
                r["source_url"] for r in evidence if r["id"] in record["evidence_ids"]
            }
            for key in ("source_url", "party_source_url", "headquarters_source_url"):
                if record.get(key) and record[key] not in source_urls:
                    raise ValueError(
                        "Regional source is not supported by its retained evidence"
                    )
            nested_urls = [source["url"] for source in record.get("party_sources", [])]
            if record is national:
                nested_urls += [source["url"] for source in national["sources"]]
                nested_urls += [
                    fact["source_url"]
                    for section in (
                        "structure",
                        "leadership",
                        "governing",
                        "opposition",
                    )
                    for fact in national[section]
                ]
            if not set(nested_urls) <= source_urls:
                raise ValueError(
                    "Political facts lack matching retained source evidence"
                )
    return data


def regional_review():
    data = validate_regional_review(json.loads(DATA_FILE.read_text(encoding="utf-8")))
    folder = ROOT / "data/official_sources/regional-review-2026-12-12"
    available = set()
    for row in data["evidence"]:
        path = folder / row["file"]
        if (
            path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
        ):
            available.add(row["id"])
    for market in data["markets"].values():
        if (
            market.get("national")
            and not set(market["national"]["evidence_ids"]) <= available
        ):
            market.pop("national")
            market["pending"].append(
                {
                    "topic": "politics",
                    "detail": "全國政治架構與執政／在野資料的留存證據缺少或指紋不符，暫不展示為已核實。",
                }
            )
        for category, topic in (
            ("companies", "companies"),
            ("economics", "economics"),
            ("politics", "politics"),
        ):
            rows = market[category]
            market[category] = [
                row for row in rows if set(row["evidence_ids"]) <= available
            ]
            if len(rows) != len(market[category]):
                market["pending"].append(
                    {
                        "topic": topic,
                        "detail": f"{len(rows) - len(market[category])} 筆回查資料的留存證據缺少或指紋不符，暫不展示為已核對。",
                    }
                )
        if (
            market.get("equity")
            and not set(market["equity"]["evidence_ids"]) <= available
        ):
            market.pop("equity")
            market["pending"].append(
                {
                    "topic": "equity",
                    "detail": "新增權重的留存證據缺少或指紋不符，沿用原待核實狀態。",
                }
            )
    return data
