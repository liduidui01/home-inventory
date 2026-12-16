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
 const mock=window.__organizerMock
 if(new URL(window.parent.location.href).searchParams.get('capture')==='items-dark')window.householdSystemDark=true
 if(!new URL(window.parent.location.href).searchParams.has('capture'))mock.config.profiles[0].model_catalog[0].name='Synthetic model with a deliberately long display name for a compact toolbar'
 mock.config.profiles[0].reasoning={mode:'default'}
 mock.config.profiles[0].compatibility_mode=true
 mock.insightInputs=[]
 mock.insights={version:1,enabled:true,tests:{},generation:'',last_attempt:0,last_hash:'',last_source:'',result:null,correction:'',profile_override:'合成画像：茶叶放在茶柜',profile_updated_at:null,
  activity:{elapsed:3900000,lastAutomatic:0,fullBucket:0,recentKey:''}}
 Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{mock.copied=text}}})
 const invoke=window.householdAi.invoke
 const ok=data=>JSON.stringify({ok:true,data})
 const responseOf=text=>({status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]})
 window.householdAi.invoke=async raw=>{
  const {action,body}=JSON.parse(raw)
  if(action==='capabilities'){
   const reply=JSON.parse(await invoke(raw))
   reply.data.actions.push('state.load','state.save');reply.data.features.push('assistant_state','streaming','timing')
   return JSON.stringify(reply)
  }
  if(action==='state.load')return ok(mock.insights)
  if(action==='state.save'){mock.insights=body.document;return ok(mock.insights)}
  if(action==='chat.generate'){
   const answerInput=body.request.body.input||[]
   if(body.request_id.startsWith('insights_')){
    const data=JSON.parse(answerInput[0].content)
    mock.insightInputs.push(data)
    return ok({request_id:body.request_id,response:responseOf(JSON.stringify({questions:['合成建议：该补什么货？','合成建议：有什么待办？','合成建议：茶叶在哪里？'],summary:'合成近期摘要'}))})
   }
   if(body.purpose==='answer'){
    mock.calls.push({action,body})
    const text=mock.answerText||'**全库咨询建议**'
    const timing={total_ms:12,headers_ms:1,first_body_ms:2,first_text_ms:3,request_bytes:30,response_bytes:60}
    return ok({request_id:body.request_id,text,response:responseOf(text),timing,...(mock.omitAnswerUsage?{}:{usage:{input_tokens:63,output_tokens:21}})})
   }
   const reply=JSON.parse(await invoke(raw))
   if(reply.ok)reply.data.usage={input_tokens:37,output_tokens:12}
   return JSON.stringify(reply)
  }
  return invoke(raw)
 }
 const forward=window.fetch.bind(window)
 const original=window.Capacitor.nativePromise
 const wrap=(body,status=200)=>({status,content:JSON.stringify(body)})
 window.Capacitor.nativePromise=async(plugin,method,options)=>{
  if(plugin!=='Household'||method!=='request')return original(plugin,method,options)
  if(options.path==='/ui/actions'&&options.body?.action==='reorder_reminder'){
   if(mock.holdReorder){
    mock.holdReorder=false
    await new Promise(resolve=>{mock.releaseReorder=resolve})
   }
   if(mock.failReorderOnce){mock.failReorderOnce=false;return wrap({error:'合成排序保存失败'},422)}
   if(mock.loseReorderOnce){
    mock.loseReorderOnce=false
    const committed=await original(plugin,method,options)
    if(committed.status<400)throw new Error('Synthetic committed reorder response lost')
    return committed
   }
  }
  if(options.path==='/ui/actions'&&options.body?.action==='save_item'){
   if(mock.failQuickOnce){mock.failQuickOnce=false;return wrap({error:'合成保存失败'},422)}
   if(mock.loseQuickOnce){
    mock.loseQuickOnce=false
    const committed=await original(plugin,method,options)
    if(committed.status<400)throw new Error('Synthetic committed response lost')
    return committed
   }
  }
  if(options.method==='GET'&&options.path.startsWith('/ui/actions/')&&mock.failReceiptOnce){
   mock.failReceiptOnce=false
   return wrap({error:'合成回执暂时不可用'},503)
  }
  if(options.path.startsWith('/timeline?')){
   if(mock.failTimeline)return wrap({error:'合成时间线暂不可用'},503)
   const range=new URLSearchParams(options.path.split('?')[1]),entries=[
    {key:'old:1',kind:'consume',id:1,name:'合成纸巾',date:'2026-10-31',time:'18:20',detail:'用掉 1 包'},
    {key:'old:2',kind:'archive',id:1,name:'合成纸巾',date:'2026-10-31',time:'19:20',detail:'归档物品'}
   ]
   if(mock.includeReminderHistory){
    const response=await forward('/api/v1/backup')
    const {data}=await response.json()
    const tasks=new Map(data.reminders.map(row=>[row.id,row]))
    for(const row of data.reminder_logs){
     if(tasks.has(row.reminder_id))entries.push({key:'completed:'+row.id,kind:'completed',id:row.reminder_id,logId:row.id,name:tasks.get(row.reminder_id).name,note:tasks.get(row.reminder_id).note,date:row.scheduled_date||'2026-11-23',time:'09:00',completedDate:'2026-11-23'})
    }
   }
   const matching=entries.filter(row=>row.date>=range.get('from')&&row.date<=range.get('to'))
   return wrap({today:'2026-11-23',dates:[...new Set(matching.map(row=>row.date))],
    entries:range.get('view')==='markers'?[]:matching})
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
const sheet=()=>[...doc().querySelectorAll('dialog[open]')].at(-1)
const buttons=()=>[...doc().querySelectorAll('button')].filter(button=>!button.closest('[inert]'))
const button=label=>buttons().find(e=>e.textContent.trim()===label||e.getAttribute('aria-label')===label)
const tabs=()=>[...doc().querySelectorAll('.android-tabs button')]
const tab=label=>tabs().find(e=>e.textContent.trim()===label)
const wait=async (predicate,label)=>{
 for(let n=0;n<180;n++){const value=predicate();if(value)return value;await new Promise(resolve=>setTimeout(resolve,30))}
 throw Error(label+' '+doc()?.body.innerText.slice(-900))
}
const check=(truth,label)=>{if(!truth)throw Error(label);checks.push(label)}
const gesture=(target,type)=>target.dispatchEvent(new (win().Event)(type,{bubbles:true,cancelable:true}))
function displayText(target,label){
 check(target&&['selectstart','contextmenu','dragstart'].every(type=>!gesture(target,type)),label+'防止误选和拖拽')
}
function selectableText(target,label){
 check(target&&win().getComputedStyle(target).userSelect==='text'&&
  ['selectstart','contextmenu'].every(type=>gesture(target,type)),label+'保留选字和复制菜单')
}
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
const pick=async label=>(await wait(()=>{const control=button(label);return control&&!control.disabled&&control},label)).click()
const clickLink=label=>[...doc().querySelectorAll('a')].find(e=>e.textContent.trim()===label).click()
const input=(element,value)=>{element.value=value;element.dispatchEvent(new (win().Event)('input',{bubbles:true}))}
const dispatchTouch=(element,type,y,x=50,pointerId=7,isPrimary=true)=>element.dispatchEvent(new (win().PointerEvent)(type,{
 bubbles:true,cancelable:true,pointerType:'touch',pointerId,isPrimary,button:0,clientX:x,clientY:y
}))
const touchClick=element=>element.dispatchEvent(new (win().MouseEvent)('click',{bubbles:true,cancelable:true,detail:1}))
window.__organizerState={history:{version:2,conversations:[
 {id:'daily_fixture_old',mode:'daily',title:'早些时候的会话',updated_at:'2026-09-10T08:00:00Z',
  messages:Array.from({length:18},(_,index)=>({id:'fixture_old_user_'+index,role:'user',content:'合成旧消息 '+index,created_at:'2026-09-10T08:00:00Z'}))}
]}}
try{
 const capture=new URL(location.href).searchParams.get('capture')
 if(capture==='assistant-empty')window.__organizerState.history.conversations=[]
 frame.src='/__v115_app'
 await wait(()=>doc()?.querySelector('.android-day'), '待办首页')
 if(capture){
  document.body.style.margin='0'
  frame.style.border='0'
  result.hidden=true
  const motion=doc().createElement('style')
  motion.textContent='.android-app .android-sheet{animation:none!important}'
  doc().head.append(motion)
  await viewport(393,873,false)
  if(capture==='month')doc().querySelector('.android-calendar-title').click()
  if(['items','items-dark','stock','duplicate','quick-item','filters'].includes(capture)){tab('物品').click();await wait(()=>doc().querySelector('.android-stock-row'),'物品页')}
  if(capture==='stock')doc().querySelector('button.android-stock-amount').click()
  if(capture==='quick-item'||capture==='duplicate')await pick('新增物品')
  if(capture==='duplicate'){
   input(await wait(()=>sheet()?.querySelector('[name=name]'),'同名物品'),'合成厨房纸')
   await viewport(393,527,true)
  }
  if(capture==='filters'){await pick('筛选物品');await pick('库存状态');await pick('已移除')}
  if(capture==='quick-reminder')await pick('新增待办')
  if(capture==='settings'){tab('物品').click();await wait(()=>doc().querySelector('.android-tools a[href="#/settings"]'),'设置入口');doc().querySelector('.android-tools a[href="#/settings"]').click();await wait(()=>doc().querySelector('.android-settings'),'设置页')}
  if(capture==='assistant-empty'){
   tab('助手').click()
   await wait(()=>doc().querySelector('.android-conversation-list .android-empty img')?.naturalWidth,'会话空态图片')
  }
  if(capture==='chat'||capture==='keyboard'||capture==='answer'||capture==='model'){
   await pick('让助手安排')
   const field=await wait(()=>doc().querySelector('[name=ai-message]'),'助手输入框')
   if(capture==='chat')await wait(()=>doc().querySelector('.ai-welcome-art')?.naturalWidth,'助手欢迎图')
   if(capture==='keyboard'){field.focus();await viewport(393,527,true)}
   if(capture==='model')doc().querySelector('.ai-model-toggle').click()
   if(capture==='answer'){
    win().__organizerMock.drafts.push({version:1,action:'ask',document:null,reply:'### 按使用频率收纳\n\n把**每天喝的茶**放在顺手的位置。\n\n1. 开封后密封，写上开封日期。\n2. 相同茶叶放在一起，快用完时再补。\n\n| 位置 | 放什么 |\n| --- | --- |\n| 上层 | 备用茶叶 |\n| 中层 | 常用茶和茶具 |'})
    input(field,'茶柜里东西有点多，怎么整理？')
    await wait(()=>button('发送')&&!button('发送').disabled,'截图等待助手就绪')
    await pick('发送')
    await wait(()=>doc().querySelector('.android-answer-markdown table'),'截图等待 Markdown')
   }
  }
  result.textContent='ready'
  await new Promise(()=>{})
 }
 check(tabs().map(x=>x.textContent.trim()).join('/')==='待办/助手/物品','独立安卓三栏使用按钮')
 check(!doc().querySelector('.android-today .android-topbar [aria-label=设置]'),'待办顶部无设置入口')
 check(!doc().querySelector('.app-header')&&!!button('新增待办'),'安卓使用独立的新增待办按钮')
 check(win().getComputedStyle(doc().body).userSelect==='none','安卓页面默认不可选字')
 displayText(doc().querySelector('.android-today .android-topbar h1'),'待办页标题')
 displayText(doc().querySelector('.android-group h3').firstChild,'待办分组标题')
 displayText(doc().querySelector('.android-calendar-title span'),'日历月份文字')
 const swipeDate=(grid,dx,dy=0)=>{
  const day=doc().querySelector(grid+' button')
  dispatchTouch(day,'pointerdown',120,175)
  dispatchTouch(day,'pointermove',120+dy,175+dx)
  dispatchTouch(day,'pointerup',120+dy,175+dx)
  if(!dy)touchClick(day)
 }
 const chosenDay=()=>doc().querySelector('.android-week .chosen')?.getAttribute('aria-label')?.slice(0,10)
 swipeDate('.android-week',-82)
 await wait(()=>chosenDay()==='2026-11-30','周历向左翻周')
 swipeDate('.android-week',82)
 await wait(()=>chosenDay()==='2026-11-23','周历向右翻周')
 swipeDate('.android-week',-60,90)
 await pause(60)
 check(chosenDay()==='2026-11-23','周历横滑后不会误选触点日期，竖滑不翻周')
 doc().querySelector('.android-calendar-title').click()
 await wait(()=>doc().querySelector('.android-month-grid'),'横滑月历')
 swipeDate('.android-month-grid',-85)
 await wait(()=>doc().querySelector('.android-month-grid [aria-label^="2026-12"]'),'月历翻到十二月')
 check(!doc().querySelector('.android-month-grid .chosen'),'翻月不修改选中日')
 doc().querySelector('.android-calendar-title').click()
 await wait(()=>chosenDay()==='2026-11-23','收起月历保留当天')
 const beforeBottomPress=win().location.hash
 for(const control of [...tabs(),button('新增待办')]){
  const label=control.getAttribute('aria-label')||control.textContent.trim()
  const part=control.querySelector('span')||control.querySelector('svg'),rect=part.getBoundingClientRect()
  const x=rect.left+rect.width/2,y=rect.top+rect.height/2
  check(win().getComputedStyle(part).userSelect==='none',label+'的图标和文字不可选中')
  for(const type of ['dragstart','selectstart','contextmenu'])
   check(!part.dispatchEvent(new (win().Event)(type,{bubbles:true,cancelable:true})),label+'拦截 '+type)
  dispatchTouch(part,'pointerdown',y,x);await pause(430)
  dispatchTouch(part,'pointerup',y,x);touchClick(part);await pause(30)
  check(win().location.hash===beforeBottomPress&&!sheet(),label+'长按松手不执行')
  dispatchTouch(part,'pointerdown',y,x);dispatchTouch(part,'pointermove',y-32,x)
  dispatchTouch(part,'pointerup',y,x);touchClick(part);await pause(30)
  check(win().location.hash===beforeBottomPress&&!sheet(),label+'起滑后回到原位松手不执行')
 }
 const bottomAssistant=tab('助手'),bottomAssistantRect=bottomAssistant.getBoundingClientRect()
 const bottomX=bottomAssistantRect.left+bottomAssistantRect.width/2,bottomY=bottomAssistantRect.top+bottomAssistantRect.height/2
 dispatchTouch(bottomAssistant,'pointerdown',bottomY,bottomX)
 dispatchTouch(bottomAssistant,'pointerup',bottomY,bottomX);touchClick(bottomAssistant)
 await wait(()=>bottomAssistant.getAttribute('aria-current')==='page'&&doc().querySelector('.android-conversation-list'),'长按之后轻点照常打开助手')
 tab('待办').click()
 await wait(()=>doc().querySelector('.android-day'),'切回待办首页')
 doc().querySelector('.android-group a.android-row-copy').click()
 const reminderNote=await wait(()=>doc().querySelector('dialog[open] textarea'),'待办编辑')
 selectableText(reminderNote,'待办备注输入框')
 input(reminderNote,'验证编辑已有待办')
 reminderNote.setSelectionRange(0,2)
 check(reminderNote.value.slice(reminderNote.selectionStart,reminderNote.selectionEnd)==='验证','表单输入框可选择部分文字')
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
 const assist=visibleControl(button('让助手安排'),'助手安排入口')
 const assistBox=assist.getBoundingClientRect(),assistX=assistBox.left+assistBox.width/2,assistY=assistBox.top+assistBox.height/2
 const beforeAssist=win().location.hash
 check(assist.closest('.android-topbar')&&win().getComputedStyle(assist).userSelect==='none','助手入口位于待办顶部且不选中文字')
 dispatchTouch(assist,'pointerdown',assistY,assistX)
 await pause(430)
 dispatchTouch(assist,'pointerup',assistY,assistX);touchClick(assist)
 check(win().location.hash===beforeAssist,'长按助手入口不会跳转')
 dispatchTouch(assist,'pointerdown',assistY,assistX)
 const allowsMenu=assist.dispatchEvent(new (win().MouseEvent)('contextmenu',{bubbles:true,cancelable:true}))
 dispatchTouch(assist,'pointerup',assistY,assistX);touchClick(assist)
 check(!allowsMenu&&win().location.hash===beforeAssist,'拦截助手入口的长按菜单及后续点击')
 dispatchTouch(assist,'pointerdown',assistY,assistX)
 dispatchTouch(assist,'pointermove',assistY+28,assistX)
 dispatchTouch(assist,'pointerup',assistY,assistX);touchClick(assist)
 check(win().location.hash===beforeAssist,'从助手入口起滑不跳转')
 dispatchTouch(assist,'pointerdown',assistY,assistX)
 dispatchTouch(assist,'pointerup',assistY,assistX);touchClick(assist)
 const composer=await wait(()=>doc().querySelector('[name=ai-message]'),'助手输入框')
 selectableText(composer,'对话输入框')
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
 await viewport(320,430,true)
 const chatModel=doc().querySelector('.ai-model-toggle')
 const mockModel=win().__organizerMock
 const initialProfile=mockModel.config.profiles.find(value=>value.id===mockModel.config.active_profile_id)
 const initialModel=initialProfile.model
 const initialModelName=initialProfile.model_catalog.find(value=>value.id===initialModel).name
 const modelWrites=()=>mockModel.calls.filter(call=>call.action==='config.select').length
 const beforeModel=modelWrites()
 visibleControl(chatModel,'窄屏对话顶栏模型').click()
 const modelSheet=await wait(()=>sheet()?.classList.contains('android-model-sheet')&&sheet(),'应用内模型面板')
 check(!!chatModel.closest('.ai-connection')&&!modelSheet.querySelector('select'),'模型入口在顶栏，模型面板使用点选行')
 const modelService=()=>sheet()?.querySelector('.android-model-service')
 modelService().click()
 await pick('合成 DeepSeek 整理连接')
 check(sheet()===modelSheet&&modelWrites()===beforeModel,'切换服务浏览目录时保持同一个面板')
 await pick('V4 Pro')
 await wait(()=>!sheet()&&mockModel.config.active_profile_id==='deepseek_fixture','点选模型后直接保存')
 chatModel.click()
 const effort=await wait(()=>sheet()?.querySelector('.android-model-footer .android-option'),'当前模型的推理强度入口')
 effort.click()
 await pick('高')
 await wait(()=>!sheet()&&mockModel.config.profiles[1].reasoning.effort==='high','推理强度独立保存')
 chatModel.click();await wait(modelService,'再次打开模型').then(control=>control.click())
 await pick(initialProfile.name);await pick(initialModelName)
 await wait(()=>!sheet()&&mockModel.config.profiles[0].model===initialModel&&mockModel.config.active_profile_id===initialProfile.id,'恢复起始会话模型')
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
 win().dispatchEvent(new (win().Event)('resize'))
 transcript.dispatchEvent(new (win().WheelEvent)('wheel',{deltaY:-80}))
 transcript.scrollTop=40
 transcript.dispatchEvent(new (win().Event)('scroll'))
 await wait(()=>button('回到最新消息'),'阅读历史时出现回到最新')
 await pause(45)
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
 displayText(doc().querySelector('.settings-group-nav button'),'设置分区标签')
 check(!doc().querySelector('[data-section=storage]'),'设置隐藏收纳管理')
 const activeConnection=await wait(()=>doc().querySelector('.relay-profile[aria-current=true]'),'设置连接列表')
 activeConnection.click()
 const settingsModel=await wait(()=>doc().querySelector('button[name=ai-model-choice]'),'连接设置模型按钮')
 settingsModel.click()
 await wait(()=>sheet()?.querySelector('.android-field-options'),'连接设置应用内选项')
 check(!sheet().querySelector('select'),'连接设置也使用点选面板')
 hostBack();await wait(()=>!sheet(),'系统返回关闭设置选项')
 for(const section of ['devices','family','data']){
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
 await pick('管理聊天记录');await pick('清空聊天记录')
 await wait(()=>doc().querySelector('dialog[open] .confirmation-copy'),'清空聊天有确认')
 await pick('取消')
 check(doc().querySelectorAll('.android-conversation-row').length===2,'取消清空对话保留会话')
 const mock=win().__organizerMock
 await wait(()=>mock.insightInputs.length,'启动分析已发送')
 check(mock.insightInputs.every(data=>data.scope==='recent'&&!data.totals&&data.inventory.length<=20&&data.user_preferences.includes('合成画像')),'超过一小时仍仅用近期数据和画像自动分析')
 await pick('新对话')
 let field=await wait(()=>doc().querySelector('[name=ai-message]'),'开启新会话')
 const emptyId=()=>new URLSearchParams(win().location.hash.split('?')[1]).get('session')
 await wait(emptyId,'空会话编号')
 const blankId=emptyId()
 input(field,'要保留的未发送文字')
 await pick('更多助手工具');await pick('新对话')
 await wait(()=>!doc().querySelector('dialog[open]'),'对话菜单关闭')
 check(emptyId()===blankId&&field.value==='要保留的未发送文字','在对话内再次点新对话保留空会话和草稿')
 hostBack()
 await wait(()=>doc().querySelector('.android-conversation-list'),'空会话返回列表')
 await pick('新对话')
 field=await wait(()=>doc().querySelector('[name=ai-message]')?.value==='要保留的未发送文字'&&doc().querySelector('[name=ai-message]'),'从列表重新打开原空对话')
 check(emptyId()===blankId&&!!doc().querySelector('.ai-insights'),'列表复用空会话并显示猜你想问')
 const sendText=async(value,draft)=>{
  if(draft)mock.drafts.push(draft)
  input(field,value)
  await wait(()=>button('发送')&&!button('发送').disabled,'发送准备完成')
  await pick('发送')
 }
 const ask=reply=>({version:1,action:'ask',reply,document:null})
 const draft={version:1,action:'add_items',reply:'',document:{format:'household-import',version:1,metadata:[],items:[{name:'合成茶叶',quantity:2,unit:'罐',category:'茶饮试验'}]}}
 const question='怎么整理茶柜？'
 const markdown='# 茶柜整理\n\n**先收常用茶**\n\n- 按使用频率\n- 记下开封日\n\n| 位置 | 建议 |\n| --- | --- |\n| 上层 | 常用 |\n\n~~~text\n地方：茶柜\n~~~\n\n<script>window.injected=true</scr'+'ipt>\n[不安全](javascript:alert%281%29)\n![不加载](https://image.invalid/a.png)'
 await sendText(question,ask(markdown))
 const copyButton=await wait(()=>button('复制答案'),'已出现答案动作')
 const answer=copyButton.closest('article'),user=answer.previousElementSibling
 check(answer.querySelector('h1')&&answer.querySelector('strong')&&answer.querySelector('li')&&answer.querySelector('table')&&answer.querySelector('pre code'),'Markdown 标题粗体列表表格代码已渲染')
 selectableText(answer.querySelector('.android-answer-markdown'),'助手 Markdown 正文')
 check(gesture(answer.querySelector('strong').firstChild,'selectstart'),'富文本的子节点保留选字')
 selectableText(user.querySelector('.ai-message-text'),'用户消息正文')
 displayText(doc().querySelector('.ai-conversation-caption h2'),'对话标题')
 check(!answer.querySelector('script,img,a[href^=javascript]')&&!win().injected,'模型文本不执行 HTML 或加载外部图片')
 check(user.getBoundingClientRect().left>answer.getBoundingClientRect().left,'问题靠右，答案靠左')
 await viewport(320,710,false)
 check(doc().documentElement.scrollWidth<=320,'长 Markdown 在窄屏不撑宽页面')
 await viewport(393,873,false)
 check(!doc().querySelector('.ai-insights,.android-compact-suggestions'),'发出第一条消息后建议区完全收起')
 await pick('复制答案');await wait(()=>mock.copied?.includes('先收常用茶'),'复制的是答案正文')
 check(!mock.copied.includes('**先收常用茶**')&&mock.copied.includes('\n'),'复制保留换行')
 await pick('查看用量')
 await wait(()=>doc().querySelector('.android-token-usage')?.innerText.includes('37'),'实际输入用量')
 check(doc().querySelector('.android-token-usage').innerText.includes('12'),'实际输出用量')
 hostBack();await wait(()=>!doc().querySelector('dialog[open]'),'用量面板关闭')
 const writes=()=>mock.fetches.filter(entry=>entry.method!=='GET'&&/\/(?:commit|execute|preview)/.test(entry.path)).length
 const before=writes()
 mock.drafts.push(draft)
 await pick('重新生成')
 await wait(()=>doc().body.innerText.includes('原答案已保留'),'拦下意外的写操作')
 check(writes()===before&&answer.querySelector('strong').textContent==='先收常用茶','重生成遇到写入意图也不预览或写库')
 mock.hold=true
 await pick('重新生成')
 await wait(()=>mock.release,'重生成请求可停止')
 await pick('停止')
 mock.hold=false;mock.release()
 await wait(()=>doc().body.innerText.includes('已停止重新生成'),'重生成停止状态')
 check(answer.querySelector('strong').textContent==='先收常用茶','停止后保留原答案')
 mock.drafts.push(ask('**新的整理办法**\n\n先整理开封的茶叶。'))
 await pick('重新生成')
 await wait(()=>answer.innerText.includes('新的整理办法'),'原位置更新答案')
 check(doc().querySelectorAll('.ai-message[data-role=user]').length===1&&doc().querySelectorAll('[aria-label=复制答案]').length===1,'重生成不新增问题或回答')
 check(mock.calls.filter(call=>call.action==='chat.generate'&&call.body?.request_id?.startsWith('regenerate_')).every(call=>call.body.request.body.input.at(-1).content===question),'重生成使用原问题')
 await sendText('请登记 2 罐合成茶叶，分类茶饮试验。',draft)
 await pick('批准写入')
 await wait(()=>doc().querySelector('[data-status=committed]'),'新单位和分类已入库')
 check(!button('重新生成'),'已写库存回执无重新生成入口')
 await sendText('合成茶叶有几罐？',{version:2,action:'query',reply:'',payload:{text:'合成茶叶'}})
 mock.answerText='**库存核对：2 罐**'
 await wait(()=>doc().body.innerText.includes('库存核对：2 罐'),'库存概括生成')
 const currentIntent=[...mock.calls].reverse().find(call=>call.action==='chat.generate'&&call.body.purpose!=='answer')
 check(currentIntent.body.request.body.instructions.includes('"units":["罐"'),'新单位进入后续助手上下文')
 const lastAction=label=>[...doc().querySelectorAll('[aria-label="'+label+'"]')].at(-1)
 lastAction('查看用量').click()
 await wait(()=>doc().querySelector('.android-token-usage')?.innerText.includes('100'),'库存意图与概括用量相加')
 check(doc().querySelector('.android-token-usage').innerText.includes('33'),'库存输出用量相加')
 hostBack()
 mock.omitAnswerUsage=true;mock.answerText='**重新查询：还是 2 罐**'
 await pick('重新生成')
 await wait(()=>doc().body.innerText.includes('重新查询：还是 2 罐'),'库存重新查询并更新')
 lastAction('查看用量').click()
 await wait(()=>doc().body.innerText.includes('无用量记录'),'服务无用量时留空')
 hostBack()
 mock.omitAnswerUsage=false;mock.answerText='**全库咨询建议**'
 await sendText('结合全库和我的画像，我可以问些什么？')
 await wait(()=>doc().body.innerText.includes('全库咨询建议'),'主动全库咨询')
 const fullCall=[...mock.calls].reverse().find(call=>call.body?.purpose==='answer')
 const fullPayload=JSON.parse(fullCall.body.request.body.input[0].content)
 check(fullPayload.local_inventory.scope==='full'&&fullPayload.local_inventory.totals.records>=24&&fullPayload.local_inventory.inventory.length<fullPayload.local_inventory.totals.records&&fullPayload.user_preferences.includes('合成画像'),'明确提问才使用本机全库统计加画像')
 hostBack()
 await wait(()=>doc().querySelector('.android-conversation-list'),'返回列表后打开物品')
 tab('物品').click()
 await wait(()=>doc().querySelector('input[aria-label=搜索物品]'),'搜索框常驻')
 input(doc().querySelector('input[aria-label="搜索物品"]'),'纸巾')
 await wait(()=>doc().querySelectorAll('.android-stock-row').length===1,'即输即搜')
 const paperAmount=()=>doc().querySelector('button.android-stock-amount')
 paperAmount().click()
 await wait(()=>sheet()?.querySelector('.stock-modes'),'打开低库存数量')
 check(button('补货').getAttribute('aria-pressed')==='true'&&paperAmount().innerText.includes('1 包'),'低库存默认选中补货，打开面板不改余量')
 await pick('用掉')
 await wait(()=>sheet()?.querySelector('[name=action-quantity]')?.max==='1','仍然可以选择用掉')
 await pick('确认用量')
 await wait(()=>!sheet()&&paperAmount()?.innerText.includes('0 包'),'用完仍可见')
 paperAmount().click()
 await wait(()=>sheet()?.querySelector('.stock-modes'),'打开已用完的物品')
 check(button('用掉').disabled&&button('补货').getAttribute('aria-pressed')==='true','零库存不能继续扣减')
 hostBack()
 await wait(()=>!sheet(),'未补货关闭操作面板')
 await pick('撤销')
 await wait(()=>paperAmount()?.innerText.includes('1 包'),'用完后撤销回到原库存')
 doc().querySelector('.android-stock-row .stock-main').click()
 await wait(()=>doc().querySelector('.android-item-summary'),'物品摘要')
 clickLink('编辑')
 const itemLocation=await wait(()=>doc().querySelector('dialog[open] input[name=location]'),'物品编辑')
 check(!!doc().querySelector('#unit-options option[value=罐]'),'编辑表单可复用登记后的新单位')
 check(!sheet().querySelector('select,[list],input[type=date],input[type=time]'),'安卓物品编辑使用应用内选项和日期')
 check(!!doc().querySelector('.android-inventory .android-stock-row'),'编辑期间原列表保持挂载')
 const itemName=sheet().querySelector('[name=name]'),originalItemName=itemName.value
 input(itemName,'');await pick('保存')
 await wait(()=>sheet().querySelector('.android-validation-hint')?.textContent==='请填写此项。','无效输入使用应用内提示')
 input(itemName,originalItemName)
 input(itemLocation,'客厅矮柜上层')
 await viewport(393,873,false)
 itemLocation.focus()
 const visual=win().visualViewport
 Object.defineProperty(visual,'height',{configurable:true,value:440})
 win().householdImeVisible=true
 visual.dispatchEvent(new (win().Event)('resize'))
 await wait(()=>doc().documentElement.style.getPropertyValue('--android-viewport-height')==='440px','键盘只压缩可见区域')
 await pause(170)
 const saveItem=visibleControl(button('保存'),'短可见区内编辑保存')
 check(saveItem.getBoundingClientRect().bottom<=440,'保存按钮在键盘上方')
 delete visual.height
 await viewport(393,873,false)
 await pick('保存')
 await wait(()=>doc().querySelector('.android-summary-location')?.textContent.includes('客厅矮柜上层'),'物品编辑保存返回摘要')
 checks.push('物品编辑保存后返回摘要')
 const back=new (win().CustomEvent)('household-back',{cancelable:true,detail:{action:'fallback'}})
 win().dispatchEvent(back)
 await wait(()=>!doc().querySelector('dialog[open]'),'系统返回关闭摘要')
 check(doc().querySelector('input[aria-label="搜索物品"]').value==='纸巾','返回保留搜索条件')
 check(!win().history.state.back?.startsWith('/items/'),'编辑返回后历史中没有重复详情')
 const inventorySearch=doc().querySelector('input[aria-label="搜索物品"]')
 input(inventorySearch,'')
 await wait(()=>doc().querySelectorAll('.android-stock-row').length>15,'使用长库存验证滚动')
 win().scrollTo(0,360);await pause(70)
 const stateRead=async()=>await (await win().fetch('/api/v1/state')).json()
 const inventoryTop=win().scrollY
 check(inventoryTop>300,'库存列表已滚动')
 const rowInView=[...doc().querySelectorAll('.android-stock-row')].find(row=>{const top=row.getBoundingClientRect().top;return top>100&&top<300})
 displayText(rowInView.querySelector('strong'),'物品列表名称')
 rowInView.querySelector('.stock-main').click();await wait(()=>sheet()?.querySelector('.android-item-summary'),'打开滚动位置附近的物品')
 displayText(sheet().querySelector('h2'),'物品详情弹层标题')
 clickLink('编辑');await wait(()=>sheet()?.querySelector('[name=location]'),'滚动位置进入编辑')
 await pick('取消');await wait(()=>sheet()?.querySelector('.android-item-summary'),'取消编辑返回详情')
 hostBack();await wait(()=>!sheet(),'滚动位置返回列表')
 check(Math.abs(win().scrollY-inventoryTop)<=2,'详情和编辑返回保留长列表滚动位置')
 input(inventorySearch,'纸巾 客厅')
 await wait(()=>doc().querySelectorAll('.android-stock-row').length===1&&win().scrollY===0,'组合搜索回到第一条结果')
 await pick('清除搜索')
 await wait(()=>Math.abs(win().scrollY-inventoryTop)<=2,'清空搜索恢复阅读位置')
 check(doc().querySelector('.stock-search').getBoundingClientRect().top>=0,'滚动后搜索仍在顶端')
 win().scrollTo(0,0);input(inventorySearch,'纸巾')
 const tools=doc().querySelector('.android-inventory .android-tools')
 check(tools.firstElementChild.getAttribute('aria-label')==='设置'&&tools.lastElementChild===button('切换物品视图'),'物品工具栏最右侧是视图模式')
 await pick('切换物品视图');await pick('信息流');await pick('取消')
 check(!!doc().querySelector('.android-item-month'),'取消视图选择保留时间线')
 await pick('切换物品视图');await pick('最早购买');await pick('确定')
 check(doc().querySelector('.android-inventory-meta').textContent.includes('最早购买'),'最早购买应用到时间线')
 await pick('切换物品视图');await pick('信息流');await pick('最近修改');await pick('确定')
 await wait(()=>doc().querySelector('.android-feed .android-stock-row'),'按最近修改')
 frame.style.width='320px'
 await new Promise(resolve=>setTimeout(resolve,70))
 check(doc().documentElement.scrollWidth<=win().innerWidth,'320px 无页面横向溢出')
 for(const [width,height] of [[320,710],[393,873],[700,350]]){
  await viewport(width,height,false)
  const plus=visibleControl(button('新增物品'),'物品＋ '+width)
  check(plus.previousElementSibling===doc().querySelector('.android-tabs'),'新增独立于三栏 '+width)
  for(const label of ['待办','助手','物品'])visibleControl(tab(label),'底栏 '+label+' '+width)
 }
 await viewport(393,873,false)
 win().location.hash='#/items?q=合成茶叶'
 await wait(()=>doc().querySelector('input[aria-label="搜索物品"]')?.value==='合成茶叶','测试来自助手的固定搜索参数')
 input(doc().querySelector('input[aria-label="搜索物品"]'),'纸巾')
 await wait(()=>doc().querySelector('.android-stock-row')?.textContent.includes('纸巾'),'用户调整搜索')
 await pick('筛选物品')
 const leaving=await wait(sheet,'打开后立即退出筛选')
 hostBack()
 await wait(()=>!sheet(),'快速退出')
 await pick('筛选物品')
 await wait(()=>sheet()&&sheet()!==leaving,'快速重新打开筛选')
 check(doc().querySelectorAll('dialog[open]').length===1&&(!leaving.isConnected||leaving.inert),'开合中重新打开只有一个可交互的面板')
 await pick('取消');await wait(()=>!sheet(),'快速开合后取消筛选')
 await pick('新增物品')
 let quickForm=await wait(()=>doc().querySelector('dialog[open] .android-quick-form'),'物品底部表单')
 check(quickForm.querySelectorAll('input').length===1&&quickForm.innerText.includes('1 件')&&doc().activeElement===quickForm.querySelector('[name=name]'),'快捷物品只显示名称，默认 1 件')
 let quickName=quickForm.querySelector('[name=name]')
 input(quickName,'待选词')
 await pause(50)
 check(quickName.dispatchEvent(new (win().KeyboardEvent)('keydown',{key:'Enter',bubbles:true,cancelable:true,isComposing:true})),'中文回车可交给输入法选词')
 quickForm.requestSubmit()
 await pause(120)
 check(quickName.isConnected&&!(await stateRead()).items.some(row=>row.name==='待选词'),'选词回车触发表单提交也不写入库存')
 input(quickName,'厨房纸'.repeat(35))
 check(sheet().scrollWidth<=sheet().clientWidth,'长名称不撑宽新增面板')
 input(quickName,'合成手动新增物品')
 hostBack()
 await wait(()=>!sheet(),'返回时保存未提交的快捷草稿')
 check(!doc().documentElement.classList.contains('android-sheet-open'),'关闭面板立即释放底层滚动')
 input(inventorySearch,'合成临时登记')
 await pick('新增「合成临时登记」')
 const seededForm=await wait(()=>sheet()?.querySelector('.draft-notice')&&sheet().querySelector('.android-quick-form'),'提示另一份物品草稿')
 check(seededForm.querySelector('[name=name]').value==='合成临时登记'&&seededForm.innerText.includes('恢复上次草稿'),'搜索词与其他未提交的草稿分开')
 await pick('保存')
 await wait(()=>!sheet()&&doc().querySelector('.stock-main')?.innerText.includes('合成临时登记'),'从搜索新增，保留先前草稿')
 input(inventorySearch,'纸巾')
 await wait(()=>doc().querySelectorAll('.android-stock-row').length===1,'回到纸巾搜索')
 doc().querySelector('.android-tools [aria-label="设置"]').click()
 const activeMotion=await wait(()=>{
  const animations=doc().querySelector('.android-main').getAnimations()
  return animations.some(animation=>animation.playState==='running')&&animations
 },'设置页面正在反馈')
 const familyIndex=await wait(()=>doc().querySelector('.android-settings-index [data-section=family]'),'设置分组入口')
 check(familyIndex.innerText.includes('提前')&&doc().querySelectorAll('.android-settings-index button').length===4,'设置先展示四个分组和当前家庭提醒')
 familyIndex.click()
 await wait(()=>doc().querySelector('input[name=family-name]'),'点家庭分组展开编辑表单')
 win().householdSystemDark=true
 win().householdReduceMotion=true
 win().dispatchEvent(new (win().Event)('household-theme'))
 check(activeMotion.every(animation=>animation.playState!=='running'),'系统减少动态效果取消已开始的页面动效')
 hostBack()
 await wait(()=>doc().querySelector('.android-inventory'),'减少动态效果时仍可立即导航')
 await pick('新增物品')
 quickForm=await wait(()=>sheet()?.querySelector('.android-quick-form'),'再次打开快捷草稿')
 quickName=await wait(()=>quickForm.querySelector('[name=name]')?.value==='合成手动新增物品'&&quickForm.querySelector('[name=name]'),'恢复上次草稿')
 check(doc().documentElement.dataset.systemTheme==='dark'&&win().getComputedStyle(sheet()).backgroundColor==='rgb(37, 33, 42)','深色使用新版面板背景')
 check(win().getComputedStyle(doc().querySelector('.stock-main strong')).color==='rgb(251, 240, 242)','深色模式下物品名称使用亮色正文')
 check(win().getComputedStyle(sheet()).animationName==='none','系统减少动态效果停用入场动画')
 check(quickForm.innerText.includes('已恢复上次草稿'),'界面标示已恢复的草稿')
 win().householdSystemDark=false
 win().householdReduceMotion=false
 win().dispatchEvent(new (win().Event)('household-theme'))
 quickName.focus()
 await viewport(393,527,true)
 visibleControl(button('保存'),'键盘打开时仍可保存新增物品')
 check(doc().querySelector('.android-bottom-bar').getBoundingClientRect().height===0,'键盘弹起收起底栏')
 quickName.blur()
 await viewport(393,873,false)
 mock.failQuickOnce=true
 await pick('保存')
 await wait(()=>quickForm.innerText.includes('合成保存失败'),'保存失败反馈')
 check(quickName.value==='合成手动新增物品','保存失败保留名称')
 mock.loseQuickOnce=true
 await pick('保存')
 await wait(()=>!doc().querySelector('dialog[open]')&&doc().body.innerText.includes('物品已新增'),'保存回应丢失时自动核对原回执并退出同一表单')
 check(doc().querySelector('input[aria-label="搜索物品"]').value==='纸巾'&&doc().querySelector('.android-feed'),'核对保存后搜索和排序保留')
 clickLink('查看物品')
 await wait(()=>doc().querySelector('.android-item-summary')&&doc().querySelector('dialog[open] h2')?.textContent.includes('合成手动新增物品'),'成功提示能打开被筛选隐藏的新增物品')
 hostBack()
 await wait(()=>!doc().querySelector('dialog[open]'),'返回物品列表')
 check(doc().querySelector('input[aria-label="搜索物品"]').value==='纸巾','查看新增物品后继续原筛选')
 const stockSearch=doc().querySelector('input[aria-label="搜索物品"]')
 input(stockSearch,'合成厨房纸')
 await pick('新增「合成厨房纸」')
 const quickItem=()=>sheet()?.querySelector('.android-quick-form')
 await wait(()=>quickItem()?.querySelector('[name=name]')?.value==='合成厨房纸','未命中时带入搜索词')
 await pick('1 件')
 const qty=await wait(()=>quickItem()?.querySelector('[name=quantity]'),'展开数量')
 input(qty,'3');input(quickItem().querySelector('[name=unit]'),'卷')
 await pick('位置')
 input(await wait(()=>quickItem()?.querySelector('[name=location]'),'展开位置'),'水槽下')
 await viewport(393,527,true)
 visibleControl(button('保存'),'键盘上方保存数量和位置')
 await viewport(393,873,false)
 hostBack();await wait(()=>!sheet(),'退出扩展草稿')
 await pick('新增物品')
 await wait(()=>quickItem()?.innerText.includes('3 卷')&&quickItem()?.innerText.includes('水槽下'),'续写数量和位置')
 quickItem().querySelector('summary').click()
 input(await wait(()=>quickItem()?.querySelector('input[name=category]'),'按需填写分类'),'日用品')
 await pick('购买日期');await pick('今天')
 await wait(()=>sheet()?.querySelector('.android-quick-form'),'选择日期后回到草稿')
 await pick('保存')
 const stockButton=()=>doc().querySelector('button.android-stock-amount')
 await wait(()=>!sheet()&&stockButton()?.innerText.includes('3 卷'),'无需编辑已有数量、位置和分类')
 const rolls=async()=> (await stateRead()).items.filter(row=>row.name==='合成厨房纸')
 const savedRolls=await rolls()
 check(savedRolls.length===1&&savedRolls[0].quantity===3&&savedRolls[0].location==='水槽下'&&savedRolls[0].unit==='卷'&&savedRolls[0].category==='日用品'&&savedRolls[0].purchased_date,'快捷登记明细落库一次')
 visibleControl(stockButton(),'库存数量入口').click()
 await wait(()=>sheet()?.querySelector('.stock-modes'),'数量入口直达库存操作')
 check(!doc().querySelector('.android-item-summary')&&!!button('用掉 1 卷'),'不用打开详情就能选择用量')
 await pick('用掉 1 卷')
 await wait(()=>!sheet()&&stockButton()?.innerText.includes('2 卷'),'扣减后返回原搜索结果')
 check((await rolls())[0].quantity===2,'快捷用量扣减正确')
 await pick('撤销')
 await wait(()=>stockButton()?.innerText.includes('3 卷'),'撤销快捷用量')
 stockButton().click();await pick('补货');await pick('补 2 卷')
 await wait(()=>!sheet()&&stockButton()?.innerText.includes('5 卷'),'列表快捷补货')
 check((await rolls())[0].quantity===5,'快捷补货增加而非覆盖库存')
 await pick('新增物品')
 input(await wait(()=>quickItem()?.querySelector('[name=name]'),'再次登记'),'合成厨房纸')
 const match=await wait(()=>quickItem()?.querySelector('.quick-match'),'同名库存提示')
 check(match.innerText.includes('水槽下')&&match.innerText.includes('5 卷')&&!!button('另记一批'),'同名可继续新建或明确补货')
 match.click();await wait(()=>sheet()?.querySelector('.quantity-sheet'),'补入同名批次')
 hostBack();await wait(()=>quickItem()?.querySelector('.quick-match'),'取消补货保留新增内容')
 quickItem().querySelector('.quick-match').click();await pick('补 1 卷')
 await wait(()=>!sheet()&&stockButton()?.innerText.includes('6 卷'),'同名批次补货完成')
 const updatedRolls=await rolls()
 check(updatedRolls.length===1&&updatedRolls[0].quantity===6&&updatedRolls[0].purchased_date===savedRolls[0].purchased_date,'同名补货不重复入库，保留购买日期')
 await pick('新增物品')
 await wait(quickItem,'核对补货后未恢复已处理草稿')
 await pause(180)
 check(!quickItem().querySelector('[name=name]').value,'补货成功清除对应的新增草稿')
 input(quickItem().querySelector('[name=name]'),'合成厨房纸')
 await pick('另记一批')
 await wait(()=>!sheet()&&doc().querySelectorAll('.android-stock-row').length===2,'同名另记一批')
 check((await rolls()).length===2,'新批次独立落库')
 const fullBatch=[...doc().querySelectorAll('.stock-main')].find(row=>row.innerText.includes('水槽下'))
 fullBatch.click()
 await wait(()=>sheet()?.querySelector('.android-item-summary'),'从物品详情带入助手')
 const beforePrompt=mock.calls.filter(call=>call.action==='chat.generate').length
 clickLink('问助手')
 const contextDraft=await wait(()=>doc().querySelector('[name=ai-message]')?.value.includes('合成厨房纸')&&doc().querySelector('[name=ai-message]'),'物品上下文填入输入框')
 check(contextDraft.value.includes('水槽下')&&contextDraft.value.includes('6 卷')&&mock.calls.filter(call=>call.action==='chat.generate').length===beforePrompt,'只预填物品上下文，不自动发送')
 await pick('找物品')
 check(contextDraft.value.includes('帮我找一下')&&contextDraft.value.includes('合成厨房纸'),'助手快捷入口保留已填入内容')
 hostBack();await wait(()=>sheet()?.querySelector('.android-item-summary'),'从助手返回原物品')
 hostBack();await wait(()=>!sheet()&&stockSearch.isConnected,'从物品返回原列表')
 check(stockSearch.value==='合成厨房纸','跨助手往返不丢搜索')
 input(stockSearch,'牛奶')
 const openMilk=async()=>{const row=await wait(()=>[...doc().querySelectorAll('.android-stock-row')].find(control=>control.textContent.includes('合成牛奶')),'合成牛奶');row.querySelector('.stock-main').click();return wait(()=>sheet()?.querySelector('.android-item-summary')&&sheet(),'物品详情')}
 const milkDetail=await openMilk()
 const stock=Number(milkDetail.querySelector('.android-summary-amount > span').textContent)
 await pick('补货')
 await wait(()=>sheet()?.querySelector('.quantity-sheet'),'打开数量页')
 check(sheet()===milkDetail&&doc().querySelectorAll('dialog[open]').length===1,'补货在同一面板内打开')
 hostBack()
 await wait(()=>doc().activeElement?.matches('[data-quantity-action=restock]'),'取消数量返回补货按钮焦点')
 await pick('补货')
 await pick('确认补货')
 const added=await wait(()=>sheet()?.querySelector('.android-quantity-result'),'补货回执在面板内可用')
 check(sheet()===milkDetail&&added.innerText.includes('剩余 '+(stock+1)),'真实补货回执与新余量同时可见')
 const undoStock=added.querySelector('button')
 visibleControl(undoStock,'面板内撤销').click()
 await wait(()=>sheet()?.querySelector('.android-quantity-result')?.innerText.includes('已撤销')&&
  Number(sheet().querySelector('.android-summary-amount > span').textContent)===stock,'同一面板中撤销后恢复真实库存')
 checks.push('补货、撤销及焦点在同一物品面板中连续')
 await pick('移除物品')
 const archiveCopy=await wait(()=>sheet()?.querySelector('.android-item-confirm'),'移除说明')
 check(sheet()===milkDetail&&archiveCopy.textContent.includes('合成牛奶')&&archiveCopy.textContent.includes('可以恢复'),'同一面板核对目标及可恢复说明')
 hostBack();await wait(()=>button('移除物品'),'系统返回取消移除')
 await pick('移除物品');await pick('确认移除')
 await wait(()=>!sheet()&&!doc().querySelector('.android-stock-row')&&button('撤销'),'移除后返回原筛选并可撤销')
 await pick('撤销');await wait(()=>doc().querySelector('.android-stock-row'),'撤销恢复在库记录')
 await openMilk();await pick('移除物品');await pick('确认移除')
 await wait(()=>!sheet()&&!doc().querySelector('.android-stock-row'),'再次移除测试库存筛选')
 await pick('筛选物品');await pick('库存状态')
 const filterSheet=sheet()
 await pause(180)
 const filterBounds=filterSheet.getBoundingClientRect()
 await pick('已移除');await pause(30)
 check(filterSheet.querySelector('header h2').textContent.includes('1 条'),'筛选面板预告与关键词匹配的移除数量')
 check(filterSheet===sheet()&&button('已移除').getAttribute('aria-pressed')==='true'&&!doc().querySelector('.android-stock-row'),'点选已移除仅更新面板勾选')
 check(filterSheet.getBoundingClientRect().top===filterBounds.top,'选项切换不挪动筛选面板')
 await pick('取消');await wait(()=>!sheet(),'取消筛选')
 check(!doc().querySelector('.android-stock-row'),'取消保留在库范围')
 await pick('筛选物品');await pick('库存状态');await pick('已移除');await pick('确定')
 await wait(()=>!sheet()&&doc().querySelector('.android-stock-row'),'应用已移除筛选')
 check(!stockButton()&&!button('新增「牛奶」'),'已移除的物品不提供用量或补货入口')
 const archivedMilk=await openMilk()
 await pick('永久删除')
 check(sheet()===archivedMilk&&doc().querySelectorAll('dialog[open]').length===1,'永久删除沿用详情面板')
 await pick('取消');await wait(()=>!sheet().querySelector('.android-item-confirm'),'取消永久删除保留物品')
 await pick('永久删除');await wait(()=>sheet().querySelector('.android-item-confirm'),'永久删除二次确认内容')
 await pick('永久删除');await wait(()=>!sheet()&&!doc().querySelector('.android-stock-row'),'永久删除后回已移除列表')
 tab('待办').click()
 await wait(()=>doc().querySelector('.android-today'),'回到日历')
 if(button('回到今天'))await pick('回到今天')
 doc().querySelector('.android-calendar-title').click()
 const chooseCalendarDate=async date=>{
  const day=await wait(()=>[...doc().querySelectorAll('.android-month-grid button')].find(node=>node.getAttribute('aria-label')?.startsWith(date)),date)
  day.click()
 }
 await chooseCalendarDate('2026-11-21')
 tab('物品').click()
 await wait(()=>doc().querySelector('.android-inventory-meta'),'切出日历')
 tab('待办').click()
 await wait(()=>button('新增待办'),'回到保留日期的待办')
 await pick('新增待办')
 const dateField=()=>sheet()?.querySelector('button[name=due_date]')
 const quickTaskName=()=>doc().querySelector('dialog[open] input[name=name]')
 await wait(dateField,'快捷待办日期字段')
 check(dateField().textContent.includes('2026 年 11 月 21 日'),'切回待办后新增直接填好选中日期')
 check(doc().activeElement===sheet().querySelector('h2'),'打开新增时聚焦标题，不唤起键盘')
 const nameField=await wait(quickTaskName,'快捷待办名称')
 nameField.focus()
 const nameStyle=win().getComputedStyle(nameField)
 check(nameStyle.outlineStyle==='none'&&nameStyle.borderTopWidth==='0px'&&nameStyle.boxShadow.includes('inset'),'输入聚焦只有内侧细线')
 input(nameField,'合成同日待办草稿')
 hostBack()
 await wait(()=>!doc().querySelector('dialog[open]'),'系统返回关闭新增表单')
 check(doc().querySelector('.android-week [aria-pressed=true]').getAttribute('aria-label').startsWith('2026-11-21'),'取消新增保留原日')
 await pick('新增待办')
 await wait(()=>quickTaskName()?.value==='合成同日待办草稿','同日自动恢复草稿')
 hostBack();await wait(()=>!sheet(),'退出同日草稿')
 await pick('2026-11-20 周五');await pick('新增待办')
 await wait(()=>button('恢复上次草稿'),'跨日可手动恢复草稿')
 check(quickTaskName().value===''&&dateField().textContent.includes('2026 年 11 月 20 日'),'跨日草稿保留新选中日期')
 await pick('恢复上次草稿')
 check(quickTaskName().value==='合成同日待办草稿'&&dateField().textContent.includes('2026 年 11 月 21 日'),'手动恢复保留旧草稿的名称和日期')
 await pick('清空草稿')
 await wait(()=>quickTaskName()?.value===''&&dateField().textContent.includes('2026 年 11 月 20 日'),'清空草稿回到本次选中日')
 hostBack();await wait(()=>!sheet(),'退出空白表单')
 await pick('2026-11-21 周六');await pick('新增待办')
 input(await wait(quickTaskName,'待办名称字段'),'合成快捷过去待办')
 check(!doc().querySelector('dialog[open] details').open,'提醒、重复和备注默认折叠')
 await pick('保存')
 const taskRow=name=>[...doc().querySelectorAll('.android-day-stream .android-task-row')].find(row=>row.textContent.includes(name))
 const past=await wait(()=>taskRow('合成快捷过去待办'),'过去日期待办已新增')
 const savedPast=(await stateRead()).reminders.find(row=>row.name==='合成快捷过去待办')
 check(savedPast.due_date==='2026-11-21'&&savedPast.reminder_time===''&&savedPast.period_unit==='none','只填名称时选中日真实落库，提醒和重复留空')
 const pastTitle=past.querySelector('.android-row-copy')
 const dayRoute=win().location.hash
 dispatchTouch(pastTitle,'pointerdown',100);dispatchTouch(pastTitle,'pointermove',135)
 await pause(560);dispatchTouch(pastTitle,'pointerup',135)
 check(!doc().querySelector('dialog[open]'),'滑动取消待办长按')
 dispatchTouch(pastTitle,'pointerdown',100);await pause(450);dispatchTouch(pastTitle,'pointerup',100)
 await wait(()=>doc().querySelector('dialog[open] .android-task-actions'),'同日只有一条时长按打开待办操作')
 const proceeded=pastTitle.dispatchEvent(new (win().MouseEvent)('click',{bubbles:true,cancelable:true,detail:1}))
 check(!proceeded&&win().location.hash===dayRoute,'长按后的点击被拦截，不再打开编辑')
 await pick('删除待办')
 const confirm=await wait(()=>doc().querySelector('dialog[open] .confirmation-copy'),'删除先确认')
 check(confirm.innerText.includes('合成快捷过去待办'),'在确认中显示目标待办名称')
 await pick('取消')
 check(!!taskRow('合成快捷过去待办'),'取消删除保留原任务')
 await pick('更多操作：合成快捷过去待办')
 await pick('删除待办');await wait(()=>button('删除待办'),'删除确认按钮');await pick('删除待办')
 await wait(()=>!taskRow('合成快捷过去待办'),'一次性待办已删除')
 doc().querySelector('.android-calendar-title').click()
 await wait(()=>doc().querySelector('[aria-label="2026-11-21"]'),'删除后移除过去日期的记录标记')
 checks.push('删除一次性待办后移除日期标记')
 await chooseCalendarDate('2026-11-21')
 await pick('看整周')
 mock.includeReminderHistory=true
 await pick('新增待办')
 input(await wait(quickTaskName,'周期待办名称'),'合成快捷周期待办')
 check(dateField().textContent.includes('2026 年 11 月 21 日'),'整周视图仍使用选中日')
 dateField().click();await pick('2026-11-28');await pick('确定')
 doc().querySelector('dialog[open] details summary').click()
 sheet().querySelector('button[name=period_unit]').click();await pick('按周')
 await pick('保存')
 check(win().location.hash.includes('date=2026-11-21')&&win().location.hash.includes('range=week')&&!taskRow('合成快捷周期待办'),'新增到别日保留正在浏览的日期和范围')
 await wait(()=>[...doc().querySelectorAll('.operation-toast a')].some(a=>a.textContent.trim()==='查看待办'),'查看新增待办入口')
 clickLink('查看待办')
 const repeating=await wait(()=>taskRow('合成快捷周期待办'),'主动打开安排的日期')
 check(!!button('撤销')&&doc().querySelector('.operation-toast')?.innerText.includes('待办已新增'),'查看新增待办后仍可撤销新增')
 repeating.querySelector('button.android-check').click()
 await wait(()=>taskRow('合成快捷周期待办')?.querySelector('.completed'),'收到真实完成回执与历史')
 await wait(()=>doc().querySelector('.operation-toast')?.innerText.includes('已完成本次'),'周期完成后列表已刷新')
 check(!doc().querySelector('dialog[open]'),'勾选周期待办不打开长按菜单')
 mock.failTimeline=true
 await pick('撤销')
 await wait(()=>taskRow('合成快捷周期待办')?.querySelector('button.android-check:not(.completed)'),'时间线读取失败时实际撤销仍恢复勾选')
 check(!taskRow('合成快捷周期待办').querySelector('.completed'),'撤销的旧完成记录不会覆盖待办状态')
 mock.failTimeline=false
 taskRow('合成快捷周期待办').querySelector('button.android-check').click()
 await wait(()=>taskRow('合成快捷周期待办')?.querySelector('.completed'),'重新完成周期待办')
 await wait(()=>doc().querySelector('.operation-toast')?.innerText.includes('已完成本次'),'重新完成产生真实回执')
 const pastCompleted=taskRow('合成快捷周期待办').querySelector('.android-row-copy')
 const holdY=pastCompleted.getBoundingClientRect().top+10
 dispatchTouch(pastCompleted,'pointerdown',holdY);await pause(450)
 check(!doc().querySelector('.task-reorder-preview'),'已完成待办长按不进入排序')
 dispatchTouch(pastCompleted,'pointerup',holdY)
 await wait(()=>button('删除完成记录'),'已完成待办长按可打开删除菜单')
 await pick('删除完成记录')
 await wait(()=>sheet()?.querySelector('.confirmation-copy'),'确认删除历史记录')
 await pick('取消')
 await wait(()=>!!taskRow('合成快捷周期待办')&&!sheet(),'取消删除保留历史记录')
 taskRow('合成快捷周期待办').querySelector('.android-row-copy').click()
 input(await wait(()=>sheet()?.querySelector('[name=history-name]'),'可编辑以往完成的事项'),'旧完成记录改名')
 input(sheet().querySelector('[name=history-note]'),'只改本次')
 await pick('保存')
 await wait(()=>taskRow('旧完成记录改名')&&!sheet(),'历史编辑回读')
 const notices=(await stateRead()).reminders
 const nextOccurrence=notices.find(row=>row.name==='合成快捷周期待办'&&!row.done)
 check(notices.some(row=>row.name==='旧完成记录改名'&&row.done&&row.note==='只改本次')&&nextOccurrence?.due_date>'2026-11-28','历史编辑独立保存并保留未来安排')
 await pick('更多操作：旧完成记录改名');await pick('删除完成记录')
 await wait(()=>sheet()?.querySelector('.confirmation-copy'),'历史记录独立删除')
 await pick('删除完成记录')
 await wait(()=>!taskRow('旧完成记录改名')&&!sheet(),'完成记录删除后在过去日期消失')
 await pick('下一周')
 await wait(()=>new URLSearchParams(win().location.hash.split('?')[1]).get('date')==='2026-12-05','日历切换完成')
 // The PHP store advances overdue recurring tasks from the server's actual day.
 if(nextOccurrence.due_date!=='2026-12-05')win().location.hash='#/reminders?date='+nextOccurrence.due_date
 const moreNext=await wait(()=>{const el=taskRow('合成快捷周期待办')?.querySelector('.android-task-more');return el&&!el.disabled&&el},'找到以后一次的安排')
 moreNext.click()
 await wait(()=>sheet()?.querySelector('.android-task-actions'),'下次安排的更多操作')
 await pick('删除待办')
 await wait(()=>doc().querySelector('dialog[open] .confirmation-copy')?.innerText.includes('后续安排和完成记录'),'周期删除说明覆盖后续与完成记录')
 await pick('删除待办')
 await wait(()=>!taskRow('合成快捷周期待办'),'删除周期待办刷新列表')
 if(nextOccurrence.due_date!=='2026-12-05'){
  win().location.hash='#/reminders?date=2026-12-05'
  await wait(()=>doc().querySelector('.android-week [aria-pressed=true]')?.getAttribute('aria-label').startsWith('2026-12-05'),'返回排序测试日期')
 }
 checks.push('新增、长按、取消、完成和删除完整通过')
 const reminderNames=()=>[...doc().querySelectorAll('.android-day-stream .android-task-row .android-row-copy strong')].map(row=>row.textContent.trim())
 for(const title of ['待办顺序甲','待办顺序乙','待办顺序丙','待办顺序丁']){
  await pick('新增待办');input(await wait(quickTaskName,'待办名称'),title)
  dateField().click();await pick('清除日期');await pick('保存')
  await wait(()=>!sheet()&&taskRow(title),'保存无日期的待办')
 }
 check(doc().body.innerText.includes('未安排日期')&&reminderNames().slice(0,2).join(' / ')==='待办顺序甲 / 待办顺序乙','无日期待办在独立一组，新增后在原页可见')
 const collapse=doc().querySelector('.unscheduled-toggle')
 collapse.click();await wait(()=>!taskRow('待办顺序甲'),'折叠无日期任务')
 check(collapse.getAttribute('aria-expanded')==='false'&&collapse.innerText.includes('4'),'折叠后保留计数')
 collapse.click();await wait(()=>taskRow('待办顺序甲'),'再展开无日期任务')
 const unscheduled=(await stateRead()).reminders.filter(row=>row.name.startsWith('待办顺序'))
 check(unscheduled.every(row=>row.due_date===''&&row.reminder_time===''&&row.days_left==null),'提交后的原始记录没有日期与提醒')
 const moveTaskWithMenu=async(name,direction)=>{await pick('更多操作：'+name);await pick(direction)}
 const readyToMove=name=>{const control=button('完成'+name);return control&&!control.disabled}
 const noMoveToast=()=>!doc().querySelector('.operation-toast:not([inert])')
 mock.failReorderOnce=true
 await moveTaskWithMenu('待办顺序乙','上移')
 await wait(()=>doc().querySelector('.operation-alert')?.textContent.includes('合成排序保存失败'),'排序保存失败仍提示')
 check(reminderNames()[0]==='待办顺序甲','排序保存失败保留原顺序')
 await pick('关闭操作提示')
 await moveTaskWithMenu('待办顺序乙','上移')
 await wait(()=>reminderNames()[0]==='待办顺序乙'&&readyToMove('待办顺序乙'),'单点上移保存次序')
 check(noMoveToast(),'菜单上移成功不弹提示或撤销')
 mock.loseReorderOnce=true;mock.failReceiptOnce=true
 await moveTaskWithMenu('待办顺序乙','下移')
 await wait(()=>button('核对结果'),'丢失排序响应后仍可核对')
 await pick('核对结果')
 await wait(()=>reminderNames()[0]==='待办顺序甲'&&readyToMove('待办顺序乙'),'核对下移结果后读回顺序')
 check(noMoveToast(),'核对到已保存的排序不弹成功提示')
 const center=node=>{const box=node.getBoundingClientRect();return box.top+box.height/2}
 const preview=()=>doc().querySelector('.task-reorder-preview')
 const source=taskRow('待办顺序丁').querySelector('.android-row-copy'),target=taskRow('待办顺序甲')
 const fromY=center(source)
 // The test clock can freeze Vue's moving row at its old visual position.
 const toY=target.parentElement.getBoundingClientRect().top+target.offsetTop+target.offsetHeight/2-9
 const lastTaskOrder=async()=>(await stateRead()).reminders.find(row=>row.name==='待办顺序丁').sort_order
 const originalLastOrder=await lastTaskOrder()
 dispatchTouch(source,'pointerdown',fromY);await pause(450)
 const lifted=await wait(preview,'长按显示跟手卡片')
 const initialTop=lifted.getBoundingClientRect().top
 dispatchTouch(source,'pointermove',toY)
 check(Math.abs(lifted.getBoundingClientRect().top-initialTop-(toY-fromY))<1,'同一指针事件内跟手位移与触点偏差小于一像素')
 await wait(()=>reminderNames()[0]==='待办顺序丁','手指未松时第 4 项已进入第 1 项位置')
 check(['待办顺序甲','待办顺序乙','待办顺序丙'].every(name=>win().getComputedStyle(taskRow(name)).transform!=='none'),'未松手时三条邻项已开始平滑向下让位')
 check(await lastTaskOrder()===originalLastOrder,'拖动中尚未写入数据库')
 dispatchTouch(source,'pointercancel',toY)
 await wait(()=>!preview()&&reminderNames()[0]==='待办顺序甲','取消拖动恢复原序并释放卡片')
 const grip=taskRow('待办顺序丁').querySelector('.android-task-grip'),dragAssist=button('让助手安排')
 const beforeDragAssist=win().location.hash
 dispatchTouch(grip,'pointerdown',center(grip));await pause(450);await wait(preview,'从把手抬起待办')
 dispatchTouch(dragAssist,'pointermove',center(dragAssist))
 dispatchTouch(dragAssist,'pointerup',center(dragAssist));touchClick(dragAssist)
 await wait(()=>!button('完成待办顺序丁').disabled&&reminderNames()[0]==='待办顺序丁','在列表外松手仍然保存拖动')
 check(win().location.hash===beforeDragAssist,'从待办拖过助手按钮并松手不会误跳转')
 check(noMoveToast(),'上拖保存不弹提示或撤销')
 for(let position=1;position<=3;position++){
  await moveTaskWithMenu('待办顺序丁','下移')
  await wait(()=>reminderNames()[position]==='待办顺序丁'&&readyToMove('待办顺序丁'),'手动下移恢复原位置')
 }
 const firstGrip=taskRow('待办顺序甲').querySelector('.android-task-grip')
 dispatchTouch(firstGrip,'pointerdown',center(firstGrip));await pause(450);await wait(preview,'拖过底栏前抬起待办')
 const bottomTab=tab('助手'),tabBounds=bottomTab.getBoundingClientRect()
 const dropX=tabBounds.left+tabBounds.width/2,dropY=tabBounds.top+tabBounds.height/2
 dispatchTouch(bottomTab,'pointermove',dropY,dropX)
 dispatchTouch(bottomTab,'pointerup',dropY,dropX);touchClick(bottomTab)
 await wait(()=>!preview()&&!button('完成待办顺序丁').disabled&&reminderNames()[3]==='待办顺序甲','底栏松手保存向下移动')
 check(win().location.hash===beforeDragAssist&&!win().getSelection().toString(),'待办拖到底栏松手不切换到助手或选字')
 check((await stateRead()).reminders.filter(row=>row.name.startsWith('待办顺序')).sort((a,b)=>a.sort_order-b.sort_order).at(-1).name==='待办顺序甲','从存储读回向下移动后的顺序')
 check(noMoveToast(),'下拖保存不弹提示或撤销')
 for(let position=2;position>=0;position--){
  await moveTaskWithMenu('待办顺序甲','上移')
  await wait(()=>reminderNames()[position]==='待办顺序甲'&&readyToMove('待办顺序甲'),'手动上移恢复原位置')
 }
 dispatchTouch(grip,'pointerdown',center(grip));await pause(450);await wait(preview,'再次从把手抬起')
 dispatchTouch(grip,'pointermove',toY)
 dispatchTouch(dragAssist,'pointerdown',center(dragAssist),50,8,false)
 dispatchTouch(dragAssist,'pointerup',center(dragAssist));touchClick(dragAssist)
 await wait(()=>!preview()&&reminderNames()[0]==='待办顺序甲','第二根手指取消拖动并恢复原序')
 check(win().location.hash===beforeDragAssist&&await lastTaskOrder()===originalLastOrder,'多指取消后没有写入或助手跳转')
 mock.holdReorder=true
 dispatchTouch(source,'pointerdown',fromY);await pause(450);dispatchTouch(source,'pointermove',toY);dispatchTouch(source,'pointerup',toY)
 await wait(()=>mock.releaseReorder&&reminderNames()[0]==='待办顺序丁','第一条正在保存时保持投影顺序')
 const second=taskRow('待办顺序乙').querySelector('.android-row-copy')
 dispatchTouch(second,'pointerdown',center(second));await pause(450)
 const last=taskRow('待办顺序丙')
 const bottom=last.parentElement.getBoundingClientRect().top+last.offsetTop+last.offsetHeight+18
 dispatchTouch(second,'pointermove',bottom)
 await pause(30)
 check(reminderNames()[3]==='待办顺序乙','上一笔未返回时第二条可实时拖到底，当前顺序 '+reminderNames().slice(0,4).join(' / '))
 dispatchTouch(second,'pointerup',bottom);mock.releaseReorder()
 await wait(()=>!button('完成待办顺序乙').disabled,'两次连续排序保存完成')
 const persisted=(await stateRead()).reminders.filter(row=>row.name.startsWith('待办顺序')).sort((a,b)=>a.sort_order-b.sort_order)
 check(persisted.map(row=>row.name.slice(-1)).join('')==='丁甲丙乙','快速连续拖动按释放次序真实写入')
 const quickCheck=await wait(()=>{const el=taskRow('待办顺序乙')?.querySelector('.android-check');return el&&!el.disabled&&el},'排序后完成按钮可用')
 dispatchTouch(quickCheck,'pointerdown',toY);dispatchTouch(quickCheck,'pointerup',toY)
 quickCheck.dispatchEvent(new (win().MouseEvent)('click',{bubbles:true,cancelable:true,detail:1}))
 await wait(()=>!taskRow('待办顺序乙')||taskRow('待办顺序乙').classList.contains('task-row-completed'),'排序后的下一次点按生效')
 await pick('撤销');await wait(()=>taskRow('待办顺序乙'),'撤销刚完成的待办')
 taskRow('待办顺序甲').querySelector('.android-row-copy').click()
 await wait(()=>dateField()&&sheet().querySelector('details'),'编辑无日期待办')
 dateField().click();await pick('2026-12-06');await pick('确定')
 sheet().querySelector('details summary').click()
 await pick('提醒时间')
 const clock=await wait(()=>sheet()?.querySelector('.android-picker-numbers'),'打开提醒时刻')
 const parts=clock.querySelectorAll('input')
 check(!parts[0].value&&!parts[1].value,'提醒时刻选择器也未预填')
 input(parts[0],'17');input(parts[1],'30')
 await pick('确定');await pick('保存')
 await wait(()=>!sheet()&&[...doc().querySelectorAll('.operation-toast a')].some(link=>link.textContent.trim()==='查看待办'),'编辑改到其他日后可按需前往')
 check(win().location.hash.includes('date=2026-12-05'),'编辑后的日期没有打断当前日历')
 clickLink('查看待办')
 await wait(()=>taskRow('待办顺序甲')?.innerText.includes('17:30'),'编辑后自选日期及提醒时刻')
 tab('物品').click()
 await pick('新增物品')
 input(await wait(quickTaskName,'重启核对草稿名称'),'合成重启核对库存')
 await pick('1 件')
 input(await wait(()=>quickItem()?.querySelector('[name=quantity]'),'重启核对数量'),'7')
 input(quickItem().querySelector('[name=unit]'),'盒')
 await pause(350)
 mock.loseQuickOnce=true
 mock.failReceiptOnce=true
 await pick('保存')
 await wait(()=>sheet()?.querySelector('.pending-action-panel'),'临时无法自动核对时保留待核对请求')
 win().location.reload()
 await wait(()=>doc()?.body.innerText.includes('已核对原操作完成'),'重新打开时自动核对已保存的原请求')
 ;(await wait(()=>tab('物品'),'重启后的物品入口')).click()
 await pick('新增物品')
 const checkedDraft=await wait(quickTaskName,'重新打开新增')
 await pause(150)
 check(checkedDraft.value===''&&!sheet().innerText.includes('已恢复上次草稿'),'冷启动核对已提交回执后清理匹配草稿')
 hostBack()
 await wait(()=>!sheet(),'退出核对后的空表单')
 const {generation}=await (await win().fetch('/api/v1/ui/context')).json()
 await new Promise((resolve,reject)=>{
  const request=win().indexedDB.open('household-drafts',1)
  request.onsuccess=()=>{
   const database=request.result,transaction=database.transaction('drafts','readwrite')
   transaction.objectStore('drafts').put({key:generation+':item:new:quick',generation,kind:'item',target:null,title:'旧版草稿',base:'',updated:Date.now(),
    payload:{name:'旧版草稿',due_date:'',reminder_days:0,reminder_time:'',period_unit:'none',period_interval:1,note:''}})
   transaction.oncomplete=()=>{database.close();resolve()}
   transaction.onerror=()=>reject(transaction.error)
  }
  request.onerror=()=>reject(request.error)
 })
 await pick('新增物品')
 await wait(()=>quickTaskName()?.value==='旧版草稿','旧版草稿仍能恢复')
 check(quickItem().innerText.includes('1 件'),'升级后旧版草稿默认 1 件')
 await pick('清空草稿');hostBack()
 await wait(()=>!sheet(),'清空旧版草稿')
 win().location.hash='#/reminders?date=2026-12-07'
 await wait(()=>taskRow('合成滚动待办 01'),'载入长待办列表')
 check(reminderNames()[0]==='合成滚动待办 01'&&reminderNames().at(-1).startsWith('待办顺序'),'所选日期的任务在未安排日期之前')
 win().scrollTo(0,0);await pause(80)
 const scrollSource=taskRow('合成滚动待办 01').querySelector('.android-row-copy')
 const startScrollY=center(scrollSource),edge=win().innerHeight-18
 dispatchTouch(scrollSource,'pointerdown',startScrollY);await pause(450);dispatchTouch(scrollSource,'pointermove',edge)
 await wait(()=>win().scrollY>180,'触点在底边时一边拖动一边自动滚动')
 await wait(()=>reminderNames().filter(name=>name.startsWith('合成滚动待办')).at(-1)==='合成滚动待办 01','滚动时跟着手指让位到底部')
 dispatchTouch(scrollSource,'pointerup',edge)
 await wait(()=>!preview()&&readyToMove('合成滚动待办 01'),'滚动拖动保存完成')
 check(noMoveToast(),'贴边滚动后保存不弹提示或撤销')
 check((await stateRead()).reminders.find(row=>row.name==='合成滚动待办 01').sort_order===17,'滚动拖到底部真实保存')
 const savedOrder=reminderNames().filter(name=>name.startsWith('合成滚动待办'))
 const sortedDateRoute=win().location.hash
 const previousDocument=doc()
 win().location.reload()
 await wait(()=>doc()!==previousDocument&&doc()?.querySelector('.android-today'),'重新打开待办页')
 win().location.hash=sortedDateRoute
 await wait(()=>taskRow('合成滚动待办 01'),'重新查看已排序的日期')
 check(reminderNames().filter(name=>name.startsWith('合成滚动待办')).join('/')===savedOrder.join('/'),'重新打开后保留已保存的待办顺序')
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
            for index in range(22):
                client.call('/items', {'name':f'合成样本库存 {index+1}','quantity':1}, status=201)
            client.call('/reminders', {'name':'合成当天事项','due_date':DAY}, status=201)
            client.call('/reminders', {'name':'合成周五事项','due_date':'2026-11-27'}, status=201)
            for index in range(1,19):
                client.call('/reminders', {'name':f'合成滚动待办 {index:02d}','due_date':'2026-12-07'}, status=201)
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
            tea = [row for row in client.call('/state')['items'] if row['name']=='合成茶叶']
            assert len(tea)==1 and tea[0]['quantity']==2 and tea[0]['unit']=='罐' and tea[0]['category']=='茶饮试验'
            assert any(row['note']=='验证编辑已有待办' for row in client.call('/state')['reminders'])
            backup = client.call('/backup')['data']
            assert not any(row['name']=='合成牛奶' for row in backup['items'])
            assert [(row['quantity'],row['unit']) for row in backup['items'] if row['name']=='合成重启核对库存']==[(7,'盒')]
            added = [row for row in backup['items'] if row['name']=='合成手动新增物品']
            assert len(added)==1 and added[0]['quantity']==1 and added[0]['unit']=='件' and not added[0]['purchased_date']
            assert all(not row['name'].startswith('合成快捷') for row in backup['reminders'])
            assert not any(row['scheduled_date']=='2026-11-28' for row in backup['reminder_logs'])
            if os.environ.get('HOME_INVENTORY_V115_SCREENSHOTS')=='1':
                folder=ROOT/os.environ.get('HOME_INVENTORY_V115_SCREENSHOT_DIR','.release/v1154-visual')
                folder.mkdir(parents=True,exist_ok=True)
                for view in ('today','items','items-dark','stock','duplicate','chat','keyboard','answer','model','filters','quick-item','quick-reminder','settings','assistant-empty'):
                    target=folder/(view+'.png')
                    path=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
                    run=chrome_run(['--headless=new','--disable-gpu','--no-proxy-server',
                        '--window-size=500,970','--virtual-time-budget=10000','--screenshot='+path,
                        url+'/__v115?capture='+view],timeout=25)
                    assert run.returncode==0 and target.is_file()
                    print('CAPTURE '+str(target.relative_to(ROOT)))

if __name__ == '__main__':
    main()
