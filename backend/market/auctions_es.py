"""Spanish Treasury primary auctions, excluding syndications and second rounds."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from io import BytesIO
from urllib.parse import urljoin
from xml.etree import ElementTree
from zipfile import ZipFile

import lxml.html
import requests

from backend.official_data.workbook_reader import cells

URL = "https://www.tesoro.es/es/deuda-publica/subastas/resultados-subastas-anteriores"
WORKBOOK = "https://www.tesoro.es/documents/d/tesoro/11-xlsx"
_KINDS = {"L": "Letras", "B": "Bonos", "O": "Obligaciones"}


def _download(url):
    response = requests.get(url, timeout=(6, 18))
    response.raise_for_status()
    return response.content


def _auction(day, label, bids, awarded, rate, url, maturity=None, cover=None):
    match = re.fullmatch(r"([LBO])(€i|\(BV\))?-(>?\d+)([may])", label)
    if not match or not (0 < awarded <= bids < 100_000 and -100 < rate < 100):
        raise ValueError("西班牙標售券種或金額異常")
    if maturity is not None and maturity <= day:
        raise ValueError("西班牙標售到期日異常")
    if cover is not None and not abs(cover - bids / awarded) <= 0.006:
        raise ValueError("西班牙標售投標倍數與金額不符")
    kind, modifier, term, unit = match.groups()
    return dict(
        auction=day,
        instrument=_KINDS[kind] + (" " + modifier if modifier else ""),
        tenor=term + ("M" if unit == "m" else "Y"),
        isin=None,
        maturity=maturity,
        offer=None,
        result=True,
        awarded=round(awarded / 1000, 6),
        bids=round(bids / 1000, 6),
        cover=round(bids / awarded, 2) if cover is None else cover,
        rate=round(rate, 4),
        url=url,
    )


def _annual(sheet):
    # Tesoro repeats the headings on each printed page. Columns B:G are bills,
    # H:N are bonds. Consecutive auctions of the same day share column A.
    if any(
        sheet[6].get(c) != label
        for c, label in (
            ("C", "SOLICITADO"),
            ("E", "ADJUDICADO"),
            ("F", "MARGINAL"),
            ("I", "SOLICITADO"),
            ("K", "ADJUDICADO"),
            ("M", "MARGINAL"),
        )
    ):
        raise ValueError("西班牙標售月報欄位已變更")
    day = None
    for row in sheet.values():
        if row.get("A", "").isdigit():
            day = (date(1899, 12, 30) + timedelta(days=int(row["A"]))).isoformat()
        for kind, bids, second, total, rate in ("BCDEF", "HIJKM"):
            label = row.get(kind, "").strip()
            if "-" not in label or "(s)" in label:
                continue
            if not day:
                raise ValueError("西班牙標售日期缺漏")
            # ADJUDICADO includes second-round allocations. Only the first
            # round belongs in the denominator of the auction cover ratio.
            awarded = float(row[total]) - float(row.get(second, 0))
            yield _auction(
                day, label, float(row[bids]), awarded, float(row[rate]), WORKBOOK
            )


def _monthly(content):
    with ZipFile(BytesIO(content)) as book:
        meta = ElementTree.fromstring(book.read("xl/workbook.xml"))
        years = [
            s.get("name")
            for s in meta.findall(".//{*}sheet")
            if re.fullmatch(r"20\d{2}", s.get("name", ""))
        ]
    rows = [row for year in years for row in _annual(cells(content, year))]
    if not rows:
        raise ValueError("西班牙標售月報查無資料")
    return rows


def _date(value):
    return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def _recent(content, cutoff):
    root = lxml.html.fromstring(content.decode("utf-8"))
    items = root.xpath('//li[@class="subastas-historico__item"]')
    if not items:
        raise ValueError("西班牙標售結果清單已變更")
    for item in items:
        day = _date(item.findtext("div").strip())
        link = urljoin(URL, item.find("a").get("href"))
        if day > cutoff and link.startswith(URL + "?"):
            yield day, link


def _detail(item):
    day, url = item
    root = lxml.html.fromstring(_download(url).decode("utf-8"))
    values = dict(
        [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
        for tr in root.xpath('//table[@class="kv-table"]//tr')
    )

    def number(key):
        return float(values[key].replace(".", "").replace(",", "."))

    if _date(values["Fecha subasta"]) != day:
        raise ValueError("西班牙標售日期與清單不符")
    term, unit = values["Plazo"].split()
    kind = values.get("Denominación", "L").split()[0]
    return _auction(
        day,
        f"{kind}-{term}{unit[0].lower()}",
        number("Nominal solicitado"),
        number("Nominal adjudicado"),
        number("Tipo de interés marginal"),
        url,
        _date(values["Fecha vencimiento"]),
        number("Ratio de cobertura"),
    )


def fetch() -> dict:
    note = (
        "西班牙國庫首輪標售，排除聯合承銷與第二輪配售。月報金額以百萬歐元取整後換算倍數，"
        "以逐券公告補上月報後的標售。天期依各期標示。殖利率為邊際利率，€i 為實質利率。"
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        archive = pool.submit(_download, URL)
        rows = _monthly(_download(WORKBOOK))
        cutoff = max(r["auction"] for r in rows)
        try:
            entries = dict.fromkeys(_recent(archive.result(), cutoff))
            recent = list(pool.map(_detail, entries))
        except (requests.RequestException, ValueError, KeyError, lxml.etree.Error):
            note += "逐券公告暫時無法核對，僅列月報資料。"
        else:
            rows.extend(recent)
    rows.sort(key=lambda r: r["auction"], reverse=True)
    return dict(
        asOf=rows[0]["auction"],
        rows=rows,
        source="Tesoro Público",
        url=URL,
        note=note,
    )
