"""ECB balance of payments, long-term general government debt securities.

Liability transactions only, in EUR millions. Country series include transactions
within the currency union. U2 measures the changing euro area vis-à-vis non-members.
"""

import csv
import math
from datetime import date, datetime, timezone
from io import StringIO

import requests

from backend.market.treasury_flows import month_end

AREAS = {"DE": "DE", "ES": "ES", "FR": "FR", "IT": "IT", "U2": "EA"}
SERIES = "M.N.{}.W1.S13.S1.T.L.FA.P.F3.L.EUR._T.M.N.ALL"
URL = "https://data-api.ecb.europa.eu/service/data/BPS/" + SERIES.format(
    "+".join(AREAS)
)


def _parse(text, today):
    series = {market: {} for market in AREAS.values()}
    for row in csv.DictReader(StringIO(text)):
        area = row["REF_AREA"]
        if (
            area not in AREAS
            or row["KEY"] != "BPS." + SERIES.format(area)
            or row["UNIT_MULT"] != "6"
        ):
            raise ValueError("ECB BPS 序列或單位不符")
        month = row["TIME_PERIOD"]
        history = series[AREAS[area]]
        if (
            date.fromisoformat(month + "-01") >= today.replace(day=1)
            or month in history
        ):
            raise ValueError("ECB BPS 月份重複或尚未結束")
        # Do not publish restricted values or convert suppressed observations to zero.
        status = row["OBS_STATUS"]
        net = None
        if row["OBS_VALUE"] and row["CONF_STATUS"] == "F" and status in ("A", "E", "P"):
            net = float(row["OBS_VALUE"])
            if not math.isfinite(net):
                raise ValueError("ECB BPS 金額格式不符")
        history[month] = dict(net=net, status=status)
    months = sorted({m for data in series.values() for m in data})[-36:]
    if (
        not months
        or any(not data for data in series.values())
        or not any(
            data.get(months[-1], {}).get("net") is not None for data in series.values()
        )
    ):
        raise ValueError("ECB BPS 缺少市場或最新一期沒有可用值")
    return {
        "asOf": month_end(months[-1]),
        "months": months,
        "issuers": {
            market: [data.get(m) for m in months] for market, data in series.items()
        },
    }


def fetch():
    response = requests.get(
        URL, params={"format": "csvdata", "lastNObservations": 36}, timeout=(6, 35)
    )
    response.raise_for_status()
    return _parse(
        response.content.decode("utf-8-sig"), datetime.now(timezone.utc).date()
    )
