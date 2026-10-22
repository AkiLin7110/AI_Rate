"""Read exact DMP expected-growth columns from the official Excel workbook."""
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from backend.official_data.ecfin_sentiment import NAMESPACE, _cells
from backend.storage.sqlite_store import (
    COUNTRY_DIR,
    MACRO_DETAIL_PATH,
    ROOT,
    connect,
    utc_now,
)

URL='https://www.bankofengland.co.uk/-/media/boe/files/decision-maker-panel-survey/2026/monthly-dmp-data-august-2026.xlsx'
SERIES={
 'BOE_DMP_1Y_CPI':('CPI expectations','E',4,'3 month average','D',3,'1-year ahead expectations','% CPI expected, 3-month mean'),
 'BOE_DMP_WAGE_EXP':('Wage growth','F',2,'3 month average','E',1,'Expected wage growth over the next year (%)','% wage growth expected, 3-month mean'),
 'BOE_DMP_OUTPUT_PRICES':('Price growth','N',4,'3 month average','M',1,'Expected price growth over the next year (%)','% own-price growth expected, 3-month mean'),
}

def parse(content):
    archive=zipfile.ZipFile(io.BytesIO(content))
    shared=ET.fromstring(archive.read('xl/sharedStrings.xml'))
    strings=[''.join(t.text or '' for t in item.findall('.//m:t',NAMESPACE)) for item in shared.findall('m:si',NAMESPACE)]
    book=ET.fromstring(archive.read('xl/workbook.xml'))
    relations=ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
    targets={r.attrib['Id']:r.attrib['Target'] for r in relations}
    sheets={s.attrib['name']:targets[s.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']] for s in book.find('m:sheets',NAMESPACE)}
    output=[]
    for sid,(name,column,header_row,header,group_column,group_row,group,unit) in SERIES.items():
        target=sheets[name];path=target.lstrip('/') if target.startswith('/') else 'xl/'+target
        tree=ET.fromstring(archive.read(path));rows=tree.findall('.//m:sheetData/m:row',NAMESPACE)
        cells={int(r.attrib['r']):_cells(r,strings) for r in rows}
        if cells[header_row].get(column)!=header or cells[group_row].get(group_column)!=group:
            raise ValueError('DMP expected growth/three-month average column changed')
        selected=[]
        for number,values in cells.items():
            try:period=datetime.strptime(values.get('A',''),'%b-%y').strftime('%Y-%m')
            except ValueError:continue
            if period<'2025-08':continue
            if values.get(column) in (None,'n/a',''):raise ValueError('Missing DMP expected observation')
            selected.append(dict(country='UK',series_id=sid,period=period,release_vintage='2026-09-04',
                value=float(values[column]),unit=unit,source='Bank of England DMP Excel',source_url=URL,
                workbook_sheet=name,workbook_cell=f'{column}{number}',definition=group+'; 3 month average',
                response_sha256=hashlib.sha256(content).hexdigest()))
        if len(selected)!=13 or selected[-1]['period']!='2026-08':raise ValueError('Incomplete DMP history')
        output.extend(selected)
    return output

def apply():
    rows=parse((ROOT/'data/official_sources/boe_dmp_august2026.xlsx').read_bytes())
    config=json.loads(MACRO_DETAIL_PATH.read_text());count=0
    for market in config.get('markets',[]):
        for dimension in market.get('dimensions',{}).values():
            for indicator in dimension.get('indicators',[]):
                sid=indicator.get('series_id')
                if sid not in SERIES:continue
                selected=sorted((r for r in rows if r['series_id']==sid),key=lambda r:r['period'])[-12:];latest=selected[-1]
                indicator.update(display=f"{latest['value']:g}%",period=latest['period'],source=latest['source'],source_url=URL,
                    description=latest['definition'],history_12m=[dict(period=r['period'],value=r['value'],source_url=URL) for r in selected]);count+=1
    if count!=3:raise ValueError('Expected three configured DMP series')
    with connect(COUNTRY_DIR/'market_uk.sqlite3') as conn:
        prior=[dict(r) for r in conn.execute('SELECT * FROM macro_release_vintages WHERE series_id IN (?,?,?)',tuple(SERIES))]
        archive=ROOT/'data/audits/replaced_boe_dmp_20260927.json'
        if not archive.exists():archive.write_text(json.dumps(dict(reason='Exact expected growth, three-month mean Excel cells; removes ambiguous units and demo histories',old_rows=prior),ensure_ascii=False,indent=2)+'\n')
        conn.execute('DELETE FROM macro_release_vintages WHERE series_id IN (?,?,?)',tuple(SERIES))
        for r in rows:
            conn.execute('INSERT INTO macro_release_vintages (series_id,reference_period,release_vintage,value,unit,source,source_url,received_at) VALUES (?,?,?,?,?,?,?,?)',
                (r['series_id'],r['period'],r['release_vintage'],r['value'],r['unit'],r['source'],r['source_url'],utc_now()))
        (ROOT/'data/official_sources/boe_dmp_reviewed_20260927.json').write_text(json.dumps(dict(source_name='Bank of England',
            captured_at=datetime.now(timezone.utc).isoformat(),publication_url='https://www.bankofengland.co.uk/decision-maker-panel/2026/august-2026',observations=rows),indent=2)+'\n')
    MACRO_DETAIL_PATH.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    return dict(replaced=len(prior),verified=len(rows))

if __name__=='__main__':print(apply())
