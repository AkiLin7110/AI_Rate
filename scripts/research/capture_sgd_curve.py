"""Capture a no-fill Bloomberg SGD SORA historical curve archive in .runtime."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from backend.market import bloomberg_parallels as bridge
from backend.market.fx_swap_backtest import banking_days, calendar_for
from backend.market.fx_swap_sgd_curve import (
    SECURITY,
    dated_receipt,
    decode_batch,
    digest,
    read_curve_receipt,
    verified_nodes,
    verify_identity,
)
from backend.settings import SOURCE_ROOT


def capture(
    directory, start="2020-01-01", end="2026-11-26", batch_size=40, execute=None
):
    if not 1 <= batch_size <= 60:
        raise ValueError("Batch size must be 1..60")
    execute = execute or (
        lambda operation, **params: bridge._execute(
            operation, bridge.configuration(), compact_worker=True, **params
        )
    )
    directory.mkdir(parents=True, exist_ok=True)
    curves = directory / "curves"
    curves.mkdir(exist_ok=True)
    identity = directory / "identity.json"
    if not identity.exists():
        params = dict(securities=[SECURITY], fields=["NAME", "CRNCY", "SECURITY_TYP"])
        record = dict(
            operation="reference",
            parameters=params,
            requested_at=datetime.now(timezone.utc).isoformat(),
            status="ok",
            response=execute("reference", **params),
        )
        verify_identity(record)
        identity.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    verify_identity(json.loads(identity.read_text()))
    days = banking_days(calendar_for(["USD/SGD"]), start, end)
    if not days:
        raise ValueError("No requested SGD/USD banking dates")
    pending = []
    for day in days:
        path = curves / (day + ".json.gz")
        if path.exists():
            read_curve_receipt(path, day)
        else:
            pending.append(day)
    for first in range(0, len(pending), batch_size):
        batch = pending[first : first + batch_size]
        params = dict(security=SECURITY, days=batch)
        requested = datetime.now(timezone.utc).isoformat()
        for attempt in range(3):
            nonce = uuid4().hex
            try:
                response = execute("curve_history", **params, request_nonce=nonce)
                break
            except (RuntimeError, OSError) as exc:
                (
                    directory / ("failed-batch-" + batch[0] + "-" + nonce + ".json")
                ).write_text(
                    json.dumps(
                        dict(
                            parameters=params,
                            requested_at=requested,
                            transport_nonce=nonce,
                            error=str(exc),
                        ),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                if attempt == 2:
                    raise
        records = decode_batch(response, batch)
        received = datetime.now(timezone.utc).isoformat()
        for row in records:
            receipt = dated_receipt(row["day"], row["messages"])
            receipt.update(
                requested_at=requested,
                received_at=received,
                fill_policy="none",
                source_operation="curve_history",
                transport_nonce=nonce,
                source_batch_request_sha256=hashlib.sha256(
                    json.dumps(params, sort_keys=True).encode()
                ).hexdigest(),
            )
            receipt["response_sha256"] = hashlib.sha256(
                json.dumps(receipt["response"], sort_keys=True).encode()
            ).hexdigest()
            try:
                verified_nodes(receipt)
            except ValueError:
                (directory / ("failed-date-" + row["day"] + ".json.gz")).write_bytes(
                    gzip.compress(
                        json.dumps(receipt, ensure_ascii=False).encode(), mtime=0
                    )
                )
                raise
            (curves / (row["day"] + ".json.gz")).write_bytes(
                gzip.compress(json.dumps(receipt, ensure_ascii=False).encode(), mtime=0)
            )
        print(
            json.dumps(
                dict(
                    completed=len(days) - len(pending) + first + len(batch),
                    total=len(days),
                    last=batch[-1],
                )
            ),
            flush=True,
        )
    nodes, files, counts = [], [identity], {}
    for day in days:
        path = curves / (day + ".json.gz")
        raw = read_curve_receipt(path, day)
        limit = (date.fromisoformat(day) + timedelta(days=62)).isoformat()
        nodes.extend(r for r in raw if r["date"] <= limit)
        counts[day] = len(raw)
        files.append(path)
    output = directory / "nodes.csv"
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "security",
                "curve_date",
                "date",
                "term",
                "discount_factor",
                "zero_rate",
            ],
        )
        writer.writeheader()
        writer.writerows(nodes)
    files.append(output)
    manifest = dict(
        security=SECURITY,
        benchmark="SORA",
        requested_dates=days,
        missing_dates=[],
        full_nodes_per_day=counts,
        retained_nodes=len(nodes),
        retained_horizon_calendar_days=62,
        fill_policy="none",
        historical_scope="current_vintage_dated_Bloomberg_curve_analytics_not_archived_traded_1W_quotes_or_CSA_curve",
        day_count="ACT/365F",
        files=[
            dict(file=str(p.relative_to(directory)), sha256=digest(p)) for p in files
        ],
    )
    (directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2)
    )
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-sgd1w/history"
    )
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default="2026-11-26")
    parser.add_argument("--batch-size", type=int, default=40)
    args = parser.parse_args(argv)
    if not args.output.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error("Keep licensed outputs in .runtime")
    result = capture(args.output, args.start, args.end, args.batch_size)
    print(
        json.dumps(
            dict(
                dates=len(result["requested_dates"]),
                nodes=result["retained_nodes"],
                output=str(args.output),
            )
        )
    )


if __name__ == "__main__":
    main()
