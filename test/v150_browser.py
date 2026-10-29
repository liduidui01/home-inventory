#!/usr/bin/env python3
"""v1.5 daily inventory operations against an isolated database and actual browser."""
import json
from pathlib import Path
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-v150-ui-') as directory:
        router=Path(directory)/'router.php'
        router.write_text('<?php\n$testPath=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);if($testPath==="/__v150_test"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v150_browser.html'))+');return;}if($testPath==="/__v150_example"){header("Content-Type:application/json");readfile('+json.dumps(str(ROOT/'skills/household-organizer/assets/example.json'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url,data):
            client=api.Client(url)
            for n in range(64):client.call('/items',{'name':f'跨页物品{n+1:02}','quantity':1,'purchased_date':'2026-01-01'},status=201)
            for name,date in [('排序最新','2026-10-20'),('排序较旧','2025-01-01'),('排序缺失',None)]:
                client.call('/items',{'name':name,'quantity':2,'purchased_date':date},status=201)
            for name in ['原有归档甲','原有归档乙']:
                item=client.call('/items',{'name':name,'quantity':1},status=201)['id']
                client.call(f'/items/{item}/archive',{})
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=95000','--window-size=1200,1000','--dump-dom',url+'/__v150_test'],timeout=120)
            dom=result.stdout.decode('utf-8',errors='replace')
            Path('/tmp/household-v150-browser.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)]
            print(report)
            if 'data-status="passed"' not in report:raise SystemExit('v1.5 UI check failed; see /tmp/household-v150-browser.html')

if __name__=='__main__':main()
