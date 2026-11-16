#!/usr/bin/env python3
"""Android-only navigation and inventory regression against a disposable household."""
from html import unescape
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]
def main():
 build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/android-web')).resolve()
 os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
 with tempfile.TemporaryDirectory(prefix='household-mobile-ui-') as directory:
  temp=Path(directory)
  mock=temp/'mock.html'
  mock.write_text((build/'index.html').read_text().replace('<head>','<head><base href="/app/"><script src="/__assistant_ui_mock.js"></script><script src="/__mobile_mock.js"></script>'))
  visual=temp/'visual.html'
  visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成安卓界面"></iframe><script>const p=new URL(location.href).searchParams,f=document.querySelector('iframe');f.style.width=p.get('width')+'px';f.style.height=p.get('height')+'px';f.src='/__mobile_mock';f.onload=()=>{setTimeout(()=>{f.contentWindow.location.hash='#'+(p.get('route')||'/home')},200)};</script>''')
  (temp/'navigation.html').write_text((ROOT/'test/v180_mobile_ui.html').read_text().replace("check(d().querySelectorAll('.hub-links>a').length===4,","check(d().querySelectorAll('.hub-links>a').length===5&&['/settings?section=ai','/settings?section=data','/settings?section=devices','/settings?section=family','/settings'].every(path=>[...d().querySelectorAll('.hub-links>a')].some(a=>a.getAttribute('href')==='#'+path)),"))
  routes={'/__v180_mobile_ui':(temp/'navigation.html','text/html'),'/__mobile_mock':(mock,'text/html'),'/__mobile_mock.js':(ROOT/'test/v180_mobile_ui.mock.js','text/javascript'),'/__assistant_ui_mock.js':(ROOT/'test/v180_assistant_ui.mock.js','text/javascript'),'/__mobile_visual':(visual,'text/html')}
  code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
  for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
  router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
  with api.server(router) as (url,_data):
   c=api.Client(url)
   for n in range(61):c.call('/items',{'name':f'合成收纳物品{n:02}','location':'合成柜 / 第1层','category':'日用品','quantity':n+1,'unit':'件','purchased_date':'2026-01-01'},status=201)
   c.call('/items',{'name':'前缀邻居物品','location':'合成柜 / 第1层旁','quantity':1},status=201)
   for name,delta in [('已过期物品',-1),('即将到期物品',2)]:c.call('/items',{'name':name,'quantity':1,'due_date':str(dt.date.today()+dt.timedelta(days=delta)),'reminder_days':7},status=201)
   c.call('/items',{'name':'库存不足物品','quantity':1,'min_quantity':2},status=201)
   old=c.call('/items',{'name':'合成归档物品','quantity':1},status=201)['id'];c.call(f'/items/{old}/archive',{})
   c.call('/reminders',{'name':'很长的合成家庭事项名称，用于检查手机换行和操作按钮','due_date':str(dt.date.today()),'period_unit':'none'},status=201)
   lid=c.call('/lists',{'name':'很长的合成出门清单名称，用于检查窄屏布局'},status=201)['id'];c.call(f'/lists/{lid}/entries',{'title':'很长的合成清单项目，身份证、钥匙和水杯','quantity':1},status=201)
   before=c.call('/backup')['data']
   run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000','--window-size=1600,1100','--dump-dom',url+'/__v180_mobile_ui'],timeout=125)
   dom=run.stdout.decode(errors='replace');evidence=ROOT/'.release/v110-mobile-ui-result.html';evidence.write_text(dom)
   report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
   if not report:raise AssertionError('Missing mobile UI report: '+str(evidence))
   print(unescape(report.group(1)),flush=True)
   if 'data-status="passed"' not in report.group(0):raise AssertionError('Mobile UI failure: '+str(evidence))
   assert c.call('/backup')['data']==before
   print('PASS complete household backup unchanged',flush=True)
   if os.environ.get('HOME_INVENTORY_CAPTURE')=='1':
    output=ROOT/'.release/v110-mobile-visual';output.mkdir(exist_ok=True)
    for width,height,route,name in [(375,740,'/home','home'),(320,568,'/items','items-small'),(740,375,'/items','items-landscape'),(375,740,'/mine','mine')]:
     target=output/f'{name}-{width}x{height}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
     chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=6000',f'--window-size={max(500,width)},{height+160}','--screenshot='+winpath,url+f'/__mobile_visual?width={width}&height={height}&route={route}'],timeout=45)
     assert target.is_file();print('CAPTURE '+str(target),flush=True)
if __name__=='__main__':main()
