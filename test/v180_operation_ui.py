#!/usr/bin/env python3
"""Stage 6 operation confirmation UI against real PHP and synthetic native AI."""
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v180-stage6-web')).resolve()
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-operation-ui-') as directory:
        temp=Path(directory)
        base=(build/'index.html').read_text().replace('<head>','<head><script src="/__operation_ui_mock.js"></script>')
        page=temp/'page.html';page.write_text(base.replace('</body>','<pre id="result" hidden data-status="running">running</pre>'+(ROOT/'test/v180_operation_ui.html').read_text()+'</body>'))
        visual=temp/'visual.html';visual.write_text(base)
        capture=temp/'capture.html';capture.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{border:0;display:block}</style><iframe title="物品操作预览"></iframe><script>const p=new URL(location.href).searchParams,f=document.querySelector('iframe');f.style.width=p.get('width')+'px';f.style.height=p.get('height')+'px';f.src='/__operation_ui?visual=1'</script>''')
        router=temp/'router.php'
        router.write_text('<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
            'if($path==="/__operation_ui"){header("Content-Type:text/html;charset=utf-8");readfile(isset($_GET["visual"])?'+json.dumps(str(visual))+':'+json.dumps(str(page))+');return;}\n'
            'if($path==="/__operation_ui_capture"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(capture))+');return;}\n'
            'if($path==="/__operation_ui_mock.js"){header("Content-Type:text/javascript;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v180_operation_ui.mock.js'))+');return;}\n'
            'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_data):
            client=api.Client(url)
            document={'format':'household-import','version':1,'metadata':[{'kind':'location','value':'合成书房 / 抽屉'},{'kind':'location','value':'合成客厅 / 抽屉'},{'kind':'category','value':'电子产品'},{'kind':'category','value':'食品'}],'items':[
                {'name':'合成充电线','quantity':1,'unit':'条','category':'电子产品','location':'合成书房 / 抽屉','note':'合成原备注'},
                {'name':'合成充电线','quantity':2,'unit':'条','category':'电子产品','location':'合成客厅 / 抽屉'},
                {'name':'合成果汁','quantity':3,'unit':'瓶','category':'食品','location':'合成厨房 / 冰箱'},
                {'name':'合成长名称物品用于窄屏修改预览验证完整名称和数量位置不能遮挡确认按钮','quantity':4,'unit':'件','category':'未分类','location':'合成杂物柜'}]}
            generation=client.call('/ai/context')['generation']
            preview=client.call('/ai/actions/preview',{'generation':generation,'mode':'daily','document':document})
            client.call('/ai/actions/commit',{'generation':generation,'mode':'daily','document':document,'request_id':'v180_operation_ui_seed','preview_hash':preview['hash']})
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000','--window-size=1500,1100','--dump-dom',url+'/__operation_ui'],timeout=125)
            dom=run.stdout.decode(errors='replace');evidence=Path('/tmp/household-v180-operation-ui.html');evidence.write_text(dom)
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('No operation UI report; see '+str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('Operation UI failed; see '+str(evidence))
            output=ROOT/'.release/v180-stage6-visual';output.mkdir(exist_ok=True)
            for width,height in [(1440,900),(1280,600),(375,667),(320,568)]:
                path=output/f'operation-preview-{width}x{height}.png';winpath=subprocess.check_output(['wslpath','-w',str(path)],text=True).strip()
                chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=8000',f'--window-size={max(500,width)},{height}','--screenshot='+winpath,url+f'/__operation_ui_capture?width={width}&height={height}'],timeout=45)
                assert path.is_file();print('CAPTURE '+str(path))

if __name__=='__main__':main()
