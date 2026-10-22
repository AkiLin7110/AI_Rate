"""Read the published yearly all-household median, not a mean of monthly medians."""

import hashlib

import lxml.html

from backend.storage.sqlite_store import ROOT
from scripts.source_review.verify_eurostat_annual import apply_annual

URL = "https://data.sca.isr.umich.edu/data-archive/mine.php"


def parse(content):
    doc = lxml.html.fromstring(content)
    if (
        len(doc.xpath('//option[@selected and @value="32"]')) != 1
        or len(doc.xpath('//input[@name="qorm" and @checked and @value="Y"]')) != 1
    ):
        raise ValueError("Wrong table or periodicity")
    tables = doc.xpath('//div[contains(@class,"output")]//table')
    if len(tables) != 1:
        raise ValueError("No unique official table")
    lines = tables[0].xpath("./tr")
    headers = [" ".join(n.text_content().split()) for n in lines[0].xpath("./td")]
    if headers.count("Median") != 1 or headers[0] != "Year":
        raise ValueError("Wrong median/year column")
    idx = headers.index("Median")
    rows = []
    for tr in lines[1:]:
        cells = [" ".join(n.text_content().split()) for n in tr.xpath("./td")]
        if len(cells) != len(headers):
            raise ValueError("Ambiguous table row")
        year = cells[0]
        if year not in {"2022", "2023", "2024", "2025"}:
            continue
        rows.append(
            dict(
                country="US",
                series_id="MACRO_US_SURVEYS_HEADLINE",
                period=year,
                release_vintage="2026-09-27",
                value=float(cells[idx]),
                unit="% one-year inflation expected, annual median",
                source="University of Michigan Surveys of Consumers Table 32",
                source_url=URL,
                definition="Official annual all-household median expected price change over next 12 months; Table 32, Yearly, Median; not arithmetic average of monthly medians; POST table=32, year=2022, qorm=Y, order=asc, format=View Below",
                response_sha256=hashlib.sha256(content).hexdigest(),
                verified_at="2026-09-27",
                version_label="官方年表版本取得日",
                source_attribution="Copyright University of Michigan Surveys of Consumers; internal organisation use under published usage agreement",
            )
        )
    if len(rows) != 4:
        raise ValueError("Incomplete annual table")
    return rows


if __name__ == "__main__":
    print(
        apply_annual(
            [
                (
                    "US",
                    "surveys",
                    parse(
                        (
                            ROOT / "data/official_sources/umich_annual32_20260927.html"
                        ).read_bytes()
                    ),
                )
            ]
        )
    )
