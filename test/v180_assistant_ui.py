#!/usr/bin/env python3
"""Unified assistant DOM/layout regressions with synthetic v2 selection and isolated data."""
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
    build = Path(os.environ.get('HOME_INVENTORY_TEST_WEB', ROOT / '.release/v180-stage4-web')).resolve()
    os.environ['HOME_INVENTORY_TEST_WEB'] = str(build)
    with tempfile.TemporaryDirectory(prefix='household-unified-ui-') as directory:
        temp = Path(directory)
        mock = temp / 'mock.html'
        mock.write_text((build / 'index.html').read_text().replace('<head>', '<head><script src="/__assistant_ui_mock.js"></script>'))
        visual = temp / 'visual.html'
        visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成统一助手"></iframe><script>
const p=new URL(location.href).searchParams,f=document.querySelector('iframe');f.style.width=p.get('width')+'px';f.style.height=p.get('height')+'px';f.src='/__assistant_ui_mock';
const timer=setInterval(()=>{const d=f.contentDocument,w=f.contentWindow,input=d?.querySelector('[name=ai-message]');if(!w?.__assistantMock||!input||input.disabled)return;clearInterval(timer);[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='整理房间').click();setTimeout(()=>{w.__assistantMock.drafts.push({version:1,action:'setup_draft',reply:'',document:{format:'household-import',version:1,metadata:Array.from({length:65},(_,n)=>({kind:'location',value:'合成房间 / 储物柜 / 第'+(n+1)+'层'})),items:[]}});input.value='房间里有一个65层储物柜';input.dispatchEvent(new w.Event('input',{bubbles:true}));setTimeout(()=>[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='发送').click(),30)},50)},50)
</script>''')
        routes = {'/__v180_assistant_ui': (ROOT / 'test/v180_assistant_ui.html', 'text/html'),
                  '/__assistant_ui_mock': (mock, 'text/html'),
                  '/__assistant_ui_mock.js': (ROOT / 'test/v180_assistant_ui.mock.js', 'text/javascript'),
                  '/__assistant_ui_visual': (visual, 'text/html')}
        code = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path, (file, mime) in routes.items():
            code += 'if($path===' + json.dumps(path) + '){header("Content-Type:' + mime + ';charset=utf-8");readfile(' + json.dumps(str(file)) + ');return;}\n'
        router = temp / 'router.php'
        router.write_text(code + 'return require ' + json.dumps(str(ROOT / 'router.php')) + ';')
        with api.server(router) as (url, _data):
            client = api.Client(url)
            client.call('/items', {'name': '统一助手只读测试保留物品', 'quantity': 3}, status=201)
            before = client.call('/backup')['data']
            result = chrome_run(['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-sync', '--no-proxy-server', '--log-level=3', '--virtual-time-budget=100000', '--window-size=1600,1100', '--dump-dom', url + '/__v180_assistant_ui'], timeout=125)
            dom = result.stdout.decode(errors='replace')
            evidence = Path('/tmp/household-v180-assistant-ui.html')
            evidence.write_text(dom)
            report = re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>', dom, re.S)
            if not report:
                raise AssertionError('Missing UI report; see ' + str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):
                raise AssertionError('Unified UI failed; see ' + str(evidence))
            assert client.call('/backup')['data'] == before
            print('PASS all 12 household backup tables unchanged')
            output = Path(os.environ.get('HOME_INVENTORY_VISUAL_DIR', ROOT / '.release/v180-stage4-visual'))
            output.mkdir(exist_ok=True)
            for width, height in [(1440, 900), (1280, 600), (375, 667), (320, 568)]:
                target = output / f'assistant-preview-{width}x{height}.png'
                winpath = subprocess.check_output(['wslpath', '-w', str(target)], text=True).strip()
                chrome_run(['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--no-proxy-server', '--log-level=3', '--virtual-time-budget=8000', f'--window-size={max(500,width)},{height}', '--screenshot=' + winpath, url + f'/__assistant_ui_visual?width={width}&height={height}'], timeout=45)
                assert target.is_file()
                print('CAPTURE ' + str(target))


if __name__ == '__main__':
    main()
