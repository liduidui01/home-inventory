#!/usr/bin/env python3
"""Real browser + real disposable household API; provider/native storage are synthetic."""
from html import unescape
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
    android=os.environ.get('HOME_INVENTORY_V191_PLATFORM')=='android'
    evidence='v191-android-features' if android else 'v191-ui'
    build=Path(os.environ.get('HOME_INVENTORY_V191_WEB',ROOT/'public/app')).resolve();os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-v191-ui-') as directory:
        temp=Path(directory);html=temp/'mock.html';html.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__v191_mock.js"></script>'))
        if android:
            html.write_text(html.read_text().replace('<head>','<head><base href="/app/">').replace('<script src="/__v191_mock.js"></script>','<script src="/__v191_mock.js"></script><script src="/__v191_android_mock.js"></script>'))
        script=(ROOT/'test/v182_organizer_ui.mock.js').read_text()
        script=script.replace("compatibility_mode:false","compatibility_mode:true")
        script=script.replace("history.replaceState(null,'',scenario===", "history.replaceState(null,'',new URL(location.href).searchParams.get('route')||(scenario===").replace(":'/assistant')", ":'/assistant'))")
        script=script.replace("'history.clear'],features:","'history.clear','state.load','state.save'],features:").replace("'history_v3','organizer_full'","'history_v3','history_v4','assistant_state','streaming','timing','organizer_full'")
        script=script.replace("case 'history.load':", "case 'state.load':return ok(copy(state.assistantState||{}))\n   case 'state.save':state.assistantState=copy(body.document);return ok(copy(state.assistantState))\n   case 'history.load':")
        script=script.replace("const text=JSON.stringify(draft),response=", "const text=body.purpose==='answer'?'已根据本机日志核对登记和删除记录。':JSON.stringify(draft),response=")
        script=script.replace("return ok({request_id:body.request_id,response})", "return ok({request_id:body.request_id,response,text,timing:{total_ms:1,headers_ms:0,first_body_ms:0,first_text_ms:0,request_bytes:1,response_bytes:1}})")
        script=script.replace("case 'state.save':state.assistantState=copy(body.document);return ok(copy(state.assistantState))", "case 'state.save':if(state.saveFailure)return fail('storage_error');state.assistantState=copy(body.document);return ok(copy(state.assistantState))")
        script=script.replace("const draft=state.drafts.shift()||", "if(body.request_id.startsWith('insights_')&&state.analysisMode==='network')return fail('network_error');const draft=body.request_id.startsWith('insights_')?{questions:['哪些日用品需要补货？','怎样整理家庭库存？','最近登记过什么？'],summary:state.summary||'根据家庭记录，日用品按需补货，具体习惯仍可修正。'}:body.request_id.startsWith('test_')?{version:1,action:'ask',reply:'连接正常',document:null}:state.drafts.shift()||")
        script=script.replace("case 'chat.cancel':return", "case 'chat.cancel':state.release?.();return")
        if android:script="window.__v191Route=new URL(location.href).searchParams.get('route')||'/assistant';\n"+script
        js=temp/'mock.js';js.write_text(script)
        android_mock=temp/'android.js';android_mock.write_text((ROOT/'test/v182_android_shell_ui.mock.js').read_text().replace("history.replaceState(null,'','/__v182_android_shell_mock#/assistant')","history.replaceState(null,'','/__v191_mock#'+window.__v191Route)"))
        visual=temp/'visual.html';visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成界面预览"></iframe><script>const q=new URLSearchParams(location.search),f=document.querySelector('iframe');f.style.width=q.get('width')+'px';f.style.height=q.get('height')+'px';f.src='/__v191_mock?route='+encodeURIComponent(q.get('route'));</script>''')
        routes={'/__v191_android_mock.js':(android_mock,'text/javascript'),'/__v191_visual':(visual,'text/html'),'/__v191_ui':(ROOT/'test/v191_ui.html','text/html'),'/__v191_mock':(html,'text/html'),'/__v191_mock.js':(js,'text/javascript')}
        router=temp/'router.php';code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_):
            c=api.Client(url);c.call('/items',{'name':'合成大米','quantity':1,'unit':'袋','min_quantity':2,'brand':'原品牌','category':'食品','purchased_date':'2026-01-01','due_date':'2028-01-01'},status=201)
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=150000','--window-size=1300,1000','--dump-dom',url+'/__v191_ui'],timeout=175)
            dom=run.stdout.decode(errors='replace');(ROOT/('.release/'+evidence+'.html')).write_text(dom)
            match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not match:raise AssertionError('Missing browser report')
            report=json.loads(unescape(match.group(1)));(ROOT/('.release/'+evidence+'-result.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2))
            assert report['passed']
            if os.environ.get('HOME_INVENTORY_CAPTURE_UI')=='1':
                folder=ROOT/'.release/v191-visual';folder.mkdir(exist_ok=True)
                for width,height,route,label in [(1200,768,'/settings?section=ai','connections'),(1200,768,'/assistant','assistant'),(375,740,'/settings?section=ai&ai=habits','habits'),(375,400,'/assistant','keyboard')]:
                    target=folder/f'{label}-{width}x{height}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    from urllib.parse import urlencode
                    query=urlencode(dict(width=width,height=height,route=route))
                    shot=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=8000',f'--window-size={max(500,width)},{height+100}','--screenshot='+winpath,url+'/__v191_visual?'+query],timeout=45)
                    assert shot.returncode==0 and target.is_file();print('CAPTURE '+str(target))

if __name__=='__main__':main()
