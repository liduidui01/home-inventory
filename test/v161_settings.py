#!/usr/bin/env python3
"""Settings navigation and state retention in real Chrome, using synthetic data."""
import json
from pathlib import Path
import tempfile
import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-v161-settings-') as directory:
        router = Path(directory) / 'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v161_settings"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v161_settings.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url, data):
            client = api.Client(url)
            client.call('/items', {'name': '设置回归物品', 'quantity': 2}, status=201)
            client.call('/family/invite', {'name': '待加入测试成员'}, status=201)
            before = client.state()
            result = chrome_run(['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-sync', '--no-proxy-server', '--log-level=3', '--virtual-time-budget=100000', '--window-size=1440,1100', '--dump-dom', url+'/__v161_settings'], timeout=125)
            dom = result.stdout.decode(errors='replace')
            Path('/tmp/household-v161-settings.html').write_text(dom)
            start = dom.find('<pre id="result"')
            report = dom[start:dom.find('</pre>', start)]
            print(report)
            if 'data-status="passed"' not in report:
                raise SystemExit('Settings UI failed: /tmp/household-v161-settings.html')
            after = client.state()
            assert before['family_name'] == after['family_name']
            assert before['items'] == after['items']
            assert before['metadata'] == after['metadata']
            assert before['members'] == after['members']
            print('PASS settings navigation, cancellation and export do not mutate household data')


if __name__ == '__main__':
    main()
