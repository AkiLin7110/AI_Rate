"""Replay the December US macro review. Bloomberg is a separate data provider."""

import hashlib
import json
import math
import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from lxml import html

from backend.settings import ROOT
from backend.validation.pending_observations import CPI_RELEASES, checked_file

DAY = "2026-12-13"
ARTIFACT = "data/official_sources/bbg_us_macro_20261213.json"
DIGEST = "3f8b52cfa65004f07edefab477449c4ae6b178a1fc0993c78d193bc85cdd7ad4"
SUPERCORE = "US_SUPERCORE_CPI"
MICHIGAN = "MACRO_US_SURVEYS_HEADLINE"
SOURCE = "Bloomberg · CSXHSPCY Index · PX_LAST"
LINK = "https://blinks.bloomberg.com/securities/CSXHSPCY%20Index/HP"
SURVEY_LINK = "https://blinks.bloomberg.com/securities/CONSPXMD%20Index/HP"
UNIT = "% y/y"
TABLE_DIGESTS = {
    "Y": "42ddad77819defaaf87d9f4b1e0a63e5e189c1258b2f1dd5f9680a6f586339d0",
    "Q": "5238d9dd6c0271bdc2446a186bc4d1b5113fde87f8c7fa659028259af9df655b",
    "M": "449987145979f0172820616262b458d81e140adbbbc9310e6535e1b43802ea70",
}


def _monthly(payload, name, ticker, figi, publisher, title, periods):
    # The native response is a second history request by global identifier,
    # independent of the normal ticker-to-rows conversion in the Windows worker.
    (ref,) = [r for r in payload["reference"]["data"] if r["security"] == ticker]
    fields = ref["fields"]
    if ref.get("error") or any(
        fields.get(k) != v
        for k, v in {
            "ID_BB_GLOBAL": figi,
            "COUNTRY_ISO": "US",
            "LONG_COMP_NAME": title,
            "INDX_SOURCE": publisher,
            "INDX_FREQ": "Monthly",
        }.items()
    ):
        raise ValueError("Unexpected Bloomberg series definition")
    native = payload["by_figi"]["data"]
    if native["request_type"] != "HistoricalDataRequest" or native["ok"] is not True:
        raise ValueError("Missing Bloomberg history response")
    (message,) = [m for m in native["messages"] if f'security = "/bbgid/{figi}"' in m]
    matches = re.findall(
        r"fieldData = \{\s+date = ([0-9-]+)\s+PX_LAST = ([-.0-9]+)\s+\}", message
    )
    by_date = dict(matches)
    if not matches or len(matches) != len(by_date):
        raise ValueError("Ambiguous Bloomberg history")
    values = {}
    for point in payload[name]["data"]:
        dt = date.fromisoformat(point["date"])
        period, value = point["date"][:7], point["value"]
        if (
            point["ticker"] != ticker
            or period in values
            or dt.day != monthrange(dt.year, dt.month)[1]
            or type(value) not in (float, int)
            or not math.isfinite(value)
            or float(by_date.get(point["date"], "nan")) != value
        ):
            raise ValueError("Bloomberg identity, date or value mismatch")
        values[period] = value
    if set(values) != set(periods):
        raise ValueError("Unexpected Bloomberg coverage")
    return values


def parse(payload):
    if (
        payload["fill"] is not False
        or payload["field"] != "PX_LAST"
        or payload["periodicity"] != "DAILY"
    ):
        raise ValueError("Unexpected history options")
    for part in ("by_figi", "ticker_yoy", "ticker_median", "reference"):
        stamp = datetime.fromisoformat(payload[part]["captured_at"])
        if (
            not stamp.tzinfo
            or stamp.astimezone(timezone(timedelta(hours=8))).date().isoformat() != DAY
        ):
            raise ValueError("Wrong Bloomberg retrieval date")
    yoy = _monthly(
        payload,
        "ticker_yoy",
        "CSXHSPCY Index",
        "BBG01FCKW500",
        "Bloomberg",
        "US Bloomberg BLS CPI Core Services Less Housing (Supercore) YoY",
        CPI_RELEASES,
    )
    median = _monthly(
        payload,
        "ticker_median",
        "CONSPXMD Index",
        "BBG007W6L109",
        "University of Michigan",
        "UMich Expected Change in Prices During the Next Year: Median",
        [f"2026-{m:02}" for m in range(1, 12)],
    )
    return yoy, median, payload["originals"]


def load_review():
    file = ROOT / ARTIFACT
    if not file.is_file():
        return None
    raw = file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        return None
    return parse(json.loads(raw))


def _survey_notes(median):
    evidence = []
    for frequency, digest in TABLE_DIGESTS.items():
        path = checked_file(f"umich_table32_{frequency}_20261213.html", digest)
        if not path:
            return {}
        evidence.append(str(path.relative_to(ROOT)))
        doc = html.fromstring(path.read_bytes())
        if not doc.xpath('//option[@selected and @value="32"]') or not doc.xpath(
            '//input[@name="qorm" and @checked and @value=$freq]', freq=frequency
        ):
            raise ValueError("Wrong survey frequency")
        (table,) = doc.xpath('//div[contains(@class,"output")]//table')
        header, *body = [
            [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
            for tr in table.xpath("./tr")
        ]
        rows = [dict(zip(header, r, strict=True)) for r in body]
        current = [r for r in rows if r["Year"] == "2026"]
        if frequency == "Y" and (current or [r["Year"] for r in rows] != ["2025"]):
            raise ValueError("Review the new Michigan annual release")
        if frequency == "Q" and [r["Qtr"] for r in current] != ["1", "2", "3"]:
            raise ValueError("Unexpected Michigan quarter coverage")
        if frequency == "M":
            if [r["Month"] for r in current] != [str(m) for m in range(1, 11)] or any(
                float(r["Median"]) != median[f"2026-{int(r['Month']):02}"]
                for r in current
            ):
                raise ValueError("Michigan and Bloomberg monthly medians differ")
    return dict(
        observation_notes="密西根大學 Table 32 年表僅至 2025 年，季表至 2026 年第 3 季。2026 年 1–10 月的月中位數逐月與 Bloomberg CONSPXMD Index 一致。"
        f"BBG 另有 11 月 {median['2026-11']:g}%。兩份舊紀錄缺少合併樣本及截止期，月資料無法證明原 YTD 值。",
        supporting_artifacts=[ARTIFACT, *evidence],
        bloomberg_url=SURVEY_LINK,
    )


def key(row):
    return row["series_id"], row["reference_period"], row["release_vintage"]


def resolve_reviews(rows, gaps):
    """Only a matching new DB observation can supersede its archived originals."""
    review = load_review()
    if not review:
        return {}
    yoy, median, originals = review
    changes = {}
    by_key = {key(r): r for r in rows}
    survey = _survey_notes(median)
    for period, value in yoy.items():
        k = SUPERCORE, period, DAY
        row = by_key.get(k)
        if row is None:
            continue
        if (row["source"], row["source_url"], row["unit"], row["value"]) != (
            SOURCE,
            LINK,
            UNIT,
            value,
        ):
            changes[k] = dict(
                status="mismatch",
                reason="與保存的 Bloomberg 年增率、來源或單位不一致。",
                next_action="重查 CSXHSPCY Index 的 PX_LAST。",
            )
            continue
        context = gaps[SUPERCORE, period]
        notes = "採用 Bloomberg 核心服務扣除住房 CPI 年增率原值。代碼與全球識別碼 BBG01FCKW500 查得相同數值，未作前值填補。獨立指數 CSXHSPCI 換算結果部分月份有差異，未用於補值。"
        if period == "2025-10":
            notes += (
                " 2025 年 10 月 BLS 因撥款中斷未發布 CPI，此值僅代表 Bloomberg 序列。"
            )
        changes[k] = dict(
            status="verified",
            verification_kind="bloomberg",
            verified_at=DAY,
            version_label="Bloomberg 取得日",
            source_artifact=ARTIFACT,
            reason="已核對 Bloomberg CSXHSPCY Index 的月末 PX_LAST 年增率，BLS 公告僅供背景查閱。",
            observation_notes=notes,
            next_action="無",
            bloomberg_url=LINK,
            reference_url=context["official_source_url"],
        )
    for original in originals:
        k = key(original)
        sid, period, _ = k
        if not by_key.get(k) or dict(by_key[k]) != original:
            continue
        if sid == MICHIGAN and survey:
            changes[k] = {
                **survey,
                "supporting_artifacts": survey["supporting_artifacts"]
                + gaps[sid, period]["supporting_artifacts"],
            }
        if (
            sid == SUPERCORE
            and changes.get((sid, period, DAY), {}).get("status") == "verified"
        ):
            changes[k] = dict(
                status="superseded",
                verification_kind="superseded",
                verified_at="",
                version_label="原快照日",
                observation_notes=gaps[sid, period]["reason"],
                replacement_value=yoy[period],
                replacement_vintage=DAY,
                reason=f"舊值未獲證實，已由 {DAY} 取得的 Bloomberg 年增率 {yoy[period]:g}% 取代。保留原始紀錄供追溯。",
                next_action="無",
                bloomberg_url=LINK,
                supporting_artifacts=[
                    ARTIFACT,
                    *gaps[sid, period]["supporting_artifacts"],
                ],
            )
    return changes
