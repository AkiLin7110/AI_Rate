"""Apply an explicitly reviewed numeric evidence file, retaining the superseded records."""

import json
import math
from pathlib import Path
from urllib.parse import urlparse

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)


def apply(path):
    path = Path(path).resolve()
    evidence = json.loads(path.read_text())
    rows = evidence["observations"]
    if not rows:
        raise ValueError("No reviewed observations")
    keys = [
        (r["country"], r["series_id"], r["period"], r["release_vintage"]) for r in rows
    ]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate reviewed records")
    for r in rows:
        if (
            not math.isfinite(r["value"])
            or not r.get("definition")
            or len(r.get("response_sha256", "")) != 64
        ):
            raise ValueError("Incomplete original-source evidence")
        if urlparse(r["source_url"]).scheme != "https":
            raise ValueError("Source must use HTTPS")
    series = {(r["country"], r["series_id"]) for r in rows}
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    found = set()
    for market in config.get("markets", []):
        for dimension in market.get("dimensions", {}).values():
            for indicator in dimension.get("indicators", []):
                key = (market["code"], indicator.get("series_id"))
                if key not in series:
                    continue
                selected = sorted(
                    (r for r in rows if (r["country"], r["series_id"]) == key),
                    key=lambda r: r["period"],
                )[-12:]
                latest = selected[-1]
                indicator.update(
                    display=f"{latest['value']:g} {latest['unit']}",
                    period=latest["period"],
                    source=latest["source"],
                    source_url=latest["source_url"],
                    description=latest["definition"],
                    history_12m=[
                        dict(
                            period=r["period"],
                            value=r["value"],
                            source_url=r["source_url"],
                        )
                        for r in selected
                    ],
                )
                found.add(key)
    if found != series:
        raise ValueError("Reviewed series not uniquely mapped to configuration")
    originals = []
    # One country per file makes the data replacement transactional.
    countries = {r["country"] for r in rows}
    if len(countries) != 1:
        raise ValueError("Use one country per reviewed evidence file")
    country = next(iter(countries))
    with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
        for _, sid in sorted(series):
            originals.extend(
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM macro_release_vintages WHERE series_id=?", (sid,)
                )
            )
        archive = ROOT / "data/audits" / ("superseded_" + path.stem + ".json")
        if not archive.exists():
            archive.write_text(
                json.dumps(
                    dict(
                        reason="Replaced by reviewed primary source with explicit measure, period, unit and version",
                        evidence=str(path.relative_to(ROOT)),
                        old_rows=originals,
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
        for _, sid in series:
            conn.execute("DELETE FROM macro_release_vintages WHERE series_id=?", (sid,))
        for r in rows:
            conn.execute(
                "INSERT INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    r["series_id"],
                    r["period"],
                    r["release_vintage"],
                    r["value"],
                    r["unit"],
                    r["source"],
                    r["source_url"],
                    utc_now(),
                ),
            )
    MACRO_DETAIL_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(replaced=len(originals), verified=len(rows))


if __name__ == "__main__":
    import sys

    print(apply(sys.argv[1]))
