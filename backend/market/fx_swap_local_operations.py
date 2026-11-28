"""Official GBP/SGD phase dates and instrument-scoped cashflow proxies.

Dates in current-vintage files are not point-in-time publication receipts.
Cash is positive into the market; neither series is whole-system net liquidity.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from backend.market.fx_liquidity_monitor import PAIRS
from backend.market.fx_swap_nzd import source_date, source_number
from backend.official_data.workbook_reader import cells

BOE_URL = "https://www.bankofengland.co.uk/markets/bank-of-england-market-operations-guide/results-and-usage-data"
MAS_URL = "https://eservices.mas.gov.sg/statistics/masbills/MASBillsAuctions.aspx"
MAS_TERMS = (
    "https://www.mas.gov.sg/bonds-and-bills/mas-bills-information-for-institutions"
)
PAUSE_URL = "https://www.bankofengland.co.uk/markets/market-notices/2026/asset-purchase-facility-gilt-sales-market-notice-17-september-2026"


def parse_boe(content: bytes) -> tuple[list[dict], list[dict]]:
    sheet = cells(content, "APF gilt sales")
    headers = {k: " ".join(v.split()) for k, v in sheet[2].items()}
    for col, text in (
        ("B", "Operation date"),
        ("C", "Settlement date"),
        ("D", "ISIN"),
        ("G", "Total allocation (proceeds £mn)"),
        ("H", "Total allocation (nominal £mn)"),
    ):
        if headers.get(col) != text:
            raise ValueError("Unrecognized BoE sales headers or units")
    rows, seen, groups = [], set(), defaultdict(list)
    for index, raw in sheet.items():
        if index < 3 or not raw.get("D"):
            continue
        trade, settle = (
            source_date(raw["B"]).isoformat(),
            source_date(raw["C"]).isoformat(),
        )
        proceeds, nominal = source_number(raw.get("G")), source_number(raw.get("H"))
        if settle < trade or any(v is None or v < 0 for v in (proceeds, nominal)):
            raise ValueError("Invalid BoE dates or allocation")
        key = (trade, raw["D"])
        if key in seen:
            raise ValueError("Duplicate BoE operation/ISIN")
        seen.add(key)
        row = dict(
            trade_date=trade,
            settlement_date=settle,
            isin=raw["D"],
            sales_proceeds_gbp_m=proceeds,
            nominal_gbp_m=nominal,
            source_sheet="APF gilt sales",
            source_row=index,
            source_url=BOE_URL,
        )
        rows.append(row)
        groups[trade, settle].append(row)
    operations = [
        dict(
            operation_id=f"BOE-APF-{trade}-{settle}",
            trade_date=trade,
            settlement_date=settle,
            bond_rows=len(values),
            sales_proceeds_gbp_m=sum(r["sales_proceeds_gbp_m"] for r in values),
            nominal_gbp_m=sum(r["nominal_gbp_m"] for r in values),
            announcement_date=None,
            source_rows=[r["source_row"] for r in values],
            source_url=BOE_URL,
        )
        for (trade, settle), values in sorted(groups.items())
    ]
    return rows, operations


def parse_mas(content: bytes) -> list[dict]:
    raw = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    header = next(
        (i for i, row in enumerate(raw) if row and row[0] == "Issue Code"), None
    )
    if header is None:
        raise ValueError("Missing MAS auction CSV header")
    required = {
        "Issue Code",
        "ISIN Code",
        "Auction Amount (S$M)",
        "Auction Date",
        "Issue Date",
        "Maturity Date",
        "Cut-off Price",
        "Term to maturity at auction",
    }
    if not required <= set(raw[header]):
        raise ValueError("Unrecognized MAS headers or units")
    rows, seen = [], set()
    for index, values in enumerate(raw[header + 1 :], header + 2):
        if not values or (len(values) == 1 and values[0].startswith("*")):
            continue
        if len(values) != len(raw[header]):
            raise ValueError("Malformed MAS row")
        r = dict(zip(raw[header], values, strict=True))
        issue = r["Issue Code"]
        if issue in seen:
            raise ValueError("Duplicate MAS issue code")
        seen.add(issue)
        auction, near, far = [
            datetime.strptime(r[k], "%d/%m/%Y").date().isoformat()
            for k in ("Auction Date", "Issue Date", "Maturity Date")
        ]
        amount, price = source_number(r["Auction Amount (S$M)"]), source_number(
            r["Cut-off Price"]
        )
        if (
            not auction <= near < far
            or amount is None
            or amount < 0
            or (price is not None and price <= 0)
        ):
            raise ValueError("Invalid MAS dates, amount or price")
        rows.append(
            dict(
                issue_code=issue,
                isin=r["ISIN Code"],
                auction_date=auction,
                issue_date=near,
                maturity_date=far,
                auction_face_sgd_m=amount,
                cutoff_price=price,
                reported_term_raw=r["Term to maturity at auction"],
                issue_to_maturity_calendar_days=(
                    date.fromisoformat(far) - date.fromisoformat(near)
                ).days,
                issue_cash_proxy_sgd_m=(
                    0.0
                    if amount == 0
                    else None if price is None else amount * price / 100
                ),
                auction_amount_is_verified_allotment=False,
                announcement_date=None,
                source_row=index,
                source_url=MAS_URL,
            )
        )
    return rows


def build_events(
    operations: list[dict], bills: list[dict], quotes: dict, as_of: str
) -> dict:
    date.fromisoformat(as_of)
    calendars = {
        p: sorted(
            {
                day
                for (ticker, field), values in quotes.items()
                if ticker.upper() == PAIRS[p][1].upper() and field == "PX_LAST"
                for day in values
                if day <= as_of
            }
        )
        for p in ("GBP/USD", "USD/SGD")
    }
    events, flows, gaps = [], [], []

    def event(pair, identifier, phase, day, info, source):
        dates = calendars[pair]
        later = [d for d in dates if d > max(day, info)]
        entry = min(later) if dates and day >= dates[0] and later else None
        events.append(
            dict(
                event_id=f"{identifier}-{phase}",
                pair=pair,
                phase=phase,
                event_date=day,
                earliest_information_date=info,
                entry_quote_date_proxy=entry,
                publication_at=None,
                historical_publication_verified=False,
                availability_rule="strictly_later_spot_quote_date_proxy_not_verified_publication",
                after_as_of=day > as_of,
                source_url=source,
                verified_trade_signal=False,
            )
        )

    for r in operations:
        key = r["operation_id"]
        if r["trade_date"] > as_of:
            gaps.append(
                dict(pair="GBP/USD", instrument_id=key, reason="operation_after_asof")
            )
            continue
        event(
            "GBP/USD",
            key,
            "auction_result_trade",
            r["trade_date"],
            r["trade_date"],
            BOE_URL,
        )
        event(
            "GBP/USD", key, "settlement", r["settlement_date"], r["trade_date"], BOE_URL
        )
        flows.append(
            dict(
                pair="GBP/USD",
                cash_date=r["settlement_date"],
                instrument_id=key,
                leg="sale_settlement",
                signed_cashflow_m=-r["sales_proceeds_gbp_m"],
                amount_basis="reported_sales_proceeds_not_nominal_or_initial_purchase_proceeds",
                source_url=BOE_URL,
            )
        )
        gaps.append(
            dict(
                pair="GBP/USD",
                instrument_id=key,
                reason="individual_schedule_announcement_and_exact_publication_times_missing",
            )
        )
    # A dated, separately verified policy announcement, not a fabricated auction schedule.
    if as_of >= "2026-09-17":
        event(
            "GBP/USD",
            "BOE-2026-09-17-PAUSE",
            "policy_announcement",
            "2026-09-17",
            "2026-09-17",
            PAUSE_URL,
        )
    for r in bills:
        key = r["issue_code"]
        if r["auction_date"] > as_of:
            gaps.append(
                dict(pair="USD/SGD", instrument_id=key, reason="auction_after_asof")
            )
            continue
        for phase, day in (
            ("auction_result", r["auction_date"]),
            ("issue", r["issue_date"]),
            ("maturity", r["maturity_date"]),
        ):
            event("USD/SGD", key, phase, day, r["auction_date"], MAS_URL)
        for day, leg, amount in (
            (
                r["issue_date"],
                "issue",
                (
                    None
                    if r["issue_cash_proxy_sgd_m"] is None
                    else -r["issue_cash_proxy_sgd_m"]
                ),
            ),
            (r["maturity_date"], "maturity", r["auction_face_sgd_m"]),
        ):
            flows.append(
                dict(
                    pair="USD/SGD",
                    cash_date=day,
                    instrument_id=key,
                    leg=leg,
                    signed_cashflow_m=amount,
                    amount_basis="auction_face_and_cutoff_price_proxy_not_verified_cash_or_allotment",
                    source_url=MAS_URL,
                )
            )
        gaps.append(
            dict(
                pair="USD/SGD",
                instrument_id=key,
                reason="historical_announcement_and_exact_publication_times_missing",
            )
        )
    grouped = defaultdict(list)
    for r in flows:
        grouped[r["pair"], r["cash_date"]].append(r)
    daily = []
    for (pair, day), values in sorted(grouped.items()):
        missing = sum(r["signed_cashflow_m"] is None for r in values)
        known = [
            r["signed_cashflow_m"] for r in values if r["signed_cashflow_m"] is not None
        ]
        daily.append(
            dict(
                pair=pair,
                cash_date=day,
                currency="GBP" if pair == "GBP/USD" else "SGD",
                unit="million",
                legs=len(values),
                missing_cashflow_legs=missing,
                gross_injection_m=sum(v for v in known if v > 0),
                gross_drain_m=-sum(v for v in known if v < 0),
                net_covered_cashflow_m=None if missing else sum(known),
                scope=(
                    "APF_sales_only"
                    if pair == "GBP/USD"
                    else "MAS_bills_only_cash_proxy"
                ),
                system_net_injection_m=None,
                complete_system_liquidity=False,
                after_as_of=day > as_of,
            )
        )
    return dict(
        events=events,
        cashflows=flows,
        daily_cashflows=daily,
        gaps=gaps,
        quote_days_by_pair=calendars,
        quote_days_sha256=hashlib.sha256(
            json.dumps(calendars, sort_keys=True).encode()
        ).hexdigest(),
    )


def import_sources(
    directory: Path, boe_file: Path, mas_file: Path, quotes: dict, as_of: str
) -> dict:
    boe, mas = boe_file.read_bytes(), mas_file.read_bytes()
    bonds, operations = parse_boe(boe)
    bills = parse_mas(mas)
    if not operations or not bills:
        raise ValueError("Empty local operation sources")
    directory.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, suffix, content, url in (
        ("boe", "xlsx", boe, BOE_URL),
        ("mas", "csv", mas, MAS_URL),
    ):
        digest = hashlib.sha256(content).hexdigest()
        filename = f"ops-{name}-{digest}.{suffix}"
        (directory / filename).write_bytes(content)
        sources.append(
            dict(file=filename, sha256=digest, source_url=url, bytes=len(content))
        )
    result = dict(
        created_at=datetime.now(timezone.utc).isoformat(),
        as_of=as_of,
        parser_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        source_files=sources,
        boe_bond_rows=bonds,
        boe_operations=operations,
        mas_bills=bills,
        **build_events(operations, bills, quotes, as_of),
        historical_publication_verified=False,
        complete_system_liquidity=False,
        net_trade_established=False,
        causal_explanation_established=False,
    )
    (directory / "local-operations-evidence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return result


def load_evidence(directory: Path) -> dict:
    path = directory / "local-operations-evidence.json"
    if not path.is_file():
        return {}
    result = json.loads(path.read_text())
    if (
        result["parser_sha256"]
        != hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    ):
        raise ValueError("Local operation parser changed; re-import sources")
    for source in result["source_files"]:
        raw = (directory / source["file"]).resolve()
        if (
            raw.parent != directory.resolve()
            or hashlib.sha256(raw.read_bytes()).hexdigest() != source["sha256"]
        ):
            raise ValueError("Local operation source hash mismatch")
    return result


def summary(dataset: dict) -> dict:
    if not dataset:
        return {}
    operations, bills = dataset["boe_operations"], dataset["mas_bills"]
    covered = [
        r
        for r in dataset["daily_cashflows"]
        if not r["after_as_of"] and r["cash_date"] >= "2020-01-01"
    ]
    return dict(
        as_of=dataset["as_of"],
        boe_bond_rows=len(dataset["boe_bond_rows"]),
        boe_operations=len(operations),
        boe_first=operations[0]["trade_date"],
        boe_last=operations[-1]["trade_date"],
        mas_bills=len(bills),
        mas_first=min(r["issue_date"] for r in bills),
        mas_last=max(r["issue_date"] for r in bills),
        phase_events=len(dataset["events"]),
        cashflow_legs=len(dataset["cashflows"]),
        daily_cashflow_rows=len(dataset["daily_cashflows"]),
        gaps=len(dataset["gaps"]),
        recent_gbp=[r for r in covered if r["pair"] == "GBP/USD"][-3:],
        recent_sgd=[r for r in covered if r["pair"] == "USD/SGD"][-5:],
        source_files=dataset["source_files"],
    )
