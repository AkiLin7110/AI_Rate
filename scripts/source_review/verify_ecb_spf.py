"""Verify quarterly SPF long-term HICP average point forecasts from ECB SDMX."""

import csv
import hashlib
import io
import json
from decimal import ROUND_HALF_UP, Decimal

from backend.storage.sqlite_store import ROOT
from scripts.maintenance.update_reviewed_observations import apply

URL = "https://data-api.ecb.europa.eu/service/data/SPF/Q.U2.HICP.POINT.LT.Q.AVG?startPeriod=2024-Q1&format=csvdata"


def parse(content):
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    out = []
    for r in rows:
        expected = {
            "KEY": "SPF.Q.U2.HICP.POINT.LT.Q.AVG",
            "FREQ": "Q",
            "REF_AREA": "U2",
            "FCT_TOPIC": "HICP",
            "FCT_BREAKDOWN": "POINT",
            "FCT_HORIZON": "LT",
            "FCT_SOURCE": "AVG",
            "UNIT": "PCPA",
            "UNIT_MULT": "0",
            "DECIMALS": "2",
        }
        if any(r[k] != v for k, v in expected.items()):
            raise ValueError("Unexpected SPF country/measure/horizon/unit")
        out.append(
            dict(
                country="EA",
                series_id="ECB_SPF_LONG_TERM",
                period=r["TIME_PERIOD"].replace("-Q", "Q"),
                release_vintage="2026-09-27",
                value=float(
                    Decimal(r["OBS_VALUE"]).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
                unit="% HICP expected y/y, long-term mean",
                source="ECB SPF SDMX",
                source_url=URL,
                definition=r["TITLE_COMPL"] + "; rounded to official DECIMALS=2",
                original_value=r["OBS_VALUE"],
                response_sha256=hashlib.sha256(content).hexdigest(),
                verified_at="2026-09-27",
                version_label="API 版本取得日",
            )
        )
    if len(out) != 11 or out[-1]["period"] != "2026Q3":
        raise ValueError("Incomplete reviewed SPF vintage")
    return out


if __name__ == "__main__":
    rows = parse((ROOT / "data/official_sources/ecb_spf_20260927.csv").read_bytes())
    p = ROOT / "data/official_sources/reviewed_numeric_ecb_spf_20260927.json"
    p.write_text(
        json.dumps(
            dict(source_name="European Central Bank", observations=rows), indent=2
        )
        + "\n"
    )
    print(apply(p))
