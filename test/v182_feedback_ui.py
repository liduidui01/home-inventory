#!/usr/bin/env python3
"""Focused connection-result and reminder return regressions; synthetic local data only."""
from html import unescape
import datetime as dt
import json
import os
from pathlib import Path
import re
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v182-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Provide an isolated frontend using HOME_INVENTORY_TEST_WEB')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-feedback-ui-') as directory:
        temp=Path(directory)
        mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__v182_feedback_mock.js"></script>'))
        fixture=temp/'mock.js'
        fixture.write_text((ROOT/'test/v181_relay_ui.mock.js').read_text().replace("case 'chat.generate':{","case 'chat.generate':{\n    if(mock.mode==='error')return JSON.stringify({ok:false,error:{code:'unauthorized',message:'raw-sensitive-provider-body'}})"))
        routes={'/__v182_feedback_ui':(ROOT/'test/v182_feedback_ui.html','text/html'),'/__v182_feedback_mock':(mock,'text/html'),'/__v182_feedback_mock.js':(fixture,'text/javascript')}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_data):
            c=api.Client(url);today=str(dt.date.today())
            document={'format':'household-import','version':1,'items':[{'name':f'合成提醒物品{n:02}','quantity':1,'unit':'件','category':'日用品','min_quantity':2,'due_date':today,'purchased_date':today,'reminder_days':7} for n in range(64)]}
            preview=c.call('/household-import/preview',{'document':document});c.call('/household-import/commit',{'document':document,'hash':preview['hash']})
            c.call('/reminders',{'name':'合成提醒已完成事项','due_date':today,'period_unit':'none'},status=201)
            before=c.state();quantities={i['id']:i['quantity'] for i in before['items']}
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=120000','--window-size=1600,1100','--dump-dom',url+'/__v182_feedback_ui'],timeout=150)
            dom=run.stdout.decode(errors='replace');evidence=Path('/tmp/household-v182-feedback-ui.html');evidence.write_text(dom)
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('Missing feedback UI report: '+str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('Feedback UI failed: '+str(evidence))
            after=c.state()
            assert {i['id']:i['quantity'] for i in after['items']}==quantities
            assert after['reminders']==before['reminders'] and after['lists']==before['lists']
            assert sum(i['note']=='v182 explicit note edit' for i in after['items'])==1
            print('PASS only one explicit note edit; all item quantities, reminders and lists preserved')

if __name__=='__main__':main()
