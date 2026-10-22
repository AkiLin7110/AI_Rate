"""Dated official forecasts and strictly comparable release-to-release changes."""

import hashlib
import json
import math
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.storage.sqlite_store import ROOT

COUNTRY_SCOPE = {
    "US": "US",
    "UK": "UK",
    "EA": "EA",
    "DE": "EA",
    "FR": "EA",
    "IT": "EA",
    "ES": "EA",
}


def compare_paths(current, previous, scenario_matches=True):
    """A different quarter, scenario or definition never becomes a revision."""
    result = deepcopy(current)
    for metric in result:
        prior = next(
            (p for p in previous or [] if p["metric_id"] == metric["metric_id"]), None
        )
        for point in metric["points"]:
            old = next(
                (
                    p
                    for p in (prior or {}).get("points", [])
                    if p["horizon"] == point["horizon"]
                ),
                None,
            )
            reason = "comparable"
            if previous is None:
                reason = "no_previous_release"
            elif not scenario_matches:
                reason = "scenario_changed"
            elif not prior or prior["status"] != "published":
                reason = "previous_not_in_source_table"
            elif (metric["unit"], metric["definition"]) != (
                prior["unit"],
                prior["definition"],
            ):
                reason = "definition_changed"
            elif old is None:
                reason = "horizon_not_in_previous"
            point["previous_value"] = old["value"] if reason == "comparable" else None
            point["revision_pp"] = (
                round(point["value"] - old["value"], 6)
                if reason == "comparable"
                else None
            )
            point["comparison_status"] = reason
    return result


def central_bank_forecasts(as_of=None):
    today = as_of or datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    target = ROOT / "config/central_bank_forecasts.json"
    if not target.exists():
        return dict(
            as_of=today,
            coverage_note="官方預測版本庫尚未建立。",
            countries=COUNTRY_SCOPE,
            banks={},
            excluded_releases=[],
        )
    dataset = json.loads(target.read_text(encoding="utf-8"))
    banks, excluded = {}, []
    releases = sorted(
        dataset["releases"], key=lambda r: (r["bank"], r["forecast_date"])
    )
    for release in releases:
        if release["forecast_date"] > today:
            continue
        artifact = (ROOT / release["source_artifact"]).resolve()
        if (
            not artifact.is_relative_to(
                (ROOT / "data/official_sources/central_bank_forecasts").resolve()
            )
            or not artifact.is_file()
            or hashlib.sha256(artifact.read_bytes()).hexdigest() != release["sha256"]
        ):
            excluded.append(
                dict(
                    bank=release["bank"],
                    forecast_date=release["forecast_date"],
                    reason="官方來源快照遺失或內容校驗不符",
                )
            )
            continue
        for scenario in release["scenarios"]:
            for metric in scenario["paths"]:
                if any(
                    not isinstance(p["value"], (float, int))
                    or not math.isfinite(p["value"])
                    for p in metric["points"]
                ):
                    raise ValueError("Forecast contains a non-finite value")
        bank = banks.setdefault(
            release["country"],
            dict(bank=release["bank"], scope_country=release["country"], releases=[]),
        )
        current = deepcopy(release)
        # Find the actual preceding recorded release, even when its proof failed.
        preceding = [
            r
            for r in releases
            if r["bank"] == release["bank"]
            and r["forecast_date"] < release["forecast_date"]
        ]
        previous = preceding[-1] if preceding else None
        validated_previous = next(
            (
                r
                for r in bank["releases"]
                if previous and r["forecast_date"] == previous["forecast_date"]
            ),
            None,
        )
        current["previous_date"] = previous["forecast_date"] if previous else None
        for scenario in current["scenarios"]:
            prior = next(
                (
                    s
                    for s in (validated_previous or {}).get("scenarios", [])
                    if s["scenario_key"] == scenario["scenario_key"]
                ),
                None,
            )
            scenario["paths"] = compare_paths(
                scenario["paths"],
                prior["paths"] if prior else ([] if validated_previous else None),
                bool(prior),
            )
        bank["releases"].append(current)
    for bank in banks.values():
        bank["releases"].reverse()
    return dict(
        as_of=today,
        coverage_note=dataset["coverage_note"],
        countries=COUNTRY_SCOPE,
        banks=banks,
        excluded_releases=excluded,
    )
