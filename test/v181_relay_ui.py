#!/usr/bin/env python3
"""Relay settings browser regressions using CEF fixtures and disposable household data."""
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]


def main():
    build = Path(os.environ.get('HOME_INVENTORY_TEST_WEB', ROOT / '.release/v181-web')).resolve()
    if not (build / 'index.html').is_file():
        raise RuntimeError('Build the isolated v1.8.1 frontend first')
    os.environ['HOME_INVENTORY_TEST_WEB'] = str(build)
    with tempfile.TemporaryDirectory(prefix='household-relay-ui-') as directory:
        temp = Path(directory)
        mocked = temp / 'mock.html'
        mocked.write_text((build / 'index.html').read_text().replace(
            '<head>', '<head><script src="/__v181_relay_mock.js"></script>'))
        visual = temp / 'visual.html'
        visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成中转连接"></iframe><script>
const p=new URL(location.href).searchParams,f=document.querySelector('iframe');f.style.width=p.get('width')+'px';f.style.height=p.get('height')+'px';f.src='/__v181_relay_mock?scenario=seeded';
const timer=setInterval(()=>{const d=f.contentDocument,w=f.contentWindow,panel=d?.querySelector('.ai-connection-settings');if(!w?.__relayMock||!panel||panel.getAttribute('aria-busy')!=='false')return;clearInterval(timer);if(p.get('view')!=='list')panel.querySelector('.relay-profile').click();if(Number(p.get('width'))<=760)setTimeout(()=>panel.scrollIntoView({block:'start'}),100);},50)
</script>''')
        routes = {'/__v181_relay_ui': (ROOT / 'test/v181_relay_ui.html', 'text/html'),
                  '/__v181_relay_mock': (mocked, 'text/html'),
                  '/__v181_relay_mock.js': (ROOT / 'test/v181_relay_ui.mock.js', 'text/javascript'),
                  '/__v181_relay_visual': (visual, 'text/html')}
        code = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path, (file, mime) in routes.items():
            code += ('if($path===' + json.dumps(path) + '){header("Content-Type:' + mime
                     + ';charset=utf-8");readfile(' + json.dumps(str(file)) + ');return;}\n')
        router = temp / 'router.php'
        router.write_text(code + 'return require ' + json.dumps(str(ROOT / 'router.php')) + ';')
        with api.server(router) as (url, _data):
            client = api.Client(url)
            client.call('/items', {'name': '界面测试保留库存标记', 'quantity': 3}, status=201)
            before = client.call('/backup')['data']
            result = chrome_run(['--headless=new', '--disable-gpu', '--no-first-run',
                                 '--no-default-browser-check', '--disable-background-networking',
                                 '--disable-sync', '--no-proxy-server', '--log-level=3',
                                 '--virtual-time-budget=120000', '--window-size=1600,1100',
                                 '--dump-dom', url + '/__v181_relay_ui'], timeout=150)
            dom = result.stdout.decode(errors='replace')
            evidence = Path('/tmp/household-v181-relay-ui.html')
            evidence.write_text(dom)
            report = re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>', dom, re.S)
            if not report:
                raise AssertionError('Missing relay UI report; see ' + str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):
                raise AssertionError('Relay UI failed; see ' + str(evidence))
            assert client.call('/backup')['data'] == before
            print('PASS all 12 household backup tables unchanged')
            output = ROOT / '.release/v181-visual'
            output.mkdir(exist_ok=True)
            for width, height in [(320, 568), (375, 667), (1440, 900)]:
                for view in (['list', 'detail'] if width <= 760 else ['detail']):
                    target = output / f'relay-{view}-{width}x{height}.png'
                    winpath = subprocess.check_output(['wslpath', '-w', str(target)], text=True).strip()
                    chrome_run(['--headless=new', '--disable-gpu', '--no-first-run',
                                '--no-default-browser-check', '--no-proxy-server', '--log-level=3',
                                '--virtual-time-budget=8000', f'--window-size={max(500, width)},{height}',
                                '--screenshot=' + winpath,
                                url + f'/__v181_relay_visual?width={width}&height={height}&view={view}'], timeout=45)
                    assert target.is_file()
                    print('CAPTURE ' + str(target))


if __name__ == '__main__':
    main()
