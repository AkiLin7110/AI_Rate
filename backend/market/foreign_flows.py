"""US resident purchases of foreign long-term government bonds, TIC SLT table 2."""

from datetime import datetime, timezone

import requests

from backend.market.treasury_flows import month_end, read_table

URL = "https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table2.txt"
# Issuer countries, including the official euro area memo entry. The euro
# area is not the EU, nor the sum of the four members on this dashboard.
ISSUERS = {
    "13005": "UK",
    "16713": "EA",
    "11002": "DE",
    "10804": "FR",
    "11509": "IT",
    "12505": "ES",
}
FIELDS = ("us_lt_govt_bond_pos", "us_lt_govt_bond_net", "us_lt_govt_bond_valchg")


def _parse(text, today):
    series = read_table(text, today, ISSUERS, FIELDS)
    months = sorted({m for data in series.values() for m in data})[-36:]
    if not months or any(months[-1] not in data for data in series.values()):
        raise ValueError("TIC 表 2 缺少發行市場最新一期")
    return {
        "asOf": month_end(months[-1]),
        "months": months,
        "issuers": {
            market: [series[code].get(m) for m in months]
            for code, market in ISSUERS.items()
        },
    }


def fetch():
    response = requests.get(URL, timeout=(10, 75))
    response.raise_for_status()
    return _parse(
        response.content.decode("utf-8-sig"), datetime.now(timezone.utc).date()
    )
