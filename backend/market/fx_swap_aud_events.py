"""Partial-universe AUD issue-day events under a user close-availability rule.

Legacy pricing_date is ANNOUNCE_DT for Bloomberg captures, not proven pricing.
Current AMT_ISSUED is not proven per-tranche size and never becomes FX flow.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from backend.market.fx_liquidity_monitor import PAIRS


def availability_policy(receipt: dict | None) -> dict:
    if not receipt or receipt.get("enabled") is False:
        return dict(enabled=False)
    if (
        receipt.get("enabled") is not True
        or receipt.get("source") != "user_request"
        or receipt.get("assumption") != "issue_day_close_available"
        or datetime.fromisoformat(receipt.get("confirmed_at", "")).tzinfo is None
    ):
        raise ValueError(
            "Explicit timestamped AUD close-availability assumption required"
        )
    return dict(
        **receipt,
        known_at_rule="issue_day_close_assumed_not_historical_receipt",
        timezone="Australia/Sydney",
        exact_close_time=None,
        entry_rule="first_available_AUD_quote_with_date_strictly_after_issue_date",
        primary_date="legacy_settlement_date_from_FIRST_SETTLE_DT_for_Bloomberg",
        historical_known_at_verified=False,
        complete_issuance_universe=False,
        tranche_amounts_verified=False,
        fx_conversion_verified=False,
    )


def prepare_events(rows: list[dict], quote_days: list[str], source_file: str) -> dict:
    days = sorted(set(quote_days))
    for day in days:
        date.fromisoformat(day)
    by_security = defaultdict(list)
    gaps, securities, groups = [], [], defaultdict(list)
    for index, row in enumerate(rows, 1):
        by_security[row["source_file"]].append((index, row))
    collapsed = 0
    for security, observations in sorted(by_security.items()):
        indices = [i for i, _ in observations]
        if not security.startswith("bloomberg:"):
            gaps.append(
                dict(
                    source_rows=indices,
                    security=security,
                    reason="legacy_date_semantics_unverified",
                )
            )
            continue
        signatures = {
            (r.get("pricing_date"), r.get("settlement_date")) for _, r in observations
        }
        if len(signatures) != 1:
            gaps.append(
                dict(
                    source_rows=indices,
                    security=security,
                    reason="conflicting_security_dates_not_a_reopening_history",
                )
            )
            continue
        collapsed += len(observations) - 1
        raw = observations[0][1]
        try:
            announce = date.fromisoformat(raw["pricing_date"]).isoformat()
            issued = date.fromisoformat(raw["settlement_date"]).isoformat()
            if issued < announce:
                raise ValueError("settlement before announcement")
        except (ValueError, TypeError, KeyError) as exc:
            gaps.append(
                dict(
                    source_rows=indices,
                    security=security,
                    reason="missing_or_invalid_issue_date",
                    detail=str(exc),
                )
            )
            continue
        i = bisect_right(days, issued)
        reason = (
            "no_AUD_quotes"
            if not days
            else (
                "pre_sample_issue_not_shifted_to_first_quote"
                if issued < days[0]
                else "no_quote_after_issue_close" if i == len(days) else None
            )
        )
        entry = None if reason else days[i]
        record = dict(
            security=security,
            issuer=raw["issuer"],
            source_rows=indices,
            announcement_date=announce,
            announcement_date_field="ANNOUNCE_DT_not_verified_pricing",
            pricing_date=None,
            issue_date=issued,
            issue_date_field="FIRST_SETTLE_DT_proxy",
            known_at_date=issued,
            known_at_rule="issue_day_close_assumed",
            entry_quote_date=entry,
            exclusion_reason=reason,
            historical_tranche_amount_aud_mn=None,
            signed_fx_flow_aud_mn=None,
            current_amount_not_used=True,
            source_url=f"local-evidence:{source_file}",
        )
        securities.append(record)
        if reason:
            gaps.append(dict(source_rows=indices, security=security, reason=reason))
        else:
            groups[entry].append(record)
    events = []
    for entry, records in sorted(groups.items()):
        constituent_days = sorted({r["issue_date"] for r in records})
        event_day = constituent_days[-1]
        events.append(
            dict(
                event_id=f"AUD-ISSUE-CLOSE-{entry}",
                event_type="aud_partial_universe_issue_day_binary",
                pair="AUD/USD",
                event_date=event_day,
                available_date=event_day,
                entry_quote_date=entry,
                value=1.0,
                unit="binary_issue_day_not_AUD_amount_or_FX_direction",
                constituent_issue_dates=constituent_days,
                securities=len(records),
                source_securities=[r["security"] for r in records],
                source_url=f"local-evidence:{source_file}",
                availability_assumed=True,
                historical_known_at_verified=False,
                complete_issuance_universe=False,
                historical_tranche_amount_aud_mn=None,
                signed_fx_flow_aud_mn=None,
            )
        )
    return dict(
        security_events=securities,
        events=events,
        gaps=gaps,
        audit=dict(
            source_rows=len(rows),
            unique_source_ids=len(by_security),
            collapsed_duplicate_snapshot_rows=collapsed,
            quote_first=days[0] if days else None,
            quote_last=days[-1] if days else None,
        ),
    )


def capture(directory: Path, database: Path, quotes: dict) -> dict:
    """Read-only snapshot; do not migrate legacy deals or import study events."""
    database = database.resolve()
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM kangaroo_deals ORDER BY source_file, pricing_date, amount_aud_mn"
            )
        ]
    if not rows:
        raise ValueError("No Kangaroo snapshot rows")
    content = json.dumps(
        rows, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).encode()
    digest = hashlib.sha256(content).hexdigest()
    filename = f"aud-source-{digest}.json"
    receipt = dict(
        enabled=True,
        source="user_request",
        assumption="issue_day_close_available",
        confirmed_at=datetime.now(timezone.utc).isoformat(),
    )
    policy = availability_policy(receipt)
    ticker = PAIRS["AUD/USD"][1].upper()
    quote_days = sorted(
        {
            d
            for (security, field), values in quotes.items()
            if security.upper() == ticker and field == "PX_LAST"
            for d in values
        }
    )
    result = dict(
        created_at=datetime.now(timezone.utc).isoformat(),
        policy=policy,
        source_file=filename,
        source_sha256=digest,
        source_database=str(database),
        legacy_mapping="aud_kangaroo_calendar.bloomberg_kangaroo_deals maps ANNOUNCE_DT to pricing_date and FIRST_SETTLE_DT to settlement_date",
        parser_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        quote_days=quote_days,
        quote_days_sha256=hashlib.sha256(json.dumps(quote_days).encode()).hexdigest(),
        **prepare_events(rows, quote_days, filename),
        data_verified=False,
        net_trade_established=False,
        causal_explanation_established=False,
    )
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_bytes(content)
    (directory / "aud-assumption.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (directory / "aud-evidence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return result


def load_evidence(directory: Path) -> dict:
    path = directory / "aud-evidence.json"
    if not path.is_file():
        return {}
    result = json.loads(path.read_text())
    if (
        result["parser_sha256"]
        != hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    ):
        raise ValueError("AUD event parser changed; re-capture the snapshot")
    raw = (directory / result["source_file"]).resolve()
    if (
        raw.parent != directory.resolve()
        or hashlib.sha256(raw.read_bytes()).hexdigest() != result["source_sha256"]
    ):
        raise ValueError("AUD source snapshot hash mismatch")
    if (
        availability_policy(json.loads((directory / "aud-assumption.json").read_text()))
        != result["policy"]
    ):
        raise ValueError("AUD availability assumption changed; re-capture the snapshot")
    if (
        hashlib.sha256(json.dumps(result["quote_days"]).encode()).hexdigest()
        != result["quote_days_sha256"]
    ):
        raise ValueError("AUD quote calendar hash mismatch")
    return result


def summary(dataset: dict) -> dict:
    if not dataset:
        return {}
    securities, events = dataset["security_events"], dataset["events"]
    return dict(
        **dataset["audit"],
        policy=dataset["policy"],
        source_file=dataset["source_file"],
        source_sha256=dataset["source_sha256"],
        security_rows=len(securities),
        aligned_securities=sum(r["entry_quote_date"] is not None for r in securities),
        binary_events=len(events),
        gaps=len(dataset["gaps"]),
        issue_first=min((r["issue_date"] for r in securities), default=None),
        issue_last=max((r["issue_date"] for r in securities), default=None),
        latest_events=events[-6:],
    )
