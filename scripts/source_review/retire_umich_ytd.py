"""Archive only the two original desk estimates once the replacement feed verifies."""

import json

from backend.market import umich_monthly as monthly
from backend.settings import COUNTRY_DIR, ROOT
from backend.storage.sqlite_store import MACRO_DETAIL_PATH, connect
from backend.validation.bloomberg_macro import MICHIGAN, load_review

ARCHIVE = ROOT / "data/audits/umich_retired_ytd_20261213.json"


def retire():
    _, _, originals = load_review()
    expected = [item for item in originals if item["series_id"] == MICHIGAN]
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    (market,) = [m for m in config["markets"] if m["code"] == "US"]
    surveys = market["dimensions"]["surveys"]
    (indicator,) = [s for s in surveys["indicators"] if s["series_id"] == monthly.SID]
    ytd = [r for r in surveys["history_5y"] if r["period"] == "2026 YTD"]
    with connect(COUNTRY_DIR / "market_us.sqlite3") as db:
        db.execute("BEGIN IMMEDIATE")
        legacy = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period=? ORDER BY release_vintage",
                (MICHIGAN, "2026 YTD"),
            )
        ]
        if (
            not legacy
            and not ytd
            and ARCHIVE.is_file()
            and json.loads(ARCHIVE.read_text())["originals"] == expected
        ):
            return 0
        if (
            len(expected) != 2
            or legacy != expected
            or ytd != [{"period": "2026 YTD", "value": expected[0]["value"]}]
        ):
            raise ValueError("Unexpected Michigan estimates. Nothing retired.")
        rows = db.execute(
            "SELECT * FROM macro_release_vintages WHERE series_id=? AND source=? ORDER BY reference_period, release_vintage",
            (monthly.SID, monthly.SOURCE),
        ).fetchall()
        checks = monthly.reviews(rows)
        current = {r["reference_period"]: r for r in rows}
        if len(current) < 60 or any(
            checks.get((monthly.SID, p, r["release_vintage"]), {}).get("status")
            != "verified"
            for p, r in current.items()
        ):
            raise ValueError("Monthly history is not fully verified")
        backup = dict(
            originals=legacy,
            original_config=surveys,
            reason="停止使用未定義截止日及合併樣本的年初至今彙整值。原值未核實，僅保留於封存紀錄。",
            replacement_series=monthly.SID,
            source_url=monthly.SURVEY_LINK,
        )
        if ARCHIVE.exists():
            if json.loads(ARCHIVE.read_text()) != backup:
                raise ValueError("Existing archive does not match legacy configuration")
        else:
            with ARCHIVE.open("x", encoding="utf-8") as file:
                json.dump(backup, file, ensure_ascii=False, indent=2)
        surveys["history_5y"] = [
            r for r in surveys["history_5y"] if r["period"] != "2026 YTD"
        ]
        points = [
            dict(period=p, value=r["value"], source_url=r["source_url"])
            for p, r in current.items()
        ]
        indicator.update(
            display=f"{points[-1]['value']:g}%",
            period=points[-1]["period"],
            source=monthly.SOURCE,
            source_url=monthly.SURVEY_LINK,
            history_12m=points[-12:],
            history_unit="%",
            description="密西根大學消費者調查，未來一年物價變動預期中位數，按調查月份顯示。",
        )
        for old in legacy:
            changed = db.execute(
                """DELETE FROM macro_release_vintages WHERE series_id=:series_id
                AND reference_period=:reference_period AND release_vintage=:release_vintage
                AND received_at=:received_at AND value=:value AND source_url=:source_url""",
                old,
            ).rowcount
            if changed != 1:
                raise ValueError("Legacy Michigan snapshot changed")
        tmp = MACRO_DETAIL_PATH.with_suffix(".umich.tmp")
        tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(MACRO_DETAIL_PATH)
        return len(legacy)


if __name__ == "__main__":
    print("Archived", retire())
