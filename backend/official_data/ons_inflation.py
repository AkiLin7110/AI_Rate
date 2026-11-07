"""Exact ONS annual inflation series, with definition and vintage validation."""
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

SERIES={
 'CPI_UK':('D7G7','CPI ANNUAL RATE 00: ALL ITEMS 2015=100'),
 'CPIH_UK':('L55O','CPIH ANNUAL RATE 00: ALL ITEMS 2015=100'),
 'CPI_UK_CORE':('DKO8','CPI 12mth: Excluding Energy, food, alcoholic beverages & tobacco 2015=100'),
 'CPI_UK_SERVICES':('D7NN','CPI ANNUAL RATE: Services 2015=100'),
}
DESTINATION=ROOT/'data/official_sources/ons_inflation_latest.json'

def parse(content, local_id):
    code,title=SERIES[local_id]
    records=list(csv.reader(io.StringIO(content.decode('utf-8-sig'))));meta=dict(records[:8])
    if meta.get('CDID')!=code or meta.get('Title')!=title or meta.get('Unit')!='%' or meta.get('Source dataset ID')!='MM23':
        raise ValueError('ONS definition does not match expected annual series')
    vintage=datetime.strptime(meta['Release date'],'%d-%m-%Y').date().isoformat();rows=[]
    for record in records[8:]:
        if len(record)!=2:continue
        try:period=datetime.strptime(record[0],'%Y %b').strftime('%Y-%m')
        except ValueError:continue
        if period<'2025-08':continue
        rows.append(dict(country='UK',series_id=local_id,period=period,release_vintage=vintage,
            value=float(record[1]),unit='% y/y',source=f'ONS {code}',
            source_url=f'https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/{code.lower()}/mm23',
            ons_series_id=code,definition=title,response_sha256=hashlib.sha256(content).hexdigest()))
    if len(rows)<13 or len({row['period'] for row in rows})!=len(rows):raise ValueError('Incomplete ONS history')
    return rows

def capture(cached=False):
    rows=[]
    raw_sources=[]
    for local_id,(code,_) in SERIES.items():
        if cached:content=(ROOT/f'data/official_sources/ons_{code.lower()}_20260927.csv').read_bytes()
        else:
            response=requests.get('https://www.ons.gov.uk/generator',params={'format':'csv','uri':f'/economy/inflationandpriceindices/timeseries/{code.lower()}/mm23'},timeout=25)
            response.raise_for_status();content=response.content
        rows.extend(parse(content,local_id))
        raw_sources.append((ROOT/f'data/official_sources/ons_{code.lower()}_{hashlib.sha256(content).hexdigest()}.csv',content))
    config=json.loads(MACRO_DETAIL_PATH.read_text());count=0
    for market in config.get('markets',[]):
        for dimension in market.get('dimensions',{}).values():
            for indicator in dimension.get('indicators',[]):
                sid=indicator.get('series_id')
                if sid not in SERIES:continue
                selected=sorted((r for r in rows if r['series_id']==sid),key=lambda r:r['period'])[-12:];latest=selected[-1]
                indicator.update(display=f"{latest['value']:g}% y/y",period=latest['period'],source=latest['source'],source_url=latest['source_url'],
                    history_12m=[dict(period=r['period'],value=r['value'],source_url=r['source_url']) for r in selected]);count+=1
    if count!=4:raise ValueError('Expected four configured ONS indicators')
    # Retain each exact response before publishing observations that cite it.
    for path,content in raw_sources:
        path.write_bytes(content)
    with connect(COUNTRY_DIR/'market_uk.sqlite3') as conn:
        prior=[dict(r) for r in conn.execute('SELECT * FROM macro_release_vintages WHERE series_id IN (?,?,?,?)',tuple(SERIES))]
        archive=ROOT/'data/audits/replaced_uk_inflation_20260927.json'
        if not archive.exists():archive.write_text(json.dumps(dict(reason='Consolidated current ONS exact annual series edition',old_rows=prior),ensure_ascii=False,indent=2)+'\n')
        conn.execute('DELETE FROM macro_release_vintages WHERE series_id IN (?,?,?,?)',tuple(SERIES))
        for r in rows:
            conn.execute('INSERT INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)',
                (r['series_id'],r['period'],r['release_vintage'],r['value'],r['unit'],r['source'],r['source_url'],utc_now()))
        DESTINATION.write_text(json.dumps(dict(source_name='Office for National Statistics',captured_at=datetime.now(timezone.utc).isoformat(),observations=rows),indent=2)+'\n')
    MACRO_DETAIL_PATH.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    return dict(replaced=len(prior),verified=len(rows))

if __name__=='__main__':print(capture())
