"""TIC Form SLT. Dollar amounts are in millions, as published."""

import calendar
import csv
from datetime import date, datetime, timezone
from io import StringIO

import requests

URL = "https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table1.txt"
# Grand total includes international organisations. Never sum countries to
# construct the aggregate. The official split is reported independently.
RESIDENTS = {
    "99996": "全部境外投資人",
    "99990": "境外官方機構",
    "99991": "境外非官方機構",
    "46302": "台灣",
    "42609": "日本",
    "41408": "中國大陸",
    "42005": "香港",
    "43001": "南韓",
    "46019": "新加坡",
    "42102": "印度",
    "13005": "英國",
    "10251": "比利時",
    "11703": "盧森堡",
    "11401": "愛爾蘭",
    "12688": "瑞士",
    "10804": "法國",
    "11002": "德國",
    "12203": "挪威",
    "29998": "加拿大",
    "36137": "開曼群島",
    "30309": "巴西",
    "45608": "沙烏地阿拉伯",
}
FIELDS = ("for_lt_treas_pos", "for_lt_treas_net", "for_lt_treas_valchg")


def _amount(raw):
    text = raw.strip()
    if text.lower() in ("n.a.", "n.a", ""):
        return None
    return int(text)


def read_table(text: str, today: date, markets: dict, fields: tuple) -> dict:
    lines = csv.reader(StringIO(text), delimiter="\t")
    header = next((line for line in lines if line[:1] == ["country"]), [])
    columns = [header.index(k) for k in ("country_code", "date", *fields)]
    series = {code: {} for code in markets}
    for line in lines:
        if len(line) <= columns[0] or line[columns[0]] not in series:
            continue
        code, month, *values = (line[i] for i in columns)
        # Earlier net figures came from the discontinued Form S.
        day = date.fromisoformat(month + "-01")
        if day < date(2023, 2, 1):
            continue
        if day >= today.replace(day=1) or month in series[code]:
            raise ValueError("TIC 月份重複或尚未結束")
        holding, net, valuation = map(_amount, values)
        if holding is not None and holding < 0:
            raise ValueError("TIC 持有額格式不符")
        series[code][month] = dict(holding=holding, net=net, valuation=valuation)
    return series


def month_end(month: str) -> str:
    last = date.fromisoformat(month + "-01")
    return last.replace(day=calendar.monthrange(last.year, last.month)[1]).isoformat()


def _parse(text: str, today: date) -> dict:
    series = read_table(text, today, RESIDENTS, FIELDS)
    months = sorted(series["99996"])[-36:]
    if not months or any(
        max(dates, default="") > months[-1] for dates in series.values()
    ):
        raise ValueError("TIC 缺少最新月份總計")
    for month in months:
        for code in ("99996", "99990", "99991"):
            if series[code].get(month, {}).get("net") is None:
                raise ValueError("TIC 缺少官方或非官方交易額")
        # Rounding of independently reported USD millions may differ by one.
        difference = series["99996"][month]["net"] - sum(
            series[code][month]["net"] for code in ("99990", "99991")
        )
        if abs(difference) > 1:
            raise ValueError("TIC 官方與非官方交易額未能核對")
    return {
        "asOf": month_end(months[-1]),
        "months": months,
        "residents": [
            dict(code=code, name=name, history=[series[code].get(m) for m in months])
            for code, name in RESIDENTS.items()
        ],
    }


def fetch() -> dict:
    response = requests.get(URL, timeout=(6, 35))
    response.raise_for_status()
    return _parse(
        response.content.decode("utf-8-sig"), datetime.now(timezone.utc).date()
    )
