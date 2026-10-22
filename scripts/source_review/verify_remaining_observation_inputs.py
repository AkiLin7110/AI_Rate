"""Record what primary inputs can and cannot establish; never certify estimates."""

import csv
import hashlib
import json
from collections import Counter

from backend.storage.sqlite_store import ROOT

DIR = ROOT / "data/official_sources"


def coverage(raw):
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    if not rows or set(rows[0]) != {"CASEID", "YYYYMM", "PX1", "WT", "METHOD"}:
        raise ValueError("Unexpected Michigan public microdata schema")
    counts = Counter()
    for row in rows:
        month = row["YYYYMM"]
        if len(month) != 6 or not month.isdigit() or not 1 <= int(month[4:]) <= 12:
            raise ValueError("Invalid survey month")
        if float(row["WT"]) < 0:
            raise ValueError("Invalid survey weight")
        counts[month] += 1
    return dict(
        cases=len(rows),
        first_month=min(counts),
        last_month=max(counts),
        cases_by_month=dict(sorted(counts.items())),
    )


def run():
    files = [
        "umich_microdata_2022_2026_20260927.csv",
        "umich_microdata_codebook_20260927.txt",
        "umich_price_expectations_method_1996_20260927.pdf",
        "bls_supercore_CUUR0000SASLE_20260927.json",
        "bls_supercore_CUUR0000SAH1_20260927.json",
        "bls_relative_importance_web_extract_20260927.json",
    ]
    artifacts = {
        name: dict(
            path=str((DIR / name).relative_to(ROOT)),
            sha256=hashlib.sha256((DIR / name).read_bytes()).hexdigest(),
        )
        for name in files
    }
    micro = coverage((DIR / files[0]).read_bytes())
    missing = {}
    for sid in ["CUUR0000SASLE", "CUUR0000SAH1"]:
        d = json.loads((DIR / f"bls_supercore_{sid}_20260927.json").read_text())
        series = d["Results"]["series"]
        if (
            d["status"] != "REQUEST_SUCCEEDED"
            or len(series) != 1
            or series[0]["seriesID"] != sid
        ):
            raise ValueError("Wrong BLS response identity")
        missing[sid] = [
            dict(period=x["year"] + "-" + x["period"], footnotes=x["footnotes"])
            for x in series[0]["data"]
            if x["value"] == "-"
        ]
    report = dict(
        checked_at="2026-09-27",
        artifacts=artifacts,
        michigan=dict(
            public_microdata=micro,
            source_url="https://sda.umsurvey.org/sda-public/cgi-bin/hsda?harcsda+sca",
            method_url="https://data.sca.isr.umich.edu/fetchdoc.php?docid=75433",
            required_period="2026-01 through 2026-09",
            blocker="Public respondent data end in February 2026; March–September respondents and weights are absent. The official annual Table 32 has no 2026 statistic. Monthly medians cannot reconstruct a pooled median. Method requires directional missing-response imputation and interpolation; public weights are rounded to two decimals. No official current YTD value is certified.",
        ),
        supercore=dict(
            source_url="https://www.bls.gov/cpi/additional-resources/cpi-item-aggregation.htm",
            retrieved_series=["CUUR0000SASLE", "CUUR0000SAH1"],
            missing_inputs=missing,
            blocker="Retrieved official NSA services-ex-energy and shelter indices and annual CPI-U relative importance tables. Original series has no identifiable publisher, formula, seasonal convention or chaining rule. Replacing it with a custom residual would verify a different statistic. October 2025 input indices are explicitly unavailable; no interpolation or substitution is accepted. Original 24 claims remain unverified.",
        ),
    )
    path = ROOT / "data/audits/remaining_observation_primary_inputs_20260927.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    r = run()
    print(r["michigan"]["public_microdata"])
    print(r["supercore"]["missing_inputs"])
