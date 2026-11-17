#!/usr/bin/env python3
"""Synthetic Android-shell layout on final Android-mode assets; not emulator/native validation."""
from html import unescape
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
import api
from browser_runtime import chrome_run

ROOT=Path(__file__).resolve().parents[1]


def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_ANDROID_WEB',ROOT/'.release/android-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Final Android-mode web assets missing')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    assets={str(p.relative_to(build)):hashlib.sha256(p.read_bytes()).hexdigest() for p in build.rglob('*') if p.is_file()}
    apk=ROOT/'dist/v1.11.0/android-arm64v8.apk'
    with zipfile.ZipFile(apk) as package:
        apk_assets={name:hashlib.sha256(package.read('assets/public/'+name)).hexdigest() for name in assets}
    assert apk_assets==assets,'Test Android assets differ from final APK payload'
    freeze=ROOT/'.release/v111-final-android-build-inputs.json';frozen=json.loads(freeze.read_text())['files']
    relevant=['web/src/App.vue','web/src/views/AiDaily.vue','web/src/components/AiModelPicker.vue','web/src/platform.ts','web/src/ai/native.ts','web/src/lib/android-interaction.ts','web/src/mobile.css','web/src/assistant.css','web/src/shell.css','web/vite.config.ts']
    source_binding={name:{'current_sha256':hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),'final_build_sha256':frozen[name]} for name in relevant}
    assert all(x['current_sha256']==x['final_build_sha256'] for x in source_binding.values()),'Relevant source changed after final Android build'
    binding={'final_apk':str(apk),'apk_sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'all_test_asset_hashes_match_apk':True,'matching_asset_count':len(assets),'apk_asset_sha256':apk_assets,'final_build_inputs':str(freeze),'relevant_source':source_binding,'bootstrap_only':'original index wrapped with test base URL and synthetic Capacitor/native fixtures; shipped JS/CSS/assets unchanged'}
    with tempfile.TemporaryDirectory(prefix='household-android-shell-ui-') as directory:
        temp=Path(directory);mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><base href="/app/"><script src="/__v182_organizer_mock.js"></script><script src="/__v182_android_shell_mock.js"></script>'))
        visual=temp/'visual.html';visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成Android外壳，非模拟器或原生验证"></iframe><script>
const p=new URL(location.href).searchParams,f=document.querySelector('iframe'),width=Number(p.get('width')),height=Number(p.get('height')),view=p.get('view');f.style.width=width+'px';f.style.height='740px';f.src='/__v182_android_shell_mock';let stage=0;
const timer=setInterval(()=>{const d=f.contentDocument,w=f.contentWindow,m=w?.__organizerMock,input=d?.querySelector('[name=ai-message]'),b=text=>[...d.querySelectorAll('button')].find(x=>x.textContent.trim()===text||x.getAttribute('aria-label')===text);if(!m||!input||input.disabled)return;
if(stage===0){b('开始家庭整理').click();m.drafts.push({version:1,action:'ask',reply:'这次想整理哪个房间、哪些柜层？',document:null});stage=1;return}
if(stage===1){if(!d.querySelector('.organizer-intro'))return;b('确认开始问答').click();stage=2;return}
if(stage===2){if(!d.querySelector('.organizer-question-actions'))return;if(view==='full'){m.drafts.push({version:1,action:'organize_draft',reply:'',document:{format:'household-import',version:1,metadata:[{kind:'location',value:'合成Android房间 / 衣柜'}],items:[{key:'coat',name:'合成Android外套',quantity:2,unit:'件',location:'合成Android房间 / 衣柜'}],reminders:[{name:'合成Android衣柜清洁',due_date:'2027-03-15'}],lists:[{name:'合成Android旅行清单',entries:[{title:'外套',item_key:'coat'}]}]},excluded:[{name:'围巾',reason:'未明确数量，本次不纳入。'}]});input.value='外套2件放衣柜，事项与清单如已说明。';input.dispatchEvent(new w.Event('input',{bubbles:true}));stage=3;return}stage=4}
if(stage===3){b('发送').click();stage=4;return}
if(view==='full'&&!d.querySelector('.ai-setup-preview'))return;if(view==='keyboard'||view==='keyboard-model'){input.value='合成中文输入，尚未发送';input.dispatchEvent(new w.Event('input',{bubbles:true}));input.focus()}else input.blur();f.style.height=height+'px';setTimeout(()=>{w.dispatchEvent(new w.Event('resize'));if(view==='model'||view==='keyboard-model'){d.querySelector('.ai-model-toggle').focus();d.querySelector('.ai-model-toggle').click();if(view==='keyboard-model')setTimeout(()=>{(()=>{d.querySelector('.ai-model-advanced').open=true;d.querySelector('[name=ai-chat-model]').focus()})();setTimeout(()=>w.dispatchEvent(new w.Event('resize')),80)},80)}if(view==='full'){const t=d.querySelector('.ai-transcript'),v=d.querySelector('.ai-setup-preview');t.scrollTop+=v.getBoundingClientRect().top-t.getBoundingClientRect().top-6}},100);clearInterval(timer)
},50)
</script>''')
        routes={'/__v182_android_shell_ui':(ROOT/'test/v111_android_shell_ui.html','text/html'),'/__v182_android_shell_mock':(mock,'text/html'),'/__v182_organizer_mock.js':(ROOT/'test/v182_organizer_ui.mock.js','text/javascript'),'/__v182_android_shell_mock.js':(ROOT/'test/v182_android_shell_ui.mock.js','text/javascript'),'/__v182_android_shell_visual':(visual,'text/html')}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_data):
            client=api.Client(url);client.call('/items',{'name':'合成Android布局保留物品','quantity':7},status=201);before=client.call('/backup')['data']
            if os.environ.get('HOME_INVENTORY_LAYOUT_CAPTURE_ONLY')=='1':
                output=ROOT/'.release/v111-android-shell-ui-result.json';parsed=json.loads(output.read_text())
                assert parsed['status']=='passed' and parsed['final_apk_binding']['apk_sha256']==binding['apk_sha256']
            else:
                run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=100000','--window-size=1600,1100','--dump-dom',url+'/__v182_android_shell_ui'],timeout=125)
                dom=run.stdout.decode(errors='replace');evidence=ROOT/'.release/v111-android-shell-ui-dom.html';evidence.write_text(dom)
                report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S);payload=re.search(r'<pre\b[^>]*\bid="evidence"[^>]*>(.*?)</pre>',dom,re.S)
                parsed=json.loads(unescape(payload.group(1))) if payload else {'status':'missing','kind':'synthetic Android-shell layout'}
                parsed['android_asset_directory']=str(build);parsed['asset_sha256']=assets;parsed['final_apk_binding']=binding;parsed['backend_backup_unchanged']=client.call('/backup')['data']==before
                output=ROOT/'.release/v111-android-shell-ui-result.json';output.write_text(json.dumps(parsed,ensure_ascii=False,indent=2)+'\n')
                if not report:raise AssertionError('Missing synthetic Android-shell report: '+str(evidence))
                print(unescape(report.group(1)))
                if 'data-status="passed"' not in report.group(0):raise AssertionError('Synthetic Android-shell failed: '+str(evidence))
                assert parsed['backend_backup_unchanged']
                print('PASS exact Android assets, synthetic plugin boundaries, real disposable PHP; household backup unchanged')
            if os.environ.get('HOME_INVENTORY_SKIP_UI_CAPTURES')=='1':return
            visuals=ROOT/'.release/v111-android-shell-visual';visuals.mkdir(exist_ok=True);captures=[]
            cases=[(375,740,'question'),(320,568,'question'),(375,740,'full'),(375,740,'model'),(375,400,'keyboard'),(375,400,'keyboard-model')]
            if os.environ.get('HOME_INVENTORY_LAYOUT_CAPTURE_ONLY')=='1':cases=[(375,400,'keyboard-model')]
            for width,height,view in cases:
                target=visuals/f'android-shell-{view}-{width}x{height}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=8000',f'--window-size={max(500,width)},{height}','--screenshot='+winpath,url+f'/__v182_android_shell_visual?width={width}&height={height}&view={view}'],timeout=45)
                assert run.returncode==0 and target.is_file();captures.append(str(target.relative_to(ROOT)));print('CAPTURE '+str(target))
            assert client.call('/backup')['data']==before
            parsed['screenshots']=list(dict.fromkeys(parsed.get('screenshots',[])+captures));output.write_text(json.dumps(parsed,ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
