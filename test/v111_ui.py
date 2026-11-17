#!/usr/bin/env python3
"""Real browser + real disposable household API; provider/native storage are synthetic."""
from html import unescape
import json
import hashlib
import zipfile
import os
from pathlib import Path
from urllib.parse import urlencode
from v160_visual import seed as seed_photos
from ui_visual import seed as seed_inventory
import re
import subprocess
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    android=os.environ.get('HOME_INVENTORY_V111_PLATFORM')=='android'
    evidence='v111-android-features' if android else 'v111-ui'
    build=Path(os.environ.get('HOME_INVENTORY_V111_WEB',ROOT/'public/app')).resolve();os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    assets={p.relative_to(build).as_posix():hashlib.file_digest(p.open('rb'),'sha256').hexdigest() for p in build.rglob('*') if p.is_file()}
    if android:
        with zipfile.ZipFile(ROOT/'dist/v1.11.0/android-arm64v8.apk') as apk:
            assert all(hashlib.sha256(apk.read('assets/public/'+name)).hexdigest()==digest for name,digest in assets.items()),'Android test assets differ from final APK'
    with tempfile.TemporaryDirectory(prefix='household-v111-ui-') as directory:
        temp=Path(directory);html=temp/'mock.html';html.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__v111_mock.js"></script>'))
        if android:
            html.write_text(html.read_text().replace('<head>','<head><base href="/app/">').replace('<script src="/__v111_mock.js"></script>','<script src="/__v111_mock.js"></script><script src="/__v111_android_mock.js"></script>'))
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
        if android:script="window.__v111Route=new URL(location.href).searchParams.get('route')||'/assistant';\n"+script
        script="if(new URL(location.href).searchParams.get('draftFailure')==='1')Object.defineProperty(window,'indexedDB',{get(){throw new DOMException('Synthetic storage unavailable','SecurityError')}});\n"+script
        script="window.__v111Empty=new URL(location.href).searchParams.get('empty')==='1';\n"+script+"\nif(window.__v111Empty){const forward=window.fetch.bind(window);window.fetch=async(...args)=>{const r=await forward(...args);if(String(args[0]).split('?')[0]==='/api/v1/state'&&r.status===200){const s=await r.json();return new Response(JSON.stringify({...s,items:[],reminders:[],lists:[]}),{status:200,headers:{'Content-Type':'application/json'}})}return r}}"
        js=temp/'mock.js';js.write_text(script)
        android_mock=temp/'android.js';android_mock.write_text((ROOT/'test/v182_android_shell_ui.mock.js').read_text().replace("history.replaceState(null,'','/__v182_android_shell_mock#/assistant')","history.replaceState(null,'','/__v111_mock#'+window.__v111Route)"))
        acceptance=temp/'acceptance.html';acceptance.write_text((ROOT/'test/v191_ui.html').read_text().replace('1.9.1','1.11.0').replace('v191','v111').replace('.hub-local-note','.settings-version').replace("button('测试连接').click()","doc().querySelector('.ai-tools-trigger').click();await wait(()=>button('测试连接'),'assistant tools');button('测试连接').click()").replace("check(!button('测试连接').disabled","doc().querySelector('.ai-tools-trigger').click();await wait(()=>button('测试连接'),'tools after stop');check(!button('测试连接').disabled").replace("doc().querySelector('.ai-insights summary').click()","doc().querySelector('dialog[open] [aria-label=关闭]').click();await pause(40);doc().querySelector('.ai-insights summary').click()"))
        routes={'/__v111_mobile':(ROOT/'test/v111_mobile_ui.html','text/html'),'/__v111_flows':(ROOT/'test/v111_flows.html','text/html'),'/__v111_android_mock.js':(android_mock,'text/javascript'),'/__v111_visual':(ROOT/'test/v111_layout.html','text/html'),'/__v111_ui':(acceptance,'text/html'),'/__v111_mock':(html,'text/html'),'/__v111_mock.js':(js,'text/javascript')}
        router=temp/'router.php';code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            c=api.Client(url)
            for path in ['/home','/items/1','/items/1?edit=1','/apps','/mine']:
                response=c.opener.open(url+path,timeout=5)
                assert response.status==200 and response.url==url+path and b'id="app"' in response.read(), 'Real HTTP deep link failed: '+path
            c.call('/items',{'name':'合成大米','quantity':1,'unit':'袋','min_quantity':2,'brand':'原品牌','category':'食品','purchased_date':'2026-01-01','due_date':'2028-01-01'},status=201)
            if os.environ.get('HOME_INVENTORY_MOBILE_ONLY')=='1':
                assert android,'Mobile test requires Android-mode assets'
                for n in range(61):c.call('/items',{'name':f'合成导航物品{n:02}','location':'合成导航柜 / 第一层','quantity':n+1,'purchased_date':'2026-01-01'},status=201)
                c.call('/items',{'name':'前缀邻居','location':'合成导航柜 / 第一层旁','quantity':1},status=201)
                before=c.call('/backup')['data']
                run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=130000','--window-size=1300,1000','--dump-dom',url+'/__v111_mobile'],timeout=155)
                dom=run.stdout.decode(errors='replace');(ROOT/'.release/v111-mobile-navigation.html').write_text(dom)
                match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S);assert match,'Missing mobile report'
                report=json.loads(unescape(match.group(1)));report['asset_sha256']=assets;report['household_unchanged']=c.call('/backup')['data']==before
                (ROOT/'.release/v111-mobile-navigation-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2),flush=True);assert report['passed'] and report['household_unchanged'];return
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=150000','--window-size=1300,1000','--dump-dom',url+'/__v111_ui'],timeout=175)
            dom=run.stdout.decode(errors='replace');(ROOT/('.release/'+evidence+'.html')).write_text(dom)
            match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not match:raise AssertionError('Missing browser report')
            report=json.loads(unescape(match.group(1)));report['asset_sha256']=assets;(ROOT/('.release/'+evidence+'-result.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2))
            assert report['passed']
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--no-proxy-server','--log-level=3','--virtual-time-budget=190000','--window-size=1300,1000','--dump-dom',url+'/__v111_flows'],timeout=210)
            dom=run.stdout.decode(errors='replace');(ROOT/('.release/'+evidence+'-flows.html')).write_text(dom)
            match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            assert match,'Missing workflow report'
            flows=json.loads(unescape(match.group(1)));flows['asset_sha256']=assets;(ROOT/('.release/'+evidence+'-flows-result.json')).write_text(json.dumps(flows,ensure_ascii=False,indent=2)+'\n');print(json.dumps(flows,ensure_ascii=False,indent=2),flush=True)
            assert flows['passed']
            if os.environ.get('HOME_INVENTORY_FLOWS_ONLY')=='1':return
            seed_inventory(data,128);seed_photos(c)
            sample=next(i['id'] for i in c.call('/state')['items'] if i.get('photo_hash') and not i.get('archived_at'))
            before=c.call('/backup')['data']
            folder=ROOT/('.release/v111-'+('android' if android else 'desktop')+'-visual');folder.mkdir(parents=True,exist_ok=True)
            cases=[(375,740,'/home',''),(375,740,'/home','reduced'),(375,740,'/items',''),(1280,800,'/assistant',''),(375,740,'/assistant',''),(375,400,'/assistant','keyboard'),(375,740,'/assistant','tools'),(375,740,'/items?category=日用品','chips'),(375,740,'/items','dialog')]
            for width in [320,414,768,1440,1920]:
                cases.extend((width,900 if width>=768 else 740,path,'') for path in ['/items','/reminders?view=calendar','/lists','/settings?section=ai','/settings?section=data'])
            cases.extend([(414,740,'/items','zoom'),(414,740,'/settings?section=storage','zoom'),(740,375,'/assistant',''),(375,740,'/reminders?view=calendar','month')])
            cases.extend([(width,900 if width>=768 else 740,'/home','') for width in [320,768,1920]])
            cases.extend([(width,900 if width>=768 else 740,'/items/'+str(sample),'') for width in [375,768,1099,1100,1440]])
            cases.append((320,740,'/items','dialog'))
            cases.extend((375,740,path,'empty') for path in ['/home','/items','/reminders','/lists'])
            if os.environ.get('HOME_INVENTORY_LAYOUT_INITIAL')=='1':cases=[(1440,900,'/home',''),(375,740,'/home',''),(1440,900,'/items',''),(375,740,'/items',''),(1440,900,'/items/1',''),(375,740,'/items/1',''),(375,740,'/items','dialog'),(1440,900,'/assistant',''),(375,740,'/reminders','')]
            reports=[]
            for width,height,route,mode in cases:
                label=route.split('?')[0].strip('/').replace('/','-')+'-'+str(width)+'x'+str(height)+('-'+mode if mode else '')+('-'+route.split('section=')[-1] if 'section=' in route else '')+('-calendar' if 'calendar' in route else '')
                target=folder/(label+'.png');winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                query=urlencode(dict(width=width,height=height,route=route,mode=mode,android=int(android)))
                shot=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--no-proxy-server','--log-level=3','--virtual-time-budget=18000',*(['--force-prefers-reduced-motion'] if mode=='reduced' else []),f'--window-size={max(750,width)},{height+100}','--screenshot='+winpath,'--dump-dom',url+'/__v111_visual?'+query],timeout=50)
                dom=shot.stdout.decode(errors='replace');(folder/(label+'.html')).write_text(dom)
                match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
                if not match:raise AssertionError('Missing layout report '+label)
                result=json.loads(unescape(match.group(1)));reports.append(result)
                if not result.get('passed'):raise AssertionError((label,result))
                print('PASS '+label,flush=True)
            assert c.call('/backup')['data']==before,'Read-only layout checks changed household records'
            (folder/'reports.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2)+'\n')
            print(str(len(reports))+' v1.11.0 layout scenarios passed; complete household unchanged',flush=True)

if __name__=='__main__':main()
