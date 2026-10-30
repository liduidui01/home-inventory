#!/usr/bin/env python3
"""Year/month navigation: pure date checks, plus optional real-browser regression.

Run after the shared web build with --browser. All API data lives in a temporary
household; the browser uses a disposable profile.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
CHECKS=r'''
import assert from 'node:assert/strict';
const {dateInMonth,monthCells,monthMove,validDate,calendarEvents}=await import(MODULE);
for(const [from,to,expected] of [
 ['2028-02-29','2027-02','2027-02-28'],['2028-01-31','2028-04','2028-04-30'],
 ['2028-01-31','2028-02','2028-02-29'],['2028-01-31','2027-02','2027-02-28'],
 ['2028-12-15','2029-01','2029-01-15'],['2028-01-31','0001-02','0001-02-28'],
 ['0001-02-28','9999-12','9999-12-28'],['2028-02-29','2000-02','2000-02-29'],
 ['2028-02-29','1900-02','1900-02-28'],['2028-02-29','0096-02','0096-02-29']
])assert.equal(dateInMonth(from,to),expected,from+' to '+to);
for(const month of ['0000-01','10000-01','2028-00','2028-13','2028-1'])assert.throws(()=>dateInMonth('2028-01-31',month),RangeError);
assert.throws(()=>dateInMonth('2027-02-29','2028-01'),RangeError);
for(const month of ['0001-01','0096-02','1900-02','2000-02','9999-12']){
 for(const date of monthCells(month).filter(Boolean))assert(validDate(date),date);
}
assert.equal(monthMove('0001-01',-1),'0001-01');assert.equal(monthMove('9999-12',1),'9999-12');
assert.equal(monthMove('2028-12',1),'2029-01');assert.equal(monthMove('2029-01',-1),'2028-12');
const item={id:1,name:'物品',quantity:2,unit:'件',location:'家',due_date:'2028-02-29',purchased_date:'2028-01-31',archived_at:null};
const reminder={id:1,name:'事项',due_date:'2028-02-29',done:0,period_unit:'none',reminder_time:'09:00'};
const before=JSON.stringify([item,reminder]);calendarEvents([item],[reminder],'due');calendarEvents([item],[reminder],'purchase');dateInMonth(item.purchased_date,'2027-02');
assert.equal(JSON.stringify([item,reminder]),before);
console.log('PASS v1.6.1 year/month date navigation in '+process.env.TZ);
'''

def helpers():
    with tempfile.TemporaryDirectory(prefix='household-v161-calendar-') as directory:
        folder=Path(directory)
        config={'root':str(ROOT/'web'),'configFile':False,'logLevel':'warn','build':{'outDir':str(folder/'module'),'minify':False,'lib':{'entry':str(ROOT/'web/src/lib/calendar.ts'),'formats':['es']}}}
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';config.build.lib.fileName=()=>"calendar.mjs";await build(config);'
        subprocess.run(['node','--input-type=module','-e',code],check=True,cwd=ROOT)
        runner=folder/'check.mjs';runner.write_text(CHECKS.replace('MODULE',json.dumps((folder/'module/calendar.mjs').as_uri())))
        for zone in ['UTC','Asia/Shanghai','America/Los_Angeles','Pacific/Kiritimati']:
            subprocess.run(['node',str(runner)],env=dict(os.environ,TZ=zone),check=True,timeout=15)

def browser():
    import api
    from browser_runtime import chrome_run
    with tempfile.TemporaryDirectory(prefix='household-v161-calendar-browser-') as directory:
        router=Path(directory)/'router.php'
        router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v161_calendar"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(ROOT/'test/v161_calendar.html'))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with api.server(router) as (url,_):
            c=api.Client(url)
            c.call('/items',{'name':'年月牛奶','quantity':2,'due_date':'2028-02-29','purchased_date':'2028-01-31'},status=201)
            archived=c.call('/items',{'name':'年月归档外套','quantity':1,'purchased_date':'2028-02-29','due_date':'2028-02-29'},status=201)['id']
            c.call(f'/items/{archived}/archive',{})
            c.call('/reminders',{'name':'年月滤芯','due_date':'2028-02-29','reminder_time':'19:30','period_unit':'month'},status=201)
            before=c.call('/backup')
            for width in [1440,375,320]:
                result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000',f'--window-size={max(width+40,550)},1100','--dump-dom',url+f'/__v161_calendar?width={width}'],timeout=125)
                dom=result.stdout.decode(errors='replace');output=Path(f'/tmp/household-v161-calendar-{width}.html');output.write_text(dom)
                start=dom.find('<pre id="result"');report=dom[start:dom.find('</pre>',start)];print(report)
                if 'data-status="passed"' not in report:raise AssertionError(f'Calendar UI failed: {output}')
            after=c.call('/backup')
            assert before['data']==after['data'],'Navigation or cancel edited household data'
            print('PASS calendar interactions preserve household records')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--browser',action='store_true');args=parser.parse_args()
    helpers()
    if args.browser:browser()
