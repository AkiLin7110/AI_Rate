"""Import dated official forecast tables without replacing earlier releases.

Add a release to config/central_bank_forecast_sources.json and run with --fetch.
Without --fetch the importer uses saved HTML only. Output is derived data.
"""

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlparse

from backend.settings import ROOT
from backend.validation.official_downloads import fetch_official_document

DOMAINS = {
    "FED": "www.federalreserve.gov",
    "BOE": "www.bankofengland.co.uk",
    "ECB": "www.ecb.europa.eu",
}


class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.rows, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(re.sub(r"\s+", " ", " ".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.rows is not None:
            self.tables.append(self.rows)
            self.rows = None


def numbers(cells):
    result = []
    for cell in cells:
        match = re.match(r"^(-?\d+(?:\.\d+)?)\s*(?:\(|$)", cell.replace("−", "-"))
        if not match:
            raise ValueError(f"Unrecognised numeric cell: {cell!r}")
        result.append(float(match.group(1)))
    return result


def path(
    metric_id, label, category, unit, definition, horizons, cells, status="published"
):
    vals = numbers(cells)
    if len(vals) != len(horizons):
        raise ValueError(f"{metric_id}: mismatched horizons")
    return dict(
        metric_id=metric_id,
        label=label,
        category=category,
        unit=unit,
        definition=definition,
        status=status,
        note="",
        points=[dict(horizon=h, value=v) for h, v in zip(horizons, vals)],
    )


def unavailable(metric_id, label, category, note):
    return dict(
        metric_id=metric_id,
        label=label,
        category=category,
        unit="%",
        definition="",
        status="not_in_source_table",
        note=note,
        points=[],
    )


def fed(release, tables):
    table = next(
        t for t in tables if any(r and r[0] == "Change in real GDP" for r in t)
    )
    horizons = next(
        [c for c in r if re.fullmatch(r"20\d{2}|Longer run", c)]
        for r in table
        if r and r[0] == release["forecast_date"][:4]
    )
    # The table repeats horizons for medians, central tendencies and ranges.
    horizons = horizons[: len(horizons) // 3]
    paths = []
    specs = [
        (
            "gdp",
            "Change in real GDP",
            "實質GDP成長",
            "growth",
            "% Q4/Q4",
            "實質GDP，第4季對上年第4季",
        ),
        (
            "unemployment",
            "Unemployment rate",
            "失業率",
            "employment",
            "%",
            "第4季平均失業率",
        ),
        (
            "headline_inflation",
            "PCE inflation",
            "PCE通膨",
            "inflation",
            "% Q4/Q4",
            "PCE，第4季對上年第4季",
        ),
        (
            "core_inflation",
            "Core PCE inflation",
            "核心PCE通膨",
            "inflation",
            "% Q4/Q4",
            "排除食品與能源，第4季對上年第4季",
        ),
        (
            "policy_rate",
            "Federal funds rate",
            "聯邦基金利率",
            "rates",
            "%",
            "年底目標區間中點；參與者適當政策路徑中位數",
        ),
    ]
    for mid, label, display, cat, unit, definition in specs:
        row = next(r for r in table if r and r[0].startswith(label))
        n = len(horizons) - (1 if mid == "core_inflation" else 0)
        paths.append(
            path(mid, display, cat, unit, definition, horizons[:n], row[1 : 1 + n])
        )
    paths.append(
        unavailable(
            "output_gap",
            "產出缺口",
            "slack",
            "SEP主要預測表未公布產出缺口；不以失業率反推。",
        )
    )
    return [dict(scenario="Participants median", scenario_key="baseline", paths=paths)]


def ecb(release, tables):
    horizons = [str(int(release["forecast_date"][:4]) + i) for i in range(3)]
    specs = [
        (
            "gdp",
            "Real GDP",
            "實質GDP成長",
            "growth",
            "% annual average",
            "年度平均；季調與工作日調整",
        ),
        (
            "unemployment",
            "Unemployment rate",
            "失業率",
            "employment",
            "% annual average",
            "年度平均，占勞動力比例",
        ),
        (
            "headline_inflation",
            "HICP",
            "HICP通膨",
            "inflation",
            "% annual average",
            "年度平均HICP年增率",
        ),
        (
            "core_inflation",
            "HICP excluding energy and food",
            "核心HICP通膨",
            "inflation",
            "% annual average",
            "排除能源與食品，年度平均",
        ),
        (
            "policy_rate",
            "Three-month EURIBOR (percentage per annum)",
            "3M EURIBOR假設",
            "rates",
            "% annual average",
            "市場隱含短期利率技術假設；非ECB存款利率預測",
        ),
    ]
    paths = []
    for mid, label, display, cat, unit, definition in specs:
        # Use detailed tables: previous year's actual + three forecasts + revisions.
        row = next(r for t in tables for r in t if r and r[0] == label and len(r) == 8)
        paths.append(path(mid, display, cat, unit, definition, horizons, row[2:5]))
    paths.append(
        unavailable(
            "output_gap",
            "產出缺口",
            "slack",
            "本次擷取的官方主要表格未列產出缺口；使用官方失業率路徑。",
        )
    )
    return [dict(scenario="Baseline", scenario_key="baseline", paths=paths)]


def boe(release, tables):
    table = next(
        t
        for t in tables
        if any(r and "Excess supply/" in r[0] for r in t)
        and any(r and "CPI inflation" in r[0] for r in t)
    )
    horizons = next(
        [c for c in r if re.fullmatch(r"20\d{2} Q[1-4]", c)]
        for r in table
        if any(re.fullmatch(r"20\d{2} Q[1-4]", c) for c in r)
    )
    scenarios, current = [], None
    for row in table:
        if not row:
            continue
        label = row[0]
        if label in (
            "Scenario A",
            "Scenario B",
            "Scenario C",
            "Central projection",
            "Milder scenario",
            "Adverse scenario",
        ):
            current = dict(
                scenario=label,
                scenario_key="baseline" if label == "Central projection" else label,
                paths=[],
            )
            scenarios.append(current)
        elif current is not None:
            spec = None
            if label.startswith("CPI inflation"):
                spec = (
                    "headline_inflation",
                    "CPI通膨",
                    "inflation",
                    "% y/y",
                    "該季CPI對上年同季",
                )
            elif label.startswith("GDP"):
                spec = (
                    "gdp",
                    "實質GDP成長",
                    "growth",
                    "% y/y",
                    "該季實質GDP對上年同季",
                )
            elif label.startswith("Excess supply/"):
                spec = (
                    "output_gap",
                    "產出缺口",
                    "slack",
                    "% potential GDP",
                    "占潛在GDP比例；負值為供給過剩",
                )
            elif label.startswith("Unemployment rate"):
                spec = (
                    "unemployment",
                    "失業率",
                    "employment",
                    "%",
                    "ILO定義，該季失業率",
                )
            elif label.startswith("Bank Rate"):
                spec = (
                    "policy_rate",
                    "Bank Rate假設",
                    "rates",
                    "%",
                    "15個英國工作日平均市場OIS曲線，季度平均",
                )
            if spec:
                current["paths"].append(
                    path(*spec, horizons, row[1 : 1 + len(horizons)])
                )
    for scenario in scenarios:
        scenario["paths"].append(
            unavailable(
                "core_inflation",
                "核心CPI通膨",
                "inflation",
                "MPR情境摘要表未列核心CPI路徑；保留CPI總體預測供參考。",
            )
        )
        if not any(p["metric_id"] == "policy_rate" for p in scenario["paths"]):
            scenario["paths"].append(
                unavailable(
                    "policy_rate",
                    "Bank Rate假設",
                    "rates",
                    "報告採15個工作日平均市場隱含利率；摘要表未列各期數值。",
                )
            )
    if not scenarios:
        raise ValueError("BoE scenarios not found")
    return scenarios


def import_release(release, html, artifact, digest):
    parsed = Tables()
    parsed.feed(html)
    scenarios = {"FED": fed, "BOE": boe, "ECB": ecb}[release["bank"]](
        release, parsed.tables
    )
    bank = release["bank"]
    assumption = {
        "FED": "各參與者自行判斷的適當貨幣政策路徑。點陣圖為個別路徑的中位數，並非所有參與者共用的一條利率假設，也不是政策承諾。",
        "BOE": "採截止日之前15個英國工作日平均的市場隱含Bank Rate／OIS曲線；不是MPC承諾的利率路徑。",
        "ECB": "採截止日市場定價的3個月EURIBOR技術假設；它不是ECB存款利率，也不是理事會的政策承諾。",
    }[bank]
    for scenario in scenarios:
        if bank == "BOE" and release["forecast_date"] == "2026-04-30":
            assumption += (
                " 4月報告的共同假設於2027年達約4.2%，至2028 Q2約4.0%；未把文字近似值當成完整季度路徑。"
                if scenario is scenarios[0]
                else ""
            )
        if not {
            "core_inflation",
            "gdp",
            "unemployment",
            "output_gap",
            "policy_rate",
        }.issubset({p["metric_id"] for p in scenario["paths"]}):
            raise ValueError("Incomplete forecast schema")
    return dict(
        **release,
        scenarios=scenarios,
        rate_assumption=assumption,
        verified_at=datetime.now(timezone.utc).date().isoformat(),
        source_artifact=artifact,
        sha256=digest,
        publisher={
            "FED": "FOMC參與者",
            "BOE": "BoE／MPC報告",
            "ECB": "ECB／Eurosystem工作人員",
        }[bank],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(
        (ROOT / "config/central_bank_forecast_sources.json").read_text()
    )
    captures = ROOT / "data/official_sources/central_bank_forecasts"
    captures.mkdir(parents=True, exist_ok=True)
    releases = []
    for release in manifest["releases"]:
        url = release["source_url"]
        if urlparse(url).hostname != DOMAINS[release["bank"]] or not url.startswith(
            "https://"
        ):
            raise ValueError("Only the bank's official HTTPS domain is allowed")
        stem = f'{release["bank"].lower()}_{release["forecast_date"]}'
        saved = sorted(captures.glob(stem + "_*.html"))
        if args.fetch:
            content = fetch_official_document(
                url, timeout=45, expected_host=DOMAINS[release["bank"]]
            )
        elif saved:
            content = saved[-1].read_bytes()
        else:
            raise FileNotFoundError(f"No saved official source for {stem}; use --fetch")
        digest = hashlib.sha256(content).hexdigest()
        artifact = captures / f"{stem}_{digest}.html"
        record = import_release(
            release,
            content.decode("utf-8-sig"),
            str(artifact.relative_to(ROOT)),
            digest,
        )
        if not artifact.exists():
            artifact.write_bytes(content)
        releases.append(record)
    target = ROOT / "config/central_bank_forecasts.json"
    # Do not silently discard older releases when the source manifest grows.
    retained = (
        json.loads(target.read_text()).get("releases", []) if target.exists() else []
    )
    by_key = {(r["bank"], r["forecast_date"]): r for r in retained}
    by_key.update({(r["bank"], r["forecast_date"]): r for r in releases})
    result = dict(
        coverage_note=manifest["coverage_note"],
        releases=sorted(by_key.values(), key=lambda r: (r["bank"], r["forecast_date"])),
    )
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"Saved {len(result['releases'])} official forecast releases to {target}")


if __name__ == "__main__":
    main()
