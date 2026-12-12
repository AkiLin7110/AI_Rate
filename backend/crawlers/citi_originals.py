"""Faithful full-text snapshots of Citi web originals, never printed PDFs."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.crawlers.citi_sources import (
    article_identity,
    classify,
    public_url,
)
from backend.crawlers.sync_state import CrawlFailure


def publication_time(raw):
    value = re.sub(r"\s+", " ", str(raw or "")).strip()
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if timestamp.tzinfo:
            return timestamp
    except ValueError:
        pass
    zone = ZoneInfo("Asia/Taipei")
    if re.search(r"\s(?:ET|EST|EDT)$", value):
        zone = ZoneInfo("America/New_York")
    value = re.sub(r"\s(?:CST|ET|EST|EDT)$", "", value)
    for fmt in [
        "%d %b %Y %H:%M:%S",
        "%d %b %Y %H:%M",
        "%b %d, %Y %I:%M%p",
        "%b %d, %Y %I:%M:%S%p",
        "%b %d, %Y %H:%M%p",
        "%Y-%m-%d %H:%M:%S",
        "%A, %b %d %Y %H:%M",
    ]:
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=zone)
        except ValueError:
            pass
    raise ValueError("Citi 原文缺少可核對的完整發布時間")


def canonical_snapshot(payload):
    return dict(
        schema="citi-web-v1",
        title=str(payload["title"]).strip(),
        source_url=public_url(payload["source_url"]),
        source_section=payload["source_section"],
        published_at=publication_time(payload["published_at"])
        .astimezone(timezone.utc)
        .isoformat(),
        text=payload["text"],
    )


def validate_snapshot(payload, item):
    if not isinstance(payload, dict) or payload.get("schema") != "citi-web-v1":
        raise ValueError("Citi 網頁原文快照格式不正確")
    classify(item)
    if article_identity(payload.get("source_url", "")) != article_identity(
        item.get("source_url", "")
    ):
        raise ValueError("Citi 原文與文章來源不符")
    if payload.get("source_section") != item.get("source_section"):
        raise ValueError("Citi 原文與指定區塊不符")
    body = payload.get("text", "")
    if not isinstance(body, str) or not 80 <= len(body) <= 8_000_000:
        raise ValueError("Citi 網頁原文內容不完整")
    if not re.search(
        r"citi(?:group|fx| research| velocity| markets)|©.*citi", body, re.I
    ):
        raise ValueError("Citi 原文未找到券商身分")
    if re.search(
        r"^(?:sign in|log in|login|access denied|access restricted)\b",
        body.lstrip(),
        re.I,
    ):
        raise ValueError("Citi 登入或權限頁面不是原文")
    normalize = lambda v: re.sub(r"[^a-z0-9]", "", str(v).lower())
    title = normalize(item.get("title", ""))
    original = normalize(payload.get("title", ""))
    if not title or (title not in original and original not in title) or not original:
        raise ValueError("Citi 原文標題與列表不符")
    if title not in normalize(body):
        raise ValueError("Citi 網頁原文內文未包含列表標題")
    stamp = publication_time(payload.get("published_at", ""))
    published = stamp.astimezone(timezone(timedelta(hours=8))).date().isoformat()
    if item.get("published_date") and published != item["published_date"]:
        raise ValueError("Citi 原文發布時間與紀錄不符")
    return published, body


def accept_web_original(run, row, payload):
    from backend.crawlers.crawler_jobs import validate_artifact
    from backend.crawlers.portal_worker import prepare_item

    item = dict(
        title=row["title"],
        source_url=public_url(row.get("href", "")),
        source_section=row.get("source_section"),
    )
    published, _ = validate_snapshot(payload, item)
    if (run.args.target_date and published != run.args.target_date) or (
        not run.args.target_date and published < run.window["start_date"]
    ):
        run.counts["skipped"] += 1
        run.document(
            row,
            "skipped",
            "publication_date_filter" if run.args.target_date else "outside_window",
        )
        return
    if published > run.window["end_date"]:
        raise CrawlFailure("pdf_invalid")
    # Preserve the complete captured article text, absolute timestamp and source;
    # omit volatile site chrome so unchanged originals have a stable hash.
    content = json.dumps(
        canonical_snapshot(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    digest = hashlib.sha256(content).hexdigest()
    path = run.root / "downloads" / (digest + ".web.json")
    if not path.exists():
        temporary = path.with_suffix(".part")
        temporary.write_bytes(content)
        temporary.replace(path)
    item = prepare_item(
        "citi",
        dict(
            item,
            path=str(path),
            published_date=published,
            original_format="html",
            listed_at=row.get("listed_at", ""),
            article_id=article_identity(item["source_url"]),
        ),
    )
    validate_artifact("citi", item)
    if any(i["path"] == str(path) for i in run.items):
        run.counts["duplicates"] += 1
        run.document(row, "duplicate", "same_original_hash", item)
    else:
        run.items.append(item)
        run.counts["downloaded"] += 1
        run.document(row, "downloaded", item=item)
    run.remember(row, item)
    run.checkpoint()


def _read_web_artifact(path):
    if not path.name.endswith(".web.json") or path.stat().st_size > 10_000_000:
        raise ValueError("Citi 網頁原文檔案格式不正確")
    content = path.read_bytes()
    payload = json.loads(content)
    if not isinstance(payload, dict) or payload.get("schema") != "citi-web-v1":
        raise ValueError("Citi 網頁原文快照格式不正確")
    if payload != canonical_snapshot(payload):
        raise ValueError("Citi 網頁快照需使用去除存取參數的標準格式")
    return content, payload


def validate_web_artifact(item):
    path = Path(item["path"])
    content, payload = _read_web_artifact(path)
    _, text = validate_snapshot(payload, item)
    return path, hashlib.sha256(content).hexdigest(), text


def validate_saved_web_original(path, report):
    _, payload = _read_web_artifact(path)
    item = dict(report, source_section=payload["source_section"])
    _, text = validate_snapshot(payload, item)
    if text != report["body"]:
        raise ValueError("Citi 網頁原文與資料庫內文不符")
