"""Append the validated BBG snapshot once without rewriting historical vintages."""

from backend.settings import COUNTRY_DIR
from backend.storage.sqlite_store import connect, utc_now
from backend.validation.bloomberg_macro import (
    DAY,
    LINK,
    SOURCE,
    SUPERCORE,
    UNIT,
    key,
    load_review,
)


def apply():
    review = load_review()
    if not review:
        raise ValueError("Missing or modified Bloomberg receipt")
    yoy, _, originals = review
    with connect(COUNTRY_DIR / "market_us.sqlite3") as db:
        db.execute("BEGIN IMMEDIATE")
        stored = {
            key(r): dict(r)
            for r in db.execute(
                "SELECT * FROM macro_release_vintages WHERE series_id=?", (SUPERCORE,)
            )
        }
        old = [o for o in originals if o["series_id"] == SUPERCORE]
        if len(old) != 2 * len(yoy) or any(stored.get(key(o)) != o for o in old):
            raise ValueError("Legacy US CPI snapshot changed")
        received = utc_now()
        for period, value in yoy.items():
            record = stored.get((SUPERCORE, period, DAY))
            if record is not None:
                if (
                    record["value"],
                    record["unit"],
                    record["source"],
                    record["source_url"],
                ) != (value, UNIT, SOURCE, LINK):
                    raise ValueError("Conflicting Bloomberg vintage")
                continue
            db.execute(
                """INSERT INTO macro_release_vintages
            (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
            VALUES (?,?,?,?,?,?,?,?)""",
                (SUPERCORE, period, DAY, value, UNIT, SOURCE, LINK, received),
            )
        return db.total_changes


if __name__ == "__main__":
    print("Added Bloomberg monthly observations", apply())
