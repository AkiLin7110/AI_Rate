"""French competitive awards from AFT press releases or Reuters' auction tables."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from lxml import html

AFT = "https://www.aft.gouv.fr/fr/communiques-de-presse/archives"
PRESS = "https://www.aft.gouv.fr/fr/publications/communiques-presse/"
NEWS = "https://www.boursorama.com/"


def _get(url):
    response = requests.get(url, timeout=(5, 15))
    response.raise_for_status()
    return response.content.decode("utf-8")


def _date(value):
    d, m, y = value.split("/")
    # Reuters uses two digits even for maturities after 2068.
    return date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(d))


def _row(
    url,
    day,
    kind,
    *,
    isin=None,
    maturity=None,
    weeks=None,
    awarded=None,
    bids=None,
    rate=None,
    offer=None,
):
    if weeks:
        tenor = f"{weeks}W"
    elif maturity and maturity > day:
        tenor = f"{max(1, round((maturity - day).days / 365.25))}Y"
    else:
        raise ValueError("法國標售到期日異常")
    if awarded is not None and not (0 < awarded <= bids < 100 and -100 < rate < 100):
        raise ValueError("法國標售金額或殖利率異常")
    return dict(
        auction=day.isoformat(),
        instrument=kind,
        tenor=tenor,
        isin=isin,
        maturity=maturity.isoformat() if maturity else None,
        awarded=awarded,
        bids=bids,
        rate=rate,
        result=awarded is not None,
        cover=round(bids / awarded, 2) if awarded else None,
        offer=offer,
        url=url,
    )


def _aft_links(text, today):
    links = []
    for anchor in html.fromstring(text).xpath("//a[@href]"):
        url = urljoin(AFT, anchor.get("href"))
        title = " ".join(anchor.text_content().lower().split())
        match = re.match(r"(\d{2}/\d{2}/\d{4})\s*:\s*(prochaine )?émission ", title)
        if (
            not match
            or not url.startswith(PRESS)
            or not re.search(r"\b(?:oat|btf)\b", title)
        ):
            continue
        age = (today - _date(match[1])).days
        if 0 <= age <= (8 if match[2] else 60):
            links.append(url)
    return list(dict.fromkeys(links))


def _aft_table(text, url):
    rows = []
    for table in html.fromstring(text).xpath("//table"):
        fields = {}
        for tr in table.xpath(".//tr"):
            cells = [
                " ".join(" ".join(c.itertext()).split()) for c in tr.xpath("./th|./td")
            ]
            if cells:
                fields[cells[0].rstrip(" *").replace("’", "'").lower()] = cells[1:]
        for i, isin in enumerate(fields.get("code isin", [])):
            if not re.fullmatch(r"FR[A-Z0-9]{10}", isin):
                raise ValueError("法國 ISIN 異常")
            day = _date(fields["date d'adjudication"][i])
            if "ligne" in fields:
                weeks = int(fields["ligne"][i].split()[0])
                kind, maturity = "BTF", _date(fields["échéance"][i])
            else:
                label = fields[""][i]
                kind, weeks = label.split()[0], None
                match = re.search(r"\d{2}/\d{2}/\d{4}", label)
                if not match:
                    raise ValueError("法國 OAT 缺少到期日")
                maturity = _date(match[0])
            values = {}
            if "volume adjugé" in fields:
                values.update(
                    awarded=int(fields["volume adjugé"][i].replace(" ", "")) / 1000,
                    bids=int(fields["volume demandé"][i].replace(" ", "")) / 1000,
                    rate=float(
                        fields["taux moyen pondéré"][i].rstrip(" %").replace(",", ".")
                    ),
                )
            elif "volume annoncé" in fields:
                # AFT gives one joint OAT range. Never allocate it to individual lines.
                offers = fields["volume annoncé"]
                if len(offers) == len(fields["code isin"]) and all(offers):
                    values["offer"] = (
                        int(re.findall(r"\d+", offers[i].replace(" ", ""))[-1]) / 1000
                    )
            else:
                raise ValueError("法國公告缺少標售額")
            rows.append(
                _row(
                    url, day, kind, isin=isin, maturity=maturity, weeks=weeks, **values
                )
            )
    if not rows:
        raise ValueError("法國公告缺少分券資料")
    return rows


def _reuters_links(pool):
    # The public news sitemap rotates its files. Restrict requests to known
    # Boursorama paths and the three auction-report titles.
    maps = re.findall(
        re.escape(NEWS) + r"sitemap/news_(?:short|long)_[A-Z]\.xml",
        _get(NEWS + "sitemaps.xml"),
    )
    pattern = re.compile(
        re.escape(NEWS) + r"bourse/actualites/(?:tableau-)?details-de-l-adjudication-"
        r"(?:d-oat|de-btf|de-titres-indexees-sur-l-inflation)-[a-f0-9]{32}"
    )
    return list(
        dict.fromkeys(
            url for text in pool.map(_get, maps) for url in pattern.findall(text)
        )
    )


def _amount(block, name):
    match = re.search(rf"VOLUME {name} (\d+(?:,\d+)?) (MDS?|MLNS?)\b", block, re.I)
    if not match:
        raise ValueError("法國轉載缺少得標額或投標額")
    value, unit = match.groups()
    return float(value.replace(",", ".")) / (
        1000 if unit.upper().startswith("ML") else 1
    )


def _reuters_table(text, url):
    document = html.fromstring(text)
    title = document.findtext(".//title") or ""
    publication = re.search(r"\d{2}/\d{2}/\d{4}", title)
    if not publication:
        raise ValueError("法國轉載缺少標售日")
    day = _date(publication[0])
    lines = [" ".join(p.text_content().split()) for p in document.xpath("//article/p")]
    rows = []
    # Bound the search to this security, never consume the next award.
    issues = re.split(
        r"^(OAT(?:e?i)?|BTF)(?: (\d+) SEMAINES)?$", "\n".join(lines), flags=re.M
    )
    for kind, weeks, block in zip(issues[1::3], issues[2::3], issues[3::3]):
        maturity = re.search(r"MATURITE (\d{2}/\d{2}/\d{2,4})", block)
        rate = re.search(r"TAUX MOYEN PONDERE (-?\d+(?:,\d+)?)\s*%", block)
        if not rate:
            raise ValueError("法國轉載缺少加權利率")
        rows.append(
            _row(
                url,
                day,
                kind.replace("OATei", "OAT€i"),
                weeks=weeks,
                maturity=_date(maturity[1]) if maturity else None,
                awarded=_amount(block, "ADJUGE"),
                bids=_amount(block, "DEMANDE"),
                rate=float(rate[1].replace(",", ".")),
            )
        )
    if not rows:
        raise ValueError("Reuters 法國標售表缺少明細")
    return rows


def _read(pool, links, parse, today):
    rows = {}
    for url, text in zip(links, pool.map(_get, links)):
        for row in parse(text, url):
            day = row["auction"]
            if (not row["result"] and day < today.isoformat()) or (
                row["result"] and day > today.isoformat()
            ):
                continue
            key = (
                day,
                row["instrument"],
                row["isin"] or row["maturity"] or row["tenor"],
            )
            if row["result"] or key not in rows:
                rows[key] = row
    if not any(row["result"] for row in rows.values()):
        raise ValueError("查無法國標售結果")
    return sorted(rows.values(), key=lambda row: row["auction"], reverse=True)


def fetch() -> dict:
    today = datetime.now(ZoneInfo("Europe/Paris")).date()
    with ThreadPoolExecutor(max_workers=4) as pool:
        try:
            rows = _read(pool, _aft_links(_get(AFT), today), _aft_table, today)
            source = "Agence France Trésor"
            url = AFT
            note = (
                "近 60 日 AFT 競標。待標額取各券公告區間上限，合併公告的 OAT 不拆分。"
            )
        except (requests.RequestException, ValueError, KeyError, IndexError):
            rows = _read(pool, _reuters_links(pool), _reuters_table, today)
            source = "Reuters · Boursorama"
            url = rows[0]["url"]
            note = "AFT 官網未能讀取，僅列 Reuters 轉載可取得的標售結果，可能缺場次及近期公告。"
    return dict(
        asOf=max(r["auction"] for r in rows if r["result"]),
        rows=rows,
        source=source,
        url=url,
        note=note
        + "不含後續非競標配售。天期為剩餘約年數或 BTF 週數。採加權平均利率，OATi 與 OAT€i 為實質殖利率。",
    )
