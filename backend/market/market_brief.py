"""Dated global headlines and receipt-backed daily market context.

GETs only read local data. A bounded background RSS refresh never starts a
Bloomberg session, and a daily close is never labelled an intraday news impact.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from backend.market import product_reactions as products
from backend.market.daily_anomalies import MARKET_TERMS, single_session
from backend.market.market_brief_sources import REGION_TERMS, SOURCES, article_scope
from backend.market.market_news_impacts import analyze_news, market_relevant
from backend.settings import RUNTIME_DIR
from backend.storage.sqlite_store import SHARED_DB, connect

CACHE = RUNTIME_DIR / "market-brief.json"
MAX_BYTES = 2_000_000
MARKETS = {
    "Global": ("PRODUCT_US_GOVT_10Y", "PRODUCT_US_EQUITY", "PRODUCT_DXY"),
    "UK": ("PRODUCT_UK_GOVT_10Y", "PRODUCT_UK_EQUITY", "PRODUCT_GBPUSD"),
    "EUR": ("PRODUCT_DE_GOVT_10Y", "PRODUCT_EA_EQUITY", "PRODUCT_EURUSD"),
    "Asia": ("PRODUCT_USDJPY",),
}
_lock = threading.Lock()
_refresh = {"running": False, "message": "尚未更新全球市場新聞"}


def now():
    return datetime.now(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat()


def safe_url(value, host=None):
    value = str(value or "").strip()
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or any(c.isspace() for c in value)
        or (host and (parsed.scheme != "https" or parsed.netloc != host))
    ):
        return None
    return value


def article_url(value, source):
    hosts = source.get("link_hosts", (source["host"],))
    url = next((safe_url(value, host) for host in hosts if safe_url(value, host)), None)
    if url and source.get("delivery") == "google_news":
        if not urlsplit(url).path.startswith("/rss/articles/"):
            return None
    return url


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "br", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        self.parts.append(" ")

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)


def plain(value, limit):
    parser = _PlainText()
    parser.feed(str(value or "")[:20000])
    return re.sub(r"\s+", " ", "".join(parser.parts)).strip()[:limit]


def parse_feed(content, source, received=None):
    received = received or now()
    if len(content) > MAX_BYTES:
        raise ValueError("新聞 RSS 超過大小限制")
    text = content.decode("utf-8-sig")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.I):
        raise ValueError("RSS 不允許 DTD 或外部實體")
    root = ET.fromstring(text)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("來源未回傳 RSS 文件")
    items = {}
    verified = 0
    for row in root.findall("./channel/item")[:200]:
        title = plain(row.findtext("title"), 500)
        url = article_url(row.findtext("link"), source)
        summary = plain(row.findtext("description"), 800)
        if source.get("delivery") == "google_news":
            publisher = row.find("source")
            if (
                publisher is None
                or not safe_url(publisher.get("url"), source["publisher_host"])
                or plain(publisher.text, 100) != source["label"]
            ):
                continue
            # Google News descriptions repeat the headline, not article content.
            summary = ""
            title = re.sub(r"\s+[-–]\s+Reuters$", "", title)
        raw_date = row.findtext("pubDate") or ""
        try:
            published = parsedate_to_datetime(raw_date)
            if published.tzinfo is None:
                continue
            published = published.astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            continue
        if not title or not url or published > received:
            continue
        verified += 1
        if source.get("filter_market") and not market_relevant(title, summary):
            continue
        region, regions, reference_zone = article_scope(source, title, summary)
        # Source id is excluded so the same article in news/speech feeds is one
        # story, while its source receipt remains explicit.
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        items[key] = dict(
            id=key,
            title=title,
            summary=summary,
            url=url,
            region=region,
            regions=regions,
            source_kind=source.get("kind", "official"),
            delivery=source.get("delivery", "direct_rss"),
            source_id=source["id"],
            source_name=source["label"],
            published_at=stamp(published),
            published_at_raw=raw_date,
            published_date=published.astimezone(ZoneInfo("Asia/Taipei"))
            .date()
            .isoformat(),
            market_date=published.astimezone(ZoneInfo(reference_zone))
            .date()
            .isoformat(),
            market_timezone=reference_zone,
            first_seen_at=stamp(received),
        )
    if root.findall("./channel/item") and not verified:
        raise ValueError("RSS 沒有可核實網址及發布時間的消息")
    return list(items.values())


def fetch_feed(source):
    if os.environ.get("RATES_TESTING") == "1":
        raise RuntimeError("Live RSS access is disabled during automated tests")
    # Fixed public URLs only. TLS verification remains enabled, redirects are
    # rejected, and streaming bounds both XML parsing and cache size.
    with requests.get(
        source["feed_url"],
        timeout=(5, 12),
        stream=True,
        allow_redirects=False,
        headers={"User-Agent": "RatesDesk/1.0 public RSS reader"},
    ) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError(f"新聞 RSS HTTP {response.status_code}")
        chunks, size = [], 0
        for chunk in response.iter_content(65536):
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("新聞 RSS 超過大小限制")
            chunks.append(chunk)
    content = b"".join(chunks)
    return parse_feed(content, source), hashlib.sha256(content).hexdigest()


def read_cache():
    if not CACHE.is_file():
        return {"version": 1, "items": [], "sources": {}}
    if CACHE.stat().st_size > 5_000_000:
        raise ValueError("快訊快取超過大小限制，請重新更新")
    value = json.loads(CACHE.read_text(encoding="utf-8"))
    if (
        not isinstance(value, dict)
        or value.get("version") != 1
        or not isinstance(value.get("items"), list)
        or not isinstance(value.get("sources"), dict)
    ):
        raise ValueError("快訊快取格式錯誤，請重新更新")
    source_by_id = {source["id"]: source for source in SOURCES}
    try:
        for row in value["items"]:
            source = source_by_id[row["source_id"]]
            published = datetime.fromisoformat(row["published_at"])
            region, regions, reference_zone = article_scope(
                source, row["title"], row["summary"]
            )
            if (
                published.tzinfo is None
                or not all(
                    isinstance(row[key], str)
                    for key in (
                        "id",
                        "title",
                        "summary",
                        "source_name",
                        "first_seen_at",
                    )
                )
                or row["region"] != region
                or row["market_timezone"] != reference_zone
                or not article_url(row["url"], source)
                or row["published_date"]
                != published.astimezone(ZoneInfo("Asia/Taipei")).date().isoformat()
                or row["market_date"]
                != published.astimezone(ZoneInfo(reference_zone)).date().isoformat()
            ):
                raise ValueError()
            row.update(
                regions=regions,
                source_name=source["label"],
                source_kind=source.get("kind", "official"),
                delivery=source.get("delivery", "direct_rss"),
            )
        for receipt in value["sources"].values():
            for key in ("last_success", "attempted_at"):
                if (
                    receipt.get(key)
                    and datetime.fromisoformat(receipt[key]).tzinfo is None
                ):
                    raise ValueError()
        if (
            value.get("refreshed_at")
            and datetime.fromisoformat(value["refreshed_at"]).tzinfo is None
        ):
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError("快訊快取內容無法核對，請重新更新") from None
    return value


def write_cache(value):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=CACHE.parent, delete=False
        ) as stream:
            path = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False)
        path.replace(CACHE)
    finally:
        if path and path.exists():
            path.unlink()


def _run_refresh():
    global _refresh
    try:
        try:
            cache = read_cache()
        except (OSError, ValueError):
            cache = {"version": 1, "items": [], "sources": {}}
        items = {row["id"]: row for row in cache["items"]}
        errors = 0

        def capture(source):
            try:
                return source, fetch_feed(source), None
            except Exception as exc:
                return source, None, str(exc)[:400]

        with ThreadPoolExecutor(max_workers=3) as executor:
            for source, result, error in executor.map(capture, SOURCES):
                status = cache["sources"].setdefault(source["id"], {})
                status.update(attempted_at=stamp(now()), error=error)
                if error:
                    errors += 1
                    continue
                rows, digest = result
                for row in rows:
                    old = items.get(row["id"])
                    if old:
                        row["first_seen_at"] = old["first_seen_at"]
                    items[row["id"]] = row
                status.update(
                    last_success=stamp(now()),
                    sha256=digest,
                    item_count=len(rows),
                    newest_at=max((r["published_at"] for r in rows), default=None),
                )
        cutoff = stamp(now() - timedelta(days=90))
        cache["items"] = sorted(
            (row for row in items.values() if row["published_at"] >= cutoff),
            key=lambda row: (row["published_at"], row["id"]),
            reverse=True,
        )[:1500]
        cache["refreshed_at"] = stamp(now())
        write_cache(cache)
        message = (
            f"已檢查 {len(SOURCES)} 個新聞來源；{errors} 個失敗"
            if errors
            else "全球市場新聞更新完成"
        )
    except Exception as exc:
        message = f"快訊更新失敗：{str(exc)[:300]}"
    finally:
        with _lock:
            _refresh = {"running": False, "message": message}


def request_refresh(force=False):
    global _refresh
    if not isinstance(force, bool):
        raise ValueError("force 必須是布林值")
    with _lock:
        if _refresh["running"]:
            return copy.deepcopy(_refresh)
        if not force:
            try:
                cache = read_cache()
                refreshed = cache.get("refreshed_at")
                all_attempted = all(
                    cache["sources"].get(source["id"], {}).get("attempted_at")
                    for source in SOURCES
                )
                if (
                    all_attempted
                    and refreshed
                    and now() - datetime.fromisoformat(refreshed)
                    < timedelta(minutes=15)
                ):
                    _refresh = dict(
                        running=False, message="已讀取 15 分鐘內的全球市場新聞快取"
                    )
                    return copy.deepcopy(_refresh)
            except (OSError, ValueError):
                pass
        _refresh = {
            "running": True,
            "message": "正在取得新聞 RSS；不會啟動 Bloomberg 行情刷新",
        }
        try:
            threading.Thread(target=_run_refresh, daemon=True).start()
        except Exception:
            _refresh = {"running": False, "message": "無法啟動快訊更新，請重試"}
            raise
        return copy.deepcopy(_refresh)


def market_context(region, day, histories):
    instruments = {row["series_id"]: row for row in products.product_instruments()}
    output = []
    for series in MARKETS[region]:
        item = instruments[series]
        history = products.observation_history(
            item, histories.get(series, []), date.fromisoformat(day)
        )
        current = history[-1] if history else None
        prior = history[-2] if len(history) > 1 else None
        status = (
            "non_trading_day"
            if date.fromisoformat(day).weekday() > 4
            else (
                "missing_day"
                if not current or current["date"] != day
                else (
                    "missing_baseline"
                    if not prior
                    else (
                        "gap" if not single_session(prior["date"], day) else "available"
                    )
                )
            )
        )
        change = None
        if status == "available":
            change = (
                (current["value"] - prior["value"]) * 100
                if item["unit"] == "pct"
                else (current["value"] / prior["value"] - 1) * 100
            )
            if not math.isfinite(change):
                status, change = "invalid_data", None
        output.append(
            dict(
                name=item["name"],
                ticker=item["ticker"],
                field=item["field"],
                source="Bloomberg",
                status=status,
                date=day,
                latest_date=current["date"] if current else None,
                previous_date=(
                    prior["date"] if status != "missing_day" and prior else None
                ),
                value=current["value"] if current and current["date"] == day else None,
                previous_value=(
                    prior["value"] if status != "missing_day" and prior else None
                ),
                change=change,
                unit="bp" if item["unit"] == "pct" else "%",
                received_at=(
                    current["received_at"]
                    if current and current["date"] == day
                    else None
                ),
                source_run_id=(
                    current["source_run_id"]
                    if current and current["date"] == day
                    else None
                ),
                previous_source_run_id=(
                    prior["source_run_id"]
                    if prior and status != "missing_day"
                    else None
                ),
            )
        )
    return output


def local_reports(start, end):
    with connect(SHARED_DB) as conn:
        rows = conn.execute(
            """SELECT id,title,tags,source_name,source_url,
            COALESCE(NULLIF(published_date,''),report_date) AS published_at
            FROM reports WHERE substr(COALESCE(NULLIF(published_date,''),report_date),1,10)
            BETWEEN ? AND ? ORDER BY published_at DESC,id LIMIT 100""",
            (start, end),
        ).fetchall()
    output = []
    for row in rows:
        text = f"{row['title']} {row['tags']}"
        regions = [
            region
            for region, code in (("UK", "UK"), ("EUR", "EA"), ("Global", "US"))
            if re.search(MARKET_TERMS[code], text, re.I)
        ]
        if re.search(REGION_TERMS["Asia"] + "|亞洲|日本|中國|台灣", text, re.I):
            regions.append("Asia")
        if not regions and re.search(r"\bglobal\b|\bworld\b|全球", text, re.I):
            regions = ["Global"]
        if regions:
            output.append(
                dict(
                    id=row["id"],
                    title=row["title"],
                    published_at=row["published_at"],
                    source_name=row["source_name"] or "本機報告",
                    url=safe_url(row["source_url"]),
                    regions=regions,
                )
            )
    return output[:30]


def publication_date_warning(row):
    # Fed URLs carry the document date. It can differ from an advance RSS
    # publication date; neither is silently substituted for the other.
    hint = re.search(r"/(?:[a-z]+)(20\d{6})[a-z]\.htm$", row["url"])
    if row["source_id"].startswith("fed-") and hint:
        raw = hint[1]
        document_day = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        if document_day != row["market_date"]:
            return (
                f"RSS 當地日期 {row['market_date']} 與原文網址日期 {document_day} 不同；"
                "實際發布時點待核對，暫不配對市場反應。"
            )
    return None


def snapshot(as_of=None, days=7):
    today = now().astimezone(ZoneInfo("Asia/Taipei")).date()
    try:
        selected = date.fromisoformat(as_of) if as_of else today
        if isinstance(days, bool) or str(days) not in {"1", "3", "7"}:
            raise ValueError()
        days = int(days)
        if selected > today:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("請選擇不晚於今天的日期，以及 1、3 或 7 日範圍") from None
    start = (selected - timedelta(days=days - 1)).isoformat()
    selected = selected.isoformat()
    warnings = []
    try:
        cache = read_cache()
    except (OSError, ValueError) as exc:
        cache = {"items": [], "sources": {}}
        warnings.append(str(exc))
    rows = [
        copy.deepcopy(row)
        for row in cache["items"]
        if start <= row["published_date"] <= selected
    ]
    try:
        histories = (
            products.load_product_histories(
                since=(date.fromisoformat(start) - timedelta(days=10)).isoformat()
            )
            if rows
            else {}
        )
    except (sqlite3.Error, OSError) as exc:
        histories = {}
        warnings.append(f"市場行情無法讀取：{exc}")
    contexts = {}
    for row in rows:
        key = (row["region"], row["market_date"])
        if key not in contexts:
            contexts[key] = market_context(*key, histories)
        row["reactions"] = copy.deepcopy(contexts[key])
        row["analysis"] = analyze_news(row["title"], row["summary"])
        row["publication_date_warning"] = publication_date_warning(row)
        if row["publication_date_warning"]:
            for reaction in row["reactions"]:
                reaction.update(status="publication_date_mismatch", change=None)
    sources = []
    for source in SOURCES:
        receipt = cache["sources"].get(source["id"], {})
        last_success = receipt.get("last_success")
        sources.append(
            dict(
                id=source["id"],
                label=source["label"],
                kind=source.get("kind", "official"),
                delivery=source.get("delivery", "direct_rss"),
                region=source["region"],
                url=source["url"],
                feed_url=source["feed_url"],
                last_success=last_success,
                attempted_at=receipt.get("attempted_at"),
                error=receipt.get("error"),
                newest_at=receipt.get("newest_at"),
                item_count=receipt.get("item_count", 0),
                status=(
                    "error"
                    if receipt.get("error")
                    else "ok" if last_success else "never"
                ),
                stale=not last_success
                or now() - datetime.fromisoformat(last_success) > timedelta(hours=24),
            )
        )
    try:
        reports = local_reports(start, selected)
    except (sqlite3.Error, OSError) as exc:
        reports = []
        warnings.append(f"延伸閱讀無法讀取：{exc}")
    with _lock:
        refresh = copy.deepcopy(_refresh)
    return dict(
        as_of=selected,
        start_date=start,
        days=days,
        generated_at=stamp(now()),
        refresh=refresh,
        sources=sources,
        items=sorted(
            rows, key=lambda row: (row["published_at"], row["id"]), reverse=True
        ),
        reports=reports,
        warnings=warnings,
    )
