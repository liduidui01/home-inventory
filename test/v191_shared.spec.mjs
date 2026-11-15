import {execFileSync} from 'node:child_process'
import assert from 'node:assert/strict'
export default async function check(root,directory,module){
 let count=0;const ok=(value,label)=>{assert.ok(value,label);count++}
 const clone=value=>JSON.parse(JSON.stringify(value)),wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const until=async(fn)=>{for(let i=0;i<100;i++){if(fn())return;await wait(20)}throw Error('Timed out waiting for a synthetic request')}
 globalThis.window=new EventTarget();globalThis.document=new EventTarget();document.hidden=false
 globalThis.fetch=()=>{throw Error('External provider network forbidden')}
 const interval=globalThis.setInterval,clear=globalThis.clearInterval,ticks=new Map()
 globalThis.setInterval=(fn,ms)=>{const id=interval(fn,ms);ticks.set(id,fn);return id}
 globalThis.clearInterval=id=>{ticks.delete(id);clear(id)}
 const wake=async()=>{for(const tick of ticks.values())tick();await wait(1200)}
 const profile={id:'synthetic',name:'合成连接',provider:'custom',base_url:'https://synthetic.invalid/v1',protocol:'chat_completions',model:'synthetic-model',has_key:true,compatibility_mode:true}
 let history={version:2,conversations:[]},memory={version:1,enabled:true,tests:{},generation:'',last_attempt:Date.now(),last_hash:'old',last_source:'old',result:{questions:['旧建议'],summary:'旧 AI 摘要',generated_at:'2026-11-15T00:00:00Z',source:'旧连接',coverage:'合成'},correction:'不囤太多纸巾'}
 let mode='success',saveFailure=false,nextReply=null,pendingResolve;const calls=[]
 globalThis.__support={available:true,platform:'windows',capabilities:{version:2,actions:['config.get','chat.generate','chat.cancel','history.load','history.save','history.clear','state.load','state.save'],features:['history_v2','history_v3','history_v4','organizer_full','assistant_state','streaming','timing']}}
 globalThis.__api=async(path,method='GET',body={})=>{const raw=JSON.parse(execFileSync('php',[root+'/test/v191_probe.php'],{input:JSON.stringify({path,method,body}),env:{...process.env,HOME_INVENTORY_AI_TEST_DATA:directory},encoding:'utf8'}));if(!raw.ok)throw Error(raw.message);return raw.data}
 let ai
 const response=(body,value)=>({request_id:body.request_id,text:typeof value==='string'?value:JSON.stringify(value),timing:{total_ms:1,headers_ms:0,first_body_ms:0,first_text_ms:null,request_bytes:1,response_bytes:1},response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:typeof value==='string'?value:JSON.stringify(value)}}]}})
 globalThis.__native=async(action,body,options={})=>{
  if(action==='config.get')return {version:1,active_profile_id:profile.id,profiles:[profile]}
  if(action==='state.load')return clone(memory)
  if(action==='state.save'){if(saveFailure)throw new ai.AiError('storage_error');memory=clone(body.document);return clone(memory)}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){history=clone(body.document);return clone(history)}
  if(action==='chat.cancel')return {cancelled:true}
  if(action==='chat.generate'){
   calls.push(clone(body))
   if(mode==='network')throw new ai.AiError('network_error')
   if(mode==='unauthorized')throw new ai.AiError('unauthorized')
   if(mode==='invalid')return response(body,'broken json')
   if(mode==='hang')return new Promise((resolve,reject)=>{pendingResolve=value=>resolve(response(body,value));options.signal?.addEventListener('abort',()=>reject(new ai.AiError('cancelled')),{once:true})})
   const value=body.purpose==='answer'?'按保存的少量补货习惯解释当前记录。':nextReply??{questions:['哪些日用品需要补货？','怎样整理库存？','近期做过哪些操作？'],summary:'根据记录，日用品按需少量补货。'};nextReply=null;return response(body,value)
  }
  throw Error('Unsupported synthetic native action '+action)
 }
 ai=await import(module);await ai.load();await ai.initInsights()
 ok(ai.insightState.value.profile_override===null,'v1.9.0 state migrates with no forced manual override')
 ok(ai.insightProfile.value.includes('旧 AI 摘要')&&ai.insightProfile.value.includes('不囤太多纸巾'),'legacy summary and correction both remain editable')
 let stop=ai.startInsights();await wait(1400)
 ok(calls.length===1,'startup analyzes without any successful manual connection test, within 24 hours')
 ok(memory.result.summary.includes('按需'),'startup result persists through encrypted-store boundary')
 ok(memory.correction==='不囤太多纸巾','automatic update preserves old user correction')
 const input=JSON.stringify(calls[0]);ok(!input.includes('photo_hash')&&!input.includes('api_key')&&!input.includes('members'),'analysis excludes unrelated private fields')
 window.dispatchEvent(new Event('household-insights-changed'));document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await wake()
 ok(calls.length===1,'route-like wakeups, visibility, polling and unchanged data do not duplicate startup')
 stop();await ai.pauseInsights();mode='network';const old=clone(memory.result);stop=ai.startInsights();await wait(1400)
 ok(calls.length===2,'another application session sends one new analysis despite cooldown')
 ok(ai.insightErrorTitle.value==='AI 连接有问题'&&!!ai.insightError.value,'network error gives an actionable connection failure')
 ok(JSON.stringify(memory.result)===JSON.stringify(old),'failed generation preserves last successful summary')
 await wake();ok(calls.length===2,'failed startup is not retried by every polling interval')
 mode='unauthorized';await ai.refreshInsights();ok(ai.insightErrorTitle.value==='AI 连接有问题','authentication failure classified as connection issue')
 mode='invalid';await ai.refreshInsights();ok(ai.insightErrorTitle.value==='AI 分析未完成','bad model JSON is distinct from a connection failure')
 mode='success';await ai.refreshInsights();ok(!ai.insightError.value,'successful retry clears global failure')
 await ai.saveInsightProfile('暖宝宝归日用品，按需买一包。');ok(memory.profile_override==='暖宝宝归日用品，按需买一包。','full edited profile is saved')
 await ai.refreshInsights();ok(ai.insightProfile.value==='暖宝宝归日用品，按需买一包。','new generated summaries never overwrite manual profile')
 ok(JSON.stringify(calls.at(-1)).includes('暖宝宝归日用品'),'background analysis receives saved profile')
 saveFailure=true;await assert.rejects(()=>ai.saveInsightProfile('不能丢掉旧画像'));count++
 ok(ai.insightProfile.value==='暖宝宝归日用品，按需买一包。'&&memory.profile_override===ai.insightProfile.value,'failed profile save preserves committed memory and disk state')
 saveFailure=false;await ai.saveInsightProfile('只买少量暖宝宝，归日用品。')
 const instance=ai.useDailyAi('daily',{unified:true});await instance.init();nextReply={version:2,action:'ask',reply:'已参考你的偏好。',payload:null};await instance.send('我有什么习惯？')
 ok(!instance.error.value&&JSON.stringify(calls.at(-1)).includes('只买少量暖宝宝'),'ordinary assistant receives saved preferences')
 nextReply={version:2,action:'query',reply:'',payload:{text:'暖宝宝'}};await instance.send('暖宝宝该怎样补货？')
 ok(!instance.error.value&&calls.at(-1).purpose==='answer'&&JSON.stringify(calls.at(-1)).includes('只买少量暖宝宝'),'inventory query final answer receives saved preferences '+JSON.stringify({error:instance.error.value,phase:instance.phase.value,purpose:calls.at(-1).purpose,tail:JSON.stringify(calls.at(-1).request).slice(-400)}))
 nextReply={version:3,action:'household_query',reply:'',payload:{resource:'history'}};await instance.send('结合习惯解释最近的操作记录')
 ok(!instance.error.value&&calls.at(-1).purpose==='answer'&&JSON.stringify(calls.at(-1)).includes('只买少量暖宝宝'),'household query final answer receives saved preferences')
 await instance.newConversation('organize');nextReply={version:1,action:'ask',reply:'这次整理哪里？',document:null};await instance.send('开始家庭整理')
 ok(!instance.error.value&&JSON.stringify(calls.at(-1)).includes('只买少量暖宝宝'),'household organizer receives saved preferences');instance.dispose()
 await ai.saveInsightProfile('');ok(memory.profile_override===null&&memory.correction===''&&ai.insightProfile.value===memory.result.summary,'clearing saved revision restores automatic profile')
 await ai.saveInsightProfile('保留我的手动习惯');await ai.clearInsights();ok(memory.result===null&&memory.profile_override==='保留我的手动习惯','clearing generated summaries keeps manual profile')
 stop();await ai.pauseInsights();await ai.setInsightsEnabled(false);const before=calls.length;stop=ai.startInsights();await wait(1300);ok(calls.length===before,'disabled startup sends no request')
 ai.foregroundAiBusy.value=true;await ai.setInsightsEnabled(true);await wait(1200);ok(calls.length===before,'foreground AI work defers startup')
 ai.foregroundAiBusy.value=false;await wait(1400);ok(calls.length===before+1,'startup runs once foreground AI is idle')
 stop();await ai.pauseInsights();mode='hang';stop=ai.startInsights();await until(()=>calls.length===before+2)
 ai.foregroundAiBusy.value=true;await ai.pauseInsights();ok(!ai.insightError.value,'preemption cancellation is silent')
 mode='success';ai.foregroundAiBusy.value=false;await wait(1400);ok(calls.length===before+3,'cancelled startup resumes once, bypassing attempt cooldown')
 stop();await ai.pauseInsights();saveFailure=true;stop=ai.startInsights();await wait(1300);const noSave=calls.length;await wake();ok(calls.length===noSave,'local state write failure does not cause repeated startup requests')
 saveFailure=false;mode='hang';pendingResolve=undefined;const inflight=ai.refreshInsights();await until(()=>!!pendingResolve)
 await ai.saveInsightProfile('分析途中保存的新画像');pendingResolve({questions:['合成建议'],summary:'稍晚返回的自动摘要'});await inflight
 ok(memory.profile_override==='分析途中保存的新画像','concurrent summary write merges with the latest manual profile')
 mode='success';await ai.refreshInsights();const cadenceCalls=calls.length,systemNow=Date.now;Date.now=()=>systemNow()+86400001
 await wake();ok(calls.length===cadenceCalls,'after 24 hours unchanged data still skips periodic analysis')
 await globalThis.__api('/items','POST',{name:'定期分析新物品',quantity:1});await ai.load();await wake();await ai.refreshInsights(false)
 ok(calls.length===cadenceCalls+1,'after 24 hours changed data triggers one periodic analysis '+JSON.stringify({actual:calls.length,expected:cadenceCalls+1,error:ai.insightError.value,last:memory.last_attempt,now:Date.now(),enabled:memory.enabled,items:ai.state.value.items.length}));Date.now=systemNow
 await ai.setInsightsEnabled(false);await globalThis.__api('/reset-generation','POST');await ai.refreshInsights(false)
 ok(memory.result===null&&memory.profile_override===null,'replacing household data invalidates old household profile even with automation disabled')
 stop();const originalNative=globalThis.__native;let loadFailure=true
 const retried=await import(module+'?state-retry');await retried.load()
 globalThis.__native=async(action,...args)=>{if(action==='state.load'&&loadFailure)throw new retried.AiError('storage_error');return originalNative(action,...args)}
 await retried.initInsights();ok(!retried.insightAvailable.value&&retried.insightErrorTitle.value.includes('本机'),'initial storage read failure is shown separately')
 loadFailure=false;await retried.refreshInsights();ok(retried.insightAvailable.value&&!retried.insightError.value,'manual retry recovers a transient initial state read failure')
 globalThis.setInterval=interval;globalThis.clearInterval=clear
 console.log(count+' v1.9.1 shared startup/profile checks passed')
}
