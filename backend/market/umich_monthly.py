"""Bloomberg US one-year inflation expectations, keyed by survey month."""

import hashlib
import json
import math
import re
from calendar import monthrange
from datetime import date, datetime
from zoneinfo import ZoneInfo

from lxml import html

from backend.settings import COUNTRY_DIR, ROOT
from backend.storage.sqlite_store import connect, utc_now
from backend.validation.bloomberg_macro import SURVEY_LINK
from backend.validation.pending_observations import TABLE

SID = "UMICH_1Y_INFL"
TICKER = "CONSPXMD Index"
FIGI = "BBG007W6L109"
ALIAS = "/bbgid/" + FIGI
SOURCE = "Bloomberg · CONSPXMD Index · PX_LAST"
FOLDER = ROOT / "data/official_sources"
HOME = "https://www.sca.isr.umich.edu/"
DEC_PAGE = "umich_december_preliminary_20261213.html"
DEC_DIGEST = "b87c0af0d559d4f8825d59f75d4e76ff523f77cf589823e36c80e40c976909c3"
IDENTITY = {
    "ID_BB_GLOBAL": FIGI,
    "COUNTRY_ISO": "US",
    "LONG_COMP_NAME": "UMich Expected Change in Prices During the Next Year: Median",
    "INDX_SOURCE": "University of Michigan",
    "INDX_FREQ": "Monthly",
}


def _month_end(month, offset=0):
    year, index = divmod(month.year * 12 + month.month - 1 + offset, 12)
    return date(year, index + 1, monthrange(year, index + 1)[1])


def _day(stamp):
    moment = datetime.fromisoformat(stamp)
    if not moment.tzinfo:
        raise ValueError("Missing capture timezone")
    return moment.astimezone(ZoneInfo("Asia/Taipei")).date()


def validate(payload):
    """Require two matching unfilled histories and a matching latest reference quote."""
    ref = payload["reference"]
    fields = ref["fields"]
    if (
        ref["security"].upper() != TICKER.upper()
        or ref.get("error")
        or any(fields.get(k) != v for k, v in IDENTITY.items())
        or payload["field"] != "PX_LAST"
        or payload["trading_days_only"] is not True
    ):
        raise ValueError("Unexpected Michigan series or fill policy")
    day = _day(payload["received_at"])
    last = date.fromisoformat(fields["LAST_UPDATE_DT"])
    # Bloomberg labels even an already released preliminary observation by month end.
    if last not in (_month_end(day), _month_end(day, -1)):
        raise ValueError("Stale or future Michigan observation")
    dates = [_month_end(last, i).isoformat() for i in range(-59, 1)]

    def points(rows, alias):
        result = {}
        for row in rows:
            dt, value = row["date"], row["value"]
            if (
                row["ticker"].upper() != alias.upper()
                or dt in result
                or type(value) not in (int, float)
                or not math.isfinite(value)
            ):
                raise ValueError("Invalid Michigan monthly point")
            result[dt] = value
        if sorted(result) != dates:
            raise ValueError("Incomplete Michigan monthly history")
        return result

    values = points(payload["ticker_rows"], TICKER)
    if (
        values != points(payload["figi_rows"], ALIAS)
        or float(fields["PX_LAST"]) != values[dates[-1]]
    ):
        raise ValueError("Bloomberg Michigan monthly values disagree")
    return {dt[:7]: values[dt] for dt in dates}


def _check_preliminary(values):
    raw = (FOLDER / DEC_PAGE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DEC_DIGEST:
        raise ValueError("Michigan preliminary report changed")
    text = " ".join(html.fromstring(raw).text_content().split())
    match = re.search(
        r"Year-ahead inflation expectations ticked down from ([0-9.]+)% last month to ([0-9.]+)% this month",
        text,
    )
    if (
        "Preliminary Results for December 2026" not in text
        or not match
        or tuple(map(float, match.groups())) != (values["2026-11"], values["2026-12"])
    ):
        raise ValueError("Michigan release and Bloomberg figures disagree")


def capture():
    from backend.market.bloomberg_client import _historical_rows, _reference_rows

    (ref,) = _reference_rows([TICKER], [*IDENTITY, "PX_LAST", "LAST_UPDATE_DT"])
    last = date.fromisoformat(ref["fields"]["LAST_UPDATE_DT"])
    today = _day(utc_now())
    if last not in (_month_end(today), _month_end(today, -1)):
        raise ValueError("Unexpected Michigan reference month")
    start = _month_end(last, -59).replace(day=1).isoformat()

    def history(identifier):
        return _historical_rows(
            [identifier], "PX_LAST", start, last.isoformat(), trading_days_only=True
        )

    payload = dict(
        reference=ref,
        field="PX_LAST",
        trading_days_only=True,
        ticker_rows=history(TICKER),
        figi_rows=history(ALIAS),
        received_at=utc_now(),
    )
    return publish(payload)


def publish(payload):
    values = validate(payload)
    stamp = payload["received_at"]
    vintage = _day(stamp).isoformat()
    if vintage == "2026-12-13":
        _check_preliminary(values)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    path = FOLDER / f"umich_bbg_{hashlib.sha256(raw).hexdigest()}.json"
    with connect(COUNTRY_DIR / "market_us.sqlite3") as db:
        db.execute("BEGIN IMMEDIATE")
        latest = {
            r["reference_period"]: r
            for r in db.execute(
                "SELECT * FROM macro_release_vintages WHERE series_id=? ORDER BY release_vintage",
                (SID,),
            )
        }
        latest_period = max(values)
        if latest and max(latest) > latest_period:
            raise ValueError("Refusing a stale Michigan history")
        inserts = []
        for period, value in values.items():
            old = latest.get(period)
            if old:
                same = (
                    old["value"],
                    old["unit"],
                    old["source"],
                    old["source_url"],
                ) == (value, "%", SOURCE, SURVEY_LINK)
                if old["release_vintage"] > vintage or (
                    not same and old["release_vintage"] == vintage
                ):
                    raise ValueError("Conflicting Michigan vintage")
                # Recheck the first possible final release even if the rounded
                # value is unchanged. The university scheduled it for 10am ET.
                stage_change = (
                    period == "2026-12"
                    and old["release_vintage"] == "2026-12-13"
                    and datetime.fromisoformat(stamp)
                    >= datetime.fromisoformat("2026-12-18T15:00:00Z")
                )
                if same and not stage_change:
                    continue
            inserts.append(
                (SID, period, vintage, value, "%", SOURCE, SURVEY_LINK, stamp)
            )
        if inserts:
            path.write_bytes(raw)
            db.executemany(
                """INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                inserts,
            )
        return dict(
            country="US",
            tickers=[TICKER],
            status="success" if inserts else "current",
            rows=len(inserts),
            period=latest_period,
        )


def reviews(rows):
    """Bind each saved observation to the exact capture, even after later releases."""
    receipts = {}
    for path in FOLDER.glob("umich_bbg_*.json"):
        raw = path.read_bytes()
        if path.stem != "umich_bbg_" + hashlib.sha256(raw).hexdigest():
            continue
        payload = json.loads(raw)
        values = validate(payload)
        stamp = payload["received_at"]
        receipts[stamp] = (values, str(path.relative_to(ROOT)))
    results = {}
    for row in rows:
        if row["series_id"] != SID or row["received_at"] not in receipts:
            continue
        values, artifact = receipts[row["received_at"]]
        period = row["reference_period"]
        vintage = _day(row["received_at"]).isoformat()
        key = (SID, period, row["release_vintage"])
        if (
            period not in values
            or key[2] != vintage
            or (row["value"], row["unit"], row["source"], row["source_url"])
            != (values[period], "%", SOURCE, SURVEY_LINK)
        ):
            results[key] = dict(
                status="mismatch",
                reason="密西根大學月值與 Bloomberg 原始回應不符。",
                next_action="重查 CONSPXMD Index 的 PX_LAST。",
                bloomberg_url=SURVEY_LINK,
            )
            continue
        notes = "密西根大學消費者調查，全體受訪者對未來一年物價變動的預期中位數。Bloomberg 以月末標記統計月份。"
        supporting = []
        flags = ""
        if period == "2026-12" and vintage == "2026-12-13":
            try:
                _check_preliminary(values)
            except (OSError, ValueError):
                continue
            supporting.append(str((FOLDER / DEC_PAGE).relative_to(ROOT)))
            flags = "初值"
            notes += " 12 月為密西根大學公布的初值。"
        results[key] = dict(
            status="verified",
            verification_kind="bloomberg",
            verified_at=vintage,
            source_artifact=artifact,
            supporting_artifacts=supporting,
            source_flags=flags,
            version_label="Bloomberg 取得日",
            bloomberg_url=SURVEY_LINK,
            reference_url=HOME
            if period >= _month_end(date.fromisoformat(vintage), -1).isoformat()[:7]
            else TABLE,
            reason="已逐月比對 CONSPXMD Index 和全球識別碼 BBG007W6L109 的 PX_LAST，最新月另核對即期報價。",
            observation_notes=notes,
            next_action="無",
        )
    return results
