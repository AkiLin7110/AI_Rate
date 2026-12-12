"""Bloomberg economic releases. BDH rows are indexed by *observation* period."""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.market import bloomberg_client as client
from backend.market import bloomberg_parallels as bridge
from backend.market import bloomberg_ssh

TAIPEI = timezone(timedelta(hours=8))
FIELDS = [
    "ECO_RELEASE_DT",
    "ACTUAL_RELEASE",
    "BN_SURVEY_MEDIAN",
    "BN_SURVEY_HIGH",
    "BN_SURVEY_LOW",
    "FORECAST_STANDARD_DEVIATION",
    "BN_SURVEY_NUMBER_OBSERVATIONS",
    "FIRST_REVISION",
    "FIRST_REVISION_DATE",
]
CALENDAR = "ECO_FUTURE_RELEASE_DATE_LIST"
# Numeric units are Bloomberg's own. Do not infer the unit from the label or
# rescale a survey separately from its release.
_SINGLE = {
    "NFP TCH": ("US", "非農就業季調月增", "千人", 1),
    "USURTOT": ("US", "失業率（季調）", "%", -1),
    "INJCJC": ("US", "初領失業救濟金人數", "千人", -1),
    "CPI CHNG": ("US", "CPI-U 季調月增率", "%", 1),
    "CPUPXCHG": ("US", "核心 CPI 季調月增率", "%", 1),
    "CPI YOY": ("US", "CPI-U 年增率", "%", 1),
    "PCE CMOM": ("US", "核心 PCE 季調月增率", "%", 1),
    "PCE CYOY": ("US", "核心 PCE 年增率", "%", 1),
    "RSTAMOM": ("US", "零售銷售季調月增率", "%", 1),
    "NAPMPMI": ("US", "ISM 製造業 PMI", "點", 1),
    "NAPMNMI": ("US", "ISM 服務業 PMI", "點", 1),
    "CONCCONF": ("US", "經濟諮商會消費者信心", "點", 1),
    "UKRPCJYR": ("UK", "CPI 年增率", "%", 1),
    "UKRPCJMR": ("UK", "CPI 月增率", "%", 1),
    "UKUEILOR": ("UK", "ILO 失業率（季調）", "%", -1),
    "ECCPEST": ("EA", "HICP 年增率 · 快估", "%", 1),
    "UMRTEMU": ("EA", "失業率（季調）", "%", -1),
    "GRUEPR": ("DE", "登記失業率（季調）", "%", -1),
    "GRUECHNG": ("DE", "失業人數變動（季調）", "千人", -1),
    "GRIFPBUS": ("DE", "Ifo 企業景氣指數", "點", 1),
    "GRZEWI": ("DE", "ZEW 經濟預期指數", "點", 1),
}
# The default stage can silently switch from preliminary to final. Always
# query the two releases separately for a multi-stage ticker.
_STAGED = {
    "GRCP2HYY": ("DE", "HICP 年增率"),
    "FRCPEECY": ("FR", "HICP 年增率"),
    "ITCPEY": ("IT", "HICP 年增率"),
    "SPCPEUY": ("ES", "HICP 年增率"),
}
SERIES = {(s + " Index", ""): meta for s, meta in _SINGLE.items()}
for _stage, _label in (("P", "初估"), ("F", "終值")):
    for _s, (_market, _name) in _STAGED.items():
        SERIES[(_s + " Index", _stage)] = (_market, f"{_name} · {_label}", "%", 1)
SERIES[("ECCPEMUY Index", "F")] = ("EA", "HICP 年增率 · 終值", "%", 1)


def history_args(today: date, since: date | None = None) -> dict:
    start = today - timedelta(days=950)
    if since:
        start = max(start, since)
    return {
        "groups": [
            dict(stage=stage, securities=[s for s, v in SERIES if v == stage])
            for stage in ("", "P", "F")
        ],
        "fields": FIELDS,
        "start": start.strftime("%Y%m%d"),
        "end": (today + timedelta(days=35)).strftime("%Y%m%d"),
    }


def _windows_history(blp, groups, fields, start, end):
    rows = []
    for group in groups:
        stage = group["stage"]
        frame = blp.bdh(
            tickers=group["securities"],
            flds=fields,
            start_date=start,
            end_date=end,
            Per="DAYS",
            **({"RELEASE_STAGE_OVERRIDE": stage} if stage else {}),
        )
        if frame is None or frame.empty:
            continue
        for ticker in group["securities"]:
            if ticker not in frame.columns.get_level_values(0):
                continue
            for index, series in frame[ticker].iterrows():
                values = {str(f).upper(): v for f, v in series.dropna().items()}
                if "ECO_RELEASE_DT" in values:
                    rows.append(
                        dict(values, ticker=ticker, stage=stage, date=str(index)[:10])
                    )
    return rows


def _schedule(tickers, transport, today):
    # The default BDS list starts at January of the previous year.
    bounds = {
        "START_DT": (today - timedelta(days=950)).strftime("%Y%m%d"),
        "END_DT": (today + timedelta(days=45)).strftime("%Y%m%d"),
    }
    if transport == "windows":
        frame = client._get_blp().bds(tickers=tickers, flds=CALENDAR, **bounds)
        if frame is None or frame.empty:
            return []
        return [
            {
                "security": ticker,
                "fields": {
                    CALENDAR: [{"time": v} for v in frame.loc[[ticker]].iloc[:, 0]]
                },
            }
            for ticker in tickers
            if ticker in frame.index
        ]
    config = (
        bloomberg_ssh.configuration() if transport == "ssh" else bridge.configuration()
    )
    return bridge.reference_rows(tickers, [CALENDAR], config=config, overrides=bounds)


def release_times(rows: list[dict]) -> dict[tuple[str, str], str]:
    """BDS returns a local clock in the Terminal profile's timezone.

    Confirm the clock against the 08:30 New York payroll calendar across
    DST before using it as Taipei time. Absent or ambiguous clocks stay dates.
    """
    times = {}
    for row in rows:
        for entry in row["fields"].get(CALENDAR, []) or []:
            if not isinstance(entry, dict) or len(entry) != 1:
                continue
            raw = str(next(iter(entry.values()))).strip().replace("/", "-")
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                continue
            if len(raw) < 16 or parsed.year < 2000:
                continue
            if parsed.tzinfo:
                parsed = parsed.astimezone(TAIPEI)
            at = parsed.strftime("%Y-%m-%dT%H:%M")
            times.setdefault((row["security"], at[:10]), set()).add(at)
    clocks = {k: next(iter(v)) for k, v in times.items() if len(v) == 1}
    anchors = set()
    for (ticker, _), stamp in clocks.items():
        if ticker != "NFP TCH Index":
            continue
        at = datetime.fromisoformat(stamp).replace(tzinfo=TAIPEI)
        try:
            local = at.astimezone(ZoneInfo("America/New_York"))
        except ZoneInfoNotFoundError:
            # Embedded Windows Python may lack the IANA database.
            if stamp[11:] in ("20:30", "21:30"):
                anchors.add(stamp[11:])
        else:
            if (local.hour, local.minute) == (8, 30):
                anchors.add(stamp[11:])
    return clocks if {"20:30", "21:30"} <= anchors else {}


def fetch_releases(today: date, since: date | None = None):
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("Live Bloomberg access is disabled during tests")
    status = client.connection_status(force=True)
    if not status.get("connected"):
        raise ConnectionError("Bloomberg 未連線")
    transport = status["transport"]
    args = history_args(today, since)
    if transport == "windows":
        rows = _windows_history(client._get_blp(), **args)
    elif sys.platform == "darwin" and transport in ("parallels", "ssh"):
        config = (
            bloomberg_ssh.configuration()
            if transport == "ssh"
            else bridge.configuration()
        )
        rows = bridge._execute("economic_history", config, compact_worker=True, **args)[
            "rows"
        ]
    else:
        raise ConnectionError("Bloomberg 連線方式不支援")
    tickers = list(dict.fromkeys(s for s, _ in SERIES))
    try:
        clocks = release_times(_schedule(tickers, transport, today))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        # A missing scheduling entitlement must not discard the BDH release.
        clocks = {}
    return rows, clocks
