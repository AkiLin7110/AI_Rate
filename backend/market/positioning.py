"""CFTC Traders in Financial Futures, futures only, by Treasury contract."""

from datetime import date, datetime, timezone

import requests

URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
DATE = "report_date_as_yyyy_mm_dd"
CODE = "cftc_contract_market_code"
# Use stable contract codes. Product names have changed over time.
CONTRACTS = {
    "042601": "2Y",
    "044601": "5Y",
    "043602": "10Y",
    "043607": "Ultra 10Y",
    "020601": "Bond",
    "020604": "Ultra Bond",
}
GROUPS = {
    "funds": "lev_money_positions_{}",
    "managers": "asset_mgr_positions_{}",
    "dealers": "dealer_positions_{}_all",
    "other": "other_rept_positions_{}",
    "nonreportable": "nonrept_positions_{}_all",
}
COLUMNS = [
    DATE,
    CODE,
    "futonly_or_combined",
    "open_interest_all",
    "conc_gross_le_4_tdr_long",
    "conc_gross_le_4_tdr_short",
    *(
        template.format(side)
        for template in GROUPS.values()
        for side in ("long", "short")
    ),
]
# Current observation plus the three-year reference distribution.
REPORTS = 157


def _contracts(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    raise ValueError("CFTC 期貨口數缺漏或格式錯誤")


def _concentration(value):
    if value is None:
        return None
    if not isinstance(value, bool) and 0 <= float(value) <= 100:
        return float(value)
    raise ValueError("CFTC 集中度超出範圍")


def _point(row, day):
    oi = _contracts(row["open_interest_all"])
    positions = {
        group: [_contracts(row[template.format(side)]) for side in ("long", "short")]
        for group, template in GROUPS.items()
    }
    longs = sum(pair[0] for pair in positions.values())
    shorts = sum(pair[1] for pair in positions.values())
    # Spreading contributes equally to both sides, so nets must balance.
    if not oi or longs != shorts or longs > oi:
        raise ValueError("CFTC 多空部位與未平倉量不符")
    return dict(
        date=day,
        oi=oi,
        long4=_concentration(row.get("conc_gross_le_4_tdr_long")),
        short4=_concentration(row.get("conc_gross_le_4_tdr_short")),
        positions=positions,
    )


def _parse(rows, today: date):
    if not isinstance(rows, list) or not rows:
        raise ValueError("CFTC 週報無資料")
    indexed = {code: {} for code in CONTRACTS}
    for row in rows:
        code = row[CODE]
        if code not in indexed or row["futonly_or_combined"] != "FutOnly":
            raise ValueError("非指定美債期貨或混入選擇權資料")
        at = datetime.fromisoformat(row[DATE]).date()
        day = at.isoformat()
        if at > today or day in indexed[code]:
            raise ValueError("CFTC 資料日期超前或重複")
        indexed[code][day] = _point(row, day)
    # Reject partial responses so a truncated download cannot replace a good cache.
    days = sorted(indexed["043602"])
    if len(days) != REPORTS or any(
        sorted(points) != days for points in indexed.values()
    ):
        raise ValueError("CFTC 各合約週報期數不完整")
    return {
        "asOf": days[-1],
        "contracts": [
            {
                "code": code,
                "name": name,
                "history": [indexed[code][day] for day in days],
            }
            for code, name in CONTRACTS.items()
        ],
    }


def fetch() -> dict:
    """Download only the columns and contracts used by the positioning view."""
    codes = ",".join(f"'{code}'" for code in CONTRACTS)
    response = requests.get(
        URL,
        params={
            "$select": ",".join(COLUMNS),
            "$where": f"{CODE} in ({codes})",
            "$order": f"{DATE} DESC,{CODE}",
            "$limit": REPORTS * len(CONTRACTS),
        },
        timeout=(8, 30),
    )
    response.raise_for_status()
    return _parse(response.json(), datetime.now(timezone.utc).date())
