#!/usr/bin/env python3
"""Measure real WebView animation frames on the owned API 26 debug fixture."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.request

from android_runtime import environment, setup
from android_v181_ui import Cdp

ROOT = Path(__file__).resolve().parents[1]
SERIAL = 'emulator-5582'
PACKAGE = 'app.homeinventory'
SEED = r"""
(async()=>{
 const request=async(path,method='GET',body={})=>{
  const reply=await Capacitor.nativePromise('Household','request',{path,method,body});
  const value=JSON.parse(reply.content);
  if(reply.status>=400)throw Error('Fixture request failed: '+path);
  return value;
 };
 const backup=await request('/backup'),state=await request('/state');
 const today=state.today;
 backup.data.items=Array.from({length:5000},(_,i)=>({
  id:i+1,name:'性能合成物品 '+(i+1),location:'测试储物柜',category:'日用品',
  quantity:i%7+1,unit:'件',purchased_date:'2026-01-'+String(i%28+1).padStart(2,'0')
 }));
 backup.data.item_history=[];
 backup.data.item_photos=[];
 backup.data.import_batches=[];
 backup.data.import_sources=[];
 backup.data.lists=[];
 backup.data.list_entries=[];
 backup.data.reminders=Array.from({length:150},(_,i)=>({
  id:i+1,name:'性能合成待办 '+(i+1),due_date:i<50?today:'2026-01-'+String(i%28+1).padStart(2,'0'),
  period_unit:'none',series_id:'motion-fixture-'+i
 }));
 backup.data.reminder_logs=[];
 await request('/backup/restore','POST',backup);
 const reply=await request('/state');
 if(reply.items.length!==5000||reply.reminders.length!==150)throw Error('Fixture size mismatch');
 return {items:reply.items.length,reminders:reply.reminders.length};
})()
"""
# The bundled API 26 image's WebView lacks the origin-aware native AI bridge.
# Replay generated text at the bridge boundary to exercise the real renderer.
CHAT_FIXTURE = r"""
(()=>{
 const stamp=new Date().toISOString();
 const messages=Array.from({length:160},(_,i)=>({
  id:'motion_message_'+i,role:i%2?'assistant':'user',created_at:stamp,
  content:('合成对话 '+i+'。这是本地生成的文本，用于测试长对话的连续滚动。').repeat(5)
 }));
 let history={version:2,conversations:[{
  id:'motion_chat',title:'合成长对话',mode:'daily',updated_at:stamp,messages
 }]};
 const listeners=[];
 window.householdAiNative={
  addEventListener(type,listener){if(type==='message')listeners.push(listener)},
  postMessage(payload){
   const {id,request}=JSON.parse(payload);
   const actions=['config.get','config.save','chat.generate','chat.cancel','history.load','history.save','history.clear'];
   let data={};
   if(request.action==='capabilities')data={version:1,actions};
   if(request.action==='history.save')history=request.body.document;
   if(request.action==='history.load')data=history;
   if(request.action==='config.get')data={version:1,active_profile_id:'',profiles:[]};
   const reply=JSON.stringify({ok:true,data});
   setTimeout(()=>listeners.forEach(listener=>listener({data:JSON.stringify({id,reply})})),0);
  }
 };
})()
"""
SAMPLE = r"""
(()=> {
 window.__motionFrames=null;
 window.__motionStage='reference';
 (async()=>{
  const q=selector=>document.querySelector(selector);
  const tabLabel={'/reminders':'待办','/assistant':'助手','/items':'物品'};
  const tab=path=>Array.from(document.querySelectorAll('.android-tabs a,.android-tabs button'))
   .find(control=>control.textContent.trim()===tabLabel[path]);
  const wait=async(check,label)=>{
   const end=performance.now()+20000;
   while(performance.now()<end){
    if(check())return;
    await new Promise(resolve=>setTimeout(resolve,20));
   }
   throw Error(label);
  };
  const next=()=>new Promise(resolve=>requestAnimationFrame(resolve));
  const sample=async(length,each)=>{
   const times=[],started=performance.now();
   do{times.push(await next());if(each)each(times.length)}while(performance.now()-started<length);
   return times.slice(1).map((time,index)=>time-times[index]);
  };
  const round=value=>Math.round(value*10)/10;
  const percentile=(values,p)=>{
   const sorted=values.slice().sort((a,b)=>a-b);
   return round(sorted[Math.ceil(sorted.length*p)-1]||0);
  };
  const go=async(path,selector)=>{
   const nav=tab(path);
   if(nav)nav.click();else location.hash=path;
   await wait(()=>q(selector),path+' did not appear');
   await next();await next();
  };
  const ready=await sample(650);
  const interval=percentile(ready,.5);
  const measure=(gaps,feedback,count)=>({
   interactions:count,frames:gaps.length,interval_p95_ms:percentile(gaps,.95),
   long_frames:gaps.filter(gap=>gap>=50).length,
   missed_intervals:gaps.filter(gap=>gap>interval*1.5).length,
   first_feedback_p95_ms:percentile(feedback,.95)
  });
  async function series(trigger,condition){
   const gaps=[],feedback=[];
   for(let i=0;i<10;i++){
    const started=performance.now(),trace=sample(350);
    trigger(i);
    await wait(()=>condition(i),'State change did not commit at iteration '+i);
    await next();
    feedback.push(performance.now()-started);
    gaps.push(...await trace);
   }
   return measure(gaps,feedback,10);
  }
  window.__motionStage='inventory';
  await go('/items','.android-stock-row');
  let appRows=q('.android-stock-row')?document.querySelectorAll('.android-stock-row').length:0;
  for(let index=0;index<10;index++){
   const button=q('.android-more');
   if(!button)break;
   button.click();
   await next();
  }
  const loadedRows=document.querySelectorAll('.android-stock-row').length;
  const listScroll=await sample(900,index=>window.scrollTo(0,index*24));
  window.scrollTo(0,0);
  window.__motionStage='panel';
  const panel=await series(index=>{
   if(index%2)q('dialog[open] button[aria-label="关闭"]').click();
   else q('button[aria-label="筛选物品"]').click();
  },index=>!!q('dialog[open]')===!(index%2));
  window.__motionStage='tabs';
  const tabs=await series(index=>tab(index%2?'/items':'/reminders').click(),
   index=>!!q(index%2?'.android-inventory':'.android-today'));
  await go('/reminders','.android-week button');
  window.__motionStage='calendar';
  const date=await series(index=>document.querySelectorAll('.android-week button')[index%7].click(),
   index=>document.querySelectorAll('.android-week button')[index%7].getAttribute('aria-pressed')==='true');
  window.__motionStage='chat';
  await go('/assistant/chat?session=motion_chat','.ai-transcript');
  await wait(()=>document.querySelectorAll('.ai-message').length===160,'Long transcript absent');
  const chat=q('.ai-transcript');
  chat.scrollTop=0;await next();await next();
  const chatScroll=await sample(900,index=>{chat.scrollTop=index*22});
  window.__motionFrames={
   viewport:[innerWidth,innerHeight],browser:navigator.userAgent,reference_interval_ms:interval,
   initial_item_rows:appRows,loaded_item_rows:loadedRows,chat_rows:document.querySelectorAll('.ai-message').length,
   tabs,panel,date,inventory_scroll:measure(listScroll,[],1),chat_scroll:measure(chatScroll,[],1)
  };
 })().catch(error=>{window.__motionFrames={error:String(error)}});
 return true;
})()
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seed', action='store_true')
    parser.add_argument('--interactions', type=int, default=10, choices=range(3, 21))
    parser.add_argument('--timeout', type=int, default=240)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / '.release'):
        parser.error('Measure into a file under .release')
    env = environment()
    adb = setup.TOOLS / 'sdk/platform-tools/adb'

    def command(*parts):
        return subprocess.run([str(adb), '-s', SERIAL, *parts], env=env,
                              check=True, capture_output=True, text=True, timeout=60).stdout.strip()

    assert (setup.TOOLS / 'avd/HouseholdCheck26.owned').read_text().strip() == 'Disposable synthetic household runtime checks'
    assert 'HouseholdCheck26' in command('emu', 'avd', 'name').splitlines()
    assert command('shell', 'getprop', 'ro.build.version.sdk') == '26'
    package = command('shell', 'dumpsys', 'package', PACKAGE)
    assert re.search(r'(?:pkgFlags|flags)=\[[^\]]*DEBUGGABLE', package), 'Use a debug build on the test AVD'
    command('shell', 'am', 'start', '-n', PACKAGE+'/.MainActivity')
    pid = command('shell', 'pidof', PACKAGE)
    port = int(command('forward', 'tcp:0', 'localabstract:webview_devtools_remote_'+pid))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    cdp = None
    try:
        for _ in range(60):
            try:
                with opener.open(f'http://127.0.0.1:{port}/json/list', timeout=3) as response:
                    pages = json.load(response)
                page = next((page for page in pages if page.get('url', '').startswith('https://localhost')), None)
                if page:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError('No household WebView on test AVD')
        cdp = Cdp(page['webSocketDebuggerUrl'], port)
        cdp.socket.settimeout(55)
        cdp.wait("!!document.querySelector('.android-tabs a,.android-tabs button')", 60)
        if args.seed:
            cdp.js('window.__motionSeed=null;'+SEED+'.then(value=>window.__motionSeed=value,error=>window.__motionSeed={error:String(error)});true')
            cdp.wait('!!window.__motionSeed', 240)
            fixture = cdp.js('window.__motionSeed')
            if 'error' in fixture:
                raise RuntimeError(fixture['error'])
            print('Synthetic fixture', fixture, flush=True)
        cdp.call('Page.addScriptToEvaluateOnNewDocument', source=CHAT_FIXTURE)
        cdp.call('Page.reload')
        time.sleep(2)
        cdp.wait("!!document.querySelector('.android-tabs a,.android-tabs button')", 60)
        sample = SAMPLE.replace('i<10;i++','i<'+str(args.interactions)+';i++')
        sample = sample.replace('measure(gaps,feedback,10)',f'measure(gaps,feedback,{args.interactions})')
        cdp.js(sample)
        try:
            cdp.wait('!!window.__motionFrames', args.timeout)
        except RuntimeError as error:
            diagnostic = cdp.js("({stage:window.__motionStage,visibility:document.visibilityState,path:location.hash})")
            raise RuntimeError('Frame sample timed out: '+str(diagnostic)) from error
        result = cdp.js('window.__motionFrames')
        if 'error' in result:
            raise RuntimeError(result['error'])
        result['app_version'] = re.search(r'\bversionName=(\S+)', package).group(1)
        focus = next((line.strip() for line in command('shell', 'dumpsys', 'window', 'windows').splitlines()
                      if 'mCurrentFocus=' in line), '')
        result['app_foreground'] = PACKAGE in focus
        if not result['app_foreground']:
            raise RuntimeError('The app must own the focused window for the measurement: '+focus)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        print(output, flush=True)
    finally:
        if cdp:
            cdp.close()
        command('forward', '--remove', f'tcp:{port}')

if __name__ == '__main__':
    main()
