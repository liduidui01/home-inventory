#!/usr/bin/env python3
"""Real Vue daily AI UI + scripted native replies + disposable actual PHP database."""
from html import unescape
import json,os,re,subprocess,tempfile
from pathlib import Path
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]


def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v170-stage7-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Build the isolated stage7 frontend first')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-ai-daily-ui-') as directory:
        temp=Path(directory);mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__ai_daily_mock.js"></script>'))
        visual=temp/'visual.html';visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%;overflow:hidden}iframe{display:block;border:0;height:100vh}</style><iframe title="合成日常登记"></iframe><script>
const f=document.querySelector('iframe'),p=new URL(location.href).searchParams;f.style.width=p.get('width')+'px';f.src='/__ai_daily_mock';
if(p.get('mode')==='receipt'){const timer=setInterval(()=>{const d=f.contentDocument,w=f.contentWindow,input=d?.querySelector('[name=ai-message]');if(!w?.__aiDailyMock||!input||input.disabled)return;clearInterval(timer);w.__aiDailyMock.drafts.push({version:1,action:'add_items',reply:'',document:{format:'household-import',version:1,metadata:[],items:[{name:'合成橘子',quantity:5,unit:'个',location:'冰箱 / 冷藏',category:'食品'}]}});input.value='买了五个橘子，放在冰箱冷藏';input.dispatchEvent(new w.Event('input',{bubbles:true}));setTimeout(()=>[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='发送').click(),50)},50)}
</script>''')
        routes={'/__v170_ai_daily':ROOT/'test/v170_ai_daily.html','/__ai_daily_mock':mock,'/__ai_daily_mock.js':ROOT/'test/v170_ai_daily.mock.js','/__ai_daily_visual':visual}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,file in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+('text/javascript' if path.endswith('.js') else 'text/html')+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            client=api.Client(url)
            client.call('/metadata',{'kind':'location','value':'冰箱 / 冷藏'},status=201)
            client.call('/items',{'name':'合成人工保留物品','quantity':3,'note':'不发送给模型的个人库存内容'},status=201)
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=180000','--window-size=1440,1100','--dump-dom',url+'/__v170_ai_daily'],timeout=210)
            dom=result.stdout.decode(errors='replace');Path('/tmp/household-v170-ai-daily.html').write_text(dom)
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('No AI daily UI report; /tmp/household-v170-ai-daily.html')
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('AI daily checks failed; /tmp/household-v170-ai-daily.html')
            assert any(i['name']=='合成人工保留物品' and i['quantity']==3 for i in client.state()['items'])
            print('PASS manually entered inventory remains after AI UI tests')
            output=Path(os.environ.get('HOME_INVENTORY_TEST_VISUAL',ROOT/'.release/v170-stage7-visual')).resolve();output.mkdir(exist_ok=True)
            for mode in ['empty','receipt']:
                for width in [375,1440]:
                    suffix='' if mode=='empty' else '-receipt'
                    target=output/f'ai-daily-{width}{suffix}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=12000',f'--window-size={max(width,500)},1100','--screenshot='+winpath,url+f'/__ai_daily_visual?width={width}&mode={mode}'],timeout=60)
                    assert target.is_file();print('CAPTURE '+str(target))


if __name__=='__main__':main()
