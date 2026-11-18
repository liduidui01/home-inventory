#!/usr/bin/env python3
"""Verify connection and composer controls with an entirely synthetic native bridge."""
from html import unescape
import json
from pathlib import Path
import re
import tempfile

import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]

with tempfile.TemporaryDirectory(prefix='household-v112-ai-') as directory:
    temp = Path(directory)
    shell = temp / 'mock.html'
    shell.write_text((ROOT / 'public/app/index.html').read_text().replace(
        '<head>', '<head><script src="/__mock.js"></script>'))
    routes = {
        '/__ui': (ROOT / 'test/v112_ai_ui.html', 'text/html'),
        '/__mock': (shell, 'text/html'),
        '/__mock.js': (ROOT / 'test/v181_relay_ui.mock.js', 'text/javascript'),
    }
    router = temp / 'router.php'
    code = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
    for path, (file, mime) in routes.items():
        code += f'if($path==={json.dumps(path)}){{header("Content-Type:{mime};charset=utf-8");readfile({json.dumps(str(file))});return;}}\n'
    router.write_text(code + 'return require ' + json.dumps(str(ROOT / 'router.php')) + ';')
    with api.server(router) as (url, _):
        result = chrome_run(['--headless=new', '--disable-gpu', '--disable-background-networking',
                             '--no-proxy-server', '--log-level=3', '--virtual-time-budget=70000',
                             '--window-size=1440,900', '--dump-dom', url + '/__ui'], timeout=90)
        dom = result.stdout.decode(errors='replace')
        report = re.search(r'<pre id="result"[^>]*>(.*?)</pre>', dom, re.S)
        if report:
            print(unescape(report[1]))
        if not report or 'data-status="passed"' not in report[0]:
            evidence = ROOT / '.release/v112-ai-ui.html'
            evidence.write_text(dom)
            raise AssertionError('AI UI regression: ' + str(evidence))
