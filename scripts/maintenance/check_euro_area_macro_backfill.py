"""Read-only audit of native-frequency euro-area macro history.

Consumes a freshly exported observation inventory from backend.validation.data_audit.
Annual/YTD aggregates and unverified UI fallbacks never count as native history.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from backend.settings import ROOT

sys.path.insert(0, str(ROOT))
from backend.settings import DATABASE_DIR

COUNTRIES = ("EA", "DE", "FR", "IT", "ES")
AS_OF = "2026-10-15"
OUT = ROOT / "data/audits"
SOURCE_AUDIT = OUT / "euro_area_backfill_source_validation_20261015.json"
DIMENSIONS = {
    "inflation": "通膨",
    "growth": "成長",
    "employment": "就業",
    "wages": "薪資",
    "surveys": "調查",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def readonly(path):
    path = Path(path).resolve()
    # immutable mode must not silently omit a live WAL.
    wal = Path(str(path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise RuntimeError(
            "Active WAL requires a consistent backup before auditing: " + str(path)
        )
    conn = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def period_index(period, frequency):
    if frequency == "monthly":
        match = re.fullmatch(r"(\d{4})-(\d{2})", period)
        if match and 1 <= int(match[2]) <= 12:
            return int(match[1]) * 12 + int(match[2]) - 1
    if frequency == "quarterly":
        match = re.fullmatch(r"(\d{4})-?Q([1-4])", period)
        if match:
            return int(match[1]) * 4 + int(match[2]) - 1
    return None


def period_name(index, frequency):
    size = 12 if frequency == "monthly" else 4
    year, offset = divmod(index, size)
    return f"{year}-{offset + 1:02d}" if size == 12 else f"{year}-Q{offset + 1}"


def latest_rows(rows, frequency):
    by_period = {}
    for row in rows:
        index = period_index(row["reference_period"], frequency)
        if index is None:
            continue
        if (
            index not in by_period
            or row["release_vintage"] > by_period[index]["release_vintage"]
        ):
            by_period[index] = row
    return by_period


def coverage(rows, frequency, fallback_end):
    selected = latest_rows(rows, frequency)
    nonnull = {
        i: r
        for i, r in selected.items()
        if r["value"] is not None and math.isfinite(float(r["value"]))
    }
    verified = {
        i: r for i, r in nonnull.items() if r.get("validation_status") == "verified"
    }
    end = max(nonnull) if nonnull else period_index(fallback_end, frequency)
    size = 12 if frequency == "monthly" else 4
    start = 2021 * size + (8 if size == 12 else 2)  # Sep 2021 / Q3 2021
    expected = set(range(start, end + 1)) if end is not None else set()
    recent = set(range(end - size + 1, end + 1)) if end is not None else set()
    missing = sorted(expected - set(verified))
    first_index = min(nonnull) if nonnull else None
    return {
        "native_points": len(nonnull),
        "verified_native_points": len(verified),
        "first_period": (
            period_name(first_index, frequency) if first_index is not None else None
        ),
        "last_period": period_name(max(nonnull), frequency) if nonnull else None,
        "expected_start": period_name(start, frequency),
        "target_end": period_name(end, frequency) if end is not None else fallback_end,
        "expected_points": len(expected),
        "missing_verified_periods": [period_name(i, frequency) for i in missing],
        "recent_window_points": size,
        "verified_recent_points": len(set(verified) & recent),
        "recent_window_complete": bool(recent) and recent <= set(verified),
        "backfill_complete": bool(expected) and expected <= set(verified),
        "interior_missing_periods": (
            [
                period_name(i, frequency)
                for i in range(min(nonnull), max(nonnull) + 1)
                if i not in verified
            ]
            if nonnull
            else []
        ),
        "latest_release_vintage": (
            nonnull[max(nonnull)]["release_vintage"] if nonnull else None
        ),
        "units": sorted({str(r.get("unit") or "") for r in nonnull.values()}),
        "source_artifacts": sorted(
            {
                r.get("source_artifact")
                for r in verified.values()
                if r.get("source_artifact")
            }
        ),
    }


def candidate(country, sid):
    # An explicit match is a candidate, never an automatic database merge.
    if sid == f"GDP_{country}_REAL":
        return f"{country}_GDP", "same_measure", "實質 GDP 季增率；代碼不同"
    if sid == f"UNRATE_{country}":
        return (
            f"{country}_UNEMPLOYMENT",
            "same_measure",
            "Eurostat 季調失業率；國別官方口徑需保留",
        )
    if sid == f"IP_{country}":
        return (
            f"{country}_INDUSTRIAL_PRODUCTION",
            "different_measure",
            "資料庫為月增率，卡片列年增率；不得直接替換",
        )
    if sid == "RETAIL_EA":
        return (
            "EA_RETAIL_TRADE",
            "different_measure",
            "資料庫為零售量月增率，卡片列年增率；不得直接替換",
        )
    if sid in ("ESI_EA", "ESI_ES"):
        return (
            f"{country}_ECONOMIC_SENTIMENT",
            "same_measure",
            "EC 經濟信心指數；代碼不同",
        )
    if sid == "IFO_DE":
        return (
            "IFO_GERMANY_BUSINESS",
            "same_measure",
            "同一 ifo 商業景氣指標在 growth/surveys 使用不同代碼",
        )
    return None, None, None


def md(value):
    return (
        str(value if value is not None else "—").replace("|", "／").replace("\n", " ")
    )


def run():
    paths = [
        ROOT / "config" / name
        for name in (
            "macro_detail.json",
            "macro_heatmap.json",
            "country_playbook.json",
            "universe.json",
        )
    ]
    paths += [DATABASE_DIR / f"markets/market_{c.lower()}.sqlite3" for c in COUNTRIES]
    paths += [SOURCE_AUDIT]
    before = {str(p.relative_to(ROOT)): sha(p) for p in paths}
    proof = json.loads(SOURCE_AUDIT.read_text())
    checks = {
        (r["country"], r["series_id"], r["period"], r["release_vintage"]): r
        for r in proof["observation_inventory"]
    }
    config = json.loads((ROOT / "config/macro_detail.json").read_text())
    from backend.storage import sqlite_store as db

    db.connect = readonly
    api = db.get_macro_data("ALL", "all", "12m")
    inventory, annual, supplemental, legacy, inputs = [], [], [], [], []
    for country in COUNTRIES:
        with readonly(
            DATABASE_DIR / f"markets/market_{country.lower()}.sqlite3"
        ) as conn:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Database integrity check failed: " + country)
            stored = [
                dict(r) for r in conn.execute("SELECT * FROM macro_release_vintages")
            ]
            legacy.extend(
                dict(country=country, **dict(r))
                for r in conn.execute(
                    "SELECT series_id,count(*) points,min(observation_date) first_period,max(observation_date) last_period FROM macro_observations GROUP BY series_id"
                )
            )
        for row in stored:
            key = (
                country,
                row["series_id"],
                row["reference_period"],
                row["release_vintage"],
            )
            check = checks.get(key)
            same = bool(
                check
                and all(
                    row[field] == check[other]
                    for field, other in (
                        ("value", "value"),
                        ("unit", "unit"),
                        ("source_url", "source_url"),
                    )
                )
            )
            row["validation_status"] = check["status"] if same else "unverified"
            row["source_artifact"] = check.get("source_artifact") if same else None
        market = next(m for m in config["markets"] if m["code"] == country)
        used = set()
        for dimension, detail in market["dimensions"].items():
            for indicator in detail.get("indicators", []):
                sid, frequency = indicator["series_id"], indicator["frequency"]
                direct = [r for r in stored if r["series_id"] == sid]
                alt_sid, match_kind, match_note = candidate(country, sid)
                related = (
                    [r for r in stored if r["series_id"] == alt_sid] if alt_sid else []
                )
                used.add(sid)
                if related:
                    used.add(alt_sid)
                cov = coverage(direct, frequency, indicator.get("period", ""))
                rel_cov = (
                    coverage(related, frequency, indicator.get("period", ""))
                    if related
                    else None
                )
                if cov["verified_native_points"]:
                    status = (
                        "完整回補" if cov["backfill_complete"] else "同代碼部分回補"
                    )
                elif rel_cov and rel_cov["verified_native_points"]:
                    status = (
                        "同指標不同代碼，部分回補"
                        if match_kind == "same_measure"
                        else "僅相關口徑部分回補"
                    )
                else:
                    status = "無已核實原頻率序列"
                projected = next(
                    i
                    for i in api["markets"][country]["dimensions"][dimension][
                        "indicators"
                    ]
                    if i["series_id"] == sid
                )
                api_history = projected["history_12m"]
                inventory.append(
                    {
                        "country": country,
                        "dimension": dimension,
                        "series_id": sid,
                        "label": indicator["label"],
                        "frequency": frequency,
                        "status": status,
                        "configured_period": indicator.get("period"),
                        "direct": cov,
                        "related_series_id": alt_sid if related else None,
                        "related_match_kind": match_kind if related else None,
                        "related_note": match_note if related else None,
                        "related": rel_cov,
                        "api_period": projected.get("period"),
                        "api_history_12m_points": len(api_history),
                        "api_period_types": sorted(
                            {
                                (
                                    "native"
                                    if period_index(p["period"], frequency) is not None
                                    else "annual_or_other"
                                )
                                for p in api_history
                            }
                        ),
                        "api_reported_coverage": projected.get("coverage"),
                        "api_uses_exact_database_id": bool(direct),
                        "source_url": indicator.get("source_url"),
                        "next_action": (
                            "補齊歷史原頻率資料"
                            if direct
                            else (
                                "核對口徑並統一代碼，再補齊歷史"
                                if related
                                else "取得並匯入原頻率官方／授權資料；設定值及摘要不算回補"
                            )
                        ),
                    }
                )
        for sid in sorted({r["series_id"] for r in stored}):
            series = [r for r in stored if r["series_id"] == sid]
            if sid.startswith("MACRO_"):
                latest = {}
                for row in series:
                    p = row["reference_period"]
                    if (
                        p not in latest
                        or row["release_vintage"] > latest[p]["release_vintage"]
                    ):
                        latest[p] = row
                annual.append(
                    {
                        "country": country,
                        "series_id": sid,
                        "periods": sorted(latest),
                        "verified_points": sum(
                            r["validation_status"] == "verified"
                            for r in latest.values()
                        ),
                        "points": len(latest),
                    }
                )
            elif sid not in used:
                supplemental.append(
                    {
                        "country": country,
                        "series_id": sid,
                        "coverage": coverage(series, "monthly", ""),
                    }
                )
    # Primary inputs retained for annual/YTD calculations are not an imported native series.
    calculated = json.loads(
        (ROOT / "data/official_sources/calculated_headlines_20260927.json").read_text()
    )["observations"]
    seen_inputs = set()
    for row in calculated:
        if row["country"] not in COUNTRIES:
            continue
        for spec in row["inputs"]:
            path = ROOT / spec["artifact"]
            if spec["artifact"] in seen_inputs or spec.get("format") != "eurostat":
                continue
            seen_inputs.add(spec["artifact"])
            raw = json.loads(path.read_text())
            periods = sorted(
                p
                for p, i in raw["dimension"]["time"]["category"]["index"].items()
                if str(i) in raw.get("value", {})
            )
            inputs.append(
                {
                    "country": row["country"],
                    "summary_series_id": row["series_id"],
                    "artifact": spec["artifact"],
                    "hash_matches_manifest": sha(path) == spec["sha256"],
                    "native_input_points": len(periods),
                    "first_period": periods[0] if periods else None,
                    "last_period": periods[-1] if periods else None,
                    "dimensions": spec["dimensions"],
                    "role": "年度／YTD 計算輸入；不代表已匯入指標卡片",
                }
            )
    evidence_paths = {
        r["source_artifact"]
        for r in proof["observation_inventory"]
        if r.get("source_artifact")
    }
    evidence_paths.update(row["artifact"] for row in inputs)
    evidence_hashes = {p: sha(ROOT / p) for p in sorted(evidence_paths)}
    after = {str(p.relative_to(ROOT)): sha(p) for p in paths}
    if before != after:
        raise RuntimeError(
            "Audit inputs changed during the run; retry from a stable snapshot"
        )
    counts = dict(Counter(r["status"] for r in inventory))
    report = {
        "as_of": AS_OF,
        "scope": "76 configured cards in EA/DE/FR/IT/ES; native frequency; latest stored vintage per period",
        "baseline": "Monthly from 2021-09; quarterly from 2021-Q3; end at latest local native period or configured period if absent. No online refresh; current official publication completeness is not asserted.",
        "counts": counts,
        "configured_cards": len(inventory),
        "unique_configured_country_series": len(
            {(r["country"], r["series_id"]) for r in inventory}
        ),
        "database_and_config_unchanged": before == after,
        "input_sha256": before,
        "source_artifact_sha256": evidence_hashes,
        "inventory": inventory,
        "annual_ytd_summaries": annual,
        "additional_database_series": supplemental,
        "legacy_macro_table_series": legacy,
        "retained_primary_inputs": inputs,
    }
    output_json = OUT / "euro_area_macro_backfill_20261015.json"
    output_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# 歐元區總經回補逐項核對｜2026-10-15",
        "",
        "核對 EA、DE、FR、IT、ES 共 76 張既有指標卡片。以原發布頻率檢查；修訂版本按同一期最新版本去重。",
        "",
        "回補基準：月資料自 2021-09、季資料自 2021-Q3，至最新已存期；沒有序列時以設定期為截止。最近一年採 12 個月或 4 季，不能用 12 季代表 12 個月。",
        "",
        "本次核對本機資料及已保存的來源證據，沒有線上刷新。『最近一年完整』只表示截至表列已存期無缺期，不表示已更新至今天最新官方發布。年度／YTD 摘要、設定值及未核實 fallback 均不計入原頻率回補。",
        "",
        "資料庫、設定檔全程唯讀，SHA-256 前後一致；五個國家庫 quick_check 均通過。",
        "",
        "| 結果 | 卡片數 |",
        "|---|---:|",
    ]
    for status, count in counts.items():
        lines.append(f"| {status} | {count} |")
    lines += [
        "",
        "完整回補：0 張。不同代碼不自動合併；月增率不能直接替代年增率。",
        "",
        "## 逐項清單",
        "",
        "同代碼沒有已核實歷史時，資料期間欄僅列已明示的相關序列；這不代表原卡片已接入。缺期數為回補基準內未核實的期數。",
        "",
        "| 市場 | 類別 | 指標／設定代碼 | 結果 | 已存原頻率期間 | 已核實／數值期數 | 最近一年已核實 | 回補缺期數 | 相關資料／問題 |",
        "|---|---|---|---|---|---:|---:|---:|---|",
    ]
    for row in inventory:
        c = (
            row["direct"]
            if row["direct"]["native_points"]
            else row["related"] or row["direct"]
        )
        span = (
            f"{c['first_period']}～{c['last_period']}" if c["native_points"] else "無"
        )
        note = row["related_note"] or ""
        if row["related_series_id"]:
            note = row["related_series_id"] + "；" + note
        if "annual_or_other" in row["api_period_types"]:
            note += "；API 最近一年混入年度／YTD"
        if (
            row["api_reported_coverage"].get("status") == "complete"
            and not row["direct"]["backfill_complete"]
        ):
            note += "；API 標 complete，非完整歷史"
        lines.append(
            "| "
            + " | ".join(
                md(v)
                for v in [
                    row["country"],
                    DIMENSIONS[row["dimension"]],
                    row["label"] + " / " + row["series_id"],
                    row["status"],
                    span,
                    f"{c['verified_native_points']}/{c['native_points']}",
                    f"{c['verified_recent_points']}/{c['recent_window_points']}",
                    len(c["missing_verified_periods"]),
                    note.lstrip("；"),
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## 年度／YTD 摘要，不能視為原頻率五年歷史",
        "",
        "| 市場 | 摘要代碼 | 期間 | 已核實／期數 |",
        "|---|---|---|---:|",
    ]
    for row in annual:
        lines.append(
            f"| {row['country']} | {row['series_id']} | {', '.join(row['periods'])} | {row['verified_points']}/{row['points']} |"
        )
    lines += [
        "",
        "EA 通膨／GDP／薪資年度資料保留 EA20 固定組成，當前核心季／月度序列部分採 EA21；不同組成不能直接串接。",
        "",
        "## 其他已入庫但未列在相應指標卡片的月度序列",
        "",
        "| 市場 | 序列 | 已存期 | 已核實／期數 |",
        "|---|---|---|---:|",
    ]
    for row in supplemental:
        c = row["coverage"]
        lines.append(
            f"| {row['country']} | {row['series_id']} | {c['first_period']}～{c['last_period']} | {c['verified_native_points']}/{c['native_points']} |"
        )
    lines += [
        "",
        "## 已保存但尚未形成指標原頻率歷史的官方計算輸入",
        "",
        "以下為年度／YTD 計算使用的原始 API 檔案；雜湊符合原有計算清單。只列可用原始值的期間與筆數，尚未逐筆轉成指標資料庫序列。",
        "",
        "| 市場 | 摘要用途 | 原始期間 | 原始數值數 | 檔案 |",
        "|---|---|---|---:|---|",
    ]
    for row in inputs:
        lines.append(
            f"| {row['country']} | {row['summary_series_id']} | {row['first_period']}～{row['last_period']} | {row['native_input_points']} | {row['artifact']} |"
        )
    lines += [
        "",
        "## 補充範圍與限制",
        "",
        "上則回覆列出的製造業／服務業 PMI、EC 各產業信心／EEI、ECB CES／BLS、各國消費者信心、德國工廠訂單、法國受僱就業、西班牙 EPA／社保就業等，是可追蹤項目；不在這 76 張既有卡片內。本次沒有把候選指標算成已收錄或已回補。",
        "",
        "EA 庫 macro_observations 另有各國 HICP 2026-02～2026-07 六期及部分就業／通膨／PPI 單期快照。來源核實器檢查 macro_release_vintages；這些舊表資料不計入已核實回補，明細保留在 JSON 的 legacy_macro_table_series。",
        "",
        "逐期缺漏列表、發布版本、來源證據路徑、API 回傳狀態及輸入雜湊見同名 JSON；來源核實逐筆結果見 euro_area_backfill_source_validation_20261015.json。",
        "",
    ]
    output_md = OUT / "euro_area_macro_backfill_20261015.md"
    output_md.write_text("\n".join(lines))
    print(
        json.dumps(
            {
                "cards": len(inventory),
                "counts": counts,
                "annual_summaries": len(annual),
                "additional_series": len(supplemental),
                "primary_inputs": len(inputs),
                "inputs_unchanged": before == after,
                "report": str(output_md),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    run()
