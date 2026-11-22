"""FX Swap 流動性「每日監控 · 情境診斷」的 Bloomberg 與官方資料。

報告 p.10–11 的每日監控項目與情境診斷驗證欄位，需要同時看市場價格
（Bloomberg）與政府／央行的操作、發債與購債（官方來源）：

Bloomberg（日資料，PX_LAST）
- 五組幣對的 Spot、O/N、T/N、1M、3M 遠期點。
- USD：SOFR、TGCR、EFFR、Fed Funds 上限、SOFR 成交量、SOFR OIS 1W/1M/3M。
- 本幣：隔夜利率、政策利率、OIS 1W/1M/3M、銀行同業期限利率
  （Euribor／BBSW／BKBM）及 SORA 複利平均。RBA、RBNZ、MAS 官網拒絕自動
  擷取，AUD／NZD／SGD 的官方利率改由 Bloomberg 取得。

官方（公開 API，不需金鑰）
- 紐約聯準銀行：SOFR、EFFR、TGCR、ON RRP 與常設 Repo（SRF）每日承作、
  公開市場國債買賣操作（購債）、SOMA 持有。
- FRED（聯準會 H.4.1／H.15）：IORB、準備金餘額、財政部一般帳戶（TGA）。
- TreasuryDirect：美國國庫券／公債標售結果與即將標售（發債）。
- ECB Data Portal：€STR、存款機制利率、存款機制、銀行往來帳戶、MRO、
  LTRO、貨幣政策持有證券（APP／PEPP 購債）。
- BoE 統計資料庫：SONIA、Bank Rate。

指標的天期與方向沿用 src/features/fx-liquidity/fx-liquidity-math.ts：USD 腿
ACT/360、EUR 腿 ACT/360、其他本幣 ACT/365F，1 pip = 0.0001；USD/SGD 為本幣
在後的報價。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sqlite3
import statistics
import sys
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from backend.settings import DATABASE_DIR

DATABASE_NAME = "fx_liquidity_monitor.sqlite3"
HISTORY_DAYS = 400
PIP = 1e-4
CHART_POINTS = 60

PAIRS = {
    # pair: (local, spot ticker, local day count, local currency is the base)
    "EUR/USD": ("EUR", "EUR Curncy", 360, True),
    "GBP/USD": ("GBP", "GBP Curncy", 365, True),
    "AUD/USD": ("AUD", "AUD Curncy", 365, True),
    "NZD/USD": ("NZD", "NZD Curncy", 365, True),
    "USD/SGD": ("SGD", "SGD Curncy", 365, False),
}
LOCAL_OIS = {
    "EUR": ("EESWE1Z Curncy", "EESWEA Curncy", "EESWEC Curncy"),
    "GBP": ("BPSWS1Z Curncy", "BPSWSA Curncy", "BPSWSC Curncy"),
    "AUD": ("ADSO1Z Curncy", "ADSOA Curncy", "ADSOC Curncy"),
    "NZD": ("NDSO1Z Curncy", "NDSOA Curncy", "NDSOC Curncy"),
    # Bloomberg has no 1W SORA OIS; 1M and 3M only.
    "SGD": (None, "SDSOAA Curncy", "SDSOAC Curncy"),
}
USD_OIS = ("USOSFR1Z Curncy", "USOSFRA Curncy", "USOSFRC Curncy")
OIS_TENORS = (("1W", 7), ("1M", 30), ("3M", 90))

# ticker: (label, group, unit). Units: pct, pips, rate (spot), usd_bn, eur_mn.
BBG_SERIES: dict[str, tuple[str, str, str]] = {
    "SOFRRATE Index": ("SOFR", "USD", "pct"),
    "TGCRRATE Index": ("TGCR 三方 GC Repo", "USD", "pct"),
    "FEDL01 Index": ("EFFR", "USD", "pct"),
    "FDTR Index": ("Fed Funds 目標上限", "USD", "pct"),
    "SOFRVOL Index": ("SOFR 成交量", "USD", "usd_bn"),
    "USOSFR1Z Curncy": ("USD SOFR OIS 1W", "USD", "pct"),
    "USOSFRA Curncy": ("USD SOFR OIS 1M", "USD", "pct"),
    "USOSFRC Curncy": ("USD SOFR OIS 3M", "USD", "pct"),
    "ESTRON Index": ("€STR", "EUR", "pct"),
    "EUORDEPO Index": ("ECB 存款機制利率", "EUR", "pct"),
    "EESWE1Z Curncy": ("EUR €STR OIS 1W", "EUR", "pct"),
    "EESWEA Curncy": ("EUR €STR OIS 1M", "EUR", "pct"),
    "EESWEC Curncy": ("EUR €STR OIS 3M", "EUR", "pct"),
    "EUR003M Index": ("Euribor 3M", "EUR", "pct"),
    "SONIO/N Index": ("SONIA", "GBP", "pct"),
    "UKBRBASE Index": ("BoE Bank Rate", "GBP", "pct"),
    "BPSWS1Z Curncy": ("GBP SONIA OIS 1W", "GBP", "pct"),
    "BPSWSA Curncy": ("GBP SONIA OIS 1M", "GBP", "pct"),
    "BPSWSC Curncy": ("GBP SONIA OIS 3M", "GBP", "pct"),
    "BPDR1T Index": ("GBP O/N 存款", "GBP", "pct"),
    "RBACOR Index": ("AONIA（RBA 隔夜拆款）", "AUD", "pct"),
    "RBACTRD Index": ("RBA Cash Rate Target", "AUD", "pct"),
    "ADSO1Z Curncy": ("AUD AONIA OIS 1W", "AUD", "pct"),
    "ADSOA Curncy": ("AUD AONIA OIS 1M", "AUD", "pct"),
    "ADSOC Curncy": ("AUD AONIA OIS 3M", "AUD", "pct"),
    "ADBB1M Index": ("BBSW 1M", "AUD", "pct"),
    "ADBB3M Index": ("BBSW 3M", "AUD", "pct"),
    "NZOCRS Index": ("RBNZ OCR", "NZD", "pct"),
    "NDDR1T Index": ("NZD O/N 存款", "NZD", "pct"),
    "NDSO1Z Curncy": ("NZD OIS 1W", "NZD", "pct"),
    "NDSOA Curncy": ("NZD OIS 1M", "NZD", "pct"),
    "NDSOC Curncy": ("NZD OIS 3M", "NZD", "pct"),
    "NDBB1M Index": ("BKBM 1M", "NZD", "pct"),
    "NDBB3M Index": ("BKBM 3M", "NZD", "pct"),
    "SIBCSORA Index": ("SORA", "SGD", "pct"),
    "SORACA1M Index": ("SORA 1M 複利平均", "SGD", "pct"),
    "SORACA3M Index": ("SORA 3M 複利平均", "SGD", "pct"),
    "SDSOAA Curncy": ("SGD SORA OIS 1M", "SGD", "pct"),
    "SDSOAC Curncy": ("SGD SORA OIS 3M", "SGD", "pct"),
}
for _pair, (_local, _spot, _dc, _front) in PAIRS.items():
    BBG_SERIES[_spot] = (f"{_pair} Spot", _local, "rate")
    for _tenor in ("ON", "TN", "1M", "3M"):
        BBG_SERIES[f"{_local}{_tenor} Curncy"] = (
            f"{_pair} {_tenor.replace('ON', 'O/N').replace('TN', 'T/N')} 遠期點",
            _local,
            "pips",
        )

NYFED = "https://markets.newyorkfed.org/api"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
ECB = "https://data-api.ecb.europa.eu/service/data"
BOE = "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
TREASURY_DIRECT = "https://www.treasurydirect.gov/TA_WS/securities"

# series: (label, group, unit, frequency)
OFFICIAL_SERIES: dict[str, tuple[str, str, str, str]] = {
    "nyfed_sofr": ("SOFR（紐約聯準銀行）", "USD", "pct", "daily"),
    "nyfed_sofr_volume": ("SOFR 成交量（紐約聯準銀行）", "USD", "usd_bn", "daily"),
    "nyfed_tgcr": ("TGCR（紐約聯準銀行）", "USD", "pct", "daily"),
    "nyfed_effr": ("EFFR（紐約聯準銀行）", "USD", "pct", "daily"),
    "nyfed_rrp": ("ON RRP 承作量", "USD", "usd_bn", "daily"),
    "nyfed_srf": ("常設 Repo（SRF）承作量", "USD", "usd_bn", "daily"),
    "nyfed_soma_total": ("SOMA 持有合計", "USD", "usd_bn", "weekly"),
    "nyfed_soma_bills": ("SOMA 持有國庫券", "USD", "usd_bn", "weekly"),
    "nyfed_soma_notesbonds": ("SOMA 持有中長期公債", "USD", "usd_bn", "weekly"),
    "nyfed_soma_mbs": ("SOMA 持有 MBS", "USD", "usd_bn", "weekly"),
    "fred_iorb": ("IORB 準備金利率", "USD", "pct", "daily"),
    "fred_reserves": ("銀行準備金餘額（H.4.1）", "USD", "usd_bn", "weekly"),
    "fred_tga": ("財政部一般帳戶 TGA（H.4.1）", "USD", "usd_bn", "weekly"),
    "ecb_estr": ("€STR（ECB）", "EUR", "pct", "daily"),
    "ecb_dfr": ("ECB 存款機制利率", "EUR", "pct", "daily"),
    "ecb_deposit_facility": ("Eurosystem 存款機制餘額", "EUR", "eur_bn", "weekly"),
    "ecb_current_accounts": ("歐元區銀行往來帳戶", "EUR", "eur_bn", "weekly"),
    "ecb_mro": ("主要再融通操作 MRO", "EUR", "eur_bn", "weekly"),
    "ecb_ltro": ("長期再融通操作 LTRO", "EUR", "eur_bn", "weekly"),
    "ecb_mp_securities": (
        "貨幣政策持有證券（APP／PEPP）",
        "EUR",
        "eur_bn",
        "weekly",
    ),
    "boe_sonia": ("SONIA（BoE）", "GBP", "pct", "daily"),
    "boe_bank_rate": ("Bank Rate（BoE）", "GBP", "pct", "daily"),
}
ECB_KEYS = {
    "ecb_estr": "EST/B.EU000A2X2A25.WT",
    "ecb_dfr": "FM/B.U2.EUR.4F.KR.DFR.LEV",
    "ecb_deposit_facility": "ILM/W.U2.C.L020200.U2.EUR",
    "ecb_current_accounts": "ILM/W.U2.C.L020100.U2.EUR",
    "ecb_mro": "ILM/W.U2.C.A050100.U2.EUR",
    "ecb_ltro": "ILM/W.U2.C.A050200.U2.EUR",
    "ecb_mp_securities": "ILM/W.U2.C.A070100.U2.EUR",
}
FRED_KEYS = {"fred_iorb": "IORB", "fred_reserves": "WRESBAL", "fred_tga": "WTREGEN"}
BOE_KEYS = {"boe_sonia": "IUDSOIA", "boe_bank_rate": "IUDBEDR"}
SOMA_FIELDS = {
    "nyfed_soma_total": "total",
    "nyfed_soma_bills": "bills",
    "nyfed_soma_notesbonds": "notesbonds",
    "nyfed_soma_mbs": "mbs",
}

# Official pages that refuse automated requests (checked 2026-11-23); the
# Bloomberg tickers listed are the substitutes used in this monitor.
UNAVAILABLE_SOURCES = [
    dict(
        source="RBA",
        items="公開市場操作（A3）、ES balances、F1 利率",
        url="https://www.rba.gov.au/statistics/tables/",
        reason="官網對自動擷取回應 HTTP 403",
        substitute="RBACOR、RBACTRD、ADBB1M／3M、ADSO OIS",
    ),
    dict(
        source="RBNZ",
        items="Settlement cash（D12）、FX swap 操作、B2 利率",
        url="https://www.rbnz.govt.nz/statistics",
        reason="官網對自動擷取回應 HTTP 403",
        substitute="NZOCRS、NDDR1T、NDBB1M／3M、ND OIS",
    ),
    dict(
        source="MAS",
        items="SORA、Money Market Operations、SGS／MAS Bills 標售",
        url="https://www.mas.gov.sg/monetary-policy/liquidity-management",
        reason="MAS API 擷取時為維護頁面",
        substitute="SIBCSORA、SORACA1M／3M、SDSOAA／SDSOAC",
    ),
    dict(
        source="UK DMO",
        items="Gilt 標售結果與計畫",
        url="https://www.dmo.gov.uk/data/",
        reason="官網以機器人驗證阻擋自動擷取",
        substitute="—",
    ),
    dict(
        source="AOFM",
        items="ACGB／Notes 標售",
        url="https://www.aofm.gov.au/",
        reason="官網未回應自動擷取",
        substitute="—",
    ),
]

_capture_lock = threading.Lock()
_capture_state: dict[str, Any] = {"running": False}


def database_path() -> Path:
    return DATABASE_DIR / DATABASE_NAME


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or database_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS observations (
            source TEXT NOT NULL CHECK(source IN ('bloomberg','official')),
            series TEXT NOT NULL,
            period TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            source_url TEXT NOT NULL,
            received_at TEXT NOT NULL,
            PRIMARY KEY (source, series, period)
        );
        CREATE TABLE IF NOT EXISTS operations (
            source TEXT NOT NULL,
            op_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            op_date TEXT NOT NULL,
            settle_date TEXT,
            label TEXT NOT NULL,
            direction TEXT,
            amount REAL,
            accepted REAL,
            detail TEXT NOT NULL,
            source_url TEXT NOT NULL,
            received_at TEXT NOT NULL,
            PRIMARY KEY (source, op_id)
        );
        CREATE TABLE IF NOT EXISTS captures (
            captured_at TEXT NOT NULL,
            source TEXT NOT NULL,
            series TEXT NOT NULL,
            rows INTEGER NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL,
            response_sha256 TEXT
        );
        """)
    return conn


# --------------------------------------------------------------------------- #
# Official parsers (pure, unit-tested on recorded payload shapes)
# --------------------------------------------------------------------------- #


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def parse_nyfed_rates(
    payload: dict, kind: str
) -> list[tuple[str, float, float | None]]:
    """(date, rate %, volume USD bn) for one NY Fed reference rate."""
    rows = []
    for item in payload.get("refRates", []):
        if str(item.get("type", "")).upper() != kind.upper():
            raise ValueError(f"Unexpected NY Fed rate type {item.get('type')!r}")
        rate = _number(item.get("percentRate"))
        if rate is None:
            continue
        rows.append(
            (
                date.fromisoformat(item["effectiveDate"]).isoformat(),
                rate,
                _number(item.get("volumeInBillions")),
            )
        )
    if not rows:
        raise ValueError(f"NY Fed returned no {kind} observations")
    return sorted(rows)


def parse_nyfed_repo(payload: dict, operation_type: str) -> list[tuple[str, float]]:
    """Daily accepted amount (USD bn) summed over all operations of one type."""
    totals: dict[str, float] = {}
    for item in payload.get("repo", {}).get("operations", []):
        if item.get("operationType") != operation_type:
            continue
        if item.get("auctionStatus") not in (None, "Results"):
            continue
        day = date.fromisoformat(item["operationDate"]).isoformat()
        amount = _number(item.get("totalAmtAccepted"))
        if amount is None:
            continue
        totals[day] = totals.get(day, 0.0) + amount / 1e9
    return sorted(totals.items())


def parse_nyfed_treasury_ops(payload: dict) -> list[dict]:
    """Outright Treasury purchase/sale operations (Fed 購債／售債)."""
    rows = []
    for item in payload.get("treasury", {}).get("auctions", []):
        if item.get("auctionStatus") != "Results":
            continue
        direction = {"P": "購入", "S": "出售"}.get(item.get("operationDirection"))
        if direction is None:
            raise ValueError("Unexpected NY Fed operation direction")
        rows.append(
            dict(
                op_id=str(item["operationId"]),
                kind="fed_treasury",
                op_date=date.fromisoformat(item["operationDate"]).isoformat(),
                settle_date=item.get("settlementDate"),
                label=str(item.get("operationType", "")),
                direction=direction,
                amount=_number(item.get("totalParAmtSubmitted")),
                accepted=_number(item.get("totalParAmtAccepted")),
                detail=dict(
                    maturity_start=item.get("maturityRangeStart"),
                    maturity_end=item.get("maturityRangeEnd"),
                    method=item.get("auctionMethod"),
                ),
            )
        )
    return rows


def parse_soma_summary(payload: dict, since: str) -> dict[str, list[tuple[str, float]]]:
    result: dict[str, list[tuple[str, float]]] = {key: [] for key in SOMA_FIELDS}
    for item in payload.get("soma", {}).get("summary", []):
        day = date.fromisoformat(item["asOfDate"]).isoformat()
        if day < since:
            continue
        for series, field in SOMA_FIELDS.items():
            value = _number(item.get(field))
            if value is not None:
                result[series].append((day, value / 1e9))
    if not result["nyfed_soma_total"]:
        raise ValueError("NY Fed SOMA summary is empty")
    return {key: sorted(rows) for key, rows in result.items()}


def parse_fred_csv(content: bytes, series_id: str) -> list[tuple[str, float]]:
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
    header = next(reader, [])
    if len(header) != 2 or header[1] != series_id:
        raise ValueError(f"Unexpected FRED header for {series_id}: {header}")
    rows = []
    for day, value in reader:
        number = _number(value)
        if number is not None:
            rows.append((date.fromisoformat(day).isoformat(), number))
    if not rows:
        raise ValueError(f"FRED returned no {series_id} observations")
    return rows


def _iso_week_end(period: str) -> str:
    """ECB weekly ILM periods are ISO weeks ending Friday (reference date)."""
    year, week = period.split("-W")
    return date.fromisocalendar(int(year), int(week), 5).isoformat()


def parse_ecb_csv(content: bytes, key: str) -> list[tuple[str, float]]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    expected = key.replace("/", ".")
    rows = []
    for record in reader:
        if record.get("KEY") != expected:
            raise ValueError(f"Unexpected ECB series in response for {key}")
        number = _number(record.get("OBS_VALUE"))
        if number is None:
            continue
        period = record["TIME_PERIOD"]
        day = _iso_week_end(period) if "-W" in period else period
        rows.append((date.fromisoformat(day).isoformat(), number))
    if not rows:
        raise ValueError(f"ECB returned no observations for {key}")
    return sorted(rows)


def parse_boe_csv(
    content: bytes, codes: Iterable[str]
) -> dict[str, list[tuple[str, float]]]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    codes = list(codes)
    if reader.fieldnames is None or reader.fieldnames[0] != "DATE":
        raise ValueError("Unexpected BoE CSV header")
    missing = [code for code in codes if code not in reader.fieldnames]
    if missing:
        raise ValueError(f"BoE CSV is missing {missing}")
    result: dict[str, list[tuple[str, float]]] = {code: [] for code in codes}
    for record in reader:
        day = datetime.strptime(record["DATE"].strip(), "%d %b %Y").date().isoformat()
        for code in codes:
            number = _number(record.get(code))
            if number is not None:
                result[code].append((day, number))
    return result


def parse_treasury_auctions(items: list[dict], kind: str) -> list[dict]:
    """TreasuryDirect auctioned/upcoming securities (美國財政部發債)."""
    rows = []
    for item in items:
        auction = item.get("auctionDate") or item.get("competitiveAuctionCloseDate")
        if not auction or not item.get("cusip"):
            continue
        auction_day = str(auction)[:10]
        issue = str(item.get("issueDate") or "")[:10] or None
        rows.append(
            dict(
                op_id=f"{kind}:{item['cusip']}:{auction_day}",
                kind=kind,
                op_date=date.fromisoformat(auction_day).isoformat(),
                settle_date=issue,
                label=f"{item.get('securityTerm', '')} {item.get('type') or item.get('securityType', '')}".strip(),
                direction="發行",
                amount=_number(item.get("offeringAmount")),
                accepted=_number(item.get("totalAccepted")),
                detail=dict(
                    cusip=item.get("cusip"),
                    reopening=item.get("reopening"),
                    bid_to_cover=_number(item.get("bidToCoverRatio")),
                    high_yield=_number(item.get("highYield")),
                    high_rate=_number(
                        item.get("highInvestmentRate") or item.get("highDiscountRate")
                    ),
                    cash_management_bill=item.get("cashManagementBill") == "Yes",
                ),
            )
        )
    return rows


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #


def _http_get(url: str) -> bytes:
    import requests

    # FRED stalls on browser-like or custom User-Agents but answers the default
    # client one; the BoE database rejects that default (HTTP 403).
    headers = (
        {}
        if url.startswith(FRED)
        else {"User-Agent": "rates-desk-monitor/1.0", "Accept-Encoding": "gzip"}
    )
    response = requests.get(url, timeout=60, headers=headers)
    response.raise_for_status()
    return response.content


def _store_series(
    conn: sqlite3.Connection,
    source: str,
    series: str,
    rows: list[tuple[str, float]],
    unit: str,
    url: str,
    received: str,
    content: bytes | None = None,
) -> dict:
    if not rows:
        raise ValueError(f"{series} has no observations")
    conn.executemany(
        "INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?,?,?)",
        [(source, series, day, value, unit, url, received) for day, value in rows],
    )
    conn.execute(
        "INSERT INTO captures VALUES (?,?,?,?,?,?,?)",
        (
            received,
            source,
            series,
            len(rows),
            "ok",
            f"{rows[0][0]}–{rows[-1][0]}",
            hashlib.sha256(content).hexdigest() if content else None,
        ),
    )
    return dict(rows=len(rows), latest=rows[-1][0])


def _store_operations(
    conn: sqlite3.Connection, source: str, rows: list[dict], url: str, received: str
) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                source,
                row["op_id"],
                row["kind"],
                row["op_date"],
                row.get("settle_date"),
                row["label"],
                row.get("direction"),
                row.get("amount"),
                row.get("accepted"),
                json.dumps(row.get("detail", {}), ensure_ascii=False),
                url,
                received,
            )
            for row in rows
        ],
    )


def _log_error(source: str, series: str, error: Exception, received: str) -> dict:
    message = str(error).splitlines()[0][:200] if str(error) else type(error).__name__
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO captures VALUES (?,?,?,?,?,?,NULL)",
            (received, source, series, 0, "error", message),
        )
    return dict(rows=0, error=message)


def official_tasks(
    start: str, end: str
) -> list[tuple[str, str, Callable[[bytes, str], dict]]]:
    """(name, url, store(content, received)) for every official request."""
    tasks: list[tuple[str, str, Callable[[bytes, str], dict]]] = []

    def series_store(
        series: str, rows_from: Callable[[bytes], list[tuple[str, float]]], url: str
    ):
        def store(content: bytes, received: str) -> dict:
            rows = rows_from(content)
            with closing(_connect()) as conn, conn:
                return _store_series(
                    conn,
                    "official",
                    series,
                    rows,
                    OFFICIAL_SERIES[series][2],
                    url,
                    received,
                    content,
                )

        return store

    for kind, series in (("sofr", "nyfed_sofr"), ("tgcr", "nyfed_tgcr")):
        url = (
            f"{NYFED}/rates/secured/{kind}/search.json?startDate={start}&endDate={end}"
        )

        def store_secured(
            content: bytes, received: str, kind=kind, series=series, url=url
        ):
            rows = parse_nyfed_rates(json.loads(content), kind)
            with closing(_connect()) as conn, conn:
                result = _store_series(
                    conn,
                    "official",
                    series,
                    [(d, r) for d, r, _ in rows],
                    "pct",
                    url,
                    received,
                    content,
                )
                if kind == "sofr":
                    volume = [(d, v) for d, _, v in rows if v is not None]
                    if volume:
                        _store_series(
                            conn,
                            "official",
                            "nyfed_sofr_volume",
                            volume,
                            "usd_bn",
                            url,
                            received,
                        )
            return result

        tasks.append((series, url, store_secured))
    effr_url = (
        f"{NYFED}/rates/unsecured/effr/search.json?startDate={start}&endDate={end}"
    )
    tasks.append(
        (
            "nyfed_effr",
            effr_url,
            series_store(
                "nyfed_effr",
                lambda content: [
                    (d, r) for d, r, _ in parse_nyfed_rates(json.loads(content), "effr")
                ],
                effr_url,
            ),
        )
    )
    for operation_type, series, path in (
        ("Reverse Repo", "nyfed_rrp", "reverserepo"),
        ("Repo", "nyfed_srf", "repo"),
    ):
        url = f"{NYFED}/rp/{path}/all/results/last/500.json"
        tasks.append(
            (
                series,
                url,
                series_store(
                    series,
                    lambda content, operation_type=operation_type: [
                        row
                        for row in parse_nyfed_repo(json.loads(content), operation_type)
                        if row[0] >= start
                    ],
                    url,
                ),
            )
        )
    treasury_url = (
        f"{NYFED}/tsy/all/results/summary/search.json?startDate={start}&endDate={end}"
    )

    def store_treasury_ops(content: bytes, received: str) -> dict:
        rows = parse_nyfed_treasury_ops(json.loads(content))
        with closing(_connect()) as conn, conn:
            _store_operations(conn, "nyfed", rows, treasury_url, received)
            conn.execute(
                "INSERT INTO captures VALUES (?,?,?,?,?,?,?)",
                (
                    received,
                    "official",
                    "nyfed_treasury_ops",
                    len(rows),
                    "ok",
                    f"{len(rows)} 筆操作",
                    hashlib.sha256(content).hexdigest(),
                ),
            )
        return dict(rows=len(rows))

    tasks.append(("nyfed_treasury_ops", treasury_url, store_treasury_ops))
    soma_url = f"{NYFED}/soma/summary.json"

    def store_soma(content: bytes, received: str) -> dict:
        parsed = parse_soma_summary(json.loads(content), start)
        with closing(_connect()) as conn, conn:
            for series, rows in parsed.items():
                result = _store_series(
                    conn, "official", series, rows, "usd_bn", soma_url, received
                )
        return result

    tasks.append(("nyfed_soma", soma_url, store_soma))
    for series, code in FRED_KEYS.items():
        url = f"{FRED}?id={code}&cosd={start}"
        scale = 1 / 1000 if code in ("WRESBAL", "WTREGEN") else 1  # USD mn → bn
        tasks.append(
            (
                series,
                url,
                series_store(
                    series,
                    lambda content, code=code, scale=scale: [
                        (d, v * scale) for d, v in parse_fred_csv(content, code)
                    ],
                    url,
                ),
            )
        )
    for series, key in ECB_KEYS.items():
        # The deposit facility rate series only lists change dates; fetch all of
        # them so the level can be carried forward into the window.
        period = "" if key.startswith("FM/") else f"startPeriod={start}&"
        url = f"{ECB}/{key}?{period}format=csvdata"
        scale = 1 / 1000 if key.startswith("ILM/") else 1  # EUR mn → bn
        tasks.append(
            (
                series,
                url,
                series_store(
                    series,
                    lambda content, key=key, scale=scale: [
                        (d, v * scale) for d, v in parse_ecb_csv(content, key)
                    ],
                    url,
                ),
            )
        )
    first = date.fromisoformat(start)
    boe_url = (
        f"{BOE}?csv.x=yes&Datefrom={first.strftime('%d/%b/%Y')}&Dateto=now"
        f"&SeriesCodes={','.join(BOE_KEYS.values())}&CSVF=TN&UsingCodes=Y"
    )

    def store_boe(content: bytes, received: str) -> dict:
        parsed = parse_boe_csv(content, BOE_KEYS.values())
        with closing(_connect()) as conn, conn:
            for series, code in BOE_KEYS.items():
                result = _store_series(
                    conn, "official", series, parsed[code], "pct", boe_url, received
                )
        return result

    tasks.append(("boe", boe_url, store_boe))
    for kind, path in (
        ("ust_auction", "auctioned?format=json&days=120"),
        ("ust_upcoming", "upcoming?format=json"),
    ):
        url = f"{TREASURY_DIRECT}/{path}"

        def store_auctions(content: bytes, received: str, kind=kind, url=url) -> dict:
            items = json.loads(content)
            if not isinstance(items, list):
                raise ValueError("TreasuryDirect did not return a list")
            rows = parse_treasury_auctions(items, kind)
            with closing(_connect()) as conn, conn:
                if kind == "ust_upcoming":
                    # Upcoming auctions move to results; keep only the latest list.
                    conn.execute("DELETE FROM operations WHERE kind = 'ust_upcoming'")
                _store_operations(conn, "treasurydirect", rows, url, received)
                conn.execute(
                    "INSERT INTO captures VALUES (?,?,?,?,?,?,?)",
                    (
                        received,
                        "official",
                        kind,
                        len(rows),
                        "ok",
                        f"{len(rows)} 筆",
                        hashlib.sha256(content).hexdigest(),
                    ),
                )
            return dict(rows=len(rows))

        tasks.append((kind, url, store_auctions))
    return tasks


def capture_official(
    end: str | None = None, fetch: Callable[[str], bytes] | None = None
) -> dict:
    fetch = fetch or _http_get
    end = end or date.today().isoformat()
    start = (date.fromisoformat(end) - timedelta(days=HISTORY_DAYS)).isoformat()
    received = _utc_now()
    summary = {}
    for name, url, store in official_tasks(start, end):
        try:
            summary[name] = store(fetch(url), received)
        except Exception as exc:  # noqa: BLE001 - one source must not stop others
            summary[name] = _log_error("official", name, exc, received)
    return summary


def _bloomberg_rows(ticker: str, start: str, end: str) -> list[dict]:
    from backend.market.bloomberg_client import _historical_rows

    # The Parallels bridge occasionally drops a request payload; shifting the
    # start date by a day changes the payload and usually succeeds.
    first = date.fromisoformat(start)
    last_error: Exception | None = None
    for shift in range(4):
        try:
            return _historical_rows(
                [ticker],
                "PX_LAST",
                (first + timedelta(days=shift)).isoformat(),
                end,
                trading_days_only=True,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced in the capture log
            last_error = exc
            message = str(exc)
            if "securityError" in message or "no observations" in message:
                break
            time.sleep(1)
    raise RuntimeError(str(last_error).splitlines()[0][:200])


def capture_bloomberg(
    end: str | None = None,
    fetch: Callable[[str, str, str], list[dict]] | None = None,
) -> dict:
    fetch = fetch or _bloomberg_rows
    end = end or date.today().isoformat()
    start = (date.fromisoformat(end) - timedelta(days=HISTORY_DAYS)).isoformat()
    received = _utc_now()
    summary = {}
    for ticker, (_, _, unit) in BBG_SERIES.items():
        try:
            rows = fetch(ticker, start, end)
            clean = sorted(
                (str(row["date"])[:10], float(row["value"]))
                for row in rows
                if isinstance(row.get("value"), (int, float))
                and not isinstance(row.get("value"), bool)
                and math.isfinite(row["value"])
            )
            with closing(_connect()) as conn, conn:
                summary[ticker] = _store_series(
                    conn,
                    "bloomberg",
                    ticker,
                    clean,
                    unit,
                    f"bloomberg://{ticker}/PX_LAST",
                    received,
                )
        except Exception as exc:  # noqa: BLE001 - one ticker must not stop others
            summary[ticker] = _log_error("bloomberg", ticker, exc, received)
    return summary


def start_capture(include_bloomberg: bool = True) -> dict:
    """Run official then Bloomberg capture once in a background thread."""
    with _capture_lock:
        if _capture_state.get("running"):
            return dict(_capture_state)
        _capture_state.clear()
        _capture_state.update(running=True, started_at=_utc_now())

    def work() -> None:
        result: dict[str, Any] = {}
        try:
            result["official"] = capture_official()
        except Exception as exc:  # noqa: BLE001
            result["official_error"] = str(exc)[:200]
        if include_bloomberg:
            try:
                result["bloomberg"] = capture_bloomberg()
            except Exception as exc:  # noqa: BLE001
                result["bloomberg_error"] = str(exc)[:200]
        errors = sum(
            1
            for group in ("official", "bloomberg")
            for row in result.get(group, {}).values()
            if row.get("error")
        )
        with _capture_lock:
            _capture_state.update(running=False, finished_at=_utc_now(), errors=errors)

    threading.Thread(target=work, daemon=True).start()
    return dict(_capture_state)


def capture_status() -> dict:
    with _capture_lock:
        return dict(_capture_state)


# --------------------------------------------------------------------------- #
# Analytics
# --------------------------------------------------------------------------- #


def implied_local_funding_pct(
    spot: float,
    pips: float,
    usd_pct: float,
    days: int,
    local_day_count: int,
    local_front: bool,
) -> float:
    """FX-implied local funding (%), simple interest, USD ACT/360 (report p.9)."""
    forward = spot + pips * PIP
    ratio = spot / forward if local_front else forward / spot
    growth = ratio * (1 + usd_pct / 100 * days / 360)
    return (growth - 1) / (days / local_day_count) * 100


def load_observations(
    path: Path | None = None,
) -> dict[str, dict[str, dict[str, float]]]:
    target = path or database_path()
    result: dict[str, dict[str, dict[str, float]]] = {"bloomberg": {}, "official": {}}
    if not target.exists():
        return result
    with closing(_connect(target)) as conn:
        for row in conn.execute(
            "SELECT source, series, period, value FROM observations"
        ):
            result[row["source"]].setdefault(row["series"], {})[row["period"]] = row[
                "value"
            ]
    return result


def _combine(fn: Callable[..., float], *series: dict[str, float]) -> dict[str, float]:
    if not series or any(not item for item in series):
        return {}
    days = set(series[0])
    for item in series[1:]:
        days &= set(item)
    result = {}
    for day in sorted(days):
        try:
            value = fn(*(item[day] for item in series))
        except (ZeroDivisionError, ValueError):
            continue
        if math.isfinite(value):
            result[day] = value
    return result


def _carry_forward(base: dict[str, float], slow: dict[str, float]) -> dict[str, float]:
    """Align a slower series (policy rate, IORB) to every day of `base`."""
    if not base or not slow:
        return {}
    slow_days = sorted(slow)
    result, index, last = {}, 0, None
    for day in sorted(base):
        while index < len(slow_days) and slow_days[index] <= day:
            last = slow[slow_days[index]]
            index += 1
        if last is not None:
            result[day] = last
    return result


def build_metrics(
    data: dict[str, dict[str, dict[str, float]]],
) -> dict[str, dict[str, Any]]:
    """Every monitor indicator as {key: {label, group, unit, source, series}}."""
    bbg, official = data["bloomberg"], data["official"]
    metrics: dict[str, dict[str, Any]] = {}

    def add(key, label, group, unit, source, series, note=""):
        if series:
            metrics[key] = dict(
                label=label,
                group=group,
                unit=unit,
                source=source,
                series=series,
                note=note,
            )

    bp = lambda a, b: (a - b) * 100  # noqa: E731 - percentage points to bp

    # USD funding
    sofr = official.get("nyfed_sofr") or bbg.get("SOFRRATE Index", {})
    tgcr = official.get("nyfed_tgcr") or bbg.get("TGCRRATE Index", {})
    iorb = official.get("fred_iorb", {})
    add(
        "usd.sofr",
        "SOFR",
        "USD",
        "pct",
        "official" if official.get("nyfed_sofr") else "bloomberg",
        sofr,
    )
    add(
        "usd.tgcr",
        "TGCR 三方 GC Repo",
        "USD",
        "pct",
        "official" if official.get("nyfed_tgcr") else "bloomberg",
        tgcr,
    )
    add(
        "usd.sofr_iorb",
        "SOFR − IORB",
        "USD",
        "bp",
        "official",
        _combine(bp, sofr, _carry_forward(sofr, iorb)),
        "正值代表有擔保隔夜資金高於準備金利率，美元現金趨緊",
    )
    add(
        "usd.tgcr_iorb",
        "TGCR − IORB",
        "USD",
        "bp",
        "official",
        _combine(bp, tgcr, _carry_forward(tgcr, iorb)),
    )
    add(
        "usd.sofr_volume",
        "SOFR 成交量",
        "USD",
        "usd_bn",
        "official",
        official.get("nyfed_sofr_volume", {}),
    )
    for series, key in (
        ("nyfed_rrp", "usd.rrp"),
        ("nyfed_srf", "usd.srf"),
        ("fred_reserves", "usd.reserves"),
        ("fred_tga", "usd.tga"),
        ("nyfed_soma_total", "usd.soma"),
        ("nyfed_soma_bills", "usd.soma_bills"),
    ):
        label, group, unit, _ = OFFICIAL_SERIES[series]
        add(key, label, group, unit, "official", official.get(series, {}))
    for (tenor, _), ticker in zip(OIS_TENORS, USD_OIS):
        add(
            f"usd.ois_{tenor}",
            f"USD SOFR OIS {tenor}",
            "USD",
            "pct",
            "bloomberg",
            bbg.get(ticker, {}),
        )

    # EUR official balance sheet (ECB) — operations and asset purchases.
    for series, key in (
        ("ecb_deposit_facility", "eur.deposit_facility"),
        ("ecb_current_accounts", "eur.current_accounts"),
        ("ecb_mro", "eur.mro"),
        ("ecb_ltro", "eur.ltro"),
        ("ecb_mp_securities", "eur.mp_securities"),
    ):
        label, group, unit, _ = OFFICIAL_SERIES[series]
        add(key, label, group, unit, "official", official.get(series, {}))

    overnight = {
        "EUR": (
            official.get("ecb_estr") or bbg.get("ESTRON Index", {}),
            official.get("ecb_dfr") or bbg.get("EUORDEPO Index", {}),
            "€STR − 存款機制利率",
        ),
        "GBP": (
            official.get("boe_sonia") or bbg.get("SONIO/N Index", {}),
            official.get("boe_bank_rate") or bbg.get("UKBRBASE Index", {}),
            "SONIA − Bank Rate",
        ),
        "AUD": (
            bbg.get("RBACOR Index", {}),
            bbg.get("RBACTRD Index", {}),
            "AONIA − Cash Rate Target",
        ),
        "NZD": (
            bbg.get("NDDR1T Index", {}),
            bbg.get("NZOCRS Index", {}),
            "NZD O/N 存款 − OCR",
        ),
        "SGD": (bbg.get("SIBCSORA Index", {}), {}, ""),
    }
    term = {
        "EUR": ("EUR003M Index", "EESWEC Curncy", "Euribor 3M − €STR OIS 3M"),
        "AUD": ("ADBB3M Index", "ADSOC Curncy", "BBSW 3M − AONIA OIS 3M"),
        "NZD": ("NDBB3M Index", "NDSOC Curncy", "BKBM 3M − NZD OIS 3M"),
    }
    for pair, (local, spot_ticker, day_count, front) in PAIRS.items():
        key = local.lower()
        rate, policy, spread_label = overnight[local]
        names = {
            "EUR": "€STR",
            "GBP": "SONIA",
            "AUD": "AONIA",
            "NZD": "NZD O/N 存款",
            "SGD": "SORA",
        }
        add(
            f"{key}.overnight",
            names[local],
            pair,
            "pct",
            "official" if local in ("EUR", "GBP") else "bloomberg",
            rate,
        )
        if policy:
            add(
                f"{key}.overnight_policy",
                spread_label,
                pair,
                "bp",
                "official" if local in ("EUR", "GBP") else "bloomberg",
                _combine(bp, rate, _carry_forward(rate, policy)),
            )
        add(
            f"{key}.overnight_sofr",
            f"{names[local]} − SOFR",
            pair,
            "bp",
            "official" if local in ("EUR", "GBP") else "mixed",
            _combine(bp, rate, sofr),
        )
        if local in term:
            fixing, ois, label = term[local]
            add(
                f"{key}.term_spread",
                label,
                pair,
                "bp",
                "bloomberg",
                _combine(bp, bbg.get(fixing, {}), bbg.get(ois, {})),
            )
        for tenor in ("ON", "TN"):
            add(
                f"{key}.points_{tenor}",
                f"{pair} {tenor.replace('ON', 'O/N').replace('TN', 'T/N')} points",
                pair,
                "pips",
                "bloomberg",
                bbg.get(f"{local}{tenor} Curncy", {}),
            )
        spot = bbg.get(spot_ticker, {})
        for (tenor, days), usd_ticker, local_ticker in zip(
            OIS_TENORS, USD_OIS, LOCAL_OIS[local]
        ):
            if local_ticker is None:
                continue
            usd_ois, local_ois = bbg.get(usd_ticker, {}), bbg.get(local_ticker, {})
            add(
                f"{key}.ois_{tenor}",
                f"{local} OIS {tenor}",
                pair,
                "pct",
                "bloomberg",
                local_ois,
            )
            add(
                f"{key}.ois_spread_{tenor}",
                f"USD − {local} OIS {tenor}",
                pair,
                "bp",
                "bloomberg",
                _combine(bp, usd_ois, local_ois),
            )
            if tenor == "1W":
                continue
            points = bbg.get(f"{local}{tenor} Curncy", {})
            add(
                f"{key}.points_{tenor}",
                f"{pair} {tenor} points",
                pair,
                "pips",
                "bloomberg",
                points,
            )
            add(
                f"{key}.basis_{tenor}",
                f"{local} Local Funding Basis {tenor}",
                pair,
                "bp",
                "bloomberg",
                _combine(
                    lambda s, p, u, l, days=days: (
                        implied_local_funding_pct(s, p, u, days, day_count, front) - l
                    )
                    * 100,
                    spot,
                    points,
                    usd_ois,
                    local_ois,
                ),
                "FX-implied 本幣融資 − 本幣 OIS；正值代表以 FX Swap 取得本幣較貴",
            )
    return metrics


def summarize(
    series: dict[str, float], chart_points: int = CHART_POINTS
) -> dict[str, Any]:
    days = sorted(series)
    values = [series[day] for day in days]
    latest = values[-1]

    def change(lag: int) -> float | None:
        return latest - values[-1 - lag] if len(values) > lag else None

    last_year = date.fromisoformat(days[-1]) - timedelta(days=365)
    window = [series[day] for day in days if date.fromisoformat(day) >= last_year]
    z = None
    if len(window) >= 20:
        sd = statistics.pstdev(window)
        if sd > 0:
            z = (latest - statistics.fmean(window)) / sd
    return dict(
        date=days[-1],
        latest=latest,
        prev_date=days[-2] if len(days) > 1 else None,
        change_1=change(1),
        change_5=change(5),
        change_20=change(20),
        z_1y=z,
        observations=len(values),
        history=[[day, series[day]] for day in days[-chart_points:]],
    )


def _operations(
    conn: sqlite3.Connection, kind: str, limit: int, ascending=False
) -> list[dict]:
    order = "ASC" if ascending else "DESC"
    rows = conn.execute(
        f"SELECT * FROM operations WHERE kind = ? ORDER BY op_date {order}, op_id LIMIT ?",
        (kind, limit),
    ).fetchall()
    return [dict(dict(row), detail=json.loads(row["detail"])) for row in rows]


def snapshot(path: Path | None = None) -> dict:
    target = path or database_path()
    data = load_observations(target)
    metrics = {
        key: dict(
            {k: v for k, v in item.items() if k != "series"},
            **summarize(item["series"]),
        )
        for key, item in build_metrics(data).items()
    }
    captures: list[dict] = []
    operations: dict[str, list[dict]] = {
        "fed_treasury": [],
        "ust_auction": [],
        "ust_upcoming": [],
    }
    if target.exists():
        with closing(_connect(target)) as conn:
            captures = [
                dict(row) for row in conn.execute("""SELECT c.* FROM captures c JOIN (
                         SELECT source, series, MAX(rowid) AS id FROM captures GROUP BY source, series
                       ) latest ON latest.id = c.rowid ORDER BY c.source, c.series""")
            ]
            operations = dict(
                fed_treasury=_operations(conn, "fed_treasury", 20),
                ust_auction=_operations(conn, "ust_auction", 30),
                ust_upcoming=_operations(conn, "ust_upcoming", 30, ascending=True),
            )
    return dict(
        metrics=metrics,
        operations=operations,
        sources=dict(
            bloomberg=[
                dict(ticker=ticker, label=label, group=group, unit=unit)
                for ticker, (label, group, unit) in BBG_SERIES.items()
            ],
            official=[
                dict(
                    series=series,
                    label=label,
                    group=group,
                    unit=unit,
                    frequency=frequency,
                )
                for series, (label, group, unit, frequency) in OFFICIAL_SERIES.items()
            ],
            unavailable=UNAVAILABLE_SOURCES,
        ),
        captures=captures,
        capture=capture_status(),
    )


def main(argv: Iterable[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    command = args[0] if args else "report"
    if command == "capture":
        result = dict(official=capture_official(), bloomberg=capture_bloomberg())
    elif command == "capture-official":
        result = dict(official=capture_official())
    elif command == "capture-bloomberg":
        result = dict(bloomberg=capture_bloomberg())
    elif command == "report":
        data = snapshot()
        result = {
            key: dict(
                label=item["label"],
                date=item["date"],
                latest=round(item["latest"], 4),
                change_1=item["change_1"],
                unit=item["unit"],
            )
            for key, item in data["metrics"].items()
        }
    else:
        print(
            "usage: fx_liquidity_monitor [capture|capture-official|capture-bloomberg|report]"
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
