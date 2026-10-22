"""Capture final September values from the publisher's dated final-results heading."""

import hashlib
import json
import re

import lxml.html

from backend.storage.sqlite_store import ROOT
from scripts.maintenance.update_reviewed_observations import apply


def parse(raw):
    doc = lxml.html.fromstring(raw)
    text = " ".join(doc.text_content().split())
    if (
        "Final Results for September 2026" not in text
        or "Next data release: Friday, October 09, 2026 for Preliminary October data"
        not in text
    ):
        raise ValueError("Wrong survey period/publication version")
    specs = [
        (
            "UMICH_1Y_INFL",
            r"Year-ahead inflation expectations jumped from 4\.0% last month to (\d+\.\d+)% this month",
            "next year",
        ),
        (
            "UMICH_5Y_INFL",
            r"Long-run inflation expectations ticked up to (\d+\.\d+)%, ending three consecutive months",
            "next 5 years",
        ),
    ]
    out = []
    for sid, pattern, horizon in specs:
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            raise ValueError("Ambiguous expected-inflation sentence")
        out.append(
            dict(
                country="US",
                series_id=sid,
                period="2026-09",
                release_vintage="2026-09-27",
                value=float(matches[0].group(1)),
                unit="% expected inflation, median",
                source="University of Michigan Surveys of Consumers September final results",
                source_url="https://www.sca.isr.umich.edu/",
                definition="Final Results for September 2026；expected price change "
                + horizon
                + "；與原官方 Table "
                + ("32" if sid == "UMICH_1Y_INFL" else "33")
                + " 月度全體受訪者預期口徑銜接；不是2026年內合併樣本中位數。官網原句："
                + matches[0].group(0),
                response_sha256=hashlib.sha256(raw).hexdigest(),
                verified_at="2026-09-27",
                version_label="官網最終結果取得日",
                usage_scope="Organisation internal use; external distribution requires express written consent",
            )
        )
    return out


if __name__ == "__main__":
    folder = ROOT / "data/official_sources"
    new = parse((folder / "umich_september_final_20260927.html").read_bytes())
    old = json.loads((folder / "reviewed_numeric_umich_20260927.json").read_text())[
        "observations"
    ]
    p = folder / "reviewed_numeric_umich_latest_final_20260927.json"
    p.write_text(
        json.dumps(
            dict(
                source_name="University of Michigan Surveys of Consumers",
                observations=old + new,
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(apply(p))
