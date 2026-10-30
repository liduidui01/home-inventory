#!/usr/bin/env python3
"""Calendar date boundaries and event semantics in two process-local time zones."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
CHECKS=r'''
import assert from 'node:assert/strict';
const {monthCells,monthMove,validDate,calendarEvents}=await import(MODULE);
assert(validDate('2028-02-29'));assert(!validDate('2027-02-29')&&!validDate('2028-02-30')&&!validDate('0000-01-01'));
assert.equal(monthCells('2028-02').filter(Boolean).length,29);
assert.equal(monthCells('2027-02').filter(Boolean).length,28);
assert.equal(monthCells('2028-01').filter(Boolean).length,31);
assert.equal(monthCells('2028-02')[1],'2028-02-01');
assert.equal(monthMove('2027-12',1),'2028-01');assert.equal(monthMove('2028-01',-1),'2027-12');
assert.equal(monthMove('0001-01',-1),'0001-01');assert.equal(monthMove('9999-12',1),'9999-12');
const item={id:1,name:'有效物品',quantity:1,unit:'件',location:'家',due_date:'2028-02-29',purchased_date:'2028-01-01',archived_at:null};
const archived={...item,id:2,name:'归档物品',archived_at:'2028-01-01'};
const reminder={id:1,name:'周期事项',done:0,due_date:'2028-02-29',reminder_time:'19:30',period_unit:'month'};
const due=calendarEvents([item,archived],[reminder,{...reminder,id:2,done:1}],'due');
assert.equal(due.length,2);assert(due.some(x=>x.kind==='reminder'&&x.id===1));assert(!due.some(x=>x.name==='归档物品'));
const purchase=calendarEvents([item,archived],[reminder],'purchase');assert.equal(purchase.length,2);assert(purchase.find(x=>x.id===2).archived);assert(purchase.every(x=>x.kind==='purchase'));
assert.deepEqual(calendarEvents([{...item,due_date:null,purchased_date:null}],[],'due'),[]);
assert.equal(item.due_date,'2028-02-29');assert.equal(reminder.due_date,'2028-02-29');
console.log('PASS calendar boundaries, leap dates and event rules in '+process.env.TZ);
'''

def main():
    with tempfile.TemporaryDirectory(prefix='household-calendar-') as directory:
        folder=Path(directory)
        config={'root':str(ROOT/'web'),'configFile':False,'logLevel':'warn','build':{'outDir':str(folder/'module'),'minify':False,'lib':{'entry':str(ROOT/'web/src/lib/calendar.ts'),'formats':['es']}}}
        code='import {build} from '+json.dumps(str(ROOT/'web/node_modules/vite/dist/node/index.js'))+';const config='+json.dumps(config)+';config.build.lib.fileName=()=>"calendar.mjs";await build(config);'
        subprocess.run(['node','--input-type=module','-e',code],check=True,cwd=ROOT)
        runner=folder/'check.mjs';runner.write_text(CHECKS.replace('MODULE',json.dumps((folder/'module/calendar.mjs').as_uri())))
        for zone in ['Asia/Shanghai','America/Los_Angeles']:
            subprocess.run(['node',str(runner)],env=dict(os.environ,TZ=zone),check=True,timeout=15)

if __name__=='__main__':main()
