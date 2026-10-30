#!/usr/bin/env python3
"""Capture v1.6.1 responsive layouts using disposable, synthetic family data."""
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlencode
import api
from browser_runtime import chrome_run
from v160_visual import seed, HARNESS as BASE
ROOT=Path(__file__).resolve().parents[1]
HARNESS=BASE.replace("mode==='calendar'", "mode.startsWith('calendar')").replace("mode==='settings'?'/settings'", "mode.startsWith('settings')?'/settings?section='+mode.split('-')[1]")
HARNESS=HARNESS.replace("await sleep(250);", "if(mode==='calendar-choice'){d.querySelector('.calendar-month-trigger').click();await wait(()=>d.querySelector('dialog[open]'),'年月选择未出现')}if(params.get('zoom')){d.documentElement.style.fontSize='20px';d.body.style.zoom='1.25'}await sleep(250);")

def main():
    output=ROOT/'.release/v161-visual';output.mkdir(parents=True,exist_ok=True);reports=[]
    with tempfile.TemporaryDirectory(prefix='household-v161-visual-') as temp:
        temp=Path(temp);html=temp/'visual.html';html.write_text(HARNESS);router=temp/'router.php';router.write_text('<?php if(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v161_visual"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(html))+');return;}return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            seed(api.Client(url))
            cases=[('cards',375,False),('cards',1440,False),('compact',320,False),('bulk-compact',375,False),('calendar',320,False),('calendar',375,False),('calendar-choice',375,False),('calendar-choice',1440,False)]
            cases += [('settings-'+group,width,False) for group in ['storage','family','devices','data'] for width in [375,1920]]
            cases += [('cards',414,True),('settings-storage',414,True),('settings-data',414,True)]
            for mode,width,zoom in cases:
                screenshot=output/f'{mode}-{width}{"-zoom" if zoom else ""}.png';winpath=subprocess.check_output(['wslpath','-w',str(screenshot)],text=True).strip()
                result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--force-device-scale-factor=1','--virtual-time-budget=16000',f'--window-size={max(width,500)},1100','--screenshot='+winpath,'--dump-dom',url+'/__v161_visual?'+urlencode({'mode':mode,'width':width,'zoom':'1' if zoom else ''})],timeout=65)
                dom=result.stdout.decode('utf-8',errors='replace');(output/(screenshot.stem+'.html')).write_text(dom);match=re.search(r'<pre\b[^>]*\bid="report"[^>]*>(.*?)</pre>',dom,re.S)
                if not match:raise AssertionError('No visual report')
                report=json.loads(unescape(match.group(1)));report['zoom']=zoom;reports.append(report)
                if 'data-status="passed"' not in match.group(0):raise AssertionError(report)
                print('PASS '+json.dumps(report,ensure_ascii=False),flush=True)
    (output/'reports.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2));print(str(len(reports))+' v1.6.1 layout captures passed.')
if __name__=='__main__':main()
