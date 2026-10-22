"""Reproduce annual inflation changes from exact BLS unadjusted index pairs."""
import hashlib
import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

import requests

from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)
from backend.validation.evidence_store import retain_response

BASE='https://api.bls.gov/publicAPI/v2/timeseries/data/'
SERIES={'CPI_US_ALL':'CUUR0000SA0','CPI_US_CORE':'CUUR0000SA0L1E','PPI_US_FINAL':'WPUFD4'}
DESTINATION=ROOT/'data/official_sources/bls_inflation_latest.json'


def parse(payload, local_id, bls_id, vintage, content):
    series=payload.get('Results',{}).get('series',[])
    if payload.get('status')!='REQUEST_SUCCEEDED' or len(series)!=1 or series[0]['seriesID']!=bls_id:
        raise ValueError('Unexpected BLS inflation series')
    levels={f"{row['year']}-{row['period'][1:]}":row for row in series[0]['data']
            if row['period'].startswith('M') and 1<=int(row['period'][1:])<=12}
    rows=[]
    for period,current in sorted(levels.items()):
        if period<'2025-08':continue
        if current['value']=='-':continue
        previous=levels.get(f'{int(period[:4])-1}{period[4:]}')
        if not previous:raise ValueError('Missing prior-year index')
        denominator=Decimal(previous['value'])
        if denominator<=0:raise ValueError('Invalid base index')
        value=((Decimal(current['value'])/denominator-1)*100).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP)
        rows.append(dict(country='US',series_id=local_id,period=period,release_vintage=vintage,
                         value=float(value),unit='% y/y',source='BLS NSA index annual change',source_url=BASE+bls_id,
                         bls_series_id=bls_id,current_index=current['value'],prior_year_index=previous['value'],
                         calculation='(current NSA index / same-month prior-year NSA index - 1) * 100; rounded to 0.1',
                         footnotes=current.get('footnotes',[]),response_sha256=hashlib.sha256(content).hexdigest()))
    if len(rows)<12:raise ValueError('Incomplete BLS inflation history')
    return rows


def capture(cached=False, series_ids=None):
    selected_series=dict(SERIES) if series_ids is None else {sid:SERIES[sid] for sid in series_ids}
    if not selected_series:raise ValueError('No BLS series selected')
    captured=datetime.now(ZoneInfo('Asia/Taipei')).isoformat();rows=[]
    previous_evidence=json.loads(DESTINATION.read_text()) if DESTINATION.exists() else {}
    for local_id,bls_id in selected_series.items():
        if cached:
            content=(ROOT/f'data/official_sources/bls_{bls_id}_20260927.json').read_bytes()
            payload=json.loads(content)
        else:
            response=requests.get(BASE+bls_id,timeout=25);response.raise_for_status()
            content=response.content;payload=response.json()
            retain_response(response)
        imported=parse(payload,local_id,bls_id,captured[:10],content)
        for row in imported:row['captured_at']=captured
        rows.extend(imported)
    config=json.loads(MACRO_DETAIL_PATH.read_text());changed=0
    for market in config.get('markets',[]):
        for dimension in market.get('dimensions',{}).values():
            for indicator in dimension.get('indicators',[]):
                sid=indicator.get('series_id')
                if sid not in selected_series:continue
                selected=sorted((row for row in rows if row['series_id']==sid),key=lambda row:row['period'])[-12:]
                latest=selected[-1];indicator.update(display=f"{latest['value']:g}% y/y",period=latest['period'],
                    source=latest['source'],source_url=latest['source_url'],
                    history_12m=[dict(period=row['period'],value=row['value'],source_url=row['source_url']) for row in selected]);changed+=1
    if changed!=len(selected_series):raise ValueError('Expected all selected configured inflation series')
    # Preserve the previous evidence edition and unrelated (e.g. PPI) rows.
    if previous_evidence:
        previous_bytes=DESTINATION.read_bytes()
        evidence_archive=DESTINATION.parent/('bls_inflation_archive_'+hashlib.sha256(previous_bytes).hexdigest()+'.json')
        if not evidence_archive.exists():evidence_archive.write_bytes(previous_bytes)
    retained=[{**row,'captured_at':row.get('captured_at',previous_evidence.get('captured_at',row['release_vintage']))}
              for row in previous_evidence.get('observations',[]) if row['series_id'] not in selected_series]
    placeholders=','.join('?' for _ in selected_series)
    with connect(COUNTRY_DIR/'market_us.sqlite3') as conn:
        prior=[dict(row) for row in conn.execute(f'SELECT * FROM macro_release_vintages WHERE series_id IN ({placeholders})',tuple(selected_series))]
        archive=ROOT/('data/audits/us_inflation_before_'+captured[:10].replace('-','')+'.json')
        if not archive.exists():archive.write_text(json.dumps(dict(reason='Exact BLS NSA index pairs, current API edition',old_rows=prior),indent=2)+'\n')
        for row in rows:
            conn.execute('INSERT OR REPLACE INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)',
                (row['series_id'],row['period'],row['release_vintage'],row['value'],row['unit'],row['source'],row['source_url'],utc_now()))
        DESTINATION.write_text(json.dumps(dict(source_name='U.S. Bureau of Labor Statistics',captured_at=captured,
            version_type='Current API edition captured on date; not original release date',
            method_source='https://www.bls.gov/cpi/questions-and-answers.htm',observations=retained+rows),indent=2)+'\n')
    MACRO_DETAIL_PATH.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    return dict(prior_rows_preserved=len(prior),verified=len(rows),series=list(selected_series),captured_at=captured)

if __name__=='__main__':print(capture())
