"""UK Debt Management Office D2.1A, results of outright gilt auctions."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from io import BytesIO

import requests
from pypdf import PdfReader

from backend.market.bond_supply import HISTORY

URL = "https://www.dmo.gov.uk/umbraco/surface/PDFReport/GetDataExport?reportCode=D2.1A"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DATE = re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+")
SECURITY = re.compile(
    r"(.+?%\s*((?:Index-linked )?Treasury|Green) Gilt (\d{4}))\s+(.+)"
)


def _auction(day, detail):
    match = SECURITY.fullmatch(detail)
    if not match:
        raise ValueError("英國 DMO 標售券名格式異常")
    name, kind, year, amounts = match.groups()
    years = int(year) - day.year
    fields = amounts.replace(",", "").split()
    # The PAOF column is blank where no post-auction option was taken.
    # The total nominal amount and cash proceeds are not auction awards.
    if len(fields) not in (7, 8):
        raise ValueError("英國 DMO 標售欄位已變動")
    awarded = float(fields[0])
    extra = float(fields[1]) if len(fields) == 8 else 0.0
    nominal, _, cover, _, rate = map(float, fields[-6:-1])
    if not (
        years > 0
        and awarded > 0
        and extra >= 0
        and abs(awarded + extra - nominal) <= 0.011
        and 0 < cover < 100
        and -100 < rate < 100
    ):
        raise ValueError("英國 DMO 標售數值異常")
    return dict(
        auction=day.isoformat(),
        instrument=kind + " Gilt",
        security=name,
        isin=None,
        maturity=None,
        tenor=f"{years}Y",
        result=True,
        awarded=awarded / 1000,
        bids=None,
        cover=cover,
        rate=rate,
        url=URL,
    )


def _parse(text: str, today: date) -> dict:
    rows = {}
    for line in text.splitlines():
        line = " ".join(line.split())
        match = DATE.match(line)
        if not match:
            continue
        day = date(int(match[3]), MONTHS.index(match[2]) + 1, int(match[1]))
        if not today - HISTORY <= day <= today:
            continue
        item = _auction(day, line[match.end() :])
        key = (day, item["security"])
        if rows.setdefault(key, item) != item:
            raise ValueError("英國同日同券標售資料衝突")
    if not rows:
        raise ValueError("未取得英國 DMO 公債標售結果")
    return dict(
        asOf=max(rows)[0].isoformat(),
        rows=[rows[key] for key in sorted(rows, reverse=True)],
        source="UK DMO · D2.1A",
        url=URL,
        note=(
            "僅含公債標售結果。天期以到期年減標售年估算。得標額不含標後增購（PAOF）。"
            "投標倍數與平均得標價對應殖利率採 DMO 公布值，通膨連結債為實質殖利率。"
            "報表未列投標總額，不以四捨五入後的倍數回推。"
        ),
    )


def fetch() -> dict:
    try:
        response = requests.get(URL, timeout=(6, 20), allow_redirects=False)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ValueError("英國 DMO 未回傳 D2.1A 標售報表，請稍後重試") from exc
    if not response.content.startswith(b"%PDF"):
        raise ValueError("英國 DMO 未回傳 D2.1A 標售報表，可能需要網站驗證")
    # The PDF is in reverse chronological order, with over 30 auctions per page.
    pdf = PdfReader(BytesIO(response.content))
    pages = (p.extract_text(extraction_mode="layout") for p in pdf.pages[:8])
    return _parse("\n".join(pages), datetime.now(timezone.utc).date())
