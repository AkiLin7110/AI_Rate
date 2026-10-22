"""Read a named OOXML worksheet without altering the original workbook."""
import io
import zipfile
from xml.etree import ElementTree as ET

from backend.official_data.ecfin_sentiment import NAMESPACE, _cells


def cells(content,name):
 z=zipfile.ZipFile(io.BytesIO(content));strings=[''.join(t.text or '' for t in s.findall('.//m:t',NAMESPACE)) for s in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',NAMESPACE)]
 rel={r.attrib['Id']:r.attrib['Target'] for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))};matches=[s for s in ET.fromstring(z.read('xl/workbook.xml')).find('m:sheets',NAMESPACE) if s.attrib['name']==name]
 if len(matches)!=1:raise ValueError('Worksheet absent/ambiguous')
 target=rel[matches[0].attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']];path=target.lstrip('/') if target.startswith('/') else 'xl/'+target
 return {int(r.attrib['r']):_cells(r,strings) for r in ET.fromstring(z.read(path)).findall('.//m:sheetData/m:row',NAMESPACE)}
