"""Replace invented October CPI values with officially documented missingness."""

import hashlib
import json

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    baseline = ROOT / "data/audits/unverified_106_baseline_20260927.json"
    if not baseline.exists():
        from backend.validation.data_audit import build_data_quality_report

        baseline.write_text(
            json.dumps(
                {
                    "rows": [
                        r
                        for r in build_data_quality_report()["observation_inventory"]
                        if r["status"] != "verified"
                    ]
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
    proofs = []
    old = []
    with connect(COUNTRY_DIR / "market_us.sqlite3") as c:
        for sid, code in [
            ("CPI_US_ALL", "CUUR0000SA0"),
            ("CPI_US_CORE", "CUUR0000SA0L1E"),
        ]:
            path = ROOT / f"data/official_sources/bls_{code}_20260927.json"
            raw = path.read_bytes()
            p = json.loads(raw)
            assert (
                p["status"] == "REQUEST_SUCCEEDED"
                and len(p["Results"]["series"]) == 1
                and p["Results"]["series"][0]["seriesID"] == code
            )
            points = [
                r
                for r in p["Results"]["series"][0]["data"]
                if r["year"] == "2025" and r["period"] == "M10"
            ]
            assert len(points) == 1
            point = points[0]
            assert point["value"] == "-" and any(
                f.get("code") == "X"
                and f.get("text")
                == "Data unavailable due to the 2025 lapse in appropriations"
                for f in point["footnotes"]
            )
            for record in c.execute(
                "SELECT * FROM macro_release_vintages WHERE series_id=? AND reference_period=?",
                (sid, "2025-10"),
            ).fetchall():
                r = dict(record)
                old.append(r)
                proofs.append(
                    dict(
                        country="US",
                        series_id=sid,
                        period="2025-10",
                        release_vintage=r["release_vintage"],
                        value=None,
                        unit=r["unit"],
                        source="BLS official missing observation",
                        source_url="https://api.bls.gov/publicAPI/v2/timeseries/data/"
                        + code,
                        official_series_id=code,
                        official_period="M10",
                        reason="BLS API 對 2025-10 回傳缺值「-」，註腳 X：政府撥款中斷造成資料不可得；已撤回原有數字，未補值。",
                        source_artifact=str(path.relative_to(ROOT)),
                        response_sha256=hashlib.sha256(raw).hexdigest(),
                        verified_at="2026-09-27",
                        reference_url="https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm",
                    )
                )
        archive = ROOT / "data/audits/corrected_official_cpi_missing_20260927.json"
        if not archive.exists():
            archive.write_text(
                json.dumps(
                    {
                        "reason": "Official API confirms missingness, not a measured number",
                        "old_rows": old,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
        for r in proofs:
            c.execute(
                "UPDATE macro_release_vintages SET value=NULL,source=?,source_url=?,received_at=? WHERE series_id=? AND reference_period=? AND release_vintage=?",
                (
                    r["source"],
                    r["source_url"],
                    utc_now(),
                    r["series_id"],
                    r["period"],
                    r["release_vintage"],
                ),
            )
    (
        ROOT / "data/official_sources/official_missing_observations_20260927.json"
    ).write_text(
        json.dumps({"observations": proofs}, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        {
            "official_missing_records": len(proofs),
            "invented_values_withdrawn": sum(r["value"] is not None for r in old),
        }
    )


if __name__ == "__main__":
    run()
