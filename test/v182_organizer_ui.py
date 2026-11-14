#!/usr/bin/env python3
"""Full organizer UI over real temporary PHP business state and synthetic native/model responses."""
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


def visual_draft():
    return {'version':1,'action':'organize_draft','reply':'','document':{
        'format':'household-import','version':1,
        'metadata':[{'kind':'location','value':'合成整理房 / 衣柜'},{'kind':'category','value':'合成整理衣物','fields':['brand','tags','note']}],
        'items':[{'key':'coat','name':'合成旅行外套','quantity':3,'unit':'件','category':'合成整理衣物','location':'合成整理房 / 衣柜','note':'只使用明确回答的实际情况。'}],
        'reminders':[{'name':'合成外套清洁','due_date':'2027-03-15','reminder_time':'08:30','reminder_days':3,'period_unit':'month','period_interval':2}],
        'lists':[{'name':'合成旅行清单','kind':'outing','scene':'travel','entries':[{'title':'带外套','item_key':'coat','quantity':1},{'title':'关窗','checked':True}]},{'name':'合成衣物穿搭','kind':'outfit','entries':[{'title':'外套','item_key':'coat','slot':'upper'}]}]},
        'excluded':[{'name':'合成未计数围巾','reason':'数量未知，本次未纳入。'}]}


def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v182-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Provide isolated v1.8.2 build via HOME_INVENTORY_TEST_WEB')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-organizer-ui-') as directory:
        temp=Path(directory);mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__v182_organizer_mock.js"></script>'))
        visual=temp/'visual.html'
        visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;overflow:hidden}iframe{display:block;border:0}</style><iframe title="合成完整家庭整理"></iframe><script>
const params=new URL(location.href).searchParams,frame=document.querySelector('iframe');frame.style.width=params.get('width')+'px';frame.style.height=params.get('height')+'px';frame.src='/__v182_organizer_mock';let stage=0;
const timer=setInterval(()=>{const d=frame.contentDocument,w=frame.contentWindow,m=w?.__organizerMock,input=d?.querySelector('[name=ai-message]'),button=text=>[...d.querySelectorAll('button')].find(b=>b.textContent.trim()===text||b.getAttribute('aria-label')===text);if(!m||!input||input.disabled)return;
if(stage===0){button('开始家庭整理').click();m.drafts.push({version:1,action:'ask',reply:'准备整理哪个房间、哪些柜层？',document:null});stage=1;return}
if(stage===1){if(!d.querySelector('.organizer-intro'))return;button('确认开始问答').click();stage=2;return}
if(stage===2){if(!d.querySelector('.organizer-flow-hint')||!d.querySelector('.ai-message[data-role=assistant]'))return;m.drafts.push(__DRAFT__);input.value='整理合成衣柜：3件外套，清洁事项和旅行、穿搭清单如已描述；围巾数量未知，暂不纳入。';input.dispatchEvent(new w.Event('input',{bubbles:true}));stage=3;return}
if(stage===3){button('发送').click();stage=4;return}
const preview=d.querySelector('.ai-setup-preview');if(!preview||button('确认新增').disabled)return;for(const disclosure of preview.querySelectorAll('details'))disclosure.open=true;
setTimeout(()=>{const transcript=d.querySelector('.ai-transcript'),target=params.get('view')==='lists'?[...preview.querySelectorAll('details')].find(e=>e.querySelector('summary')?.textContent.includes('家庭事项')):preview;transcript.scrollTop+=target.getBoundingClientRect().top-transcript.getBoundingClientRect().top-8;},80);clearInterval(timer)
},50)
</script>'''.replace('__DRAFT__',json.dumps(visual_draft(),ensure_ascii=False)))
        routes={'/__v182_organizer_ui':(ROOT/'test/v182_organizer_ui.html','text/html'),'/__v182_organizer_mock':(mock,'text/html'),'/__v182_organizer_mock.js':(ROOT/'test/v182_organizer_ui.mock.js','text/javascript'),'/__v182_organizer_visual':(visual,'text/html')}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,(file,mime) in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+mime+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,_data):
            client=api.Client(url)
            client.call('/items',{'name':'原有保留物品','quantity':7,'unit':'件','note':'原有备注与数量保留'},status=201)
            client.call('/reminders',{'name':'原有保留事项','due_date':'2028-01-01','period_unit':'none'},status=201)
            listing=client.call('/lists',{'name':'原有保留清单'},status=201)['id'];client.call(f'/lists/{listing}/entries',{'title':'原有保留清单项目','quantity':1},status=201)
            before=client.call('/backup')['data']
            run=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=150000','--window-size=1600,1100','--dump-dom',url+'/__v182_organizer_ui'],timeout=175)
            dom=run.stdout.decode(errors='replace');evidence=Path('/tmp/household-v182-organizer-ui.html');evidence.write_text(dom)
            json_report=re.search(r'<pre\b[^>]*\bid="evidence"[^>]*>(.*?)</pre>',dom,re.S)
            if json_report:
                parsed=json.loads(unescape(json_report.group(1)));(ROOT/'.release/v182-organizer-ui-result.json').write_text(json.dumps(parsed,ensure_ascii=False,indent=2)+'\n')
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('Missing organizer UI report: '+str(evidence))
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('Organizer UI failed: '+str(evidence))
            assert client.call('/backup')['data']==before
            print('PASS real commit/replay/undo and all preview/configuration flows preserve original household backup')
            if os.environ.get('HOME_INVENTORY_SKIP_UI_CAPTURES')=='1':return
            output=Path(os.environ.get('HOME_INVENTORY_VISUAL_DIR',ROOT/'.release/v182-organizer-visual'));output.mkdir(exist_ok=True)
            for width,height in [(1440,900),(375,667)]:
                for view in ['preview','lists']:
                    target=output/f'organizer-{view}-{width}x{height}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    captured=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=10000',f'--window-size={max(500,width)},{height}','--screenshot='+winpath,url+f'/__v182_organizer_visual?width={width}&height={height}&view={view}'],timeout=45)
                    assert captured.returncode==0 and target.is_file()
                    print('CAPTURE '+str(target))
            assert client.call('/backup')['data']==before
            print('PASS screenshots show real read-only organizer previews without household writes')

if __name__=='__main__':main()
