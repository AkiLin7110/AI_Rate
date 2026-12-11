"""Capture and replay primary-source proofs for missing policy heatmap inputs.

Original responses and reviewed manifests stay in the local evidence store. Older
release vintages are retained; native-frequency observations never replace YTD.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from backend.official_data import ecfin_sentiment, heatmap_eurostat, heatmap_ons
from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def validate_reviewed_evidence(evidence: dict) -> list[dict]:
    """Reproduce every reviewed field from the retained response, without network."""
    if evidence.get("schema_version") != 1:
        raise ValueError("Unsupported heatmap evidence schema")
    as_of = date.fromisoformat(evidence["as_of"])
    rows = evidence["observations"]
    if not rows:
        raise ValueError("Empty heatmap evidence")
    groups = defaultdict(list)
    keys = set()
    for row in rows:
        key = (row["country"], row["series_id"], row["period"], row["release_vintage"])
        if key in keys:
            raise ValueError("Duplicate heatmap observation")
        keys.add(key)
        groups[(row["series_id"], row["source_url"], row["source_artifact"])].append(
            row
        )
    folder = (ROOT / "data/official_sources").resolve()
    for (series_id, url, artifact), observations in groups.items():
        path = (ROOT / artifact).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            raise ValueError(
                "Heatmap primary artifact missing or outside evidence store"
            )
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if any(row["response_sha256"] != digest for row in observations):
            raise ValueError("Heatmap primary artifact digest mismatch")
        decoder = (
            heatmap_ons.decode
            if series_id.startswith("UK_")
            else heatmap_eurostat.decode
        )
        replayed = decoder(content, series_id, url, as_of)
        reviewed = [
            {k: v for k, v in row.items() if k != "source_artifact"}
            for row in observations
        ]
        if sorted(replayed, key=lambda r: r["period"]) != sorted(
            reviewed, key=lambda r: r["period"]
        ):
            raise ValueError(
                f"Heatmap reviewed fields disagree with primary response: {series_id}"
            )
    return rows


def publish(rows: list[dict], as_of: date, capture_id: str) -> dict:
    """Publish validated per-country proofs and append/upsert their exact vintages."""
    evidence = {"schema_version": 1, "as_of": as_of.isoformat(), "observations": rows}
    validate_reviewed_evidence(evidence)
    sources = ROOT / "data/official_sources"
    audits = ROOT / "data/audits"
    audits.mkdir(parents=True, exist_ok=True)
    by_country = defaultdict(list)
    for row in rows:
        by_country[row["country"]].append(row)
    manifests = []
    for country, selected in sorted(by_country.items()):
        with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = []
            for row in selected:
                old = conn.execute(
                    "SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period=? AND release_vintage=?",
                    (row["series_id"], row["period"], row["release_vintage"]),
                ).fetchone()
                if old:
                    prior.append(dict(old))
            archive = audits / f"heatmap_before_{capture_id}_{country.lower()}.json"
            archive.write_text(
                json.dumps(
                    {"country": country, "old_rows": prior},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            # Proofs precede visibility in the database. No destructive deletion.
            manifest = (
                sources
                / f"reviewed_numeric_heatmap_{capture_id}_{country.lower()}.json"
            )
            payload = {**evidence, "captured_at": utc_now(), "observations": selected}
            temporary = manifest.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            )
            temporary.replace(manifest)
            conn.executemany(
                """INSERT INTO macro_release_vintages
                (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(series_id,reference_period,release_vintage)
                DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source,
                source_url=excluded.source_url,received_at=excluded.received_at""",
                [
                    (
                        r["series_id"],
                        r["period"],
                        r["release_vintage"],
                        r["value"],
                        r["unit"],
                        r["source"],
                        r["source_url"],
                        utc_now(),
                    )
                    for r in selected
                ],
            )
            manifests.append(str(manifest.relative_to(ROOT)))
    return {
        "observations": len(rows),
        "series": len({(r["country"], r["series_id"]) for r in rows}),
        "manifests": manifests,
    }


def verify_esi() -> int:
    """Independently replay the existing official workbook parser against its proof."""
    evidence = json.loads(ecfin_sentiment.DESTINATION.read_text())
    rows = evidence["observations"]
    digests = {r["response_sha256"] for r in rows}
    urls = {r["source_url"] for r in rows}
    if len(digests) != 1 or len(urls) != 1:
        raise ValueError("Ambiguous ESI workbook evidence")
    digest, url = next(iter(digests)), next(iter(urls))
    artifacts = [
        p
        for p in (ROOT / "data/official_sources").glob(f"raw_{digest}.*")
        if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == digest
    ]
    if not artifacts or ecfin_sentiment.parse(artifacts[0].read_bytes(), url) != rows:
        raise ValueError("ESI proof does not reproduce official workbook cells")
    return len(rows)


def capture(as_of: date | None = None, progress=print) -> dict:
    as_of = as_of or datetime.now(ZoneInfo("Asia/Taipei")).date()
    capture_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    rows, failures = [], []
    for importer in (heatmap_ons, heatmap_eurostat):
        captured, failed = importer.capture(as_of, progress)
        rows.extend(captured)
        failures.extend(failed)
    result = (
        publish(rows, as_of, capture_id)
        if rows
        else {"observations": 0, "series": 0, "manifests": []}
    )
    try:
        ecfin_sentiment.capture()
        result["verified_esi_observations"] = verify_esi()
    except Exception as exc:
        failures.append({"series_id": "ECFIN_ESI", "reason": str(exc)})
    result.update(as_of=as_of.isoformat(), failures=failures)
    report = ROOT / "data/audits" / f"heatmap_capture_{capture_id}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    result["report"] = str(report)
    return result


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False, indent=2))
