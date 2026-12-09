"""Read Murex and bond report snapshots without modifying books or source files."""

import math
import posixpath
import re
from datetime import date, timedelta
from functools import lru_cache
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from backend.settings import SOURCE_ROOT
from backend.workspace.position_pnl import amount, parse_day, today_taipei

FOLDER_NAME = "Murex及債券損益"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
PERIODS = ("day", "month", "year")


class BondDateMismatch(ValueError):
    pass


def worksheets(path):
    """Keep text, numbers, blanks and Excel errors distinct; read cached formulas."""
    with ZipFile(path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                "".join(t.text or "" for t in s.findall(".//m:t", NS))
                for s in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall(
                    "m:si", NS
                )
            ]
        relationships = {
            r.attrib["Id"]: r.attrib["Target"]
            for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            if r.attrib.get("TargetMode") != "External"
        }
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        if workbook.find("m:workbookPr", NS) is not None and workbook.find(
            "m:workbookPr", NS
        ).get("date1904") in {"1", "true"}:
            raise ValueError("報表日期須使用 Excel 1900 日期系統")
        result = {}
        for sheet in workbook.findall("m:sheets/m:sheet", NS):
            target = relationships[
                sheet.attrib[
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                ]
            ]
            member = posixpath.normpath(
                target.lstrip("/") if target.startswith("/") else "xl/" + target
            )
            rows = {}
            for row in ET.fromstring(archive.read(member)).findall(
                "m:sheetData/m:row", NS
            ):
                cells = {}
                for cell in row.findall("m:c", NS):
                    ref = cell.attrib["r"]
                    raw = cell.findtext("m:v", default=None, namespaces=NS)
                    kind = cell.get("t")
                    if kind == "s" and raw is not None:
                        value = strings[int(raw)]
                    elif kind == "inlineStr":
                        value = "".join(
                            t.text or "" for t in cell.findall("m:is//m:t", NS)
                        )
                    elif kind in {"e", "str", "b"}:
                        value = raw
                    else:
                        value = amount(raw) if raw is not None else None
                    cells[re.sub(r"\d+$", "", ref)] = value
                rows[int(row.attrib["r"])] = cells
            result[sheet.attrib["name"]] = rows
        return result


def numeric(row, column, ref):
    value = row.get(column)
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{ref} 缺少有效數值；公式須先在 Excel 計算並儲存")
    return value


def murex_sheet(sheets):
    required = {
        "Closing Entity",
        "Portfolio",
        "Family",
        "PL_TWD_DAILY",
        "PL_TWD_MONTHLY",
        "PL_TWD_YEARLY",
    }
    matches = [
        (name, rows, {v: c for c, v in rows.get(1, {}).items()})
        for name, rows in sheets.items()
        if required <= set(rows.get(1, {}).values())
    ]
    if len(matches) != 1:
        raise ValueError("找不到唯一的 Murex 損益工作表或必要欄位")
    return matches[0]


def murex_rows(sheets):
    name, rows, columns = murex_sheet(sheets)
    items, seen = [], set()
    for index, row in rows.items():
        entity = row.get(columns["Closing Entity"])
        portfolio = row.get(columns["Portfolio"])
        # Only book totals: never add entity totals, intermediate totals or trades.
        if not portfolio or str(portfolio).startswith("Total "):
            continue
        if row.get(columns["Family"]) != f"Total {portfolio}":
            continue
        key = f"{entity}/{portfolio}"
        if key in seen:
            raise ValueError(f"Murex 交易簿彙總重複：{key}")
        seen.add(key)
        items.append(
            dict(
                id=key,
                label=key,
                source_ref=f"{name}!{columns['PL_TWD_DAILY']}{index}:{columns['PL_TWD_YEARLY']}{index}",
                **{
                    period: numeric(row, columns[f"PL_TWD_{label}"], f"{name}!{index}")
                    for period, label in zip(PERIODS, ("DAILY", "MONTHLY", "YEARLY"))
                },
            )
        )
    if not items:
        raise ValueError("Murex 工作表沒有交易簿彙總列")
    return items


def bond_rows(sheets, stamp):
    rows = sheets.get("債券價格")
    if rows is None:
        raise ValueError("缺少「債券價格」工作表")
    items, seen = [], set()
    # Locate named blocks and their period headers instead of fixed row offsets.
    for index, row in rows.items():
        for label_column, first_column in (("B", "C"), ("H", "I")):
            title = row.get(label_column)
            if not isinstance(title, str) or not re.fullmatch(
                r"[A-Z]{3}\s*債券\s*\(TWD\)", title
            ):
                continue
            label = title[:3] + " 債券"
            if label in seen:
                raise ValueError(f"債券區塊重複：{label}")
            seen.add(label)
            header = next(
                (
                    r
                    for r in range(index + 1, min(index + 6, max(rows) + 1))
                    if rows.get(r, {}).get(first_column) == "Daily"
                ),
                None,
            )
            if header is None:
                raise ValueError(f"{label} 缺少期間欄位")
            header_row = rows[header]
            serial = numeric(header_row, label_column, f"債券價格!{header}")
            if serial != (date.fromisoformat(stamp) - date(1899, 12, 30)).days:
                actual = date(1899, 12, 30) + timedelta(days=serial)
                raise BondDateMismatch(
                    f"{label} 報表日期 {actual.isoformat()} 與檔名 {stamp} 不一致；債券數值未列入當日及週損益"
                )
            block_end = next(
                (
                    r
                    for r in range(header + 1, max(rows) + 1)
                    if "債券" in str(rows.get(r, {}).get(label_column, ""))
                ),
                max(rows) + 1,
            )
            end = next(
                (
                    r
                    for r in range(header + 1, block_end)
                    if str(rows.get(r, {}).get(label_column, "")).strip().lower()
                    == "sum"
                ),
                None,
            )
            if end is None:
                raise ValueError(f"{label} 缺少 sum 合計列")
            columns = {
                heading: chr(ord(first_column) + offset)
                for offset, heading in enumerate(("Daily", "Monthly", "Yearly"))
            }
            if any(header_row.get(c) != heading for heading, c in columns.items()):
                raise ValueError(f"{label} 缺少 Daily／Monthly／Yearly")
            components = []
            for r in range(header + 1, end):
                component = rows.get(r, {}).get(label_column)
                if isinstance(component, str) and component.strip():
                    components.append(
                        dict(
                            label=component,
                            **{
                                period: numeric(
                                    rows[r], columns[heading], f"債券價格!{r}"
                                )
                                for period, heading in zip(
                                    PERIODS, ("Daily", "Monthly", "Yearly")
                                )
                            },
                        )
                    )
            items.append(
                dict(
                    id=label[:3],
                    label=label,
                    source_ref=f"債券價格!{first_column}{end}:{chr(ord(first_column) + 2)}{end}",
                    components=components,
                    holding={
                        "label": label,
                        "currency": label[:3],
                        "size": rows.get(index + 1, {}).get(label_column),
                        "size_label": rows.get(index + 1, {}).get(
                            chr(ord(label_column) - 1)
                        ),
                        "bpv_usd": (
                            rows.get(index + 1, {}).get(first_column)
                            if str(row.get(first_column, "")).strip() == "BPV(USD)"
                            else None
                        ),
                        "source_ref": f"債券價格!{label_column}{index + 1}:{first_column}{index + 1}",
                    },
                    **{
                        period: numeric(rows[end], columns[heading], f"債券價格!{end}")
                        for period, heading in zip(
                            PERIODS, ("Daily", "Monthly", "Yearly")
                        )
                    },
                )
            )
    if not items:
        raise ValueError("債券價格沒有可辨識的 TWD 損益區塊")
    return items


@lru_cache(maxsize=32)
def read_report(path, mtime_ns, size, stamp):
    # The file signature invalidates cached snapshots when a report is replaced.
    try:
        from backend.workspace.folder_holdings import bond_holdings, murex_holdings

        sheets = worksheets(path)
        warnings = []
        try:
            bonds = bond_rows(sheets, stamp)
        except BondDateMismatch as exc:
            bonds = []
            warnings.append(f"{path.name}：{exc}")
        result = {
            source: [{**row, "source_file": path.name} for row in rows]
            for source, rows in (
                ("murex", murex_rows(sheets)),
                ("bonds", bonds),
            )
        }
        result["warnings"] = warnings
        result["holdings"] = {
            "file": path.name,
            "report_date": stamp,
            "murex": murex_holdings(sheets, stamp),
            "bonds": bond_holdings(bonds),
        }
        return result
    except (
        BadZipFile,
        ET.ParseError,
        KeyError,
        IndexError,
        OSError,
        ValueError,
    ) as exc:
        raise ValueError(f"{path.name}：{exc}") from exc


def summary(as_of=None):
    requested = parse_day(today_taipei().isoformat() if as_of is None else as_of)
    folder = SOURCE_ROOT / FOLDER_NAME
    files = []
    for path in sorted(folder.glob("*_mpl.xlsx")):
        if not re.fullmatch(r"\d{8}_mpl\.xlsx", path.name):
            continue
        try:
            stamp = date(int(path.name[:4]), int(path.name[4:6]), int(path.name[6:8]))
        except ValueError as exc:
            raise ValueError(f"無效的報表檔名：{path.name}") from exc
        if stamp <= requested:
            files.append((stamp, path))
    result = dict(
        as_of=requested.isoformat(),
        folder=FOLDER_NAME,
        reports=[],
        warnings=[],
        file_count=len(files),
        latest_data_date=None,
        holdings=None,
    )
    if not files:
        return result
    report_day, latest = files[-1]
    week_start = report_day - timedelta(days=report_day.weekday())
    week_files = [(d, p) for d, p in files if d >= week_start]
    snapshots = []
    for stamp, path in week_files:
        stat = path.stat()
        snapshots.append(
            (
                stamp,
                read_report(path, stat.st_mtime_ns, stat.st_size, stamp.isoformat()),
            )
        )
    latest_data = snapshots[-1][1]
    result["holdings"] = latest_data["holdings"]
    result["warnings"] = [
        message for _, snapshot in snapshots for message in snapshot["warnings"]
    ]
    for source, label in (("murex", "Murex 交易簿"), ("bonds", "債券損益")):
        dates = [stamp.isoformat() for stamp, snapshot in snapshots if snapshot[source]]
        missing = [
            (week_start + timedelta(days=i)).isoformat()
            for i in range((report_day - week_start).days + 1)
            if (week_start + timedelta(days=i)).weekday() < 5
            and (week_start + timedelta(days=i)).isoformat() not in dates
        ]
        rows = []
        all_items = {r["id"]: r for _, snapshot in snapshots for r in snapshot[source]}
        current_items = {r["id"]: r for r in latest_data[source]}
        for key, historical in all_items.items():
            item = current_items.get(key) or {
                **historical,
                **{p: None for p in PERIODS},
                "components": [],
            }
            values = [
                r["day"]
                for _, snapshot in snapshots
                for r in snapshot[source]
                if r["id"] == item["id"]
            ]
            rows.append(
                {**item, "week": math.fsum(values), "week_available": len(values)}
            )
        result["reports"].append(
            dict(
                source=source,
                label=label,
                currency="TWD",
                file=latest.name,
                report_date=report_day.isoformat(),
                week_start=week_start.isoformat(),
                week_dates=dates,
                missing_weekdays=missing,
                rows=rows,
                metrics={
                    p: (
                        math.fsum(r[p] for r in rows if r[p] is not None)
                        if any(r[p] is not None for r in rows)
                        else None
                    )
                    for p in (*PERIODS, "week")
                },
            )
        )
    result["latest_data_date"] = report_day.isoformat()
    return result
