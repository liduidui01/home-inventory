#!/usr/bin/env python3
"""Exercise the built importer in local Chrome with synthetic XLSX files only.

Run the web build before this test. The browser, PHP server, fixture workbooks and
database are disposable; no reference orders or external service are used.
"""
import base64
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('api_checks', ROOT / 'test/api.py')
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def workbook(start, stop):
    """Minimal standards-shaped XLSX, generated entirely from public test strings."""
    namespace = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    relationships = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    package_relationships = 'http://schemas.openxmlformats.org/package/2006/relationships'
    header = ['订单号', '订单提交时间', '商品名称', '型号款式', '商品数量']
    names = ['洗衣液4瓶装', '棉质衬衫', '未识别记录']
    rows = [header] + [
        [f'UI-ORDER-{number:03}', '2026-01-03 10:00:00',
         f'{names[(number - 1) % 3]}（合成测试{number:03}）',
         'PRIVATE-SKU-NOT-FOR-DISPLAY', '2' if number == 1 else '1']
        for number in range(start, stop + 1)
    ]
    sheet_rows = []
    for row_number, values in enumerate(rows, 1):
        cells = ''.join(
            f'<c r="{chr(65 + column)}{row_number}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for column, value in enumerate(values)
        )
        sheet_rows.append(f'<row r="{row_number}">{cells}</row>')
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as package:
        package.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?>'
                         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                         '<Default Extension="xml" ContentType="application/xml"/>'
                         '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                         '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        package.writestr('_rels/.rels', f'<Relationships xmlns="{package_relationships}"><Relationship Id="workbook" Type="{relationships}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        package.writestr('xl/workbook.xml', f'<workbook xmlns="{namespace}" xmlns:r="{relationships}"><sheets><sheet name="合成订单" sheetId="1" r:id="sheet1"/></sheets></workbook>')
        package.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{package_relationships}"><Relationship Id="sheet1" Type="{relationships}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        package.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{namespace}"><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    return base64.b64encode(archive.getvalue()).decode()


def main():
    chrome = Path('/mnt/c/Program Files/Google/Chrome/Application/chrome.exe')
    if not chrome.is_file():
        raise SystemExit('Optional browser test requires an existing Windows Chrome installation.')
    with tempfile.TemporaryDirectory(prefix='household-order-browser-') as directory:
        directory = Path(directory)
        fixtures = directory / 'fixtures.json'
        fixtures.write_text(json.dumps([
            {'name':'合成订单A.xlsx', 'content_base64':workbook(1, 35)},
            {'name':'合成订单B.xlsx', 'content_base64':workbook(36, 65)},
        ], ensure_ascii=False))
        router = directory / 'router.php'
        router.write_text(
            '<?php\n$path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
            'if($path==="/__order_ui_test"){header("Content-Type: text/html; charset=UTF-8");readfile('
            + json.dumps(str(ROOT / 'test/order_import_browser.html')) + ');return;}\n'
            'if($path==="/__order_fixtures"){header("Content-Type: application/json; charset=UTF-8");readfile('
            + json.dumps(str(fixtures)) + ');return;}\n'
            'return require ' + json.dumps(str(ROOT / 'router.php')) + ';\n'
        )
        win = lambda path: subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()
        with api.server(router) as (url, _):
            result = subprocess.run([
                str(chrome), '--headless=new', '--disable-gpu', '--no-first-run',
                '--no-default-browser-check', '--disable-background-networking', '--disable-sync',
                '--log-level=3', '--user-data-dir=' + win(directory / 'profile'),
                '--virtual-time-budget=55000', '--window-size=1440,1500',
                '--screenshot=' + win(Path('/tmp/household-order-browser.png')),
                '--dump-dom', url + '/__order_ui_test',
            ], capture_output=True, timeout=75)
            dom = result.stdout.decode('utf-8', errors='replace')
            Path('/tmp/household-order-browser.html').write_text(dom)
            start = dom.find('<pre id="result"')
            report = dom[start:dom.find('</pre>', start)]
            print(report)
            if 'data-status="passed"' not in report:
                raise SystemExit('Order import UI test failed; see /tmp/household-order-browser.html')


if __name__ == '__main__':
    main()
