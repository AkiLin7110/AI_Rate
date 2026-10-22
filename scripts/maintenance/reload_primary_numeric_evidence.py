"""Re-open core official sources, retain raw bytes and retire superseded API editions."""

import importlib
import json

from backend.storage.sqlite_store import COUNTRY_DIR, ROOT, connect, utc_now


def run():
    archive = ROOT / "data/audits/reverified_core_prior_20260927.json"
    previous = json.loads(archive.read_text()) if archive.exists() else {"groups": []}
    done = {r["module"] for r in previous["groups"]}
    out = []
    for name in [
        "import_bls_official",
        "import_eurostat_official",
        "import_eurostat_hicp_official",
        "import_ons_core_official",
        "import_us_core_official",
    ]:
        module = importlib.import_module(
            "scripts.data_import." + name.replace("import_", "load_", 1)
        )
        old = json.loads(module.DESTINATION.read_text())
        series = {(r["country"], r["series_id"]) for r in old["observations"]}
        prior = []
        for country, sid in sorted(series):
            with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as c:
                prior.extend(
                    dict(r, country=country)
                    for r in c.execute(
                        "SELECT * FROM macro_release_vintages WHERE series_id=?", (sid,)
                    )
                )
        if name not in done:
            previous["groups"].append(
                dict(module=name, old_evidence=old, old_database_rows=prior)
            )
            archive.write_text(
                json.dumps(previous, ensure_ascii=False, indent=2) + "\n"
            )
            done.add(name)
        try:
            result = module.capture()
            new = json.loads(module.DESTINATION.read_text())
            if {(r["country"], r["series_id"]) for r in new["observations"]} != series:
                raise ValueError("Unexpected series set after source check")
            for country in sorted({c for c, s in series}):
                with connect(COUNTRY_DIR / f"market_{country.lower()}.sqlite3") as c:
                    for _, sid in sorted(k for k in series if k[0] == country):
                        c.execute(
                            "DELETE FROM macro_release_vintages WHERE series_id=?",
                            (sid,),
                        )
                    for r in new["observations"]:
                        if r["country"] != country:
                            continue
                        c.execute(
                            "INSERT INTO macro_release_vintages(series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)",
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
            out.append(dict(module=name, status="reverified", result=result))
        except Exception as e:
            out.append(
                dict(module=name, status="blocked", reason=f"{type(e).__name__}: {e}")
            )
        print(json.dumps(out[-1], ensure_ascii=False), flush=True)
    (ROOT / "data/audits/core_source_reverification_20260927.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    )
    return out


if __name__ == "__main__":
    run()
