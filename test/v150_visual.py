#!/usr/bin/env python3
"""Focused v1.5 desktop/phone layout captures using only synthetic records."""
import json
import argparse
from html import unescape
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlencode
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]
HARNESS=r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>html,body{margin:0;padding:0;background:#f5f6f1}iframe{border:0;height:100vh;display:block}pre{display:none}</style><pre id="report" data-status="running"></pre><iframe title="v1.5合成家庭界面"></iframe><script type="module">
const report=document.querySelector('#report'),frame=document.querySelector('iframe'),params=new URLSearchParams(location.search),mode=params.get('mode'),width=+params.get('width');frame.style.width=width+'px';
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)),wait=async(fn,message)=>{for(let i=0;i<400;i++){if(fn())return;await sleep(30)}throw Error(message)},req=async(path,body,method='POST')=>{const r=await fetch('/api/v1'+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error);return d};
try{
 const metadataFree=url=>{const bytes=Uint8Array.from(atob(url.split(',')[1]),c=>c.charCodeAt(0)),parts=[bytes.slice(0,2)];let offset=2;while(offset+4<bytes.length){const marker=bytes[offset+1];if(marker===218||marker===217){parts.push(bytes.slice(offset));break}const length=bytes[offset+2]*256+bytes[offset+3],end=offset+length+2;if(!(marker>=225&&marker<=239)&&marker!==254)parts.push(bytes.slice(offset,end));offset=end}let binary='';for(const part of parts)for(const b of part)binary+=String.fromCharCode(b);return btoa(binary)};
 const canvas=document.createElement('canvas');canvas.width=720;canvas.height=400;const ctx=canvas.getContext('2d');ctx.fillStyle='#dce8ce';ctx.fillRect(0,0,720,400);ctx.fillStyle='#487455';ctx.fillRect(260,65,200,280);ctx.fillStyle='#88a079';ctx.fillRect(285,90,150,230);ctx.fillStyle='#f6f3e7';ctx.fillRect(330,125,60,105);const photo={mime:'image/jpeg',data:metadataFree(canvas.toDataURL('image/jpeg',.8))};await req('/items/1/photo',photo,'PUT');await req('/items/2/photo',photo,'PUT');
 frame.src=mode==='ai'?'/settings?section=data':'/items';await wait(()=>frame.contentDocument?.querySelector('.main-nav')&&!frame.contentDocument.querySelector('.page-state'),'界面未就绪');const d=frame.contentDocument,w=frame.contentWindow,b=text=>[...d.querySelectorAll('button')].find(el=>el.textContent.trim()===text);
 if(mode==='bulk'){b('批量选择').click();await wait(()=>d.querySelector('.item-select input'),'批量选择未显示');b('选择当前页').click()}
 if(mode==='archive'){d.querySelector('.summary-archive').click();await wait(()=>d.querySelector('.archive-list'),'归档未显示')}
 if(mode==='form'){d.querySelector('[aria-label="编辑带图的日用品"]')?.click();await wait(()=>d.querySelector('dialog[open]'),'图片表单未显示');await wait(()=>d.querySelector('.photo-editor-preview'),'原图未加载')}
 if(mode==='ai'){const details=d.querySelector('.ai-import-paste');details.open=true;const input=d.querySelector('[name="household-import-content"]');input.value=JSON.stringify({format:'household-import',version:1,items:[{name:'口述整理：低温鲜牛奶',quantity:2,category:'食品',due_date:'unknown',min_quantity:3},{name:'口述整理：四季纯棉衬衫',quantity:1,category:'衣物'}],reminders:[{name:'更换滤芯',due_date:'2027-01-01'}],lists:[{name:'出门准备',entries:[{title:'检查门窗'}]}]});input.dispatchEvent(new Event('input',{bubbles:true}));await sleep(30);b('预览导入内容').click();await wait(()=>d.querySelector('.ai-import-preview'),'AI预览未显示');d.querySelector('#household-import').scrollIntoView({block:'start'})}
 if(width<700&&(mode==='items'||mode==='bulk'||mode==='archive'))d.querySelector('.inventory-operations').scrollIntoView({block:'start'});
 await sleep(200);if(mode==='items'||mode==='bulk'||mode==='archive')await wait(()=>d.querySelector('.item-photo-open img'),'主图未加载');
 const overflow=[...d.querySelectorAll('body *')].filter(el=>{const r=el.getBoundingClientRect(),s=w.getComputedStyle(el);return s.display!=='none'&&s.position!=='fixed'&&r.width>0&&r.right>d.documentElement.clientWidth+2&&!el.closest('dialog:not([open])')&&!el.closest('.responsive-table')}).slice(0,8).map(el=>({tag:el.tagName,class:el.className,right:el.getBoundingClientRect().right}));
 const data={mode,width,documentWidth:d.documentElement.scrollWidth,clientWidth:d.documentElement.clientWidth,overflow,photos:d.querySelectorAll('.item-photo-open img').length};if(data.documentWidth>data.clientWidth+2||overflow.length)throw Error('页面横向溢出 '+JSON.stringify(data));report.dataset.status='passed';report.textContent=JSON.stringify(data);
}catch(error){report.dataset.status='failed';report.textContent=JSON.stringify({error:String(error.stack||error),body:frame.contentDocument?.body.innerText.slice(0,600)});}
</script></html>'''

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--mode');args=parser.parse_args()
    output=ROOT/'.release/v150-visual';output.mkdir(parents=True,exist_ok=True)
    reports=[]
    with tempfile.TemporaryDirectory(prefix='household-v150-visual-') as temporary:
        temporary=Path(temporary);html=temporary/'visual.html';html.write_text(HARNESS)
        router=temporary/'router.php';router.write_text('<?php\nif(parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH)==="/__v150_visual"){header("Content-Type:text/html;charset=utf-8");readfile('+json.dumps(str(html))+');return;}return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            client=api.Client(url)
            for name in ['带图的日用品','带图的归档物品','完整显示：超长名称的四季纯棉衬衫与宽松长裤组合','低温鲜牛奶','旅行用充电器']:
                client.call('/items',{'name':name,'quantity':2,'category':'日用品','location':'厨房 / 储物间 / 第三层抽屉','purchased_date':'2026-10-02' if name=='带图的日用品' else '2026-10-01','due_date':'2026-12-01','reminder_time':'18:30','tags':['旅行','待核对']},status=201)
            client.call('/items/2/archive',{})
            cases=[('items',1200),('items',375),('bulk',1200),('bulk',375),('bulk',320),('archive',1200),('archive',375),('form',375),('ai',1200),('ai',375)]
            for mode,width in cases:
                if args.mode and mode!=args.mode:continue
                screenshot=output/f'{mode}-{width}.png'
                winpath=subprocess.check_output(['wslpath','-w',str(screenshot)],text=True).strip()
                result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--force-device-scale-factor=1','--virtual-time-budget=18000',f'--window-size={width},1000','--screenshot='+winpath,'--dump-dom',url+'/__v150_visual?'+urlencode({'mode':mode,'width':width})],timeout=60)
                dom=result.stdout.decode('utf-8',errors='replace');(output/f'{mode}-{width}.html').write_text(dom)
                report=re.search(r'<pre\b[^>]*\bid="report"[^>]*>(.*?)</pre>',dom,re.S)
                if not report:raise AssertionError('No visual report')
                parsed=json.loads(unescape(report.group(1)));reports.append(parsed)
                if 'data-status="passed"' not in report.group(0):raise AssertionError(parsed)
                print('PASS '+json.dumps(parsed,ensure_ascii=False),flush=True)
    (output/('reports-'+args.mode+'.json' if args.mode else 'reports.json')).write_text(json.dumps(reports,ensure_ascii=False,indent=2))
    print(f'{len(reports)} v1.5 focused layout captures passed.')

if __name__=='__main__':main()
