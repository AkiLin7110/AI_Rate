"""Dated desk inputs kept separate from official evidence and market observations."""

import csv
import hashlib
import io
import json
import math
import re
from datetime import datetime, timedelta, timezone

from backend.storage.sqlite_store import SHARED_DB, atomic_connection, connect, utc_now

TAIPEI = timezone(timedelta(hours=8))
KEYS = {
    "pricing": ("asOf", "bank", "meeting"),
    "surprise": ("releaseAt", "market", "indicator", "period"),
}
WINDOWS = {
    f"{instrument}{label}": minutes
    for instrument in ("two", "ten", "policy")
    for label, minutes in (("5", 5), ("30", 30), ("120", 120), ("Close", 0))
}
NUMBERS = {
    "pricing": ("rate", "base", "broker", "desk"),
    "surprise": (
        "previous",
        "revised",
        "consensus",
        "low",
        "high",
        "sd",
        "actual",
        "direction",
        *WINDOWS,
    ),
}


def _number(value, field):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not re.fullmatch(
        r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", str(value).strip(), re.ASCII
    ):
        raise ValueError(f"{field} 請填數字，不含單位或千分位")
    result = float(value)
    if not math.isfinite(result) or abs(result) > 1e15:
        raise ValueError(f"{field} 超出可用範圍")
    return result


def _time(value, field, minute=False):
    fmt = "%Y-%m-%dT%H:%M" if minute else "%Y-%m-%d"
    try:
        result = datetime.strptime(value, fmt)
        if result.strftime(fmt) == value:
            return result.replace(tzinfo=TAIPEI)
    except ValueError:
        pass
    raise ValueError(
        f"{field} 格式須為 " + ("YYYY-MM-DDTHH:mm（台北）" if minute else "YYYY-MM-DD")
    )


def _validate_surprise(row, now):
    if row["market"] not in {"US", "UK", "EA", "DE", "FR", "IT", "ES"}:
        raise ValueError("市場代碼不在七市場中")
    released = _time(row["releaseAt"], "公布時間", True)
    if row["direction"] is None:
        row["direction"] = 1
    if row["direction"] not in (1, -1):
        raise ValueError("方向須為 1 或 -1")
    if row["consensusAt"]:
        cutoff = _time(row["consensusAt"], "共識時間", True)
        if cutoff > now or cutoff >= released:
            raise ValueError("共識時間須早於公布且不能晚於現在")
    elif any(row[k] is not None for k in ("consensus", "low", "high", "sd")):
        raise ValueError("有調查值時須填寫公布前共識時間")
    survey = [row[k] for k in ("low", "consensus", "high") if row[k] is not None]
    if sorted(survey) != survey or (row["sd"] is not None and row["sd"] < 0):
        raise ValueError("調查最低值、共識、最高值須依序遞增或相等，標準差不可為負")
    if released > now and (row["actual"] is not None or row["revised"] is not None):
        raise ValueError("公布前不可填寫實際值或前值修正")
    for key, delay in WINDOWS.items():
        if row[key] is None:
            continue
        if released > now - timedelta(minutes=delay):
            raise ValueError(f"{key} 觀測時間尚未到達")
        if key.startswith("policy") and not row["policyLabel"]:
            raise ValueError("政策變動須填寫參照會議或期限")


def _validate(kind, raw, now):
    if not isinstance(raw, dict):
        raise ValueError("每筆須為資料物件")
    required = (*KEYS[kind], "source")
    optional = ()
    if kind == "surprise":
        required += ("unit",)
        optional = ("consensusAt", "policyLabel")
    if set(raw).difference(required, optional, NUMBERS[kind]):
        raise ValueError("欄位名稱或欄數不符，請核對範本")
    row = {}
    for key in (*required, *optional):
        value = raw.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{key} 須為文字")
        value = (value or "").strip()
        if not value and key in required:
            raise ValueError(f"{key} 為必填欄位")
        if len(value) > (500 if key == "source" else 120):
            raise ValueError(f"{key} 文字過長")
        row[key] = value or None
    row.update({key: _number(raw.get(key), key) for key in NUMBERS[kind]})
    if kind == "pricing":
        if row["bank"] not in {"US", "UK", "EA"}:
            raise ValueError("央行代碼須為 US、UK 或 EA")
        if row["rate"] is None:
            raise ValueError("會後隱含政策利率為必填欄位")
        observed = _time(row["asOf"], "報價日")
        if observed > now or _time(row["meeting"], "決議日") < observed:
            raise ValueError("報價日不可晚於今天或決議日")
    else:
        _validate_surprise(row, now)
    return row


def _parse(kind, payload):
    raw = payload.get("rows")
    if "csv" in payload:
        source = payload["csv"]
        if raw is not None or not isinstance(source, str) or len(source) > 2_000_000:
            raise ValueError("請單獨提供最多 200 萬字元的 CSV 內容")
        try:
            reader = csv.DictReader(io.StringIO(source.lstrip("\ufeff")), strict=True)
            headers = reader.fieldnames or []
            if not headers or len(set(headers)) != len(headers):
                raise ValueError("CSV 缺少欄名或欄名重複")
            raw = list(reader)
        except csv.Error as exc:
            raise ValueError(f"CSV 格式錯誤：{exc}") from exc
    if not isinstance(raw, list) or not 1 <= len(raw) <= 1000:
        raise ValueError("每次請提供 1 至 1,000 筆資料")
    rows = {}
    now = datetime.now(TAIPEI)
    for index, item in enumerate(raw, 1):
        try:
            if "csv" in payload and None in item.values():
                raise ValueError("CSV 欄數不足，空值須保留分隔符號")
            row = _validate(kind, item, now)
            key = json.dumps([row[k] for k in KEYS[kind]], ensure_ascii=False)
            if key in rows:
                raise ValueError("同批主鍵重複")
            rows[key] = row
        except ValueError as exc:
            raise ValueError(f"第 {index} 筆：{exc}") from exc
    return rows


def _read(conn, kind):
    return {
        key: json.loads(data)
        for key, data in conn.execute(
            "SELECT record_key, data FROM desk_records WHERE kind=? ORDER BY record_key DESC",
            (kind,),
        )
    }


def _revision(records):
    encoded = json.dumps(records, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def records(kind):
    with connect(SHARED_DB) as conn:
        current = _read(conn, kind)
    return {"rows": list(current.values()), "revision": _revision(current)}


def change_records(kind, payload):
    """Validate the whole batch and compare the version under the writer lock."""
    action = payload.get("action")
    if action not in ("preview", "save", "delete"):
        raise ValueError("未知的登錄操作")
    batch = _parse(kind, payload)
    if action == "delete" and len(batch) != 1:
        raise ValueError("一次只能刪除一筆")
    with atomic_connection(SHARED_DB) as conn:
        current = _read(conn, kind)
        if payload.get("revision") != _revision(current):
            return {"error": "資料已變動，請重新讀取後再確認"}, 409
        if action == "delete":
            key = next(iter(batch))
            if current.get(key) != batch[key]:
                return {"error": "刪除內容與原紀錄不符，請重新讀取"}, 409
            conn.execute(
                "DELETE FROM desk_records WHERE kind=? AND record_key=?", (kind, key)
            )
        else:
            if kind == "pricing":
                bases = {}
                for row in (current | batch).values():
                    day = (row["bank"], row["asOf"])
                    if (
                        row["base"] is not None
                        and bases.setdefault(day, row["base"]) != row["base"]
                    ):
                        raise ValueError("同一銀行同一報價日須使用相同基準政策利率")
            if action == "preview":
                return {
                    "rows": list(batch.values()),
                    "replaced": [
                        index for index, key in enumerate(batch) if key in current
                    ],
                }, 200
            conn.executemany(
                """INSERT INTO desk_records(kind,record_key,data,updated_at) VALUES(?,?,?,?)
                   ON CONFLICT(kind,record_key) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at""",
                [
                    (kind, k, json.dumps(v, ensure_ascii=False), utc_now())
                    for k, v in batch.items()
                ],
            )
        return records(kind), 200
