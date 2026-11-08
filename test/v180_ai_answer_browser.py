#!/usr/bin/env python3
"""Read-only Vue/CEF streaming DOM probe, served only from temporary build files."""
from html import unescape
import json
import re
import subprocess
import tempfile
from pathlib import Path

import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='household-answer-browser-') as directory:
        temp = Path(directory)
        entry = temp / 'entry.ts'
        entry.write_text('export {useAiAnswer} from ' + json.dumps(str(ROOT / 'web/src/ai/answer.ts')) + ';\n'
                         'export {createApp,nextTick,watch,h} from ' + json.dumps(str(ROOT / 'web/node_modules/vue/dist/vue.runtime.esm-bundler.js')) + ';\n')
        config = {'configFile': False, 'root': str(ROOT / 'web'), 'logLevel': 'warn',
                  'define': {'process.env.NODE_ENV': '"production"', '__VUE_OPTIONS_API__': True,
                             '__VUE_PROD_DEVTOOLS__': False, '__VUE_PROD_HYDRATION_MISMATCH_DETAILS__': False},
                  'build': {'outDir': str(temp / 'module'), 'emptyOutDir': True, 'minify': False,
                            'lib': {'entry': str(entry), 'formats': ['es']}}}
        build = ('import {build} from ' + json.dumps(str(ROOT / 'web/node_modules/vite/dist/node/index.js')) + ';\n'
                 'const config=' + json.dumps(config) + ';config.build.lib.fileName=()=>"answer-browser.mjs";await build(config);')
        subprocess.run(['node', '--input-type=module', '-e', build], cwd=ROOT, check=True, timeout=30)
        routes = {'/__v180_answer_browser': (ROOT / 'test/v180_ai_answer_browser.html', 'text/html'),
                  '/__v180_answer_mock.js': (ROOT / 'test/v180_ai_answer_browser.mock.js', 'text/javascript'),
                  '/__v180_answer_module.mjs': (temp / 'module/answer-browser.mjs', 'text/javascript')}
        code = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for route, (file, mime) in routes.items():
            code += 'if($path===' + json.dumps(route) + '){header("Content-Type:' + mime + ';charset=utf-8");readfile(' + json.dumps(str(file)) + ');return;}\n'
        router = temp / 'router.php'
        router.write_text(code + 'return require ' + json.dumps(str(ROOT / 'router.php')) + ';')
        with api.server(router) as (url, _data):
            client = api.Client(url)
            client.call('/items', {'name': '只读流式探针保留物品', 'quantity': 3}, status=201)
            before = client.call('/backup')['data']
            result = chrome_run(['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
                                 '--disable-background-networking', '--disable-sync', '--no-proxy-server', '--log-level=3',
                                 '--run-all-compositor-stages-before-draw', '--virtual-time-budget=20000',
                                 '--window-size=1280,900', '--dump-dom', url + '/__v180_answer_browser'], timeout=90)
            dom = result.stdout.decode(errors='replace')
            evidence = Path('/tmp/household-v180-answer-browser.html')
            evidence.write_text(dom)
            report = re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>', dom, re.S)
            if not report:
                raise AssertionError('No answer browser report; see ' + str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):
                raise AssertionError('Answer browser probe failed; see ' + str(evidence))
            assert client.call('/backup')['data'] == before, 'Read-only answer changed household backup'
            print('PASS all 12 household backup tables unchanged; evidence ' + str(evidence))


if __name__ == '__main__':
    main()
