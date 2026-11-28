"""Read official RBNZ workbooks; keep stocks, gross flows and signed flows apart.

Publication times below are conservative rule-based proxies, not historical
release receipts. Nothing in this module establishes an exogenous policy shock.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import math
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.official_data.workbook_reader import cells

BASE = "https://www.rbnz.govt.nz"
D12_PAGE = BASE + "/statistics/series/reserve-bank/standing-facilities"
D10_PAGE = BASE + "/statistics/series/reserve-bank/influences-on-settlement-cash"
SRF_PAGE = (
    BASE
    + "/financial-markets/domestic-markets/our-monetary-policy-implementation-framework/key-facilities"
)
NZ = ZoneInfo("Pacific/Auckland")


def source_date(value: str) -> date:
    text = str(value).strip().replace("Sept", "Sep")
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d-%b-%Y", "%b %Y", "%B %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    serial = float(text)
    if not math.isfinite(serial) or serial != int(serial) or not 20000 < serial < 80000:
        raise ValueError("Invalid Excel date")
    return date(1899, 12, 30) + timedelta(days=int(serial))


def source_number(value) -> float | None:
    if value is None or str(value).strip() in ("", "-", ".."):
        return None
    result = float(str(value).replace(",", ""))
    if not math.isfinite(result):
        raise ValueError("Non-finite RBNZ observation")
    return result


def nz_bank_day(day: date, advance: int = 1) -> date:
    import QuantLib as ql

    cal = ql.NewZealand(ql.NewZealand.Wellington)
    qdate = ql.Date(day.day, day.month, day.year)
    result = (
        cal.advance(qdate, advance, ql.Days)
        if advance
        else cal.adjust(qdate, ql.Preceding)
    )
    return date(result.year(), int(result.month()), result.dayOfMonth())


def publication_proxy(day: date, frequency: str) -> dict:
    if frequency == "daily":
        publication_day = nz_bank_day(day)
    elif frequency == "monthly":
        year, month = day.year + (day.month == 12), day.month % 12 + 1
        publication_day = nz_bank_day(
            date(year, month, calendar.monthrange(year, month)[1]), 0
        )
    else:
        raise ValueError("Unsupported publication frequency")
    # After the whole release day, never label the 3pm lower bound an exact release.
    safe_day = nz_bank_day(publication_day)
    return dict(
        publication_day_rule=publication_day.isoformat(),
        conservative_available_at=datetime.combine(safe_day, time(), NZ).isoformat(),
        availability_status="current_rule_and_QuantLib_calendar_proxy_not_historical_timestamp",
        historical_publication_verified=False,
        source_vintage="current_download_not_point_in_time_archive",
    )


def candidate_asof(row: dict, decision_at: str) -> dict:
    decision = datetime.fromisoformat(decision_at)
    cutoff = datetime.fromisoformat(row["conservative_available_at"])
    if decision.tzinfo is None:
        raise ValueError("Timezone-aware decision timestamp required")
    return dict(
        candidate_available=decision >= cutoff,
        verified_trade_signal=False,
        causal_shock_verified=False,
        availability_status=row["availability_status"],
    )


def parse_d12(content: bytes) -> tuple[list[dict], list[dict], dict]:
    sheet = "Standing Facilities"
    data = cells(content, sheet)
    if (data[3].get("B"), data[4].get("E"), data[5].get("B"), data[5].get("E")) != (
        "Settlement Cash",
        "FX Swaps",
        "$m",
        "$m",
    ):
        raise ValueError("Unrecognized D12 headers or units")
    rows = []
    for index, raw in data.items():
        if index < 6 or not raw.get("A"):
            continue
        day = source_date(raw["A"])
        cash, gross = source_number(raw.get("B")), source_number(raw.get("E"))
        if gross is not None and gross < 0:
            raise ValueError("D12 gross FX swaps must not become signed injections")
        rows.append(
            dict(
                observation_date=day.isoformat(),
                settlement_cash_m=cash,
                cash_change_m=None,
                total_fx_swaps_gross_m=gross,
                gross_missing_symbol=raw.get("E", "") if gross is None else None,
                net_fx_injection_m=None,
                cash_change_is_policy_operation=False,
                unit="NZD million",
                source_sheet=sheet,
                source_row=index,
                source_url=D12_PAGE,
                **publication_proxy(day, "daily"),
            )
        )
    rows.sort(key=lambda r: r["observation_date"])
    if len({r["observation_date"] for r in rows}) != len(rows):
        raise ValueError("Duplicate D12 observation dates")
    gaps = []
    for previous, row in zip(rows, rows[1:]):
        expected = nz_bank_day(date.fromisoformat(previous["observation_date"]))
        row["previous_observation_date"] = previous["observation_date"]
        row["cash_change_is_one_model_bank_day"] = (
            row["observation_date"] == expected.isoformat()
        )
        if row["observation_date"] != expected.isoformat():
            gaps.append(
                dict(
                    previous=previous["observation_date"],
                    following=row["observation_date"],
                    model_expected=expected.isoformat(),
                )
            )
        if (
            row["settlement_cash_m"] is not None
            and previous["settlement_cash_m"] is not None
        ):
            row["cash_change_m"] = (
                row["settlement_cash_m"] - previous["settlement_cash_m"]
            )
    flows, unknown = [], 0
    srf = cells(content, "Standing Repurchase Facility")
    if (srf[3].get("D"), srf[4].get("F"), srf[4].get("G")) != (
        "Total Sucessful Bids",
        "Date",
        "Date",
    ):
        raise ValueError("Unrecognized SRF allocation/date headers")
    for index, raw in srf.items():
        if index < 5 or not raw.get("A"):
            continue
        amount = source_number(raw.get("D"))
        if amount is None:
            unknown += 1
            continue
        if amount < 0:
            raise ValueError("Negative SRF allocation")
        if not amount:
            continue
        trade, near, far = [source_date(raw.get(k, "")) for k in ("A", "F", "G")]
        if not trade <= near < far:
            raise ValueError("Invalid SRF transaction/settlement/maturity dates")
        for day, value, leg in (
            (near, -amount, "settlement_drain"),
            (far, amount, "maturity_return"),
        ):
            flows.append(
                dict(
                    instrument="standing_repurchase_facility_not_FX_swap",
                    source_row=index,
                    source_sheet="Standing Repurchase Facility",
                    transaction_date=trade.isoformat(),
                    settlement_date=near.isoformat(),
                    maturity_date=far.isoformat(),
                    cash_date=day.isoformat(),
                    principal_cashflow_proxy_m=value,
                    leg=leg,
                    unit="NZD million",
                    interest_included=False,
                    complete_system_net_injection=False,
                    source_url=D12_PAGE,
                    direction_source_url=SRF_PAGE,
                    **publication_proxy(trade, "daily"),
                )
            )
    return (
        rows,
        flows,
        dict(daily_calendar_differences=gaps, srf_unavailable_allocation_rows=unknown),
    )


def parse_d10(content: bytes) -> list[dict]:
    rows = []
    for sheet in ("History_D10 (Apr 99 to Dec 07)", "History_D10 (Jan 08 onwards)"):
        data = cells(content, sheet)

        def column(header_row, prefix):
            found = [
                k
                for k, v in data[header_row].items()
                if " ".join(v.lower().split()).startswith(prefix)
            ]
            if len(found) != 1:
                raise ValueError("Unrecognized or ambiguous D10 column")
            return found[0]

        net = column(5, "net fx swaps and basis swaps")
        total = column(5, "net total liquidity management operations")
        close = column(4, "8.")
        if "million" not in " ".join(data[2].values()).lower():
            raise ValueError("Unrecognized D10 units")
        for index, raw in data.items():
            if index < 7 or not raw.get("A"):
                continue
            day = source_date(raw["A"])
            public, operations, closing = [
                source_number(raw.get(k)) for k in ("K", total, close)
            ]
            rows.append(
                dict(
                    period=day.strftime("%Y-%m"),
                    frequency="monthly",
                    net_fx_and_basis_swaps_m=source_number(raw.get(net)),
                    cash_after_public_transactions_m=public,
                    net_liquidity_operations_m=operations,
                    closing_cash_m=closing,
                    source_accounting_residual_m=(
                        closing - public - operations
                        if all(v is not None for v in (public, operations, closing))
                        else None
                    ),
                    positive_sign="increases_cash_in_monthly_accounting_not_daily_new_trade_direction",
                    unit="NZD million",
                    source_sheet=sheet,
                    source_row=index,
                    source_column=net,
                    source_url=D10_PAGE,
                    **publication_proxy(day, "monthly"),
                )
            )
    rows.sort(key=lambda r: r["period"])
    if len({r["period"] for r in rows}) != len(rows):
        raise ValueError("Duplicate D10 months")
    return rows


def import_workbooks(directory: Path, d12_file: Path, d10_file: Path) -> dict:
    d12, d10 = d12_file.read_bytes(), d10_file.read_bytes()
    daily, srf, audit = parse_d12(d12)
    monthly = parse_d10(d10)
    if not daily or not monthly:
        raise ValueError("Empty official NZD histories")
    by_month = {}
    for row in daily:
        if row["settlement_cash_m"] is not None:
            by_month[row["observation_date"][:7]] = row
    reconciliations = []
    for row in monthly:
        daily_end = by_month.get(row["period"])
        if not daily_end or row["closing_cash_m"] is None:
            continue
        yy, mm = map(int, row["period"].split("-"))
        expected_end = nz_bank_day(
            date(yy, mm, calendar.monthrange(yy, mm)[1]), 0
        ).isoformat()
        difference = daily_end["settlement_cash_m"] - row["closing_cash_m"]
        reconciliations.append(
            dict(
                period=row["period"],
                d12_date=daily_end["observation_date"],
                expected_last_bank_day_model=expected_end,
                calendar_matches=daily_end["observation_date"] == expected_end,
                difference_nzd_m=difference,
                within_1m_rounding=abs(difference) <= 1,
            )
        )
    review_months = {
        r["period"] for r in reconciliations if not r["within_1m_rounding"]
    }
    for row in daily:
        row["cross_source_month_requires_review"] = (
            row["observation_date"][:7] in review_months
        )
    for row in monthly:
        row["cross_source_month_requires_review"] = row["period"] in review_months
    stored = directory / "nzd"
    stored.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, content, page in (("d12", d12, D12_PAGE), ("d10", d10, D10_PAGE)):
        digest = hashlib.sha256(content).hexdigest()
        target = stored / f"{name}-{digest}.xlsx"
        target.write_bytes(content)
        sources.append(
            dict(
                series=name,
                file=str(target.relative_to(directory)),
                sha256=digest,
                bytes=len(content),
                source_url=page,
                acquisition="local_import_of_RBNZ_workbook_shape_validated",
            )
        )
    result = dict(
        created_at=datetime.now(timezone.utc).isoformat(),
        parser_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        source_files=sources,
        daily=daily,
        monthly=monthly,
        srf_principal_flows=srf,
        audit=dict(**audit, monthly_cash_reconciliation=reconciliations),
        scope="official_current_vintage_with_modelled_publication_not_verified_trade_or_causal_signal",
        daily_fx_swap_net_injection_available=False,
        point_in_time_publication_verified=False,
        net_trade_established=False,
        causal_explanation_established=False,
    )
    (directory / "nzd-evidence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return result


def load_evidence(directory: Path) -> dict:
    path = directory / "nzd-evidence.json"
    if not path.is_file():
        return {}
    result = json.loads(path.read_text())
    if (
        result.get("parser_sha256")
        != hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    ):
        raise ValueError("NZD parser changed; re-import the official workbooks")
    for source in result["source_files"]:
        raw = (directory / source["file"]).resolve()
        if (
            not raw.is_relative_to((directory / "nzd").resolve())
            or hashlib.sha256(raw.read_bytes()).hexdigest() != source["sha256"]
        ):
            raise ValueError("NZD source workbook hash mismatch")
    return result


def summary(dataset: dict) -> dict:
    if not dataset:
        return {}
    daily, monthly = dataset["daily"], dataset["monthly"]
    checks = dataset["audit"]["monthly_cash_reconciliation"]
    return dict(
        daily_rows=len(daily),
        daily_first=daily[0]["observation_date"],
        daily_last=daily[-1]["observation_date"],
        monthly_rows=len(monthly),
        monthly_first=monthly[0]["period"],
        monthly_last=monthly[-1]["period"],
        srf_principal_legs=len(dataset["srf_principal_flows"]),
        calendar_differences=len(dataset["audit"]["daily_calendar_differences"]),
        reconciliations=len(checks),
        rounding_exceptions=sum(not r["within_1m_rounding"] for r in checks),
        research_daily_rows=sum(r["observation_date"] >= "2020-01-01" for r in daily),
        research_monthly_rows=sum(r["period"] >= "2020-01" for r in monthly),
        research_rounding_exceptions=[
            r
            for r in checks
            if r["period"] >= "2020-01" and not r["within_1m_rounding"]
        ],
        gross_fx_missing_rows=sum(r["total_fx_swaps_gross_m"] is None for r in daily),
        latest_daily=daily[-5:],
        latest_monthly=monthly[-6:],
        source_files=dataset["source_files"],
        daily_fx_swap_net_injection_available=False,
        point_in_time_publication_verified=False,
    )
