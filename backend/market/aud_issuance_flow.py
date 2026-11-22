"""AUD/USD FX Swap liquidity factor 4.2: offshore USD funding vs Kangaroo flow.

Research note section 4.2 (FX Swap Liquidity five-pair report, p.6): Australian
banks swap offshore foreign-currency bond proceeds into AUD (structural AUD
funding demand) while non-resident Kangaroo issuers swap AUD proceeds back out
(the opposite flow). The flow first shows in long-tenor CCS basis; short FX
swaps are affected only indirectly.

Sources
- BIS debt securities statistics (official, quarterly, USD millions):
  * Australian-resident private banks, international markets, foreign
    currencies, gross issues  -> bank offshore issuance.
  * Issuers resident outside Australia, international markets, AUD, gross
    issues -> non-resident AUD issuance (Kangaroo proxy).
- Bloomberg daily: AUD spot, forward points, SOFR OIS, AONIA OIS, BBSW and the
  AUD/USD CCS basis: SOFR-era ADBSQQ (from 2021-10) and the legacy LIBOR-era
  ADBS (ends 2022-07). Both rise when AUD funding becomes more expensive.

The FX-implied AUD funding basis uses the same simple-interest convention as
src/features/fx-liquidity/fx-liquidity-math.ts (USD ACT/360, AUD ACT/365F).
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

DATABASE_NAME = "aud_issuance_flow.sqlite3"
BIS_BASE = "https://stats.bis.org/api/v1/data/WS_DEBT_SEC2_PUB/"
BIS_START = "2015-Q1"
# Dimension order: FREQ.ISSUER_RES.ISSUER_NAT.ISSUER_BUS_IMM.ISSUER_BUS_ULT.MARKET.
# ISSUE_TYPE.ISSUE_CUR_GROUP.ISSUE_CUR.ISSUE_OR_MAT.ISSUE_RE_MAT.ISSUE_RATE.
# ISSUE_RISK.ISSUE_COL.MEASURE (C = gross issues, G = net issues).
BIS_SERIES = {
    "bank_offshore_gross": "Q.AU.3P.E.1.C.A.F.TO1.A.A.A.A.A.C",
    "bank_offshore_net": "Q.AU.3P.E.1.C.A.F.TO1.A.A.A.A.A.G",
    "bank_offshore_usd_gross": "Q.AU.3P.E.1.C.A.F.USD.A.A.A.A.A.C",
    "kangaroo_gross": "Q.3P.3P.1.1.C.A.A.AUD.A.A.A.A.A.C",
    "kangaroo_net": "Q.3P.3P.1.1.C.A.A.AUD.A.A.A.A.A.G",
}
BIS_LABELS = {
    "bank_offshore_gross": "澳洲民營銀行 國際市場 外幣 總發行",
    "bank_offshore_net": "澳洲民營銀行 國際市場 外幣 淨發行",
    "bank_offshore_usd_gross": "澳洲民營銀行 國際市場 USD 總發行",
    "kangaroo_gross": "非澳洲居民 國際市場 AUD 總發行（Kangaroo 代理）",
    "kangaroo_net": "非澳洲居民 國際市場 AUD 淨發行（Kangaroo 代理）",
}
BBG_START = "2018-01-02"
BBG_SERIES = {
    "AUD Curncy": "AUD/USD spot",
    "AUD1W Curncy": "AUD/USD 1W 遠期點",
    "AUD1M Curncy": "AUD/USD 1M 遠期點",
    "AUD3M Curncy": "AUD/USD 3M 遠期點",
    "AUD6M Curncy": "AUD/USD 6M 遠期點",
    "AUD12M Curncy": "AUD/USD 1Y 遠期點",
    "SOFRRATE Index": "USD SOFR overnight",
    "USOSFR1Z Curncy": "USD SOFR OIS 1W",
    "USOSFRA Curncy": "USD SOFR OIS 1M",
    "USOSFRC Curncy": "USD SOFR OIS 3M",
    "USOSFRF Curncy": "USD SOFR OIS 6M",
    "USOSFR1 Curncy": "USD SOFR OIS 1Y",
    "ADSO1Z Curncy": "AUD AONIA OIS 1W",
    "ADSOA Curncy": "AUD AONIA OIS 1M",
    "ADSOC Curncy": "AUD AONIA OIS 3M",
    "ADSOF Curncy": "AUD AONIA OIS 6M",
    "ADSO1 Curncy": "AUD AONIA OIS 1Y",
    "ADBB3M Index": "AUD BBSW 3M",
    "ADBS1 Curncy": "AUD/USD CCS basis 1Y（LIBOR，至 2022-07）",
    "ADBS5 Curncy": "AUD/USD CCS basis 5Y（LIBOR，至 2022-07）",
    "ADBSQQ1 Curncy": "AUD/USD CCS basis 1Y（SOFR，2021-10 起）",
    "ADBSQQ5 Curncy": "AUD/USD CCS basis 5Y（SOFR，2021-10 起）",
    "ADBSQQ10 Curncy": "AUD/USD CCS basis 10Y（SOFR，2021-10 起）",
}
# FX-implied basis tenors: forward points, USD OIS, AUD OIS, days.
IMPLIED_TENORS = {
    "1M": ("AUD1M Curncy", "USOSFRA Curncy", "ADSOA Curncy", 30),
    "3M": ("AUD3M Curncy", "USOSFRC Curncy", "ADSOC Curncy", 90),
    "6M": ("AUD6M Curncy", "USOSFRF Curncy", "ADSOF Curncy", 180),
    "1Y": ("AUD12M Curncy", "USOSFR1 Curncy", "ADSO1 Curncy", 365),
}
# SOFR and LIBOR CCS differ by ~20bp in level over their overlap, so they are
# kept as separate tenors rather than spliced into one history.
CCS_TENORS = {
    "CCS 1Y": "ADBS1 Curncy",
    "CCS 5Y": "ADBS5 Curncy",
    "SOFR CCS 1Y": "ADBSQQ1 Curncy",
    "SOFR CCS 5Y": "ADBSQQ5 Curncy",
    "SOFR CCS 10Y": "ADBSQQ10 Curncy",
}
TENOR_ORDER = (
    "1M",
    "3M",
    "6M",
    "1Y",
    "SOFR CCS 1Y",
    "SOFR CCS 5Y",
    "SOFR CCS 10Y",
    "CCS 1Y",
    "CCS 5Y",
)
PIP = 1e-4
DEFAULTS = dict(threshold=1.0, cost_bp=0.5, window=8, lag_days=120)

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
            source TEXT NOT NULL CHECK(source IN ('bis','bloomberg')),
            series TEXT NOT NULL,
            period TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            source_url TEXT NOT NULL,
            received_at TEXT NOT NULL,
            PRIMARY KEY (source, series, period)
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
# Capture
# --------------------------------------------------------------------------- #


def bis_url(key: str) -> str:
    return f"{BIS_BASE}{key}/all?startPeriod={BIS_START}&format=csv"


def parse_bis_csv(content: bytes, key: str) -> list[tuple[str, float]]:
    """Return (quarter, USD millions) for exactly the requested BIS key."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    dimensions = key.split(".")
    names = (
        "FREQ ISSUER_RES ISSUER_NAT ISSUER_BUS_IMM ISSUER_BUS_ULT MARKET "
        "ISSUE_TYPE ISSUE_CUR_GROUP ISSUE_CUR ISSUE_OR_MAT ISSUE_RE_MAT "
        "ISSUE_RATE ISSUE_RISK ISSUE_COL MEASURE"
    ).split()
    rows = []
    for record in reader:
        if [record.get(name) for name in names] != dimensions:
            raise ValueError(f"Unexpected BIS series in response for {key}")
        if record.get("UNIT_MEASURE") != "USD" or record.get("UNIT_MULT") != "6":
            raise ValueError("BIS debt securities must be USD millions")
        period = record.get("TIME_PERIOD", "")
        if len(period) != 7 or period[4:6] != "-Q" or period[6] not in "1234":
            raise ValueError(f"Unexpected BIS period {period!r}")
        value = (record.get("OBS_VALUE") or "").strip()
        if value in ("", "NaN"):
            continue
        rows.append((period, float(value)))
    if len(rows) < 8:
        raise ValueError(f"Incomplete BIS history for {key}")
    return sorted(rows)


def capture_bis(fetch: Callable[[str], bytes] | None = None) -> dict:
    if fetch is None:
        import requests

        def fetch(url: str) -> bytes:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            return response.content

    received = _utc_now()
    summary = {}
    with closing(_connect()) as conn, conn:
        for series, key in BIS_SERIES.items():
            url = bis_url(key)
            content = fetch(url)
            rows = parse_bis_csv(content, key)
            conn.executemany(
                "INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?,?,?)",
                [
                    ("bis", series, period, value, "USD mn", url, received)
                    for period, value in rows
                ],
            )
            conn.execute(
                "INSERT INTO captures VALUES (?,?,?,?,?,?,?)",
                (
                    received,
                    "bis",
                    series,
                    len(rows),
                    "ok",
                    f"{rows[0][0]}–{rows[-1][0]}",
                    hashlib.sha256(content).hexdigest(),
                ),
            )
            summary[series] = dict(rows=len(rows), latest=rows[-1][0])
    return summary


def _bloomberg_rows(ticker: str, start: str, end: str) -> list[dict]:
    from backend.market.bloomberg_client import _historical_rows

    # The Parallels bridge occasionally drops a specific request payload; a
    # one-day shift of the start date changes the payload and succeeds.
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
    received = _utc_now()
    summary = {}
    for ticker in BBG_SERIES:
        try:
            rows = fetch(ticker, BBG_START, end)
            clean = [
                (str(row["date"])[:10], float(row["value"]))
                for row in rows
                if isinstance(row.get("value"), (int, float))
                and math.isfinite(row["value"])
            ]
            if not clean:
                raise ValueError("Bloomberg returned no observations")
        except Exception as exc:  # noqa: BLE001 - one ticker must not stop others
            with closing(_connect()) as conn, conn:
                conn.execute(
                    "INSERT INTO captures VALUES (?,?,?,?,?,?,NULL)",
                    (received, "bloomberg", ticker, 0, "error", str(exc)[:200]),
                )
            summary[ticker] = dict(rows=0, error=str(exc)[:200])
            continue
        with closing(_connect()) as conn, conn:
            conn.executemany(
                "INSERT OR REPLACE INTO observations VALUES (?,?,?,?,?,?,?)",
                [
                    (
                        "bloomberg",
                        ticker,
                        day,
                        value,
                        (
                            "points"
                            if ticker.startswith("AUD") and ticker != "AUD Curncy"
                            else "level"
                        ),
                        f"bloomberg://{ticker}/PX_LAST",
                        received,
                    )
                    for day, value in clean
                ],
            )
            conn.execute(
                "INSERT INTO captures VALUES (?,?,?,?,?,?,NULL)",
                (
                    received,
                    "bloomberg",
                    ticker,
                    len(clean),
                    "ok",
                    f"{clean[0][0]}–{clean[-1][0]}",
                ),
            )
        summary[ticker] = dict(rows=len(clean), latest=clean[-1][0])
    return summary


def start_capture() -> dict:
    """Run BIS then Bloomberg capture once in a background thread."""
    with _capture_lock:
        if _capture_state.get("running"):
            return dict(_capture_state)
        _capture_state.clear()
        _capture_state.update(running=True, started_at=_utc_now())

    def work() -> None:
        result: dict[str, Any] = {}
        try:
            result["bis"] = capture_bis()
        except Exception as exc:  # noqa: BLE001
            result["bis_error"] = str(exc)[:200]
        try:
            result["bloomberg"] = capture_bloomberg()
        except Exception as exc:  # noqa: BLE001
            result["bloomberg_error"] = str(exc)[:200]
        with _capture_lock:
            _capture_state.update(running=False, finished_at=_utc_now(), result=result)

    threading.Thread(target=work, daemon=True).start()
    return dict(_capture_state)


def capture_status() -> dict:
    with _capture_lock:
        return dict(_capture_state)


# --------------------------------------------------------------------------- #
# Analytics
# --------------------------------------------------------------------------- #


def implied_aud_basis_bp(
    spot: float, pips: float, usd_ois_pct: float, aud_ois_pct: float, days: int
) -> float:
    """FX-implied AUD funding minus AONIA OIS, in bp (AUD is the base currency)."""
    forward = spot + pips * PIP
    growth = (spot / forward) * (1 + usd_ois_pct / 100 * days / 360)
    implied_pct = (growth - 1) / (days / 365) * 100
    return (implied_pct - aud_ois_pct) * 100


def quarter_end(period: str) -> date:
    year, quarter = int(period[:4]), int(period[-1])
    month = quarter * 3
    following = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return following - timedelta(days=1)


def load_observations(
    path: Path | None = None,
) -> dict[str, dict[str, dict[str, float]]]:
    target = path or database_path()
    result: dict[str, dict[str, dict[str, float]]] = {"bis": {}, "bloomberg": {}}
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


def basis_series(
    bloomberg: dict[str, dict[str, float]],
) -> dict[str, list[tuple[str, float]]]:
    spot = bloomberg.get("AUD Curncy", {})
    series: dict[str, list[tuple[str, float]]] = {}
    for tenor, (points, usd, aud, days) in IMPLIED_TENORS.items():
        p, u, a = (
            bloomberg.get(points, {}),
            bloomberg.get(usd, {}),
            bloomberg.get(aud, {}),
        )
        days_common = sorted(set(spot) & set(p) & set(u) & set(a))
        series[tenor] = [
            (day, implied_aud_basis_bp(spot[day], p[day], u[day], a[day], days))
            for day in days_common
        ]
    for tenor, ticker in CCS_TENORS.items():
        series[tenor] = sorted(bloomberg.get(ticker, {}).items())
    return series


def _zscore(value: float, history: list[float]) -> float | None:
    if len(history) < 4:
        return None
    sd = statistics.pstdev(history)
    if sd == 0:
        return None
    return (value - statistics.fmean(history)) / sd


def factor_table(
    bis: dict[str, dict[str, float]], window: int, lag_days: int
) -> list[dict]:
    bank = bis.get("bank_offshore_gross", {})
    kangaroo = bis.get("kangaroo_gross", {})
    quarters = sorted(set(bank) & set(kangaroo))
    rows = []
    history: list[float] = []
    for quarter in quarters:
        net = bank[quarter] - kangaroo[quarter]
        z = _zscore(net, history[-window:]) if len(history) >= window else None
        end = quarter_end(quarter)
        rows.append(
            dict(
                quarter=quarter,
                quarter_end=end.isoformat(),
                available_from=(end + timedelta(days=lag_days)).isoformat(),
                bank_offshore_gross=bank[quarter],
                kangaroo_gross=kangaroo[quarter],
                bank_offshore_net=bis.get("bank_offshore_net", {}).get(quarter),
                kangaroo_net=bis.get("kangaroo_net", {}).get(quarter),
                net_flow=net,
                kangaroo_ratio=(
                    kangaroo[quarter] / bank[quarter] if bank[quarter] else None
                ),
                z=z,
            )
        )
        history.append(net)
    return rows


def _on_or_after(points: list[tuple[str, float]], day: str) -> tuple[str, float] | None:
    for point in points:
        if point[0] >= day:
            return point
    return None


def _on_or_before(
    points: list[tuple[str, float]], day: str
) -> tuple[str, float] | None:
    found = None
    for point in points:
        if point[0] > day:
            break
        found = point
    return found


def _correlation(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 4:
        return None
    try:
        return statistics.correlation(xs, ys)
    except statistics.StatisticsError:
        return None


def _metrics(trades: list[dict]) -> dict:
    pnl = [trade["pnl_bp"] for trade in trades]
    cumulative, peak, drawdown = 0.0, 0.0, 0.0
    for value in pnl:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = min(drawdown, cumulative - peak)
    sd = statistics.stdev(pnl) if len(pnl) > 1 else None
    mean = statistics.fmean(pnl) if pnl else None
    return dict(
        trades=len(pnl),
        wins=sum(value > 0 for value in pnl),
        hit_rate=(sum(value > 0 for value in pnl) / len(pnl)) if pnl else None,
        total_bp=sum(pnl),
        avg_bp=mean,
        t_stat=(mean / sd * math.sqrt(len(pnl))) if sd else None,
        max_drawdown_bp=drawdown,
        best_bp=max(pnl) if pnl else None,
        worst_bp=min(pnl) if pnl else None,
    )


def backtest_tenor(
    factors: list[dict],
    points: list[tuple[str, float]],
    threshold: float,
    cost_bp: float,
) -> dict:
    """Trade the published factor: hold sign(z) basis exposure until the next release."""
    usable = [row for row in factors if row["z"] is not None]
    trades, predictive_x, predictive_y = [], [], []
    for index, row in enumerate(usable):
        entry = _on_or_after(points, row["available_from"])
        if entry is None:
            continue
        if index + 1 < len(usable):
            exit_point = _on_or_after(points, usable[index + 1]["available_from"])
        else:
            exit_point = None
        if exit_point is None or exit_point[0] <= entry[0]:
            continue
        change = exit_point[1] - entry[1]
        predictive_x.append(row["z"])
        predictive_y.append(change)
        direction = 1 if row["z"] >= threshold else -1 if row["z"] <= -threshold else 0
        if direction == 0:
            continue
        trades.append(
            dict(
                quarter=row["quarter"],
                z=row["z"],
                direction="做多 basis" if direction > 0 else "做空 basis",
                entry_date=entry[0],
                entry_bp=entry[1],
                exit_date=exit_point[0],
                exit_bp=exit_point[1],
                change_bp=change,
                pnl_bp=direction * change - cost_bp,
            )
        )
    # Mechanism check: same-quarter flow vs quarter-on-quarter basis change.
    # Not tradable (BIS publishes months later); it tests the 4.2 direction only.
    same_x, same_y = [], []
    for row in factors:
        end = _on_or_before(points, row["quarter_end"])
        start = _on_or_before(
            points,
            (date.fromisoformat(row["quarter_end"]) - timedelta(days=92)).isoformat(),
        )
        if (
            end
            and start
            and end[0] > start[0]
            and end[0]
            >= (date.fromisoformat(row["quarter_end"]) - timedelta(days=7)).isoformat()
        ):
            same_x.append(row["net_flow"])
            same_y.append(end[1] - start[1])
    return dict(
        metrics=_metrics(trades),
        trades=trades,
        predictive_ic=_correlation(predictive_x, predictive_y),
        predictive_n=len(predictive_x),
        same_quarter_corr=_correlation(same_x, same_y),
        same_quarter_n=len(same_x),
        first=points[0][0] if points else None,
        last=points[-1][0] if points else None,
        latest_bp=points[-1][1] if points else None,
    )


def _quarter_end_levels(
    points: list[tuple[str, float]], factors: list[dict]
) -> dict[str, float]:
    levels = {}
    for row in factors:
        found = _on_or_before(points, row["quarter_end"])
        if (
            found
            and found[0]
            >= (date.fromisoformat(row["quarter_end"]) - timedelta(days=7)).isoformat()
        ):
            levels[row["quarter"]] = round(found[1], 2)
    return levels


def _clean_params(params: dict | None) -> dict:
    merged = dict(DEFAULTS)
    for key, (low, high) in dict(
        threshold=(0.0, 3.0), cost_bp=(0.0, 20.0), window=(4, 20), lag_days=(0, 365)
    ).items():
        raw = (params or {}).get(key)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{key} 必須是數字") from None
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key} 必須介於 {low:g} 與 {high:g}")
        merged[key] = int(value) if key in ("window", "lag_days") else value
    return merged


def snapshot(params: dict | None = None, path: Path | None = None) -> dict:
    settings = _clean_params(params)
    data = load_observations(path)
    factors = factor_table(data["bis"], settings["window"], settings["lag_days"])
    bases = basis_series(data["bloomberg"])
    results = {
        tenor: backtest_tenor(
            factors, bases.get(tenor, []), settings["threshold"], settings["cost_bp"]
        )
        for tenor in TENOR_ORDER
        if bases.get(tenor)
    }
    captures = []
    target = path or database_path()
    if target.exists():
        with closing(_connect(target)) as conn:
            captures = [
                dict(row) for row in conn.execute("""SELECT c.* FROM captures c JOIN (
                         SELECT source, series, MAX(rowid) AS id FROM captures GROUP BY source, series
                       ) latest ON latest.id = c.rowid ORDER BY c.source, c.series""")
            ]
    quarter_levels = {
        tenor: _quarter_end_levels(bases[tenor], factors) for tenor in results
    }
    return dict(
        params=settings,
        sources=dict(
            bis=[
                dict(series=k, key=v, label=BIS_LABELS[k], url=bis_url(v))
                for k, v in BIS_SERIES.items()
            ],
            bloomberg=[dict(ticker=k, label=v) for k, v in BBG_SERIES.items()],
        ),
        factors=[
            dict(
                row,
                basis=(
                    {t: quarter_levels[t].get(row["quarter"]) for t in quarter_levels}
                ),
            )
            for row in factors
        ],
        results=results,
        captures=captures,
        capture=capture_status(),
    )


def main(argv: Iterable[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    command = args[0] if args else "report"
    if command == "capture":
        print(
            json.dumps(
                dict(bis=capture_bis(), bloomberg=capture_bloomberg()),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if command == "capture-bis":
        print(json.dumps(capture_bis(), ensure_ascii=False, indent=2))
        return 0
    if command == "report":
        report = snapshot()
        print(
            json.dumps(
                dict(
                    params=report["params"],
                    results={
                        k: dict(
                            v["metrics"],
                            predictive_ic=v["predictive_ic"],
                            same_quarter_corr=v["same_quarter_corr"],
                            same_quarter_n=v["same_quarter_n"],
                            first=v["first"],
                            last=v["last"],
                        )
                        for k, v in report["results"].items()
                    },
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print("usage: aud_issuance_flow [capture|capture-bis|report]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
