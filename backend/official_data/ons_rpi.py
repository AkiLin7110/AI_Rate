"""Capture the exact ONS CZBH monthly RPI annual growth series."""
import csv
import hashlib
import io
import json
from datetime import datetime, timezone

import requests

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)
from backend.validation.evidence_store import retain_response

URL = 'https://www.ons.gov.uk/generator?format=csv&uri=%2Feconomy%2Finflationandpriceindices%2Ftimeseries%2Fczbh%2Fmm23'
DESTINATION = ROOT / 'data/official_sources/ons_rpi_latest.json'


def parse(content):
    records = list(csv.reader(io.StringIO(content.decode('utf-8-sig'))))
    metadata = dict(row for row in records[:8] if len(row) == 2)
    if (metadata.get('CDID') != 'CZBH' or metadata.get('Source dataset ID') != 'MM23'
            or metadata.get('Unit') != '%' or metadata.get('Title') !=
            'RPI All Items: Percentage change over 12 months: Jan 1987=100'):
        raise ValueError('Unexpected ONS RPI definition')
    vintage = datetime.strptime(metadata['Release date'], '%d-%m-%Y').date().isoformat()
    rows = []
    for row in records[8:]:
        if len(row) != 2:
            continue
        try:
            period = datetime.strptime(row[0], '%Y %b').strftime('%Y-%m')
        except ValueError:
            continue
        if period < '2025-08':
            continue
        rows.append(dict(country='UK', series_id='RPI_UK', period=period,
                         release_vintage=vintage, value=float(row[1]), unit='% y/y',
                         source='ONS CZBH', source_url=URL, response_sha256=hashlib.sha256(content).hexdigest()))
    if len(rows) < 13:
        raise ValueError('Incomplete ONS RPI history')
    return rows


def capture():
    response = requests.get(URL, timeout=25)
    response.raise_for_status()
    rows = parse(response.content)
    retain_response(response)
    evidence = dict(source_name='Office for National Statistics',
                    captured_at=datetime.now(timezone.utc).isoformat(), observations=rows)
    config = json.loads(MACRO_DETAIL_PATH.read_text())
    selected = sorted(rows, key=lambda row: row['period'])[-12:]
    changed = 0
    for market in config.get('markets', []):
        for dimension in market.get('dimensions', {}).values():
            for indicator in dimension.get('indicators', []):
                if indicator.get('series_id') == 'RPI_UK':
                    latest = selected[-1]
                    indicator.update(display=f"{latest['value']:g}% y/y", period=latest['period'],
                                     source='ONS CZBH', source_url=URL,
                                     history_12m=[dict(period=row['period'],value=row['value'],source_url=URL) for row in selected])
                    changed += 1
    if changed != 1:
        raise ValueError('Expected one configured RPI indicator')
    with connect(COUNTRY_DIR / 'market_uk.sqlite3') as conn:
        prior = [dict(row) for row in conn.execute("SELECT * FROM macro_release_vintages WHERE series_id='RPI_UK'")]
        archive = ROOT / 'data/audits/replaced_uk_rpi_20260927.json'
        if not archive.exists():
            archive.write_text(json.dumps(dict(reason='Replaced with exact ONS CZBH published version', old_rows=prior), indent=2)+'\n')
        conn.execute("DELETE FROM macro_release_vintages WHERE series_id='RPI_UK'")
        for row in rows:
            conn.execute('INSERT INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)',
                         (row['series_id'],row['period'],row['release_vintage'],row['value'],row['unit'],row['source'],row['source_url'],utc_now()))
        DESTINATION.write_text(json.dumps(evidence, indent=2)+'\n')
    MACRO_DETAIL_PATH.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    return {'replaced':len(prior),'verified':len(rows)}

if __name__ == '__main__':
    print(capture())
