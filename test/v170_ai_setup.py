#!/usr/bin/env python3
"""Actual setup Vue UI, synthetic native/model replies and disposable real PHP data."""
from html import unescape
import json,os,re,subprocess,tempfile
from pathlib import Path
import api
from browser_runtime import chrome_run
ROOT=Path(__file__).resolve().parents[1]


def main():
    build=Path(os.environ.get('HOME_INVENTORY_TEST_WEB',ROOT/'.release/v170-stage8-web')).resolve()
    if not (build/'index.html').is_file():raise RuntimeError('Build the isolated stage8 frontend first')
    os.environ['HOME_INVENTORY_TEST_WEB']=str(build)
    with tempfile.TemporaryDirectory(prefix='household-ai-setup-ui-') as directory:
        temp=Path(directory);mock=temp/'mock.html'
        mock.write_text((build/'index.html').read_text().replace('<head>','<head><script src="/__ai_setup_mock.js"></script>'))
        visual=temp/'visual.html';visual.write_text('''<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%;overflow:hidden}iframe{display:block;border:0;height:100vh}</style><iframe title="合成家庭初始化"></iframe><script>
const f=document.querySelector('iframe'),p=new URL(location.href).searchParams;f.style.width=p.get('width')+'px';f.src='/__ai_setup_mock';
if(p.get('mode')==='preview'){const timer=setInterval(()=>{const d=f.contentDocument,w=f.contentWindow,input=d?.querySelector('[name=ai-message]');if(!w?.__aiSetupMock||!input||input.disabled)return;clearInterval(timer);w.__aiSetupMock.drafts.push({version:1,action:'setup_draft',reply:'',document:{format:'household-import',version:1,metadata:['单间','单间 / 预览用储物柜','单间 / 预览用储物柜 / 第1层','单间 / 预览用储物柜 / 第2层'].map(value=>({kind:'location',value})),items:[]}});input.value='我住单间，有一个预览用储物柜，共两层';input.dispatchEvent(new w.Event('input',{bubbles:true}));setTimeout(()=>[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='发送').click(),50)},50)}
</script>''')
        routes={'/__v170_ai_setup':ROOT/'test/v170_ai_setup.html','/__ai_setup_mock':mock,'/__ai_setup_mock.js':ROOT/'test/v170_ai_setup.mock.js','/__ai_setup_visual':visual}
        code='<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for path,file in routes.items():code+='if($path==='+json.dumps(path)+'){header("Content-Type:'+('text/javascript' if path.endswith('.js') else 'text/html')+';charset=utf-8");readfile('+json.dumps(str(file))+');return;}\n'
        router=temp/'router.php';router.write_text(code+'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url,data):
            client=api.Client(url)
            client.call('/metadata',{'kind':'location','value':'单间'},status=201)
            client.call('/metadata',{'kind':'category','value':'合成已有分类','fields':['price'],'custom_fields':[{'key':'color','label':'颜色','type':'text'}]},status=201)
            client.call('/items',{'name':'合成人工保留物品','quantity':3,'note':'不发送给模型的个人库存内容'},status=201)
            result=chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--no-proxy-server','--log-level=3','--virtual-time-budget=220000','--window-size=1440,1100','--dump-dom',url+'/__v170_ai_setup'],timeout=250)
            dom=result.stdout.decode(errors='replace');Path('/tmp/household-v170-ai-setup.html').write_text(dom)
            report=re.search(r'<pre\b[^>]*\bid="result"[^>]*>(.*?)</pre>',dom,re.S)
            if not report:raise AssertionError('No setup UI report; /tmp/household-v170-ai-setup.html')
            print(unescape(report.group(1)))
            if 'data-status="passed"' not in report.group(0):raise AssertionError('Setup UI checks failed; /tmp/household-v170-ai-setup.html')
            assert any(row['name']=='合成人工保留物品' and row['quantity']==3 for row in client.state()['items'])
            print('PASS manually entered inventory remains after setup UI checks')
            output=ROOT/'.release/v170-stage8-visual';output.mkdir(exist_ok=True)
            for mode in ['empty','preview']:
                for width in [375,1440]:
                    target=output/f'ai-setup-{width}-{mode}.png';winpath=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--no-proxy-server','--log-level=3','--virtual-time-budget=12000',f'--window-size={max(width,500)},1100','--screenshot='+winpath,url+f'/__ai_setup_visual?width={width}&mode={mode}'],timeout=60)
                    assert target.is_file();print('CAPTURE '+str(target))


if __name__=='__main__':main()
