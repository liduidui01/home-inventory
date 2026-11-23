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
 // dump-dom advances timers without a reliable animation frame signal for the iframe.
 window.requestAnimationFrame=callback=>window.setTimeout(()=>callback(performance.now()),16)
 window.cancelAnimationFrame=window.clearTimeout.bind(window)
 window.__organizerMock.config.profiles[0].reasoning={mode:'default'}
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
SCENARIOS = r'''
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
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const hostBack=()=>win().dispatchEvent(new (win().CustomEvent)('household-back',{cancelable:true,detail:{action:'fallback'}}))
function visibleControl(element,label){
 const w=win(),r=element?.getBoundingClientRect()
 const targetSize=element?.matches('textarea')?40:44
 if(!r||r.width<targetSize||r.height<targetSize||r.left<-1||r.top<-1||r.right>w.innerWidth+1||r.bottom>w.innerHeight+1)
  throw Error(label+' outside viewport '+JSON.stringify(r)+' '+w.innerWidth+'x'+w.innerHeight)
 for(let parent=element.parentElement;parent;parent=parent.parentElement){
  const style=w.getComputedStyle(parent),bounds=parent.getBoundingClientRect()
  if((style.overflowX==='hidden'||style.overflowX==='clip'||style.overflowX==='auto')&&(r.left<bounds.left-1||r.right>bounds.right+1))
   throw Error(label+' clipped horizontally by '+parent.className)
  if((style.overflowY==='hidden'||style.overflowY==='clip'||style.overflowY==='auto')&&(r.top<bounds.top-1||r.bottom>bounds.bottom+1))
   throw Error(label+' clipped vertically by '+parent.className)
 }
 const hit=doc().elementFromPoint(r.left+r.width/2,r.top+r.height/2)
 if(!element.contains(hit))throw Error(label+' hit target is '+hit?.className)
 return element
}
async function viewport(width,height,keyboard){
 frame.style.width=width+'px';frame.style.height=height+'px'
 win().householdImeVisible=keyboard
 win().dispatchEvent(new (win().Event)('household-ime'))
 await pause(45)
 await wait(()=>doc().documentElement.classList.contains('android-keyboard')===keyboard,'键盘状态')
}
const pick=async label=>(await wait(()=>button(label),label)).click()
const clickLink=label=>[...doc().querySelectorAll('a')].find(e=>e.textContent.trim()===label).click()
const input=(element,value)=>{element.value=value;element.dispatchEvent(new (win().Event)('input',{bubbles:true}))}
window.__organizerState={history:{version:2,conversations:[
 {id:'daily_fixture_old',mode:'daily',title:'早些时候的会话',updated_at:'2026-09-10T08:00:00Z',
  messages:Array.from({length:18},(_,index)=>({id:'fixture_old_user_'+index,role:'user',content:'合成旧消息 '+index,created_at:'2026-09-10T08:00:00Z'}))}
]}}
try{
 frame.src='/__v115_app'
 await wait(()=>doc()?.querySelector('.android-day'), '待办首页')
 const capture=new URL(location.href).searchParams.get('capture')
 if(capture){
  document.body.style.margin='0'
  frame.style.border='0'
  if(capture==='month')doc().querySelector('.android-calendar-title').click()
  if(capture==='items'){tab('物品').click();await wait(()=>doc().querySelector('.android-stock-row'),'物品页')}
  if(capture==='chat'||capture==='keyboard'){
   clickLink('让助手安排')
   const field=await wait(()=>doc().querySelector('[name=ai-message]'),'助手输入框')
   await viewport(393,873,false)
   if(capture==='keyboard'){field.focus();await viewport(393,527,true)}
  }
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
 await wait(()=>!button('发送')?.disabled,'合成配置可以发送')
 check(!doc().querySelector('.android-tabs'),'会话全屏')
 doc().documentElement.style.setProperty('--safe-area-inset-top','27px')
 doc().documentElement.style.setProperty('--safe-area-inset-bottom','18px')
 for(const [width,full,keyboard] of [[320,710,430],[360,800,480],[393,873,527],[412,916,570],[432,960,600],[700,350,224]]){
  await viewport(width,full,false)
  composer.blur()
  visibleControl(composer,'键盘收起输入框 '+width)
  visibleControl(button('发送'),'键盘收起发送 '+width)
  composer.focus()
  await viewport(width,keyboard,true)
  visibleControl(composer,'键盘弹起输入框 '+width)
  visibleControl(button('发送'),'键盘弹起发送 '+width)
  visibleControl(button('添加图片或文件'),'附件 '+width)
  visibleControl(doc().querySelector('.ai-model-toggle'),'模型 '+width)
 }
 checks.push('六组可见视口中输入区、发送、附件、模型在键盘开合时完整命中')
 await viewport(393,527,true)
 input(composer,('合成中文多行候选与长文本。\n').repeat(12))
 doc().documentElement.style.fontSize='125%'
 visibleControl(button('发送'),'长文本和大字号的发送')
 await pick('全屏编辑消息');await wait(()=>doc().querySelector('dialog[open] textarea'),'全屏编辑')
 await pick('完成');await wait(()=>!doc().querySelector('dialog[open]'),'关闭全屏编辑')
 visibleControl(button('发送'),'退出全屏编辑后的发送')
 doc().documentElement.style.fontSize=''
 input(composer,'用于发送和停止按钮的合成文本')
 win().__organizerMock.hold=true
 visibleControl(button('发送'),'实际发送').click()
 await wait(()=>button('停止'),'发送已进入等待')
 visibleControl(button('停止'),'实际停止').click()
 win().__organizerMock.hold=false
 win().__organizerMock.release?.()
 await wait(()=>button('发送'),'停止后重新显示发送')
 checks.push('点击可见的发送和停止按钮触发本机接口')
 await viewport(393,873,false)
 composer.blur()
 input(composer,'属于第一个会话的草稿')
 const firstSession=new URLSearchParams(win().location.hash.split('?')[1]).get('session')
 hostBack()
 await wait(()=>doc().querySelectorAll('.android-record-row').length===2,'从日期进入后返回原日')
 tab('助手').click()
 await wait(()=>doc().querySelector('.android-conversation-list'),'助手先显示会话列表')
 const oldRow=()=>[...doc().querySelectorAll('.android-conversation-open')].find(row=>row.textContent.includes('早些时候的会话'))
 oldRow().click()
 const other=await wait(()=>doc().querySelector('[name=ai-message]'),'第二个会话输入框')
 check(!other.value.includes('属于第一个会话'),'新打开的会话未串草稿')
 const transcript=doc().querySelector('.ai-transcript')
 transcript.scrollTop=40
 transcript.dispatchEvent(new (win().Event)('scroll'))
 await wait(()=>button('回到最新消息'),'阅读历史时出现回到最新')
 check(transcript.scrollTop===40,'回看历史时保留滚动位置')
 input(other,'第二个会话的草稿')
 hostBack()
 await wait(()=>doc().querySelector('.android-conversation-list'),'返回会话列表')
 const draftRow=[...doc().querySelectorAll('.android-conversation-open')].find(row=>!row.textContent.includes('早些时候的会话'))
 draftRow.click()
 await wait(()=>doc().querySelector('[name=ai-message]')?.value==='属于第一个会话的草稿','第一条草稿保留')
 check(new URLSearchParams(win().location.hash.split('?')[1]).get('session')===firstSession,'回到正确会话')
 await pick('更多助手工具')
 clickLink('连接设置')
 await wait(()=>doc().querySelector('.settings-group-nav'),'进入设置')
 for(const section of ['storage','family','data']){
  doc().querySelector('[data-section="'+section+'"]').click()
  await wait(()=>doc().querySelector('[data-section="'+section+'"]').getAttribute('aria-current')==='page','设置分区 '+section)
 }
 hostBack()
 await wait(()=>doc().querySelector('[name=ai-message]')?.value==='属于第一个会话的草稿','一次系统返回设置')
 hostBack()
 await wait(()=>doc().querySelector('.android-conversation-list'),'再次返回列表')
 doc().querySelector('[aria-label="助手设置"]').click()
 await wait(()=>doc().querySelector('.settings-group-nav'),'会话列表进入设置')
 doc().querySelector('[data-section="family"]').click()
 await wait(()=>doc().querySelector('[data-section="family"]').getAttribute('aria-current')==='page','设置分区已切换')
 await pick('返回')
 await wait(()=>doc().querySelector('.android-conversation-list'),'一次顶部返回设置')
 checks.push('设置切分区后一次返回原会话或会话列表')
 oldRow().click()
 await wait(()=>doc().querySelector('[name=ai-message]')?.value==='第二个会话的草稿','第二条草稿保留')
 await wait(()=>doc().querySelector('.ai-transcript')?.scrollTop===40,'第二个会话恢复阅读位置')
 await pick('回到最新消息')
 await wait(()=>!button('回到最新消息'),'回到最新后收起入口')
 hostBack()
 await pick('清空聊天记录')
 await wait(()=>doc().querySelector('dialog[open]'),'清空聊天有确认')
 await pick('取消')
 check(doc().querySelectorAll('.android-conversation-row').length===2,'取消清空对话保留会话')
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
 await pick('切换物品视图');await pick('信息流');await pick('取消')
 check(!!doc().querySelector('.android-item-month'),'取消视图选择保留时间线')
 await pick('切换物品视图');await pick('最早购买');await pick('确定')
 check(doc().querySelector('.android-inventory-meta').textContent.includes('最早购买'),'最早购买应用到时间线')
 await pick('切换物品视图');await pick('信息流');await pick('最近修改');await pick('确定')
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
            '/__v115_ai.js': ('javascript', (ROOT/'test/v182_organizer_ui.mock.js').read_text().replace('gpt-6-luna','synthetic-test-model-with-a-long-display-identifier-and-version')),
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
                '--virtual-time-budget=85000','--window-size=900,850','--dump-dom',url+'/__v115'], timeout=110)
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
                folder=ROOT/'.release/v1151-visual'
                folder.mkdir(exist_ok=True)
                for view in ('today','items','chat','keyboard'):
                    target=folder/(view+'.png')
                    path=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    run=chrome_run(['--headless=new','--disable-gpu','--no-proxy-server',
                        '--window-size=500,970','--virtual-time-budget=10000','--screenshot='+path,
                        url+'/__v115?capture='+view],timeout=25)
                    assert run.returncode==0 and target.is_file()
                    print('CAPTURE '+str(target.relative_to(ROOT)))

if __name__ == '__main__':
    main()
