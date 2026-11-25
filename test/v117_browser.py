#!/usr/bin/env python3
"""Use the built desktop frontend with isolated PHP data and Windows Chrome."""
import json
from pathlib import Path
import tempfile

import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-v117-browser-') as temporary:
        router = Path(temporary) / 'router.php'
        page = json.dumps(str(ROOT/'test/v117_browser.html'))
        app = json.dumps(str(ROOT/'router.php'))
        router.write_text('<?php if(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v117"){'
                          'header("Content-Type:text/html;charset=utf-8");readfile('+page+');return;}return require '+app+';')
        with api.server(router) as (url, _):
            client = api.Client(url)
            item = client.call('/items', {'name': '合成备用钥匙', 'quantity': 1}, status=201)['id']
            checklist = client.call('/lists', {'name': '合成清单'}, status=201)['id']
            entry = client.call(f'/lists/{checklist}/entries', {'item_id': item, 'quantity': 1}, status=201)['id']
            client.call(f'/list-entries/{entry}', {'checked': True}, 'PUT')
            client.call(f'/lists/{checklist}/entries', {'title': '检查窗户', 'quantity': 1}, status=201)
            run = chrome_run(['--headless=new', '--disable-gpu', '--no-proxy-server', '--disable-background-networking',
                              '--virtual-time-budget=65000', '--window-size=1380,1050', '--dump-dom', url+'/__v117'])
            output = run.stdout.decode(errors='replace')
            Path('/tmp/household-v117-desktop-browser.html').write_text(output)
            start = output.index('<pre id="result"')
            report = output[start:output.index('</pre>', start)]
            print(report)
            assert 'data-status="passed"' in report


if __name__ == '__main__':
    main()
