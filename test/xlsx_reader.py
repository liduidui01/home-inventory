#!/usr/bin/env python3
"""XLSX value and rejection checks. Uses PHP and the Python standard library only."""
import datetime as dt
import json
from pathlib import Path
import subprocess
import tempfile
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE = 'http://schemas.openxmlformats.org/package/2006/relationships'
COUNT = 0
PHP = '''require $argv[1];
try {
    $sheets = Household\\XlsxReader::read($argv[2]);
    if (($argv[3] ?? '') === 'summary') {
        $sheets = array_map(fn($sheet) => ['rows'=>count($sheet['rows']), 'merges'=>count($sheet['merges']), 'filled_orders'=>count(array_filter(array_slice($sheet['rows'],1),fn($row)=>($row['cells'][0]??'')!==''&&($row['cells'][1]??'')!==''))], $sheets);
    }
    echo json_encode(['ok'=>true,'sheets'=>$sheets], JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
} catch (Throwable $error) {
    echo json_encode(['ok'=>false,'error'=>$error->getMessage()], JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
}'''


def check(value, message):
    global COUNT
    if not value:
        raise AssertionError(message)
    COUNT += 1
    print('PASS ' + message)


def read(path, summary=False):
    result = subprocess.run(['php', '-r', PHP, str(ROOT/'server/XlsxReader.php'), str(path), 'summary' if summary else ''], capture_output=True, text=True, check=True)
    if result.stderr:
        raise AssertionError('PHP emitted unexpected diagnostics: ' + result.stderr)
    return json.loads(result.stdout)


def sheet(rows, merges=()):
    merged = '<mergeCells>' + ''.join('<mergeCell ref="'+escape(value)+'"/>' for value in merges) + '</mergeCells>' if merges else ''
    return f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData>{merged}</worksheet>'


def workbook(path, sheets, shared=None, styles=None, date1904=False, overrides=None, compression=ZIP_DEFLATED):
    entries = {
        '_rels/.rels': f'<Relationships xmlns="{PACKAGE}"><Relationship Id="book" Type="{OFFICE}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><workbookPr date1904="{int(date1904)}"/><sheets>' + ''.join(f'<sheet name="表{index}" sheetId="{index}" r:id="s{index}"/>' for index in range(1,len(sheets)+1)) + '</sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="{PACKAGE}">' + ''.join(f'<Relationship Id="s{index}" Type="{OFFICE}/worksheet" Target="worksheets/sheet{index}.xml"/>' for index in range(1,len(sheets)+1)) + (f'<Relationship Id="strings" Type="{OFFICE}/sharedStrings" Target="sharedStrings.xml"/>' if shared is not None else '') + (f'<Relationship Id="styles" Type="{OFFICE}/styles" Target="styles.xml"/>' if styles is not None else '') + '</Relationships>',
        **{f'xl/worksheets/sheet{index}.xml': content for index,content in enumerate(sheets,1)},
    }
    if shared is not None:
        entries['xl/sharedStrings.xml'] = f'<sst xmlns="{MAIN}">{shared}</sst>'
    if styles is not None:
        entries['xl/styles.xml'] = f'<styleSheet xmlns="{MAIN}">{styles}</styleSheet>'
    entries.update(overrides or {})
    with ZipFile(path, 'w', compression=compression) as archive:
        for name,content in entries.items():
            archive.writestr(name, content)
    return path


def cells(row):
    # PHP JSON naturally represents a contiguous array as a list and a sparse array as an object.
    return {int(key): value for key,value in enumerate(row['cells'])} if isinstance(row['cells'],list) else {int(key):value for key,value in row['cells'].items()}


def run(directory):
    date = dt.date(2026, 8, 1)
    serial = (date-dt.date(1899,12,30)).days
    styles = '<numFmts><numFmt numFmtId="164" formatCode="yyyy&quot;年&quot;m&quot;月&quot;d&quot;日&quot; h:mm:ss"/><numFmt numFmtId="165" formatCode="&quot;days&quot;0.00"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs>'
    shared = '<si><t>物品名称</t></si><si><r><t>棉 </t></r><r><t>T 恤</t></r><rPh sb="0" eb="1"><t>ignored phonetics</t></rPh></si>'
    rows = f'''<row r="1"/><row r="3"><c r="A3" t="s"><v>0</v></c><c r="C3" t="str"><v>数量</v></c></row>
    <row r="4"><c r="A4" t="s"><v>1</v></c><c r="B4"><v>3</v></c><c r="D4" s="1"><v>{serial}</v></c><c r="E4" s="2"><v>{serial+.5}</v></c><c r="F4"><f>B4+1</f><v>4</v></c><c r="G4" t="str"><v>12345678901234567890</v></c><c r="H4" s="3"><v>12.5</v></c></row>
    <row r="5"><c r="A5" t="inlineStr"><is><r><t>洗衣</t></r><r><t>液</t></r></is></c><c r="B5" t="b"><v>1</v></c><c r="D5" t="d"><v>2026-06-02T12:34:56Z</v></c></row>'''
    path = workbook(directory/'values.xlsx', [sheet(rows),sheet('<row r="2"><c r="A2" t="inlineStr"><is><t>未分类</t></is></c><c r="E2"><v>1e3</v></c></row>')], shared, styles)
    result = read(path)
    check(result['ok'] and len(result['sheets'])==2, 'all worksheets are read')
    first = result['sheets'][0]['rows']
    check([row['row'] for row in first]==[1,3,4,5] and not first[0]['cells'], 'empty leading rows, row gaps and physical row numbers are retained')
    check(cells(first[1])=={0:'物品名称',2:'数量'}, 'headers and sparse column indexes are retained')
    data = cells(first[2])
    check(data[0]=='棉 T 恤' and data[1]=='3' and data[6]=='12345678901234567890', 'shared rich text excludes phonetics and long identifiers remain exact')
    check(data[3]=='2026-08-01' and data[4]=='2026-08-01 12:00:00', 'built-in and custom formatted Excel dates are decoded')
    check(data[5]=='4' and data[7]=='12.5', 'formulas use saved values and quoted format literals are not treated as dates')
    check(cells(first[3])=={0:'洗衣液',1:'1',3:'2026-06-02 12:34:56'}, 'inline rich text, booleans and ISO date cells are read')
    check(cells(result['sheets'][1]['rows'][0])=={0:'未分类',4:'1e3'}, 'later worksheets preserve sparse numeric values')

    merged_rows = '<row r="2"><c r="A2" t="str"><v>test-order</v></c><c r="B2" t="str"><v>2026-08-01</v></c><c r="E2" t="str"><v>first item</v></c></row><row r="3"><c r="E3" t="str"><v>second item</v></c></row><row r="5"><c r="E5" t="str"><v>unmerged item</v></c></row>'
    merged = read(workbook(directory/'merged.xlsx',[sheet(merged_rows,['A2:A4','B2:B3','E5'])]))
    mrows = merged['sheets'][0]['rows']
    check([row['row'] for row in mrows]==[2,3,5] and cells(mrows[1])[0]=='test-order' and cells(mrows[1])[1]=='2026-08-01' and 0 not in cells(mrows[2]), 'declared merges expand only to existing rows inside their ranges')
    check(merged['sheets'][0]['merges']==['A2:A4','B2:B3','E5'], 'single-cell merge declarations and merge references are retained')

    old_dates = read(workbook(directory/'old-dates.xlsx',[sheet('<row r="1"><c r="A1" s="1"><v>59</v></c><c r="B1" s="1"><v>61</v></c></row>')],styles=styles))
    check(cells(old_dates['sheets'][0]['rows'][0])=={0:'1900-02-28',1:'1900-03-01'}, '1900 date system accounts for Excel leap-year compatibility')
    mac_dates = read(workbook(directory/'1904.xlsx',[sheet('<row r="1"><c r="A1" s="1"><v>0</v></c><c r="B1" s="2"><v>1.25</v></c></row>')],styles=styles,date1904=True))
    check(cells(mac_dates['sheets'][0]['rows'][0])=={0:'1904-01-01',1:'1904-01-02 06:00:00'}, '1904 date system and fractional days are supported')

    invalid = [
        ('missing-shared',sheet('<row r="1"><c r="A1" t="s"><v>999</v></c></row>'),{},'共享文本'),
        ('uncached-formula',sheet('<row r="1"><c r="A1"><f>1+1</f></c></row>'),{},'未保存计算结果'),
        ('formula-error',sheet('<row r="1"><c r="A1" t="e"><v>#VALUE!</v></c></row>'),{},'公式错误'),
        ('invalid-leap-day',sheet('<row r="1"><c r="A1" s="1"><v>60</v></c></row>'),{'styles':styles},'1900-02-29'),
        ('invalid-iso-date',sheet('<row r="1"><c r="A1" t="d"><v>2026-02-31</v></c></row>'),{},'无效的日期'),
        ('malformed',f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"></sheetData></worksheet>',{},'XML'),
        ('duplicate-rows',sheet('<row r="1"/><row r="1"/>'),{},'行号'),
        ('duplicate-cells',sheet('<row r="1"><c r="A1"/><c r="A1"/></row>'),{},'列号'),
        ('overlapping-merges',sheet('<row r="1"/>',['A1:A2','A2:A3']),{},'重叠'),
        ('huge-merge',sheet('<row r="1"/>',['A1:XFD1048576']),{},'范围过大'),
        ('conflicting-merge',sheet('<row r="1"><c r="A1" t="str"><v>one</v></c></row><row r="2"><c r="A2" t="str"><v>two</v></c></row>',['A1:A2']),{},'冲突'),
        ('doctype','<!DOCTYPE worksheet [<!ENTITY x SYSTEM "file:///etc/passwd">]>'+sheet('<row r="1"><c r="A1" t="str"><v>&x;</v></c></row>'),{},'XML 声明'),
    ]
    for name,xml,options,message in invalid:
        rejected = read(workbook(directory/(name+'.xlsx'),[xml],**options))
        check(not rejected['ok'] and message in rejected['error'],name+' fails clearly without partial rows')

    external = f'<Relationships xmlns="{PACKAGE}"><Relationship Id="s1" Type="{OFFICE}/worksheet" Target="https://example.invalid/sheet.xml" TargetMode="External"/></Relationships>'
    rejected = read(workbook(directory/'external.xlsx',[sheet('')],overrides={'xl/_rels/workbook.xml.rels':external}))
    check(not rejected['ok'] and '外部' in rejected['error'], 'external relationships are never fetched')
    rejected = read(workbook(directory/'traversal.xlsx',[sheet('')],overrides={'../escape.xml':'content'}))
    check(not rejected['ok'] and '路径' in rejected['error'], 'ZIP traversal entries are rejected without extraction')
    rejected = read(workbook(directory/'large-entry.xlsx',[sheet('')],overrides={'large.xml':'x'*(16*1024*1024+1)}))
    check(not rejected['ok'] and '内容过大' in rejected['error'], 'compressed oversized entries are rejected before inflation')
    oversized = directory/'large-file.xlsx'
    with oversized.open('wb') as stream:
        stream.truncate(8*1024*1024+1)
    check('8 MiB' in read(oversized)['error'], 'compressed file size limit is enforced')
    invalid_file = directory/'not-a-workbook.xlsx'
    invalid_file.write_text('not a zip')
    check(not read(invalid_file)['ok'], 'non-ZIP workbooks fail clearly')

    crc = workbook(directory/'crc.xlsx',[sheet('<row r="1"><c r="A1" t="str"><v>crc-marker</v></c></row>')],compression=ZIP_STORED)
    content = crc.read_bytes().replace(b'crc-marker',b'bad-marker',1)
    crc.write_bytes(content)
    check(not read(crc)['ok'], 'corrupted ZIP entry checksum cannot produce partial data')

    # Only aggregate results leave the process; sample order/customer values are never printed.
    supplied = sorted(ROOT.parent.glob('交易成功订单数据*.xlsx'))
    if supplied:
        results = [read(path,summary=True) for path in supplied]
        check(len(results)==4 and all(result['ok'] and len(result['sheets'])==1 for result in results), 'all four supplied order workbooks read successfully')
        check([result['sheets'][0]['rows'] for result in results]==[291,278,279,174], 'supplied workbook row totals match independent XML inspection')
        check(sum(result['sheets'][0]['filled_orders'] for result in results)==1018, 'all 1018 supplied product rows retain order IDs and dates after merge expansion')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='household-xlsx-') as temporary:
        run(Path(temporary))
    print(f'{COUNT} XLSX checks passed')
