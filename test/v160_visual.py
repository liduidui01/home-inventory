#!/usr/bin/env python3
"""Actual desktop/phone layout checks with synthetic inventory and outfits."""
import argparse
import base64
from html import unescape
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlencode
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]
HARNESS=r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>html,body{margin:0;padding:0;background:#f5f6f1}iframe{border:0;height:100vh;display:block}pre{display:none}</style><pre id="report" data-status="running"></pre><iframe title="v1.6合成家庭界面"></iframe><script type="module">
const report=document.querySelector('#report'),frame=document.querySelector('iframe'),params=new URLSearchParams(location.search),mode=params.get('mode'),width=+params.get('width');frame.style.width=width+'px';
const sleep=ms=>new Promise(r=>setTimeout(r,ms)),wait=async(fn,label)=>{for(let i=0;i<400;i++){if(fn())return;await sleep(30)}throw Error(label)};
try{
 frame.src=mode==='calendar'?'/reminders?view=calendar&date=2026-10-01&mode=purchase':mode==='settings'?'/settings':mode.startsWith('out')?'/lists':'/items';await wait(()=>frame.contentDocument?.querySelector('.main-nav')&&!frame.contentDocument.querySelector('.page-state'),'页面未就绪');const d=frame.contentDocument,w=frame.contentWindow,b=text=>[...d.querySelectorAll('button')].find(el=>el.textContent.trim()===text);
 if(mode.includes('compact')){[...d.querySelectorAll('button')].find(el=>el.textContent.includes('显示方式：')).click();await wait(()=>d.querySelector('input[name="item-view-choice"]'),'显示选择未出现');d.querySelector('input[value=compact]').click();b('应用显示方式').click();await wait(()=>d.querySelector('.compact-item'),'紧凑列表未出现')}
 if(mode==='bulk-compact'){b('批量选择').click();await wait(()=>b('选择当前页'),'批量工具栏未出现');b('选择当前页').click();await wait(()=>d.querySelector('.compact-select input:checked'),'选择状态未出现')}
 if(mode.startsWith('outfit')){d.querySelector('[aria-label="选择清单"]').querySelectorAll('button')[1].click();await wait(()=>d.querySelector('.outfit-sections'),'穿搭未出现');if(mode==='outfit-form'){d.querySelector('[aria-label="编辑通勤穿搭"]').click();await wait(()=>d.querySelector('.outfit-picker-grid'),'穿搭编辑未出现')}}
 if(mode.startsWith('outing')){d.querySelector('[aria-label="选择清单"]').querySelectorAll('button')[0].click();await wait(()=>d.querySelector('.checklist-entries'),'出门清单未出现');if(mode==='outing-form'){d.querySelector('[aria-label="编辑旅游准备"]').click();await wait(()=>d.querySelector('.outing-drafts'),'出门编辑未出现')}}
 if(mode==='calendar')await wait(()=>d.querySelector('.calendar-panel'),'日历未出现');
 if(width<700&&!mode.endsWith('form'))(d.querySelector('.compact-inventory')||d.querySelector('.outfit-sections')||d.querySelector('.checklist-layout .panel')||d.querySelector('.inventory-toolbar'))?.scrollIntoView({block:'start'});
 await sleep(250);if(mode==='cards'||mode.includes('compact')||mode.startsWith('outfit'))await wait(()=>d.querySelector('.item-photo-open img'),'主图未显示');
 const overflow=[...d.querySelectorAll('body *')].filter(el=>{const s=w.getComputedStyle(el),r=el.getBoundingClientRect();return s.display!=='none'&&s.position!=='fixed'&&r.width>0&&r.right>d.documentElement.clientWidth+2&&!el.closest('dialog:not([open])')&&!el.closest('.responsive-table')}).slice(0,8).map(el=>({tag:el.tagName,class:el.className,right:el.getBoundingClientRect().right}));
 const values={mode,width,documentWidth:d.documentElement.scrollWidth,clientWidth:d.documentElement.clientWidth,overflow,photos:d.querySelectorAll('.item-photo-open img').length};if(values.documentWidth>values.clientWidth+2||overflow.length)throw Error('横向溢出 '+JSON.stringify(values));report.dataset.status='passed';report.textContent=JSON.stringify(values);
}catch(error){report.dataset.status='failed';report.textContent=JSON.stringify({error:String(error.stack||error),body:frame.contentDocument?.body.innerText.slice(0,700)})}
</script></html>'''

def seed(client):
    photo={'mime':'image/jpeg','data':base64.b64encode((ROOT/'web/android/app/src/test/resources/fixtures/plain.jpg').read_bytes()).decode()}
    outfit=[]
    for name,label,slot in [('四季纯棉长袖衬衫','上身','upper'),('浅色外套','上身','upper'),('日常休闲长裤','下身','lower'),('舒适运动鞋','鞋子','shoes'),('通勤配饰','配饰','accessory')]:
        result=client.call('/items',{'name':name,'quantity':1,'unit':'件','location':'卧室 / 衣柜 / 第三层','category':'衣物','purchased_date':'2026-10-01','tags':[label,'通勤'],'photo':photo},status=201)
        outfit.append({'item_id':result['id'],'title':name,'quantity':1,'slot':slot})
    client.call('/items',{'name':'无图长名称的备用旅行充电器和充电线组合','quantity':2,'unit':'套','category':'工具','location':'玄关 / 抽屉'},status=201)
    client.call('/lists',{'name':'旅游准备','kind':'outing','scene':'travel','note':'出发前按实际情况调整','entries':[{'title':'身份证或护照','quantity':1,'checked':True},{'title':'手机与充电器','quantity':1},{'title':'换洗衣物与洗漱用品','quantity':2},{'title':'出发前检查门窗和电源','quantity':1}]},status=201)
    client.call('/lists',{'name':'通勤穿搭','kind':'outfit','scene':None,'note':'上身可以叠穿，主图来自原衣物','entries':outfit},status=201)

def main():
    p=argparse.ArgumentParser();p.add_argument('--mode');args=p.parse_args()
    output=ROOT/'.release/v160-visual';output.mkdir(parents=True,exist_ok=True);reports=[]
    with tempfile.TemporaryDirectory(prefix='household-v160-visual-') as temp:
        temp=Path(temp);html=temp/'visual.html';html.write_text(HARNESS);router=temp/'router.php';router.write_text('<?php if(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v160_visual"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(html))+');return;}return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            seed(api.Client(url))
            cases=[('cards',1440),('cards',375),('compact',1920),('compact',320),('bulk-compact',375),('outfit',1440),('outfit',375),('outfit',320),('outing',1440),('outing',375),('outfit-form',375),('outing-form',320),('calendar',320),('calendar',375),('settings',1920)]
            for mode,width in cases:
                if args.mode and mode!=args.mode:continue
                screenshot=output/f'{mode}-{width}.png';winpath=subprocess.check_output(['wslpath','-w',str(screenshot)],text=True).strip()
                result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--force-device-scale-factor=1','--virtual-time-budget=16000',f'--window-size={width},1050','--screenshot='+winpath,'--dump-dom',url+'/__v160_visual?'+urlencode({'mode':mode,'width':width})],timeout=65)
                dom=result.stdout.decode('utf-8',errors='replace');(output/f'{mode}-{width}.html').write_text(dom);match=re.search(r'<pre\b[^>]*\bid="report"[^>]*>(.*?)</pre>',dom,re.S)
                if not match:raise AssertionError('No visual report')
                report=json.loads(unescape(match.group(1)));reports.append(report)
                if 'data-status="passed"' not in match.group(0):raise AssertionError(report)
                print('PASS '+json.dumps(report,ensure_ascii=False),flush=True)
    (output/('reports-'+args.mode+'.json' if args.mode else 'reports.json')).write_text(json.dumps(reports,ensure_ascii=False,indent=2));print(str(len(reports))+' v1.6 layout captures passed.')
if __name__=='__main__':main()
