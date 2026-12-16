#!/usr/bin/env python3
"""Exercise the production bundle with a disposable household and synthetic native bridges."""
import argparse
from html import unescape
import json
import os
from pathlib import Path
import re
import tempfile

import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--android-web', type=Path, help='Test the web assets built for Android')
    parser.add_argument('--empty-states', action='store_true', help='Exercise illustrated empty states in a new household')
    parser.add_argument('--assistant-flow', action='store_true', help='Exercise the shared attachment and approval workflow')
    parser.add_argument('--startup-flow', action='store_true', help='Exercise startup analysis priority and scoped errors')
    options = parser.parse_args()
    build = Path(options.android_web or os.environ.get('HOME_INVENTORY_TEST_WEB') or ROOT / 'public/app').resolve()
    os.environ['HOME_INVENTORY_TEST_WEB'] = str(build)
    with tempfile.TemporaryDirectory(prefix='household-v121-ui-') as directory:
        temp = Path(directory)
        app = temp / 'app.html'
        native_scripts = '<script src="/__v121_ai.js"></script>'
        if options.android_web:
            native_scripts = '<base href="/app/">' + native_scripts + '<script src="/__v121_native.js"></script>'
        app.write_text((build / 'index.html').read_text().replace('<head>', '<head>' + native_scripts))
        bridge = ROOT / 'test/v181_relay_ui.mock.js'
        if options.assistant_flow:
            script = bridge.read_text().replace("&&method!=='GET'){mock.writes", "&&method!=='GET'&&!/^\\/api\\/v1\\/(?:imports|ai\\/actions|ai\\/household)\\//.test(url.pathname)){mock.writes")
            bridge = temp / 'assistant-mock.js'
            bridge.write_text(script)
        if options.startup_flow:
            script = bridge.read_text().replace("url.pathname.startsWith('/api/')&&method!=='GET'", "url.pathname.startsWith('/api/')&&method!=='GET'&&url.pathname!=='/api/v1/ai/household/query'")
            bridge = temp / 'startup-mock.js'
            bridge.write_text(script)
        android = temp / 'android.js'
        android.write_text((ROOT / 'test/v182_android_shell_ui.mock.js').read_text().replace(
            "'/__v182_android_shell_mock#/assistant'", "'/__v121_app#'+location.pathname+location.search").replace(
            "'sync','saveFile'", "'sync','saveFile','speech','cancelSpeech','stopSpeech'").replace(
            "if(method==='getLaunchRoute')", "if(method==='speech')return {text:'把纸巾放到客厅'}\n  if(method==='getLaunchRoute')"))
        routes = {
            '/__v121_ui': (ROOT / 'test/v121_frontend.html', 'text/html'),
            '/__v121_app': (app, 'text/html'),
            '/__v121_ai.js': (bridge, 'text/javascript'),
            '/__v121_native.js': (android, 'text/javascript'),
        }
        router = temp / 'router.php'
        code = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path, (file, mime) in routes.items():
            code += f'if($path==={json.dumps(path)}){{header("Content-Type:{mime};charset=utf-8");readfile({json.dumps(str(file))});return;}}\n'
        router.write_text(code + 'return require ' + json.dumps(str(ROOT / 'router.php')) + ';')
        with api.server(router) as (url, _):
            owner = api.Client(url)
            if options.startup_flow:
                owner.call('/items', dict(name='合成旧衣物', category='衣物', quantity=7, unit='件'), status=201)
                for index in range(63):
                    owner.call('/items', dict(name='合成近期物品'+str(index), category='用品', quantity=1, unit='个'), status=201)
            if not (options.empty_states or options.assistant_flow or options.startup_flow):
                for name, category, location, quantity in [('厨房纸巾', '日用品', '厨房', 2), ('燕麦片', '食品', '食物柜', 1)]:
                    owner.call('/items', dict(name=name, category=category, location=location,
                                              quantity=quantity, min_quantity=2), status=201)
                reminder = owner.call('/reminders', {'name':'换滤芯', 'due_date':'2026-11-18'}, status=201)
                owner.call(f'/reminders/{reminder["id"]}/complete', {})
                owner.call('/lists', {'name':'出门准备', 'entries':[{'title':'钥匙','quantity':1}]}, status=201)
            before = owner.call('/backup')['data']
            empty_query = '?startup=1' if options.startup_flow else '?assistant=1' if options.assistant_flow else '?empty=1' if options.empty_states else ''
            result = chrome_run(['--headless=new', '--disable-gpu', '--disable-background-networking',
                                 '--no-proxy-server', '--log-level=3', '--virtual-time-budget=110000',
                                 '--window-size=1440,950', '--dump-dom', url + '/__v121_ui' + empty_query], timeout=130)
            dom = result.stdout.decode(errors='replace')
            report = re.search(r'<pre id="result"[^>]*>(.*?)</pre>', dom, re.S)
            platform = 'android' if options.android_web else 'desktop'
            suite = 'startup' if options.startup_flow else 'assistant' if options.assistant_flow else 'empty' if options.empty_states else 'ui'
            evidence = ROOT / '.release' / f'v121-{platform}-{suite}.html'
            evidence.write_text(dom)
            if report:
                print(unescape(report[1]))
            if not report or 'data-status="passed"' not in report[0]:
                raise AssertionError(f'Frontend regression: {evidence}')
            if options.assistant_flow:
                items = {row['name']:row for row in owner.call('/backup')['data']['items']}
                assert items['合成线稿纸巾']['quantity']==2 and items['合成文件收纳篮']['quantity']==3
                assert items['合成饮水杯']['quantity']==5 and items['合成饮水杯']['archived_at']
                assert '合成只读物品' not in items and len(items)==3, items.keys()
            else:
                assert owner.call('/backup')['data'] == before, 'UI preview wrote household data'


if __name__ == '__main__':
    main()
