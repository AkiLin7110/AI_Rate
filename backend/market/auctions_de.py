"""German Finance Agency auction results and ISIN-specific issuance plans."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import requests
from lxml import html

from backend.market.bond_supply import HISTORY
from backend.official_data.workbook_reader import cells

BASE = "https://www.deutsche-finanzagentur.de"
RESULTS = BASE + "/en/federal-securities/issuances/issuance-results"
CALENDAR = BASE + "/en/federal-securities/issuances/issuance-calendar"
DOWNLOADS = BASE + "/fileadmin/user_upload/Institutionelle-investoren/auktionen/"
WORKBOOK = DOWNLOADS + "emissionshistorie_en.xlsx"


def _download(url):
    response = requests.get(url, timeout=(6, 20))
    response.raise_for_status()
    return response.content


def _date(serial):
    return date(1899, 12, 30) + timedelta(days=int(serial))


def _number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("德國標售資料含無效數值")
    return number


def _history(table, today):
    headers = table[9]
    if (headers.get("K"), headers.get("N"), table[10].get("Q")) != (
        "Bids",
        "Volumes",
        "Yield (%)4",
    ):
        raise ValueError("德國財務署標售結果欄位已變動")
    results = {}
    for row in table.values():
        if row.get("J") not in {"Auc", "M-A"}:
            continue  # Syndicates and own-holdings taps are not auctions.
        auction = _date(row["B"])
        if not today - HISTORY <= auction <= today:
            continue
        isin, maturity = row["C"], _date(row["F"])
        offer, bids, awarded, retention = (_number(row[key]) for key in "HKNR")
        cover = _number(row["S"])
        # The official denominator excludes amounts held back by the issuer.
        if (
            not re.fullmatch(r"DE[A-Z0-9]{10}", isin)
            or maturity <= auction
            or awarded <= 0
            or bids < awarded
            or retention < 0
            or abs(offer - awarded - retention) > 0.01
            or abs(cover - bids / awarded) > 0.05001
        ):
            raise ValueError("德國標售金額、倍數或識別資料異常")
        item = dict(
            auction=auction.isoformat(),
            instrument=row["D"].strip(),
            isin=isin,
            maturity=maturity.isoformat(),
            tenor=row["G"].replace(" ", ""),
            offer=offer / 1000,
            awarded=awarded / 1000,
            bids=bids / 1000,
            cover=cover,
            rate=_number(row["Q"]),
            result=True,
            url=RESULTS,
        )
        if results.setdefault((auction, isin), item) != item:
            raise ValueError("德國同日同券標售資料衝突")
    if not results:
        raise ValueError("未取得德國標售結果")
    return results


def _outlooks(page, today, end):
    links = {}
    for href in html.fromstring(page).xpath("//a/@href"):
        url = urljoin(CALENDAR, href)
        if not url.startswith(DOWNLOADS):
            continue
        match = re.fullmatch(
            r"issuance_outlook_(\d{4})(?:_update_Q([1-4]))?_en\.xlsx",
            url[len(DOWNLOADS) :],
            re.I,
        )
        if match:
            links[int(match[1]), int(match[2] or 1)] = url
    if not links:
        raise ValueError("找不到德國發債日曆")
    # The annual file provides Q1 details. Newer quarterly files supersede it.
    for year, quarter in sorted(
        {(d.year, (d.month - 1) // 3 + 1) for d in (today, end)}
    ):
        if (year, quarter) in links:
            yield links[year, quarter]


def _plans(table, today, end, results, url):
    if table[7].get("H") != "ISIN" or table[7].get("F") != "Volume in € mn":
        raise ValueError("德國發債日曆欄位已變動")
    for row in table.values():
        isin = row.get("H", "").strip()
        if not re.fullmatch(r"DE[A-Z0-9]{10}", isin):
            continue  # No arbitrary split of a multi-ISIN indicative total.
        auction = _date(row["B"])
        if not today <= auction <= end or (auction, isin) in results:
            continue
        maturity, offer = _date(row["G"]), _number(row["F"])
        term = re.fullmatch(r"(\d+) (years|months)", row.get("D", "").strip())
        if not term or maturity <= auction or offer <= 0:
            continue
        kind = row["C"].strip().removesuffix(" issue")
        # Bubill calendar terms are residual, results classify by original term.
        tenor = "12M" if kind == "Bubill" else term[1] + term[2][0].upper()
        results[auction, isin] = dict(
            auction=auction.isoformat(),
            instrument=kind,
            isin=isin,
            maturity=maturity.isoformat(),
            tenor=tenor,
            offer=offer / 1000,
            awarded=None,
            bids=None,
            cover=None,
            rate=None,
            result=False,
            url=url,
        )


def fetch() -> dict:
    today = datetime.now(timezone.utc).date()
    results = _history(cells(_download(WORKBOOK), "Seite1"), today)
    as_of = max(results)[0]
    note = (
        "僅含單券與多券標售。發行額含政府留存，得標額扣除留存，倍數為總投標額除以得標額。"
        "殖利率按加權平均得標價計算。Bubill 依原始天期分類。"
        "待標取未來 31 日已列明 ISIN 與金額的發行計畫，仍可能調整。"
    )
    end = today + timedelta(days=31)
    try:
        for url in _outlooks(_download(CALENDAR), today, end):
            _plans(cells(_download(url), "Tabelle1"), today, end, results, url)
    except (
        requests.RequestException,
        ValueError,
        BadZipFile,
        KeyError,
        ParseError,
        html.etree.Error,
    ):
        note += "部分發行計畫暫時無法讀取。"
    return dict(
        asOf=as_of.isoformat(),
        rows=[results[key] for key in sorted(results, reverse=True)],
        note=note,
        source="Deutsche Finanzagentur",
        url=RESULTS,
    )
