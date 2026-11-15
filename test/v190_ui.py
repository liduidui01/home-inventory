#!/usr/bin/env python3
"""Real browser + real disposable household API; provider/native storage are synthetic."""
from html import unescape
import json
import os
from pathlib import Path
import re
import tempfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]

def main():
    build=ROOT/'.release/v190-web';os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-v190-ui-') as directory:
        temp=Path(directory);html=temp/'mock.html';html.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__v190_mock.js"></script>'))
        script=(ROOT/'test/v182_organizer_ui.mock.js').read_text()
        script=script.replace("compatibility_mode:false","compatibility_mode:true")
        script=script.replace("history.replaceState(null,'',scenario===", "history.replaceState(null,'',new URL(location.href).searchParams.get('route')||(scenario===").replace(":'/assistant')", ":'/assistant'))")
        script=script.replace("'history.clear'],features:","'history.clear','state.load','state.save'],features:").replace("'history_v3','organizer_full'","'history_v3','history_v4','assistant_state','streaming','timing','organizer_full'")
        script=script.replace("case 'history.load':", "case 'state.load':return ok(copy(state.assistantState||{}))\n   case 'state.save':state.assistantState=copy(body.document);return ok(copy(state.assistantState))\n   case 'history.load':")
        script=script.replace("const text=JSON.stringify(draft),response=", "const text=body.purpose==='answer'?'已根据本机日志核对登记和删除记录。':JSON.stringify(draft),response=")
        script=script.replace("return ok({request_id:body.request_id,response})", "return ok({request_id:body.request_id,response,text,timing:{total_ms:1,headers_ms:0,first_body_ms:0,first_text_ms:0,request_bytes:1,response_bytes:1}})")
        js=temp/'mock.js';js.write_text(script)
        routes={'/__v190_ui':(ROOT/'test/v190_ui.html','text/html'),'/__v190_mock':(html,'text/html'),'/__v190_mock.js':(js,'text/javascript')}
        router=temp/'router.php';code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_):
            c=api.Client(url);c.call('/items',{'name':'合成大米','quantity':1,'unit':'袋','min_quantity':2,'brand':'原品牌','category':'食品','purchased_date':'2026-01-01','due_date':'2028-01-01'},status=201)
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=150000','--window-size=1300,1000','--dump-dom',url+'/__v190_ui'],timeout=175)
            dom=run.stdout.decode(errors='replace');(ROOT/'.release/v190-ui.html').write_text(dom)
            match=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not match:raise AssertionError('Missing browser report')
            report=json.loads(unescape(match.group(1)));(ROOT/'.release/v190-ui-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2))
            assert report['passed']

if __name__=='__main__':main()
