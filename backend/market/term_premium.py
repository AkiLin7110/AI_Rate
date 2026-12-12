"""New York Fed ACM Daily. Only decode the official workbook's BIFF8 layout."""

import math
import struct
from collections import deque
from datetime import date, datetime, timezone

import requests

URL = "https://www.newyorkfed.org/medialibrary/media/research/data_indicators/ACMTermPremium.xls"
_LIMIT = 20 * 1024 * 1024
_COLUMNS = [
    "DATE",
    *(f"{field}{n:02d}" for field in ("ACMY", "ACMTP", "ACMRNY") for n in range(1, 11)),
]
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _workbook(raw):
    # The Fed's export has a single contiguous Workbook stream immediately
    # before the OLE directory. Reject other layouts instead of chasing links.
    if (
        not 1024 <= len(raw) <= _LIMIT
        or raw[:8] != bytes.fromhex("d0cf11e0a1b11ae1")
        or struct.unpack_from("<HHH", raw, 26) != (3, 65534, 9)
    ):
        raise ValueError("ACM 檔案格式錯誤")
    directory = (struct.unpack_from("<I", raw, 48)[0] + 1) * 512
    if directory + 512 <= len(raw):
        for start in range(directory, directory + 512, 128):
            entry = raw[start : start + 128]
            if entry[:18] != "Workbook\0".encode("utf-16le") or entry[66] != 2:
                continue
            sector, length = struct.unpack_from("<IQ", entry, 116)
            if sector == 0 and 512 + length <= directory:
                return memoryview(raw)[512 : 512 + length]
    raise ValueError("ACM 活頁簿結構已變更")


def _records(book, offset):
    if book[offset : offset + 2] != b"\x09\x08":
        raise ValueError("ACM 工作表開頭缺漏")
    while offset + 4 <= len(book):
        kind, size = struct.unpack_from("<HH", book, offset)
        offset += 4
        if not kind or size > 8224 or offset + size > len(book):
            break
        if kind == 0x000A:  # EOF
            return
        yield kind, book[offset : offset + size]
        offset += size
    raise ValueError("ACM 工作表不完整")


def _labels(parts):
    # SST entries are plain ASCII dates and column names. CONTINUE records
    # repeat the encoding byte only when interrupting the characters.
    chunks = iter(parts)
    block = next(chunks)
    count = struct.unpack_from("<I", block, 4)[0]
    if count > 65536:
        raise ValueError("ACM 文字數量異常")
    offset = 8
    result = []
    for _ in range(count):
        if offset == len(block):
            block = next(chunks)
            offset = 0
        n, flags = struct.unpack_from("<HB", block, offset)
        if flags or not 0 < n <= 32:
            raise ValueError("ACM 欄位編碼已變更")
        offset += 3
        text = bytes(block[offset : offset + n])
        offset += n
        if len(text) < n:
            block = next(chunks)
            if block[0] != 0:
                raise ValueError("ACM 文字續行格式已變更")
            offset = 1 + n - len(text)
            text += bytes(block[1:offset])
        result.append(text.decode("ascii"))
    return result


def _daily(book):
    sheet = None
    parts = []
    for kind, body in _records(book, 0):
        if kind == 0x0085 and body[8:] == b"ACM Daily":  # BOUNDSHEET
            sheet = struct.unpack_from("<I", body)[0]
        if kind == 0x00FC or (kind == 0x003C and parts):
            parts.append(body)
    if sheet is None or not parts:
        raise ValueError("找不到 ACM Daily")
    labels = _labels(parts)
    # Require the complete rectangle, in row order. An unsupported cell type
    # or missing number must never silently move another maturity into its slot.
    values = []
    height = index = 0
    for kind, body in _records(book, sheet):
        if kind == 0x0200:  # DIMENSIONS
            height, _, width = struct.unpack_from("<IHH", body, 4)
            if width != len(_COLUMNS) or not 2 <= height <= 65536:
                raise ValueError("ACM Daily 維度異常")
        if kind not in (0x00FD, 0x0203):  # LABELSST, NUMBER
            continue
        row, col = struct.unpack_from("<HH", body)
        if (row, col) != (index, len(values)) or row >= height:
            raise ValueError("ACM Daily 資料缺漏或重複")
        if kind == 0x00FD:
            values.append(labels[struct.unpack_from("<I", body, 6)[0]])
        else:
            values.append(struct.unpack_from("<d", body, 6)[0])
        if len(values) == len(_COLUMNS):
            if row == 0:
                if values != _COLUMNS:
                    raise ValueError("ACM Daily 欄序已變更")
            else:
                yield values
            values = []
            index += 1
    if not height or index != height or values:
        raise ValueError("ACM Daily 資料不完整")


def _parse(raw, today):
    # At most five calendar years of daily observations are exposed to the UI.
    recent = deque(maxlen=1830)
    try:
        recent.extend(_daily(_workbook(raw)))
    except (IndexError, StopIteration, struct.error) as exc:
        raise ValueError("ACM Daily 資料格式錯誤") from exc
    rows = []
    previous = None
    for values in recent:
        day, month, year = values[0].split("-")
        dt = date(int(year), _MONTHS.index(month) + 1, int(day))
        if dt > today or (previous and dt <= previous):
            raise ValueError("ACM 觀測日期異常")
        previous = dt
        fitted, premium, expected = values[1:11], values[11:21], values[21:31]
        if not all(
            isinstance(v, float) and math.isfinite(v) and abs(v) < 100
            for v in values[1:]
        ) or any(abs(y - p - r) > 1e-7 for y, p, r in zip(fitted, premium, expected)):
            raise ValueError("ACM 殖利率與分解明細不符")
        rows.append(
            dict(
                date=dt.isoformat(),
                fitted=[round(v, 7) for v in fitted],
                premium=[round(v, 7) for v in premium],
                expected=[round(v, 7) for v in expected],
            )
        )
    if not rows:
        raise ValueError("ACM Daily 無資料")
    end = rows[-1]["date"]
    start = f"{int(end[:4])-5}{end[4:]}"
    return dict(asOf=end, rows=[r for r in rows if r["date"] > start])


def fetch() -> dict:
    """Read the daily multi-tenor file. The web chart CSV only has monthly 10Y."""
    raw = bytearray()
    with requests.get(URL, stream=True, timeout=(12, 45)) as response:
        response.raise_for_status()
        for part in response.iter_content(65536):
            raw.extend(part)
            if len(raw) > _LIMIT:
                raise ValueError("ACM 檔案大小超出上限")
    data = _parse(raw, datetime.now(timezone.utc).date())
    if len(data["rows"]) < 1000:
        raise ValueError("ACM 五年日資料不足")
    return data
