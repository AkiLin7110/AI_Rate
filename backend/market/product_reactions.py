"""Bloomberg daily market moves; catalogue and calculations shared by both hosts."""

from __future__ import annotations

import calendar
import json
import math
from datetime import date, timedelta

from backend.market.fx_rate_curves import build_curves, fx_rate_instruments
from backend.storage.sqlite_store import (
    COUNTRIES,
    COUNTRY_DIR,
    SHARED_DB,
    connect,
    utc_now,
)

TENORS = (1, 2, 3, 5, 7, 10, 20, 30)
PERIODS = ("daily", "weekly", "monthly", "3m")
GOVERNMENT_QUOTES = {
    ("US", 1): ("USGG12M Index", "PX_LAST"),
    ("IT", 1): ("GBOTS12M Index", "PX_LAST"),
    ("IT", 2): ("GBTPGR2 Index", "PX_LAST"),
    ("IT", 3): ("GBTPGR3 Index", "PX_LAST"),
    ("ES", 1): ("GSPG12M Index", "PX_LAST"),
    ("ES", 3): ("GSPG3YR Index", "PX_LAST"),
    ("ES", 20): ("GTESP20Y Govt", "YLD_YTM_MID"),
}


def product_instruments():
    items = []

    def add(
        country,
        key,
        asset,
        name,
        ticker,
        unit,
        tenor="",
        field="PX_LAST",
        transform="identity",
        **extra,
    ):
        items.append(
            dict(
                series_id=f"PRODUCT_{key}",
                country=country,
                asset_class=asset,
                name=name,
                ticker=ticker,
                field=field,
                tenor=tenor,
                unit=unit,
                transform=transform,
                active=True,
                **extra,
            )
        )

    # Yield indices deliberately have separate IDs from legacy bond-price rows.
    for country, prefix in (
        ("US", "USGG"),
        ("UK", "GUKG"),
        ("DE", "GDBR"),
        ("FR", "GFRN"),
        ("IT", "GBTP"),
        ("ES", "GSPG"),
    ):
        for years in TENORS:
            ticker = f"{prefix}{years}{'YR' if country == 'US' else ''} Index"
            ticker, field = GOVERNMENT_QUOTES.get((country, years), (ticker, "PX_LAST"))
            add(
                country,
                f"{country}_GOVT_{years}Y",
                "cash",
                f"{country} 公債 {years}Y",
                ticker,
                "pct",
                f"{years}Y",
                field=field,
            )
    for country, currency, prefix, benchmark in (
        ("US", "USD", "USOSFR", "SOFR OIS"),
        ("UK", "GBP", "BPSO", "SONIA OIS"),
        ("EA", "EUR", "EUSA", "IRS"),
    ):
        for years in TENORS:
            add(
                country,
                f"{currency}_IRS_{years}Y",
                "irs",
                f"{currency} {benchmark} {years}Y",
                f"{prefix}{years} Curncy",
                "pct",
                f"{years}Y",
                markets=(
                    [country] if country != "EA" else ["EA", "DE", "FR", "IT", "ES"]
                ),
            )
    for country, name, ticker in (
        ("US", "S&P 500", "SPX Index"),
        ("UK", "FTSE 100", "UKX Index"),
        ("EA", "EURO STOXX 50", "SX5E Index"),
        ("DE", "DAX", "DAX Index"),
        ("FR", "CAC 40", "CAC Index"),
        ("IT", "FTSE MIB", "FTSEMIB Index"),
        ("ES", "IBEX 35", "IBEX Index"),
    ):
        add(country, f"{country}_EQUITY", "equity", name, ticker, "index")
    for country, pair, quote, markets in (
        ("US", "DXY", "美元指數；上升代表美元走強", ["US"]),
        ("UK", "GBPUSD", "1 GBP = USD；上升代表英鎊對美元升值", ["UK"]),
        (
            "EA",
            "EURUSD",
            "1 EUR = USD；上升代表歐元對美元升值",
            ["EA", "DE", "FR", "IT", "ES"],
        ),
        (
            "EA",
            "EURGBP",
            "1 EUR = GBP；上升代表歐元對英鎊升值",
            ["EA", "DE", "FR", "IT", "ES"],
        ),
        ("US", "USDJPY", "1 USD = JPY；上升代表美元對日圓升值", ["US"]),
    ):
        add(
            country,
            pair,
            "fx",
            pair,
            f"{pair} {'Index' if pair == 'DXY' else 'Curncy'}",
            "index" if pair == "DXY" else "fx",
            "SPOT",
            quote=quote,
            markets=markets,
        )
    for country, currency, rating, spread, total_return in (
        ("US", "USD", "IG", "LUACOAS", "LUACTRUU"),
        ("US", "USD", "HY", "LF98OAS", "LF98TRUU"),
        ("EA", "EUR", "IG", "LECPOAS", "LECPTREU"),
        ("EA", "EUR", "HY", "LP01OAS", "LP01TREU"),
        ("UK", "GBP", "IG", "LC61OAS", "LC61TRGU"),
    ):
        for group, ticker, unit, label in (
            ("oas", spread, "bp", "公司債 OAS"),
            ("total_return", total_return, "index", "公司債總報酬"),
        ):
            add(
                country,
                f"CREDIT_{currency}_{rating}_{group.upper()}",
                "credit",
                f"{currency} {rating} {label}",
                f"{ticker} Index",
                unit,
                markets=[],
                credit_group=group,
                transform="pct_to_bp" if group == "oas" else "identity",
                quote=(
                    f"{currency} 計價 · 選擇權調整利差；上升代表利差擴大"
                    if group == "oas"
                    else f"{currency} 計價 · 含息總報酬指數；變動為該幣別報酬，未換算匯率"
                ),
            )
    for country, name, ticker in (
        ("US", "CDX IG 5Y", "CDX IG CDSI GEN 5Y Corp"),
        ("EA", "iTraxx Europe Main 5Y", "ITRX EUR CDSI GEN 5Y Corp"),
        ("EA", "iTraxx Europe Crossover 5Y", "ITRX XOVER CDSI GEN 5Y Corp"),
    ):
        add(
            country,
            f"CREDIT_{name.upper().replace(' ', '_')}",
            "credit",
            name,
            ticker,
            "bp",
            "5Y",
            markets=[],
            credit_group="cds",
            quote="Generic 當期 CDS 指數利差；上升代表保護成本增加，跨換券日包含系列切換影響",
        )
    return items


def fx_swap_instruments():
    """Native forward-point quotes, separate from spot/strategy return units."""
    items = []
    for country, pair, prefix, markets, scale in (
        ("EA", "EUR/USD", "EUR", ["US", "EA", "DE", "FR", "IT", "ES"], 4),
        ("UK", "GBP/USD", "GBP", ["US", "UK"], 4),
        ("US", "USD/JPY", "JPY", ["US"], 2),
        # USD-funding pairs from the five-pair FX Swap liquidity research.
        # No AU/NZ/SG market databases exist, so they live with the USD leg.
        ("US", "AUD/USD", "AUD", ["US"], 4),
        ("US", "NZD/USD", "NZD", ["US"], 4),
        ("US", "USD/SGD", "SGD", ["US"], 4),
    ):
        for tenor, alias in (
            ("1W", "1W"),
            ("1M", "1M"),
            ("3M", "3M"),
            ("6M", "6M"),
            ("1Y", "12M"),
        ):
            items.append(
                dict(
                    series_id=f"PRODUCT_FXSWAP_{pair.replace('/', '')}_{tenor}",
                    country=country,
                    markets=markets,
                    asset_class="fx_swap",
                    name=f"{pair} FX Swap {tenor}",
                    fx_pair=pair,
                    ticker=f"{prefix}{alias} Curncy",
                    field="PX_LAST",
                    tenor=tenor,
                    unit="points",
                    forward_scale=scale,
                    transform="identity",
                    active=True,
                    quote="Bloomberg 原始遠期點；保留正負值，期間變動為點差，未年化。",
                )
            )
    return items


def months_before(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def observation_history(item, rows, today):
    points = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["observation_date"])
            value = float(row["value"])
            if day > today or not math.isfinite(value):
                continue
            if item["unit"] not in ("pct", "bp", "points") and value <= 0:
                continue
            points[day] = dict(
                date=day.isoformat(),
                value=value,
                received_at=row["received_at"],
                source_run_id=row["source_run_id"],
                **(
                    {"components": row["components"]}
                    if "components" in row.keys()
                    else {}
                ),
            )
        except (TypeError, ValueError):
            continue
    return [points[day] for day in sorted(points)]


def summarize(item, rows, today=None):
    today = today or date.today()
    history = observation_history(item, rows, today)
    latest = history[-1] if history else None
    changes = {}
    trends = {}
    for period in PERIODS:
        baseline = None
        target = None
        if latest:
            day = date.fromisoformat(latest["date"])
            target = (
                day - timedelta(days=1 if period == "daily" else 7)
                if period in ("daily", "weekly")
                else months_before(day, 1 if period == "monthly" else 3)
            )
            baseline = next(
                (
                    point
                    for point in reversed(history[:-1])
                    if point["date"] <= target.isoformat()
                ),
                None,
            )
            # Do not turn a gap in the source into a plausible period return.
            if baseline and (target - date.fromisoformat(baseline["date"])).days > 7:
                baseline = None
        change = None
        if baseline and latest:
            change = (
                (latest["value"] - baseline["value"]) * 100
                if item["unit"] == "pct"
                else (
                    latest["value"] - baseline["value"]
                    if item["unit"] in ("bp", "points")
                    else (latest["value"] / baseline["value"] - 1) * 100
                )
            )
        changes[period] = dict(
            value=change,
            baseline_date=baseline["date"] if baseline else None,
            target_date=target.isoformat() if target else None,
            unit=(
                "points"
                if item["unit"] == "points"
                else "bp" if item["unit"] in ("pct", "bp") else "%"
            ),
        )
        trends[period] = [
            dict(date=point["date"], value=point["value"])
            for point in history
            if target
            and point["date"] >= (baseline["date"] if baseline else target.isoformat())
        ]
    age = (today - date.fromisoformat(latest["date"])).days if latest else None
    return dict(
        **{**item, "markets": item.get("markets", [item["country"]])},
        latest=latest,
        changes=changes,
        trends=trends,
        age_days=age,
        status="missing" if not latest else "stale" if age > 7 else "available",
    )


def swap_spread_instruments(instruments=None):
    """Shared catalog and legs; synthetic quotes are never fetched."""
    instruments = product_instruments() if instruments is None else instruments
    by_id = {item["series_id"]: item for item in instruments}
    spreads = []
    for bond in instruments:
        if bond["asset_class"] != "cash":
            continue
        country, tenor = bond["country"], bond["tenor"]
        currency = {"US": "USD", "UK": "GBP"}.get(country, "EUR")
        swap = by_id[f"PRODUCT_{currency}_IRS_{tenor}"]
        item = dict(
            series_id=f"PRODUCT_{country}_SWAP_SPREAD_{tenor}",
            country=country,
            markets=["EA", "DE"] if country == "DE" else [country],
            asset_class="swap_spread",
            name=f"{country} Swap Spread {tenor}",
            ticker=f"{swap['ticker']} − {bond['ticker']}",
            field=f"{swap['field']} − {bond['field']}",
            tenor=tenor,
            unit="bp",
            legs=[
                {
                    key: leg[key]
                    for key in ("series_id", "country", "name", "ticker", "tenor")
                }
                for leg in (swap, bond)
            ],
            quote=f"{swap['name']} − {bond['name']}；同日同天期相減 × 100，正值代表交換利率較高"
            + ("；歐元區以德國公債為基準" if country == "DE" else ""),
        )
        spreads.append(item)
    return spreads


def swap_spread_reactions(instruments, rows_by_id, today):
    """Join same-tenor daily observations; derived series are never fetched."""
    histories = {
        item["series_id"]: {
            point["date"]: point
            for point in observation_history(
                item, rows_by_id.get(item["series_id"], []), today
            )
        }
        for item in instruments
        if item["asset_class"] in ("cash", "irs")
    }
    by_id = {item["series_id"]: item for item in instruments}
    spreads = []
    for item in swap_spread_instruments(instruments):
        swap, bond = [by_id[leg["series_id"]] for leg in item["legs"]]
        swap_points = histories[swap["series_id"]]
        bond_points = histories[bond["series_id"]]
        rows = []
        for day in sorted(swap_points.keys() & bond_points.keys()):
            legs = [swap_points[day], bond_points[day]]
            rows.append(
                dict(
                    observation_date=day,
                    value=(legs[0]["value"] - legs[1]["value"]) * 100,
                    received_at=max(leg["received_at"] for leg in legs),
                    source_run_id=" / ".join(leg["source_run_id"] for leg in legs),
                    components=[
                        dict(
                            name=source["name"],
                            ticker=source["ticker"],
                            field=source["field"],
                            **leg,
                        )
                        for source, leg in zip((swap, bond), legs)
                    ],
                )
            )
        spreads.append(summarize(item, rows, today))
    return spreads


def load_product_histories(since=None, country=None, series_id=None):
    """Receipt-verified raw Bloomberg history shared by both research views."""
    rows_by_id = {}
    for code in ([country] if country else COUNTRIES):
        clauses = []
        values = []
        for column, value, operator in (
            ("observation_date", since, ">="),
            ("series_id", series_id, "="),
        ):
            if value is not None:
                clauses.append(f" AND {column}{operator}?")
                values.append(value)
        with connect(COUNTRY_DIR / f"market_{code.lower()}.sqlite3") as conn:
            rows = conn.execute(
                """SELECT series_id,observation_date,value,received_at,source_run_id,source
                   FROM observations WHERE series_id LIKE 'PRODUCT_%'
                   AND source='bloomberg' AND COALESCE(source_run_id,'') <> ''
                   AND source_run_id NOT LIKE 'seed%'"""
                + "".join(clauses)
                + " ORDER BY observation_date",
                values,
            ).fetchall()
        for row in rows:
            rows_by_id.setdefault(row["series_id"], []).append(row)
    return rows_by_id


def product_reactions(today=None):
    today = today or date.today()
    instruments = product_instruments()
    forwards = fx_swap_instruments()
    rows_by_id = load_product_histories(since=(today - timedelta(days=210)).isoformat())
    curve_history = {
        item["ticker"]: {
            point["date"]: point["value"]
            for point in observation_history(
                item, rows_by_id.get(item["series_id"], []), today
            )
        }
        for item in [*fx_rate_instruments(), *forwards, *instruments]
        if item["asset_class"] in ("fx_rate", "fx_swap")
        or item["series_id"]
        in ("PRODUCT_EURUSD", "PRODUCT_GBPUSD", "PRODUCT_USD_IRS_1Y")
    }
    with connect(SHARED_DB) as conn:
        row = conn.execute(
            "SELECT id,status,progress,message,result_json FROM refresh_jobs WHERE mode='products' ORDER BY created_at DESC,rowid DESC LIMIT 1"
        ).fetchone()
    job = dict(row) if row else None
    if job:
        job["result"] = json.loads(job.pop("result_json"))
    return dict(
        generated_at=utc_now(),
        countries=list(COUNTRIES),
        source="Bloomberg",
        frequency="daily",
        periods=list(PERIODS),
        job=job,
        fx_rate_curves=build_curves(curve_history, forwards),
        methodology="Daily 比前一交易日；Weekly 比一週前；Monthly／3M 比一／三個曆月前。非交易日取之前最近觀測，最多容許七日缺口。利率變動以 bp 表示；Swap Spread =（同日同天期 IRS／OIS − 公債殖利率）× 100，水準與變動皆為 bp，不補齊任一邊缺值。歐元區 Swap Spread 以德國公債為基準，其餘國家使用各國公債。股匯為報價變動（%），股市不含股息。FX Swap 為原始遠期點，期間變動採點差，非百分比報酬或年化利率。各列依自己的最新觀測日計算；歐元區國家共用 EUR IRS 與歐元匯率。",
        items=[
            summarize(item, rows_by_id.get(item["series_id"], []), today)
            for item in instruments
        ]
        + swap_spread_reactions(instruments, rows_by_id, today)
        + [
            summarize(item, rows_by_id.get(item["series_id"], []), today)
            for item in forwards
        ],
    )
