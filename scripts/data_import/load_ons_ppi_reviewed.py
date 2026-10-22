"""Apply exact output annual rates in the reviewed ONS August 2026 bulletin table."""
import csv
import hashlib
import io
import json
from datetime import datetime, timezone

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)

SOURCE='https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/producerpriceinflation/august2026'

def parse(content):
    records=list(csv.reader(io.StringIO(content.decode('utf-8-sig'))))
    if (records[0] != ['Table 1: PPI values and inflation rates']
            or records[1] != ['UK, August 2025 to August 2026']
            or records[3][5] != 'All manufactured products (GB7S)'
            or records[4][7].replace('\n',' ') != 'Annual inflation rate (%)'):
        raise ValueError('Unexpected ONS output PPI table definition')
    months={'Aug':8,'Sept':9,'Oct':10,'Nov':11,'Dec':12,'Jan':1,'Feb':2,'Mar':3,'Apr':4,'May':5,'June':6,'July':7}
    rows=[];year=None
    for record in records[5:]:
        if len(record)!=8 or record[1] not in months:continue
        if record[0]:year=int(record[0])
        if year is None:raise ValueError('Missing PPI year')
        period=f'{year}-{months[record[1]]:02d}'
        rows.append(dict(country='UK',series_id='PPI_UK_OUTPUT',period=period,release_vintage='2026-09-16',
            value=float(record[7]),unit='% y/y',source='ONS output PPI bulletin Table 1',source_url=SOURCE,
            definition='All manufactured products (GB7S); annual factory-gate inflation',
            provisional=period in {'2026-07','2026-08'},response_sha256=hashlib.sha256(content).hexdigest()))
    if len(rows)!=13 or rows[-1]['period']!='2026-08':raise ValueError('Incomplete PPI history')
    return rows


def apply():
    content=(ROOT/'data/official_sources/ons_ppi_august2026.csv').read_bytes();rows=parse(content)
    config=json.loads(MACRO_DETAIL_PATH.read_text());count=0
    for market in config.get('markets',[]):
        for dimension in market.get('dimensions',{}).values():
            for indicator in dimension.get('indicators',[]):
                if indicator.get('series_id')=='PPI_UK_OUTPUT':
                    indicator.update(display='3.7% y/y',period='2026-08',source=rows[-1]['source'],source_url=SOURCE,
                        history_12m=[dict(period=row['period'],value=row['value'],source_url=SOURCE) for row in rows[-12:]]);count+=1
    if count!=1:raise ValueError('Expected one configured PPI indicator')
    with connect(COUNTRY_DIR/'market_uk.sqlite3') as conn:
        prior=[dict(row) for row in conn.execute("SELECT * FROM macro_release_vintages WHERE series_id='PPI_UK_OUTPUT'")]
        archive=ROOT/'data/audits/replaced_uk_ppi_20260927.json'
        if not archive.exists():archive.write_text(json.dumps(dict(reason='Old JVZ7 link points to discontinued 2020 index, not annual rate',old_rows=prior),indent=2)+'\n')
        conn.execute("DELETE FROM macro_release_vintages WHERE series_id='PPI_UK_OUTPUT'")
        for row in rows:
            conn.execute('INSERT INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)',
                (row['series_id'],row['period'],row['release_vintage'],row['value'],row['unit'],row['source'],row['source_url'],utc_now()))
        (ROOT/'data/official_sources/ons_ppi_reviewed_20260927.json').write_text(json.dumps(dict(
            source_name='Office for National Statistics',captured_at=datetime.now(timezone.utc).isoformat(),
            observations=rows),indent=2)+'\n')
    MACRO_DETAIL_PATH.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    return dict(replaced=len(prior),verified=len(rows))

if __name__=='__main__':print(apply())
