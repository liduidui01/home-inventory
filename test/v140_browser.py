#!/usr/bin/env python3
"""Actual browser checks for archive confirmation/list and household management."""
import json
from pathlib import Path
import sqlite3
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-v140-ui-') as directory:
        router=Path(directory)/'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v140_test"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v140_browser.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url,data):
            client=api.Client(url)
            client.call('/items',{'name':'等待归档的合成水杯','location':'厨房','quantity':2,'unit':'个'},status=201)
            newer=client.call('/items',{'name':'归档时间较新的旧编号','quantity':1},status=201)['id']
            older=client.call('/items',{'name':'归档时间较旧的新编号','quantity':1},status=201)['id']
            client.call('/items/'+str(newer)+'/archive',{})
            client.call('/items/'+str(older)+'/archive',{})
            invite=client.call('/family/invite',{'name':'已加入待移除家人'},status=201)
            guest=api.Client(url,owner=False)
            guest.call('/invitations/'+invite['token'],{})
            with sqlite3.connect(data/'household.db') as database:
                database.execute("UPDATE items SET archived_at='2026-01-02 09:00:00' WHERE id=?",(newer,))
                database.execute("UPDATE items SET archived_at='2026-01-01 09:00:00' WHERE id=?",(older,))
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=65000','--window-size=1200,1000','--dump-dom',url+'/__v140_test'],timeout=85)
            dom=result.stdout.decode('utf-8',errors='replace')
            Path('/tmp/household-v140-browser.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)]
            print(report)
            if 'data-status="passed"' not in report:raise SystemExit('v1.4 UI check failed; see /tmp/household-v140-browser.html')

if __name__=='__main__':main()
