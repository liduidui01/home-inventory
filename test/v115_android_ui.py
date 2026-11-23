#!/usr/bin/env python3
"""Exercise the Android web bundle with an isolated PHP store and synthetic native bridge."""
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import api
from browser_runtime import chrome_run

ROOT = Path(__file__).resolve().parents[1]
DAY = '2026-11-23'
BRIDGE = '''
;(() => {
 const forward=window.fetch.bind(window)
 const original=window.Capacitor.nativePromise
 const wrap=(body,status=200)=>({status,content:JSON.stringify(body)})
 window.Capacitor.nativePromise=async(plugin,method,options)=>{
  if(plugin!=='Household'||method!=='request')return original(plugin,method,options)
  if(options.path.startsWith('/timeline?')){
   const range=new URLSearchParams(options.path.split('?')[1]),entries=[
    {key:'old:1',kind:'consume',id:1,name:'合成纸巾',date:'2026-10-31',time:'18:20',detail:'用掉 1 包'},
    {key:'old:2',kind:'archive',id:1,name:'合成纸巾',date:'2026-10-31',time:'19:20',detail:'归档物品'}
   ].filter(row=>row.date>=range.get('from')&&row.date<=range.get('to'))
   return wrap({today:'2026-11-23',dates:[...new Set(entries.map(row=>row.date))],
    entries:range.get('view')==='markers'?[]:entries})
  }
  if(options.path==='/state'){
   const response=await forward('/api/v1/state'),body=await response.json()
   return wrap({...body,today:'2026-11-23'},response.status)
  }
  return original(plugin,method,options)
 }
})()
'''
SCENARIOS = '''
<!doctype html><html lang="zh"><meta charset="utf-8"><iframe title="安卓本机壳模拟" width="375" height="740"></iframe>
<pre id="result"></pre><script type="module">
const frame=document.querySelector('iframe'),result=document.querySelector('#result'),checks=[]
const doc=()=>frame.contentDocument
const win=()=>frame.contentWindow
const buttons=()=>[...doc().querySelectorAll('button')]
const button=label=>buttons().find(e=>e.textContent.trim()===label||e.getAttribute('aria-label')===label)
const tab=label=>[...doc().querySelectorAll('.android-tabs a')].find(e=>e.textContent.trim()===label)
const wait=async (predicate,label)=>{
 for(let n=0;n<180;n++){const value=predicate();if(value)return value;await new Promise(resolve=>setTimeout(resolve,30))}
 throw Error(label+' '+doc()?.body.innerText.slice(-900))
}
const check=(truth,label)=>{if(!truth)throw Error(label);checks.push(label)}
const pick=async label=>(await wait(()=>button(label),label)).click()
const clickLink=label=>[...doc().querySelectorAll('a')].find(e=>e.textContent.trim()===label).click()
const input=(element,value)=>{element.value=value;element.dispatchEvent(new (win().Event)('input',{bubbles:true}))}
try{
 frame.src='/__v115_app'
 await wait(()=>doc()?.querySelector('.android-day'), '待办首页')
 const capture=new URL(location.href).searchParams.get('capture')
 if(capture){
  document.body.style.margin='0'
  frame.style.border='0'
  if(capture==='month')doc().querySelector('.android-calendar-title').click()
  if(capture==='items'){tab('物品').click();await wait(()=>doc().querySelector('.android-stock-row'),'物品页')}
  result.textContent='ready'
  await new Promise(()=>{})
 }
 check([...doc().querySelectorAll('.android-tabs a')].map(x=>x.textContent.trim()).join('/')==='待办/助手/物品','独立安卓三栏')
 check(!doc().querySelector('.app-header')&&!button('新增物品'),'没有桌面侧栏或手动新增')
 doc().querySelector('.android-group a.android-row-copy').click()
 const reminderNote=await wait(()=>doc().querySelector('dialog[open] textarea'),'待办编辑')
 input(reminderNote,'验证编辑已有待办')
 await pick('保存')
 await wait(()=>doc().querySelector('.android-today')&&!doc().querySelector('dialog[open]'),'待办编辑保存返回')
 checks.push('待办编辑保存后返回当天')
 await pick('看整周');await wait(()=>doc().body.innerText.includes('合成周五事项'),'整周安排')
 await pick('看当天')
 await pick('补货')
 await wait(()=>doc().querySelector('dialog[open]'),'补货面板')
 await pick('补 2 包')
 await wait(()=>doc().body.innerText.includes('剩余 3 包'),'补货写入')
 await pick('撤销')
 await wait(()=>doc().body.innerText.includes('已撤销，数据已恢复'),'撤销写入')
 const title=doc().querySelector('.android-calendar-title');title.click()
 const month=await wait(()=>doc().querySelector('.android-month-grid'),'月历展开')
 const height=month.getBoundingClientRect().height
 await pick('上个月')
 check(height===doc().querySelector('.android-month-grid').getBoundingClientRect().height,'翻月保持六行高度')
 await wait(()=>doc().querySelector('[aria-label="2026-10-31 有记录"]'),'历史标记')
 doc().querySelector('[aria-label="2026-10-31 有记录"]').click()
 await wait(()=>doc().querySelectorAll('.android-record-row').length===2,'历史记录')
 check(doc().body.innerText.includes('用掉')&&doc().body.innerText.includes('移除'),'用掉与移除分别展示')
 clickLink('让助手安排')
 const composer=await wait(()=>doc().querySelector('[name=ai-message]'),'助手输入框')
 await wait(()=>composer.value.includes('2026-10-31'),'选中日期进入草稿')
 tab('待办').click()
 await wait(()=>doc().querySelectorAll('.android-record-row').length===2,'切回保留历史日期')
 tab('助手').click()
 await wait(()=>doc().querySelector('[name=ai-message]')?.value.includes('2026-10-31'),'切回保留未发送草稿')
 tab('物品').click()
 await pick('搜索物品')
 input(doc().querySelector('input[aria-label="搜索物品"]'),'纸巾')
 await wait(()=>doc().querySelectorAll('.android-stock-row').length===1,'即输即搜')
 doc().querySelector('.android-stock-row').click()
 await wait(()=>doc().querySelector('.android-item-summary'),'物品摘要')
 clickLink('编辑')
 const itemLocation=await wait(()=>doc().querySelector('dialog[open] input[name=location]'),'物品编辑')
 input(itemLocation,'客厅矮柜上层')
 await pick('保存')
 await wait(()=>doc().querySelector('.android-summary-location')?.textContent.includes('客厅矮柜上层'),'物品编辑保存返回摘要')
 checks.push('物品编辑保存后返回摘要')
 const back=new (win().CustomEvent)('household-back',{cancelable:true,detail:{action:'fallback'}})
 win().dispatchEvent(back)
 await wait(()=>!doc().querySelector('dialog[open]'),'系统返回关闭摘要')
 check(doc().querySelector('input[aria-label="搜索物品"]').value==='纸巾','返回保留搜索条件')
 await pick('切换物品视图');await pick('最近修改')
 await wait(()=>doc().querySelector('.android-feed .android-stock-row'),'按最近修改')
 frame.style.width='320px'
 await new Promise(resolve=>setTimeout(resolve,70))
 check(doc().documentElement.scrollWidth<=win().innerWidth,'320px 无页面横向溢出')
 result.textContent=JSON.stringify({passed:true,checks})
}catch(error){result.textContent=JSON.stringify({passed:false,checks,error:String(error.stack||error)})}
</script></html>
'''

def main():
    build = ROOT / '.release/android-web'
    os.environ['HOME_INVENTORY_TEST_WEB'] = str(build)
    with tempfile.TemporaryDirectory(prefix='household-android-v115-') as directory:
        temp = Path(directory)
        pages = {
            '/__v115': ('html', SCENARIOS),
            '/__v115_app': ('html', (build/'index.html').read_text().replace('<head>',
                '<head><base href="/app/"><script src="/__v115_ai.js"></script><script src="/__v115_bridge.js"></script>')),
            '/__v115_ai.js': ('javascript', (ROOT/'test/v182_organizer_ui.mock.js').read_text()),
            '/__v115_bridge.js': ('javascript', (ROOT/'test/v182_android_shell_ui.mock.js').read_text().replace(
                "/__v182_android_shell_mock#/assistant", "/__v115_app#/") + BRIDGE),
        }
        router = temp/'routes.php'
        script = '<?php $path=parse_url($_SERVER["REQUEST_URI"],PHP_URL_PATH);\n'
        for index, (route, (mime, content)) in enumerate(pages.items()):
            file = temp/f'page-{index}'
            file.write_text(content)
            script += f'if($path==={json.dumps(route)}){{header("Content-Type:text/{mime};charset=utf-8");readfile({json.dumps(str(file))});return;}}\n'
        router.write_text(script + 'return require '+json.dumps(str(ROOT/'router.php'))+';')
        with api.server(router) as (url, _):
            client = api.Client(url)
            client.call('/items', {'name':'合成纸巾','location':'客厅矮柜','quantity':1,'unit':'包','min_quantity':2,'purchased_date':'2026-01-01'}, status=201)
            client.call('/items', {'name':'合成牛奶','quantity':1}, status=201)
            client.call('/reminders', {'name':'合成当天事项','due_date':DAY}, status=201)
            client.call('/reminders', {'name':'合成周五事项','due_date':'2026-11-27'}, status=201)
            run = chrome_run(['--headless=new','--disable-gpu','--no-first-run','--no-proxy-server',
                '--virtual-time-budget=45000','--window-size=900,850','--dump-dom',url+'/__v115'], timeout=65)
            dom = run.stdout.decode(errors='replace')
            match = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
            assert match, run.stderr.decode(errors='replace')[-1200:]
            report = json.loads(unescape(match[1]))
            print(json.dumps(report, ensure_ascii=False))
            assert report['passed']
            item = next(row for row in client.call('/state')['items'] if row['name']=='合成纸巾')
            assert item['quantity']==1 and item['location']=='客厅矮柜上层'
            assert any(row['note']=='验证编辑已有待办' for row in client.call('/state')['reminders'])
            if os.environ.get('HOME_INVENTORY_V115_SCREENSHOTS')=='1':
                folder=ROOT/'.release/v115-visual'
                folder.mkdir(exist_ok=True)
                for view in ('today','month','items'):
                    target=folder/(view+'.png')
                    path=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    run=chrome_run(['--headless=new','--disable-gpu','--no-proxy-server',
                        '--window-size=500,755','--virtual-time-budget=10000','--screenshot='+path,
                        url+'/__v115?capture='+view],timeout=25)
                    assert run.returncode==0 and target.is_file()
                    print('CAPTURE '+str(target.relative_to(ROOT)))

if __name__ == '__main__':
    main()
