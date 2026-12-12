"""Official TreasuryDirect auction announcements and competitive awards."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

ENDPOINT = "https://www.treasurydirect.gov/TA_WS/securities/search"
HISTORY = timedelta(days=730)


def _number(raw):
    if raw in ("", None, "null"):
        return None
    value = float(raw)
    if isinstance(raw, bool) or not math.isfinite(value):
        raise ValueError("標售資料含無效數值")
    return value


def _instrument(row):
    """Identify the auction tenor. Bill reopenings use remaining weeks."""
    term = row["securityTerm"]
    if row["securityType"] == "Bill":
        match = re.fullmatch(r"(\d+)-(Week|Day)", term)
        if not match:
            raise ValueError("無法判讀國庫券期限")
        kind = "CMB" if row.get("cashManagementBill") == "Yes" else "Bill"
        return kind, match[1] + match[2][0], "highRate"

    # A shorter benchmark can reopen a security first sold as a longer note.
    # A regular 9Y11M reopening, on the other hand, is still a 10Y auction.
    years = re.fullmatch(r"(\d+)-Year", term) or re.fullmatch(
        r"(\d+)-Year", row["originalSecurityTerm"]
    )
    if not years or row["securityType"] not in ("Note", "Bond"):
        raise ValueError("無法判讀美債標售天期")
    tenor = years[1] + "Y"
    if row["competitiveBidExpression"] == "Discount Margin":
        return "FRN", tenor, "highDiscountMargin"
    if row["competitiveBidExpression"] != "Yield":
        raise ValueError("不支援的標售報價方式")
    if row.get("inflationProtected") == "Yes" or row.get("type") == "TIPS":
        return "TIPS", tenor, "highYield"
    return "Nominal", tenor, "highYield"


def _shares(row):
    # These are percentages of competitive awards. Neither noncompetitive
    # bids nor SOMA add-ons belong in the denominator.
    amounts = {
        key: _number(row.get(field + "CompetitiveParAwarded"))
        for key, field in (
            ("dealer", "primaryDealers"),
            ("direct", "directBidders"),
            ("indirect", "indirectBidders"),
        )
    }
    total = _number(row.get("subtotalCompetitiveParAwardedInsideOfOfferingAmount"))
    if (
        not total
        or total < 0
        or any(v is None or v < 0 for v in amounts.values())
        or sum(amounts.values()) != total
    ):
        return dict.fromkeys(amounts)
    return {key: round(100 * amount / total, 5) for key, amount in amounts.items()}


def _normalize(rows, today: date):
    if not isinstance(rows, list):
        raise ValueError("美國財政部回覆格式錯誤")
    items = {}
    published = []
    for row in rows:
        auction = datetime.fromisoformat(row["competitiveAuctionCloseDate"]).date()
        announcement = datetime.fromisoformat(row["announcementDate"]).date()
        if announcement > today or auction < today - HISTORY:
            continue
        issue = datetime.fromisoformat(row["issueDate"]).date()
        cusip = row["cusip"]
        offer = _number(row["offeringAmount"])
        if (
            not announcement <= auction <= issue
            or not re.fullmatch(r"[A-Z0-9]{9}", cusip)
            or offer is None
            or offer <= 0
            or not offer.is_integer()
        ):
            raise ValueError("公告日期、CUSIP 或標售額異常")
        kind, tenor, field = _instrument(row)
        rate = _number(row.get(field))
        cover = _number(row.get("bidToCoverRatio"))
        result = (
            rate is not None
            or cover is not None
            or bool(row.get("treasuryAuctionResultsPressReleaseFileName"))
        )
        if (result and auction > today) or (cover is not None and cover <= 0):
            raise ValueError("標售結果的日期或投標倍數異常")
        if result:
            published.append(auction)
        item = dict(
            auction=auction.isoformat(),
            announcement=announcement.isoformat(),
            close=row.get("competitiveAuctionCloseTime") or None,
            issue=issue.isoformat(),
            cusip=cusip,
            kind=kind,
            tenor=tenor,
            reopening={"Yes": True, "No": False}.get(row.get("reopening")),
            offer=int(offer),
            result=result,
            rate=rate,
            cover=cover,
            **_shares(row if result else {}),
        )
        if items.setdefault((auction, cusip), item) != item:
            raise ValueError("相同標售日與 CUSIP 的資料不一致")
    if not published:
        raise ValueError("未取得美國財政部歷史標售結果")
    ordered = [items[key] for key in sorted(items, reverse=True)]
    return dict(
        asOf=max(max(published).isoformat(), max(r["announcement"] for r in ordered)),
        observedOn=today.isoformat(),
        rows=ordered,
    )


def fetch() -> dict:
    try:
        zone = ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:
        # Embedded Windows runtimes can lack IANA data. Use the earlier US date.
        zone = timezone(timedelta(hours=-5))
    today = datetime.now(zone).date()
    # TreasuryDirect applies startDate and endDate to issue dates. Allow
    # future settlements of both announced and already awarded securities.
    response = requests.get(
        ENDPOINT,
        params={
            "format": "json",
            "startDate": (today - HISTORY).isoformat(),
            "endDate": (today + timedelta(days=60)).isoformat(),
        },
        timeout=(8, 35),
    )
    response.raise_for_status()
    return _normalize(response.json(), today)
