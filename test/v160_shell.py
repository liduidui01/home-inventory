#!/usr/bin/env python3
"""Actual browser checks for global search, calendar, dialogs and shared pagination."""
import json
from pathlib import Path
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='household-v160-shell-') as directory:
        router=Path(directory)/'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v160_shell"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v160_shell.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url,data):
            c=api.Client(url)
            c.call('/items',{'name':'日历牛奶','quantity':2,'location':'厨房','note':'蓝色保温关键词','due_date':'2028-02-29','purchased_date':'2028-01-01'},status=201)
            old=c.call('/items',{'name':'归档外套','quantity':1,'due_date':'2028-02-29','purchased_date':'2028-02-29'},status=201)['id']
            c.call(f'/items/{old}/archive',{})
            c.call('/reminders',{'name':'日历滤芯','due_date':'2028-02-29','reminder_time':'19:30','period_unit':'month'},status=201)
            for n in range(41):c.call('/metadata',{'kind':'location','value':f'分页位置{n:02}'},status=201)
            r=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000','--window-size=1440,1100','--dump-dom',url+'/__v160_shell'],timeout=125)
            dom=r.stdout.decode(errors='replace');Path('/tmp/household-v160-shell.html').write_text(dom)
            start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
            if 'data-status="passed"' not in report:raise SystemExit('Shell UI failed: /tmp/household-v160-shell.html')

if __name__=='__main__':main()
