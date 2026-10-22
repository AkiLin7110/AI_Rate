"""Reparse every retained verified ECB HTML source after speaker/Q&A fixes."""

import json

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now
from scripts.source_review.verify_european_speech_sources import DESTINATION, extract


def run():
    evidence = json.loads(DESTINATION.read_text())
    changed = []
    failures = []
    checked = 0
    with connect(COUNTRY_DIR / "market_ea.sqlite3") as c:
        for r in evidence["reviews"]:
            if (
                r["bank"] != "ECB"
                or r["status"] != "verified_excerpt"
                or not r["check"]["local_source_path"].endswith(".html")
            ):
                continue
            checked += 1
            old = r["check"]
            try:
                new = extract(
                    (ROOT / old["local_source_path"]).read_bytes(),
                    old["source_url"],
                    "ECB",
                )
            except Exception as exc:
                failures.append(
                    dict(id=r["id"], source_url=r["source_url"], reason=str(exc))
                )
                continue
            new["local_source_path"] = old["local_source_path"]
            if any(old[k] != new[k] for k in ["speaker", "summary", "date", "title"]):
                changed.append(
                    dict(
                        id=r["id"],
                        source_url=r["source_url"],
                        old_check=old,
                        new_check=new,
                    )
                )
                r["check"] = new
                c.execute(
                    "UPDATE central_bank_communications SET published_date=?,official_name=?,title=?,summary=?,signal='unclassified',stance_score=0,trigger_reason='',macro_context_json='[]',reaction_weights_json='{}',updated_at=? WHERE id=?",
                    (
                        new["date"],
                        new["speaker"],
                        new["title"],
                        new["summary"],
                        utc_now(),
                        r["id"],
                    ),
                )
        DESTINATION.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        )
    report = dict(
        checked=checked, corrected=len(changed), changes=changed, failures=failures
    )
    (ROOT / "data/audits/ecb_html_revalidation_20260927.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    return dict(checked=checked, corrected=len(changed), failures=failures)


if __name__ == "__main__":
    print(run())
