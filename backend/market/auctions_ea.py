"""European Commission competitive auctions, separate from member-state debt."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from lxml import html

INDEX = (
    "https://commission.europa.eu/strategy-and-policy/eu-budget/"
    "eu-borrower-investor-relations/news-and-press-material/"
    "auction-announcements-and-results"
)
NEWS = "https://commission.europa.eu/news-and-media/news/"
SESSIONS = 4


def _get(url):
    response = requests.get(url, timeout=(5, 12))
    response.raise_for_status()
    return html.fromstring(response.content.decode("utf-8"))


def _links(document, today):
    """Keep the result in preference to the initial announcement."""
    links = {}
    for anchor in document.xpath("//main//a[@href]"):
        url = urljoin(INDEX, anchor.get("href"))
        text = " ".join(anchor.text_content().split())
        match = re.search(r"\b(\d{2}-\d{2}-\d{4})\b", text)
        if not url.startswith(NEWS) or not match:
            continue
        day = datetime.strptime(match[1], "%d-%m-%Y").date()
        if text.startswith("Results of") and day <= today:
            links[day] = (True, url)
        elif text.startswith("Announcement of") and day >= today:
            links.setdefault(day, (False, url))
    return links


def _issues(kind, today):
    links = {}
    for year in (today.year, today.year - 1):
        try:
            index = _get(f"{INDEX}/{kind.lower()}-{year}_en")
        except requests.HTTPError as exc:
            # In January the new year's first auction may not be listed yet.
            if (
                exc.response is not None
                and exc.response.status_code == 404
                and today.month == 1
            ):
                continue
            raise
        links.update(_links(index, today))
        if sum(result for result, _ in links.values()) >= SESSIONS:
            break
    if not any(result for result, _ in links.values()):
        raise ValueError(f"未取得 {kind} 歷史標售結果")
    closed = sorted((day for day in links if links[day][0]), reverse=True)
    pending = [day for day in links if not links[day][0]]
    return [(kind, day, *links[day]) for day in pending + closed[:SESSIONS]]


def _number(value):
    text = "".join(value.split()).rstrip("%").replace(",", ".")
    if text in ("", "-", "–", "—", "n/a"):
        return None
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        raise ValueError("歐盟標售數值格式異常")
    return float(text)


def _billions(value):
    millions = _number(value.lower().removeprefix("up to"))
    if millions is not None and not 0 <= millions < 100_000:
        raise ValueError("歐盟標售金額異常")
    return None if millions is None else millions / 1000


def _parse(document, kind, day, result, url):
    columns = {}
    for tr in document.xpath("//main//table//tr"):
        cells = [" ".join(c.text_content().split()) for c in tr.xpath("./th|./td")]
        if cells and cells[0]:
            columns[cells[0].rstrip(" *").lower()] = cells[1:]
    isins = columns.get("isin", [])
    day_field = "date of auction" if kind == "EU-Bills" else "competitive auction"
    fields = ["maturity", day_field]
    fields += (
        ["volume bids", "volume allotment", "cover ratio", "weighted average yield"]
        if result
        else ["announced volume"]
    )
    if (
        not isins
        or len(set(isins)) != len(isins)
        or any(len(columns.get(k, [])) != len(isins) for k in fields)
    ):
        raise ValueError("歐盟標售欄位不完整")
    rows = []
    for i, isin in enumerate(isins):
        day_text = columns[day_field][i]
        if not re.fullmatch(r"EU[A-Z0-9]{10}", isin) or day_text != day.strftime(
            "%d/%m/%Y"
        ):
            raise ValueError("歐盟標售日期或 ISIN 異常")
        maturity = datetime.strptime(columns["maturity"][i], "%d/%m/%Y").date()
        days = (maturity - day).days
        if days <= 0:
            raise ValueError("歐盟標售到期日異常")
        tenor = (
            f"{round(days * 12 / 365.25)}M"
            if kind == "EU-Bills" or days < 365
            else f"{round(days / 365.25)}Y"
        )
        bids = _billions(columns["volume bids"][i]) if result else None
        awarded = _billions(columns["volume allotment"][i]) if result else None
        cover = _number(columns["cover ratio"][i]) if result else None
        if awarded is not None and bids is not None:
            # Published amounts are whole millions, cover rounded to two digits.
            tolerance = awarded * 0.005 + 0.002
            if awarded > bids or (
                cover is not None and abs(awarded * cover - bids) > tolerance
            ):
                raise ValueError("歐盟標售金額與投標倍數不符")
        rows.append(
            dict(
                auction=day.isoformat(),
                instrument=kind,
                isin=isin,
                maturity=maturity.isoformat(),
                tenor=tenor,
                result=result,
                offer=None if result else _billions(columns["announced volume"][i]),
                awarded=awarded,
                bids=bids,
                cover=cover,
                rate=_number(columns["weighted average yield"][i]) if result else None,
                url=url,
            )
        )
    return rows


def _read(issue):
    kind, day, result, url = issue
    return _parse(_get(url), kind, day, result, url)


def _results(pool, issues, previous):
    # The Commission serves each auction on a separate, rate-limited page.
    # Check the latest award of each kind and all announcements on each refresh.
    saved = {}
    for row in (previous or {}).get("rows", []):
        if row["result"]:
            key = (row["instrument"], row["auction"], row["url"])
            saved.setdefault(key, []).append(row)
    newest = {}
    for kind, day, result, _ in issues:
        if result:
            newest[kind] = max(day, newest.get(kind, day))

    def read(issue):
        kind, day, result, url = issue
        history = saved.get((kind, day.isoformat(), url))
        if history and result and day < newest[kind]:
            return history
        return _read(issue)

    return [row for group in pool.map(read, issues) for row in group]


def fetch(previous=None) -> dict:
    today = datetime.now(ZoneInfo("Europe/Brussels")).date()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(_issues, kind, today) for kind in ("EU-Bonds", "EU-Bills")]
        issues = [issue for job in jobs for issue in job.result()]
        rows = _results(pool, issues, previous)
    rows.sort(key=lambda row: row["auction"], reverse=True)
    return dict(
        asOf=max(r["auction"] for r in rows if r["result"]),
        rows=rows,
        note=f"歐盟共同發債，涵蓋 EU-Bonds 與 EU-Bills 各近 {SESSIONS} 場競標及已公告待標。待標額為公告上限。得標額不含後續非競標配售。採加權平均殖利率，天期為標售日剩餘期限約數。",
        source="European Commission",
        url=f"{INDEX}_en",
    )
