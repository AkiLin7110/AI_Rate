"""Banca d'Italia regular auctions, daily results and upcoming offers."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from io import BytesIO
from urllib.parse import urljoin
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import lxml.html
import requests
import xlrd
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from backend.market.bond_supply import HISTORY
from backend.official_data.workbook_reader import cells

BASE = "https://www.bancaditalia.it"
URL = BASE + "/compiti/operazioni-mef/risultati-aste/"
CURRENT = URL + "Aste_anno_corrente.zip"
ARCHIVE = URL + "storico_aste.zip"
PRESS = (
    BASE + "/media/comunicati/ricerca/ricerca.html?tutte_le_parole=aste+di+collocamento"
)
NOTICE = BASE + "/compiti/operazioni-mef/annunci-operazioni/"
_MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
_KINDS = {
    "BOT": "BOT",
    "BTP": "BTP",
    "BTPI": "BTP€i",
    "BTPEI": "BTP€i",
    "BTPGREEN": "BTP Green",
    "CCTEU": "CCTeu",
}
_DOCUMENT_ERRORS = (
    requests.RequestException,
    ValueError,
    KeyError,
    PdfReadError,
    lxml.etree.Error,
)


def _download(url):
    response = requests.get(url, timeout=(6, 18))
    response.raise_for_status()
    return response.content


def _date(value):
    text = str(value).replace("/", "-")
    if "-" in text:
        return datetime.strptime(text, "%d-%m-%Y").date()
    return date(1899, 12, 30) + timedelta(days=int(float(text)))


def _security(day, kind, isin, start, maturity, url, offer=None):
    if not re.fullmatch(r"IT\d{10}", isin) or maturity <= max(day, start):
        raise ValueError("義大利標售 ISIN 或到期日異常")
    years = (maturity - start).days / 365.25
    tenor = f"{round(years * 12)}M" if kind == "BOT" else f"{round(years)}Y"
    return dict(
        auction=day.isoformat(),
        instrument=_KINDS[kind],
        isin=isin,
        maturity=maturity.isoformat(),
        tenor=tenor,
        url=url,
        result=False,
        offer=offer,
        awarded=None,
        bids=None,
        rate=None,
        cover=None,
    )


def _result(item, bids, awarded, rate):
    if not (
        0 < awarded <= bids < 100 and -100 < rate < 100 and awarded <= item["offer"]
    ):
        raise ValueError("義大利標售金額或利率異常")
    return dict(
        item,
        result=True,
        bids=round(bids, 9),
        awarded=round(awarded, 9),
        rate=rate,
        cover=round(bids / awarded, 2),
    )


def _workbook(raw):
    # The current year uses BIFF8, while the historical ZIP contains OOXML.
    with ZipFile(BytesIO(raw)) as archive:
        [file] = [
            f
            for f in archive.infolist()
            if f.filename.lower().endswith((".xls", ".xlsx"))
        ]
        if file.file_size > 10_000_000:
            raise ValueError("義大利標售檔案過大")
        content = archive.read(file)
    if file.filename.lower().endswith(".xls"):
        book = xlrd.open_workbook(file_contents=content)
        sheet = book.sheet_by_index(0)
        return [sheet.row_values(i) for i in range(sheet.nrows)]
    with ZipFile(BytesIO(content)) as book:
        meta = ElementTree.fromstring(book.read("xl/workbook.xml"))
        [name] = [s.get("name") for s in meta.findall(".//{*}sheet")]
    return [
        [r.get(c, "") for c in "ABCDEFGHIJKLMNOPQR"]
        for r in cells(content, name).values()
    ]


def _history(sheet, url, today):
    if (
        sheet[1][0:3] != ["data asta", "data regolamento", "ISIN"]
        or sheet[2][12:14] != ["richiesto", "assegnato"]
        or sheet[1][15:17]
        != [
            "rendimento aggiudicazione (BOT)",
            "rendimento aggiudicazione (altri titoli)",
        ]
    ):
        raise ValueError("義大利央行標售工作表欄位已變更")
    for row in sheet[3:]:
        if row[4] != "O":
            continue  # S is a supplementary allocation, not a new auction.
        day = _date(row[0])
        if not today - HISTORY <= day <= today:
            continue
        kind = row[8]
        start = _date(row[5].split(" - ")[0].split()[-1].replace(".", "-"))
        item = _security(
            day, kind, row[2], start, _date(row[6]), url, float(row[9]) / 1000
        )
        yield _result(
            item,
            float(row[12]) / 1000,
            float(row[13]) / 1000,
            float(row[15 if kind == "BOT" else 16]),
        )


def _documents(raw, cutoff, notices=False):
    page = lxml.html.fromstring(raw.decode("utf-8"))
    for anchor in page.xpath('//a[contains(@href, ".pdf")]'):
        url = urljoin(BASE, anchor.get("href").strip())
        title = " ".join(anchor.text_content().lower().split())
        if notices:
            if not url.startswith(NOTICE) or "emissione" not in title:
                continue
            match = re.search(r"\d{1,2}\.\d{1,2}\.\d{4}", title)
            if not match:
                raise ValueError("義大利標售公告日期缺漏")
            day = _date(match[0].replace(".", "-"))
        else:
            if (
                not url.startswith(BASE + "/media/comunicati/")
                or "aste di collocamento" not in title
            ):
                continue
            match = re.search(r"(\d{1,2}) (\w+) (\d{4})", title)
            if not match:
                raise ValueError("義大利標售公報日期缺漏")
            day = date(int(match[3]), _MONTHS.index(match[2]) + 1, int(match[1]))
        if day > cutoff:
            yield day, url


def _release(day, url, text):
    # Search results may label a buyback as a placement. Verify the PDF itself.
    if "aste di acquisto" in text:
        return
    blocks = re.split(r"Tipo titolo\s+", text)[1:]
    if not blocks:
        raise ValueError("義大利標售公報缺少券別")
    for block in blocks:

        def field(label):
            match = re.search(re.escape(label) + r"\s+(\S+)", block)
            if not match:
                raise ValueError(f"義大利標售公報缺少 {label}")
            return match[1]

        kind = "BTPGREEN" if block.startswith("BTP Green") else block.split()[0].upper()
        offered = field(
            "Importo massimo offerto"
            if "Importo massimo offerto" in block
            else "Importo offerto"
        )
        item = _security(
            day,
            kind,
            field("ISIN"),
            _date(field("Data emissione")),
            _date(field("Data scadenza")),
            url,
            int(offered.replace(".", "")) / 1e9,
        )
        term = re.search(r"\b(\d+) (anni|mesi)\b", block.splitlines()[0])
        if term:
            item["tenor"] = term[1] + ("Y" if term[2] == "anni" else "M")
        bids = int(field("Importo richiesto").replace(".", "")) / 1e9
        awarded = int(field("Importo assegnato").replace(".", "")) / 1e9
        label = (
            "Rendimento medio ponderato semplice (%)"
            if kind == "BOT"
            else "Rendimento lordo (%)"
        )
        row = _result(item, bids, awarded, float(field(label).replace(",", ".")))
        cover = float(field("Rapporto di copertura").replace(",", "."))
        if abs(cover - bids / awarded) > 0.006:
            raise ValueError("義大利標售公報投標倍數與金額不符")
        yield dict(row, cover=cover)


def _offers(today, url, text):
    # A notice can contain multiple tables, each with a separate auction date.
    for block in text.split("Giorni dietimi"):
        if "Importo offerto" not in block:
            continue
        issues = re.findall(
            r"(BOT|BTPGREEN|BTPI|BTP|CCTEU)\s+(?:[\d,]+%\s+)?(IT\d{10}) / \d+\s+([\d/]+) - ([\d/]+)",
            block,
        )
        offers = re.search(r"Importo offerto \(mln\. €\)\s+([\d./ ]+)", block)
        days = re.search(r"Data asta\s+([\d/ ]+)", block)
        if not offers or not days:
            raise ValueError("義大利待標公告欄位缺漏")
        for (kind, isin, start, maturity), amount, raw_day in zip(
            issues, offers[1].split(), days[1].split(), strict=True
        ):
            day = _date(raw_day)
            if day >= today:
                maximum = float(amount.split("/")[-1].replace(".", "")) / 1000
                yield _security(
                    day, kind, isin, _date(start), _date(maturity), url, maximum
                )


def _pdf(document):
    day, url = document
    reader = PdfReader(BytesIO(_download(url)))
    return day, url, "\n".join(p.extract_text() for p in reader.pages)


def fetch() -> dict:
    today = datetime.now(ZoneInfo("Europe/Rome")).date()
    note = (
        "義大利央行一般標售，排除補充配售與買回。公告金額採上限。天期依公報，無標示時按原始發行期間估算。"
        "BOT 為加權平均殖利率，其他為邊際殖利率，BTP€i 為實質利率。"
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloads = {
            url: pool.submit(_download, url)
            for url in (CURRENT, ARCHIVE, PRESS, NOTICE)
        }
        results = {}
        for url in (ARCHIVE, CURRENT):
            for row in _history(_workbook(downloads[url].result()), url, today):
                results[row["auction"], row["isin"]] = row
        if not results:
            raise ValueError("義大利央行標售資料缺漏")
        cutoff = date.fromisoformat(max(results)[0])
        try:
            notices = pool.map(
                _pdf,
                _documents(downloads[NOTICE].result(), today - timedelta(days=8), True),
            )
        except _DOCUMENT_ERRORS:
            notices = ()
            note += "部分待標公告暫時無法讀取。"
        try:
            releases = pool.map(_pdf, _documents(downloads[PRESS].result(), cutoff))
            daily = [
                row for day, url, text in releases for row in _release(day, url, text)
            ]
        except _DOCUMENT_ERRORS:
            note += "每日公報暫時無法核對，標售結果僅列年度檔案。"
        else:
            results.update({(r["auction"], r["isin"]): r for r in daily})
        try:
            for _, url, text in notices:
                for row in _offers(today, url, text):
                    results.setdefault((row["auction"], row["isin"]), row)
        except _DOCUMENT_ERRORS:
            note += "部分待標公告暫時無法讀取。"
    return dict(
        asOf=max(r["auction"] for r in results.values() if r["result"]),
        rows=[results[k] for k in sorted(results, reverse=True)],
        source="Banca d’Italia",
        url=URL,
        note=note,
    )
