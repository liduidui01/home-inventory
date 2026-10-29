#!/usr/bin/env python3
"""Capture real UI pages with synthetic inventory, isolated Chrome and a disposable DB.

Uses only existing local PHP/Windows Chrome. Does not read household backups or
orders. Screenshots and layout reports are written to ignored .release/ui-visual.
"""
import argparse
import base64
import contextlib
import datetime as dt
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlencode
sys.dont_write_bytecode=True
from api import server

ROOT=Path(__file__).resolve().parents[1]
CHROME=Path('/mnt/c/Program Files/Google/Chrome/Application/chrome.exe')
HARNESS=r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>合成数据界面检查</title>
<style>html,body{margin:0;padding:0;background:#f5f6f1}iframe{display:block;border:0;height:100vh}pre{display:none}</style>
<pre id="visual-report" data-status="running"></pre><iframe title="合成数据应用界面"></iframe>
<script type="module">
const report=document.querySelector('#visual-report'),frame=document.querySelector('iframe'),params=new URLSearchParams(location.search)
const width=Number(params.get('width'))||1200,route=params.get('route')||'/items',mode=params.get('mode')||''
frame.style.width=width+'px';frame.src=route
const wait=async(test,message)=>{for(let n=0;n<300;n++){if(test())return;await new Promise(r=>setTimeout(r,30))}throw Error(message)}
try{
 await wait(()=>frame.contentDocument?.querySelector('.main-nav')&&!frame.contentDocument.querySelector('.page-state'),'Page did not become ready')
 const d=frame.contentDocument,w=frame.contentWindow
 if(mode==='archive'){d.querySelector('.summary-archive').click();await wait(()=>d.querySelector('.archive-heading'),'Archive did not open')}
 if(mode==='archive-dialog'){d.querySelector('.item-card [title=归档]').click();await wait(()=>d.querySelector('dialog[open]'),'Archive confirmation did not open')}
 if(mode==='dialog'){
  ;[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='登记物品').click()
  await wait(()=>d.querySelector('dialog[open]'),'Item dialog did not open')
  const name=d.querySelector('[name=name]');name.value='合成测试：超长物品名称需要完整显示并可以正常编辑';name.dispatchEvent(new Event('input',{bubbles:true}))
 }
 if(mode==='history'){
  d.querySelector('.item-card [title="变更历史"]').click()
  await wait(()=>d.querySelector('.history-list li'),'History did not render')
  const first=d.querySelector('.history-list li').textContent
  d.querySelector('[aria-label="下一页物品记录"]').scrollIntoView({block:'end',behavior:'auto'})
  d.querySelector('[aria-label="下一页物品记录"]').click()
  await wait(()=>d.querySelector('.history-list li').textContent!==first,'History next page did not change records')
  await new Promise(r=>setTimeout(r,40))
  if(d.querySelector('dialog').scrollTop>5)throw Error('History pagination did not return to the beginning of the records')
 }
 if(mode==='import'){
  ;[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='CSV / JSON 表格').click()
  await wait(()=>d.querySelector('[name=import-content]'),'CSV content field did not open')
  const text=d.querySelector('[name=import-content]');text.value='名称,分类,数量,购买时间,备注\n合成洗衣液,日用品,2,2026-10-01,请按包装补充保质期\n合成棉质衬衫,衣物,1,2026-09-01,衣柜下层\n合成长标题物品用于检查表格换行和完整显示,未分类,3,2026-10-05,来源信息也应该正常换行';text.dispatchEvent(new Event('input',{bubbles:true}))
  await new Promise(r=>setTimeout(r,30))
  ;[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='预览并自动分类').click()
  await wait(()=>d.querySelector('.order-import-result-title'),'Preview did not render')
  d.querySelector('.import-result').scrollIntoView({block:'start',behavior:'auto'})
 }
 await new Promise(r=>setTimeout(r,130))
 const clientWidth=d.documentElement.clientWidth
 const overflow=[...d.querySelectorAll('body *')].filter(el=>{const style=w.getComputedStyle(el),r=el.getBoundingClientRect();return style.position!=='fixed'&&style.display!=='none'&&r.width>0&&r.right>clientWidth+2&&!el.closest('.responsive-table')&&!el.closest('.checklist-nav')&&!el.closest('dialog:not([open])')}).slice(0,8).map(el=>({tag:el.tagName,class:el.className,right:el.getBoundingClientRect().right}))
 const values={route,mode,width:w.innerWidth,clientWidth,documentWidth:d.documentElement.scrollWidth,height:w.innerHeight,navCount:d.querySelectorAll('.main-nav a').length,itemCards:d.querySelectorAll('.item-card').length,reminderRows:d.querySelectorAll('.reminder-row').length,listEntries:d.querySelectorAll('.checklist-entries li').length,itemOptions:d.querySelector('[name=list-item]')?.options.length||0,historyRows:d.querySelectorAll('.history-list li').length,overflow}
 if(values.width!==width||values.documentWidth>clientWidth+2)throw Error('Horizontal overflow: '+JSON.stringify(values))
 if(values.navCount!==4)throw Error('Expected four navigation destinations')
 if(values.itemCards>60||values.listEntries>50||values.reminderRows>90)throw Error('Visible rows exceed page limits')
 if(values.itemOptions>81)throw Error('Item picker created too many options')
 if(mode==='history'&&values.historyRows!==50)throw Error('History rendering was not limited to one page')
 report.textContent=JSON.stringify(values);report.dataset.status='passed'
}catch(error){report.textContent=JSON.stringify({error:String(error.stack||error),body:frame.contentDocument?.body.innerText.slice(0,500)});report.dataset.status='failed'}
</script></html>'''


def seed(directory:Path,count:int):
    today=dt.date.today()
    rows=[{'name':f'合成库存物品 {n:05}','category':'未分类','location':'储物间','quantity':1,'unit':'件','note':'仅用于界面与性能验证的合成记录。'} for n in range(count-8)]
    examples=[
        {'name':'长标题测试：适合四季穿着的纯棉衬衫与宽松休闲长裤组合，完整名称可以在编辑窗口查看','category':'衣物','location':'衣柜 / 下层','quantity':2,'unit':'件','season':'四季'},
        {'name':'厨房纸巾','category':'日用品','location':'厨房 / 上柜','quantity':12,'unit':'包','min_quantity':4},
        {'name':'空气净化器替换滤芯','category':'家电','location':'储物间 / 收纳盒','quantity':2,'unit':'个'},
        {'name':'旅行充电器','category':'工具','location':'玄关 / 抽屉','quantity':1,'unit':'个','tags':['旅行']},
        {'name':'常备药盒','category':'药品','location':'客厅 / 药品箱','quantity':1,'unit':'盒','due_date':str(today-dt.timedelta(days=2))},
        {'name':'亲肤纯棉长袖衬衫','category':'衣物','location':'衣柜 / 挂衣区','quantity':2,'unit':'件','price':198,'season':'春秋','tags':['常用']},
        {'name':'家庭装洗衣液','category':'日用品','location':'阳台 / 收纳柜','quantity':1,'unit':'瓶','min_quantity':2,'tags':['备用']},
        {'name':'低温鲜牛奶','category':'食品','location':'冰箱 / 冷藏层','quantity':3,'unit':'瓶','due_date':str(today+dt.timedelta(days=4)),'tags':['早餐']},
    ]
    for example in examples:
        rows.append({'purchased_date':str(today-dt.timedelta(days=12)),'note':'这是一条合成示例记录。\n用于检查长备注与来源信息，不代表真实家庭数据。',**example})
    php=r'''<?php
require $argv[1].'/server/Store.php';
$s=new Household\Store($argv[2]);$rows=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
$s->transaction(function()use($s,$rows){foreach($rows as $row)$s->saveItem($row);});
$s->saveSettings(['family_name'=>'示例家庭','reminder_days'=>7]);
$s->archive(1,true);$s->archive(2,true);
$s->transaction(function()use($s,$rows){for($i=0;$i<130;$i++)$s->run("INSERT INTO item_history(item_id,action,detail,member_id) VALUES(?, 'edit', ?, 1)",[count($rows),'合成历史记录 '.($i+1)]);});
$first=$s->saveList(['name'=>'周末短途旅行','note'=>'出发前看一遍，准备好后勾选。']);
$second=$s->saveList(['name'=>'日常出门','note'=>'钥匙、证件与随身物品']);
$s->saveList(['name'=>'家庭应急包','note'=>'定期检查、按需补充']);
$names=['身份证与证件','手机与充电线','旅行水杯','洗漱包','一套换洗衣物','雨伞'];
$s->transaction(function()use($s,$first,$names){for($i=0;$i<126;$i++){$e=$s->saveListEntry($first['id'],['title'=>$i<6?$names[$i]:'合成准备项目 '.($i+1),'quantity'=>1]);if($i<3)$s->toggleEntry($e['id'],['checked'=>true]);}});
$s->saveListEntry($second['id'],['title'=>'备用钥匙','quantity'=>1]);
$today=new DateTimeImmutable('today',new DateTimeZone('Asia/Shanghai'));
$s->saveReminder(['name'=>'更换饮水机滤芯','due_date'=>$today->modify('+3 days')->format('Y-m-d'),'period_unit'=>'month','period_interval'=>3,'note'=>'更换后清洗储水盒']);
$s->saveReminder(['name'=>'清洁空调过滤网','due_date'=>$today->modify('+7 days')->format('Y-m-d'),'period_unit'=>'month','period_interval'=>1]);
$s->saveReminder(['name'=>'家庭保险续期','due_date'=>$today->modify('+15 days')->format('Y-m-d'),'period_unit'=>'none']);
echo count($rows).' synthetic items seeded';
'''
    script=directory/'seed.php';script.write_text(php)
    result=subprocess.run(['php',str(script),str(ROOT),str(directory)],input=json.dumps(rows,ensure_ascii=False).encode(),capture_output=True,timeout=60)
    if result.returncode:raise RuntimeError(result.stderr.decode())
    print(result.stdout.decode(),flush=True)


@contextlib.contextmanager
def local_profiles():
    powershell='/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe'
    create="[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false); $p=Join-Path ([IO.Path]::GetTempPath()) ('HomeInventory-UiVisual-'+[Guid]::NewGuid().ToString('N')); $null=New-Item -ItemType Directory -Path $p; [Console]::Write($p)"
    encoded=base64.b64encode(create.encode('utf-16le')).decode()
    result=subprocess.run([powershell,'-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,timeout=15)
    if result.returncode:raise RuntimeError('Could not create isolated Windows browser profile')
    profile=result.stdout.decode('utf-8').strip()
    try:yield profile
    finally:
        cleanup=r"""$ErrorActionPreference='Stop';$p='__PROFILE__';$full=[IO.Path]::GetFullPath($p);$parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\');if(([IO.Path]::GetDirectoryName($full)-ne $parent)-or([IO.Path]::GetFileName($full)-notmatch '^HomeInventory-UiVisual-[a-f0-9]{32}$')){throw 'Refusing unsafe browser profile cleanup'};if(Test-Path -LiteralPath $full){Remove-Item -LiteralPath $full -Recurse -Force}"""
        cleanup=cleanup.replace('__PROFILE__',profile.replace("'","''"))
        encoded=base64.b64encode(cleanup.encode('utf-16le')).decode()
        subprocess.run([powershell,'-NoProfile','-NonInteractive','-EncodedCommand',encoded],check=True,timeout=15,capture_output=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count',type=int,default=10008)
    args=parser.parse_args()
    output=ROOT/'.release/ui-visual';output.mkdir(parents=True,exist_ok=True)
    if not CHROME.is_file():raise SystemExit('Existing Windows Chrome is required')
    reports=[]
    with tempfile.TemporaryDirectory(prefix='household-ui-visual-') as temporary, local_profiles() as profiles:
        temporary=Path(temporary);html=temporary/'visual.html';html.write_text(HARNESS)
        router=temporary/'router.php';router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__visual"){header("Content-Type: text/html; charset=UTF-8");readfile('+json.dumps(str(html))+');return;}\nreturn require '+json.dumps(str(ROOT/'router.php'))+';\n')
        with server(router) as (url,data):
            seed(data,args.count)
            cases=[('items',1200,''),('items',1440,''),('reminders',1200,''),('lists',1200,''),('settings',1200,''),('items',375,''),('settings',375,''),('lists',375,''),('reminders',320,''),('items',1200,'dialog'),('items',1200,'history'),('settings',1200,'import'),('settings',375,'import'),('items',1200,'archive'),('items',375,'archive'),('items',320,'archive-dialog')]
            for index,(route,width,mode) in enumerate(cases):
                stem=route+'-'+str(width)+(('-'+mode) if mode else '')
                win=lambda p:subprocess.check_output(['wslpath','-w',str(p)],text=True).strip()
                screenshot=output/(stem+'.png')
                process=subprocess.run([str(CHROME),'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--force-device-scale-factor=1','--user-data-dir='+profiles+'\\profile-'+str(index),'--virtual-time-budget=18000',f'--window-size={width},1000','--screenshot='+win(screenshot),'--dump-dom',url+'/__visual?'+urlencode({'route':'/'+route,'width':width,'mode':mode})],capture_output=True,timeout=60)
                dom=process.stdout.decode('utf-8',errors='replace');(output/(stem+'.html')).write_text(dom)
                result=re.search(r'<pre\b[^>]*\bid="visual-report"[^>]*>(.*?)</pre>',dom,re.S)
                if not result:raise RuntimeError('No layout report: '+process.stderr.decode('utf-8',errors='replace')[-1000:])
                raw=unescape(result.group(1));
                if not raw.strip():raise RuntimeError('Visual harness remained running: '+process.stderr.decode('utf-8',errors='replace')[-1200:])
                report=json.loads(raw);reports.append(report)
                if 'data-status="passed"' not in result.group(0):
                    (output/'reports.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2));raise AssertionError(report)
                print('PASS '+stem+' '+json.dumps(report,ensure_ascii=False),flush=True)
    (output/'reports.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2))
    print(str(len(reports))+' visual/layout captures passed; all input data was synthetic.',flush=True)


if __name__=='__main__':main()
