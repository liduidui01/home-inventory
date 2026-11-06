#!/usr/bin/env python3
"""Actual AI settings UI with a synthetic native bridge and disposable household."""
from html import unescape
import json,os,re,subprocess,tempfile
from pathlib import Path
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]

def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v170-stage2-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Build the isolated stage2 frontend first')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-ai-ui-') as directory:
        temp=Path(directory);mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__ai_mock_bridge.js"></script>'))
        visual=temp/'visual.html';visual.write_text('''<!doctype html><meta charset="utf-8"><style>body{margin:0}iframe{border:0;height:1100px}</style><iframe title="合成AI配置"></iframe><script>const f=document.querySelector('iframe');f.style.width=new URL(location.href).searchParams.get('width')+'px';f.src='/__ai_mock?scenario=seeded';const t=setInterval(()=>{const p=f.contentDocument?.querySelector('.ai-connection-settings');if(p?.querySelector('[name=ai-model]')){p.scrollIntoView({block:'start'});clearInterval(t)}},50)</script>''')
        routes={'/__v170_ai_settings':ROOT/'test/v170_ai_settings.html','/__ai_mock':mock,'/__ai_mock_bridge.js':ROOT/'test/v170_ai_settings.mock.js','/__ai_visual':visual}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,file in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+('text/javascript' if path.endswith('.js') else 'text/html')+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            client=api.Client(url);client.call('/items',{'name':'合成AI配置保留物品','quantity':3},status=201);before=client.call('/backup')['data']
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000','--window-size=1440,1100','--dump-dom',url+'/__v170_ai_settings'],timeout=125)
            dom=result.stdout.decode(errors='replace');Path('/tmp/household-v170-ai-settings.html').write_text(dom)
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('No AI UI report')
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('AI settings check failed; /tmp/household-v170-ai-settings.html')
            assert client.call('/backup')['data']==before;print('PASS all household tables unchanged by AI configuration tests')
            output=ROOT/'.release/v170-stage2-visual';output.mkdir(exist_ok=True)
            for width in [375,1440]:
                target=output/f'ai-settings-{width}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=12000',f'--window-size={max(width,500)},1100','--screenshot='+winpath,url+f'/__ai_visual?width={width}'],timeout=60)
                assert target.is_file();print('CAPTURE '+str(target))
if __name__=='__main__':main()
