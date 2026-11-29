"""Run, export and publish a funded FX-swap monetary MODEL backtest."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.market import fx_swap_backtest as backtest
from backend.market.fx_swap_costs import cost_policy
from backend.market.fx_swap_execution import execution_policy
from backend.market.fx_swap_research_data import DEFAULT_DATABASE
from backend.settings import ROOT, SOURCE_ROOT
from scripts.research.run_fx_swap_study import export_csv, render_report


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_market(path, archive_path=None):
    quotes = {}
    checksum = hashlib.sha256()
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as conn:
        conn.execute("BEGIN")
        archived = (
            archive_path.open("w", encoding="utf-8-sig", newline="")
            if archive_path
            else None
        )
        writer = csv.writer(archived) if archived else None
        if writer:
            writer.writerow(["ticker", "field", "day", "value", "capture_id"])
        try:
            for row in conn.execute(
                "SELECT ticker,field,day,value,capture_id FROM quotes ORDER BY ticker,field,day"
            ):
                checksum.update(
                    json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode()
                )
                checksum.update(b"\n")
                ticker, field, day, value, _ = row
                quotes.setdefault((ticker.upper(), field), {})[day] = value
                if writer:
                    writer.writerow(row)
        finally:
            if archived:
                archived.close()
        captures = [
            dict(zip(("capture_id", "status", "fill_policy", "sha256"), row))
            for row in conn.execute(
                "SELECT capture_id,status,fill_policy,sha256 FROM captures ORDER BY capture_id"
            )
        ]
    return quotes, checksum.hexdigest(), captures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "docs/research/fx-swap-five-pairs"
    )
    parser.add_argument(
        "--receipts", type=Path, default=SOURCE_ROOT / ".runtime/logs/fx-verification"
    )
    parser.add_argument("--start", default="2024-01-01")
    parser.add_argument("--end")
    parser.add_argument("--notional-usd", type=float, default=1_000_000)
    parser.add_argument("--capital-usd", type=float, default=10_000_000)
    args = parser.parse_args(argv)
    if args.output.resolve().is_relative_to(
        SOURCE_ROOT
    ) and not args.output.resolve().is_relative_to(SOURCE_ROOT / ".runtime"):
        parser.error(
            "Licensed outputs must be under .runtime or outside the source repository"
        )
    original = args.output / "report.json"
    source = json.loads(original.read_text(encoding="utf-8"))
    original_hash = digest(original)
    end = args.end or source["requested_end"]
    if end > source["requested_end"]:
        parser.error(
            "End date exceeds the stored source report; capture and reanalyse separately"
        )
    policies = {}
    for name, parse in (
        ("execution-assumption", execution_policy),
        ("cost-assumption", cost_policy),
    ):
        path = args.receipts / f"{name}.json"
        policies[name] = parse(
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        )
        if not policies[name]["enabled"]:
            parser.error(f"Explicit existing user authorization required: {name}")
    date_file = args.receipts / "date-comparison.json"
    dates = (
        json.loads(date_file.read_text(encoding="utf-8")) if date_file.exists() else {}
    )
    overrides = {
        (r["pair"], r["day"], r["tenor"]): (r["near"], r["far"])
        for r in dates.get("rows", [])
    }
    quote_archive = args.output / "backtest-input-quotes.csv"
    quotes, quote_hash, captures = read_market(args.database, quote_archive)
    result = backtest.run_backtest(
        backtest.ModelMarket(quotes, overrides),
        source,
        start=args.start,
        end=end,
        notional=args.notional_usd,
        capital=args.capital_usd,
        progress=lambda row: print(json.dumps(row, ensure_ascii=False), flush=True),
    )
    files = [
        dict(
            file=quote_archive.name,
            rows=sum(len(v) for v in quotes.values()),
            sha256=digest(quote_archive),
        )
    ]
    override_file = args.output / "backtest-date-overrides.csv"
    export_csv(override_file, dates.get("rows", []))
    files.append(
        dict(
            file=override_file.name,
            rows=len(dates.get("rows", [])),
            sha256=digest(override_file),
        )
    )
    for name in ("summary", "annual", "trades", "daily", "ledger", "contracts", "gaps"):
        path = args.output / f"backtest-{name}.csv"
        export_csv(path, result[name])
        files.append(dict(file=path.name, rows=len(result[name]), sha256=digest(path)))
    payload = dict(
        schema_version=1,
        created_at_taipei=datetime.now(ZoneInfo("Asia/Taipei")).isoformat(),
        source_report_sha256=original_hash,
        quote_input_sha256=quote_hash,
        date_evidence_sha256=digest(date_file) if date_file.exists() else None,
        code_sha256={
            str(path.relative_to(SOURCE_ROOT)): digest(path)
            for path in (
                SOURCE_ROOT / "backend/market/fx_swap_backtest.py",
                SOURCE_ROOT / "scripts/research/backtest_fx_swap.py",
                SOURCE_ROOT / "backend/market/fx_swap_execution.py",
                SOURCE_ROOT / "backend/market/fx_swap_event_study.py",
                SOURCE_ROOT / "backend/market/fx_liquidity_monitor.py",
                SOURCE_ROOT / "backend/market/fx_swap_costs.py",
            )
        },
        captures=captures,
        packages={"QuantLib": importlib.metadata.version("QuantLib")},
        authorization=policies,
        files=files,
        assumptions=result["assumptions"],
        summary=result["summary"],
        annual=result["annual"],
        model_backtest_completed=True,
        verified_net_trade_established=False,
        actual_trade_reconciled=False,
    )
    assert digest(original) == original_hash, "Source statistics must remain immutable"
    (args.output / "backtest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    render_report(source, args.output / "report.html")
    print(
        json.dumps(
            dict(
                model_backtest_completed=True,
                scenarios=len(payload["summary"]),
                output=str(args.output / "report.html"),
                verified_net_trade_established=False,
            ),
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
