import {execFileSync} from 'node:child_process'
import assert from 'node:assert/strict'

export default async function check(root,directory,module){
 let count=0;const ok=(v,label)=>{assert.ok(v,label);count++}
 globalThis.window={addEventListener(){},removeEventListener(){},dispatchEvent(){}}
 globalThis.document={hidden:false,addEventListener(){},removeEventListener(){}}
 globalThis.fetch=()=>{throw Error('Provider network forbidden')}
 let history={version:2,conversations:[]},memory={},next=null,lost=false;const calls=[]
 const clone=v=>JSON.parse(JSON.stringify(v))
 const profile={id:'synthetic',name:'合成连接',provider:'custom',base_url:'https://synthetic.invalid/v1',protocol:'chat_completions',model:'synthetic-model',has_key:true,compatibility_mode:true}
 globalThis.__support={available:true,platform:'windows',capabilities:{version:2,actions:['config.get','config.save','chat.generate','chat.cancel','history.load','history.save','history.clear','state.load','state.save'],features:['history_v2','history_v3','history_v4','organizer_full','assistant_state','streaming','timing']}}
 globalThis.__api=async(path,method='GET',body={})=>{
  const raw=JSON.parse(execFileSync('php',[root+'/test/v190_probe.php'],{input:JSON.stringify({path,method,body}),env:{...process.env,HOME_INVENTORY_AI_TEST_DATA:directory},encoding:'utf8'}))
  if(!raw.ok){const e=Error(raw.message);e.code=raw.code;e.status=raw.status;throw e}
  if(lost&&path==='/ai/household/commit'){lost=false;throw Error('Synthetic response lost after real commit')}
  return raw.data
 }
 globalThis.__native=async(action,body)=>{
  if(action==='config.get')return {version:1,active_profile_id:profile.id,profiles:[profile]}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){history=clone(body.document);return clone(history)}
  if(action==='history.clear'){history={version:2,conversations:[]};return history}
  if(action==='state.load')return clone(memory)
  if(action==='state.save'){memory=clone(body.document);return clone(memory)}
  if(action==='chat.cancel')return {cancelled:true,request_id:body.request_id}
  if(action==='chat.generate'){
   calls.push(clone(body));const value=body.purpose==='answer'?'已根据本机日志核对登记记录。':next;if(value===null)throw Error('No synthetic response queued');next=null
   return {request_id:body.request_id,text:typeof value==='string'?value:JSON.stringify(value),timing:{total_ms:1,headers_ms:0,first_body_ms:0,first_text_ms:0,request_bytes:1,response_bytes:1},response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:typeof value==='string'?value:JSON.stringify(value)}}]}}
  }
  throw Error('Unsupported synthetic native action '+action)
 }
 const ai=await import(module);await ai.load()
 const instance=ai.useDailyAi('daily',{unified:true});await instance.init();ok(instance.canSend.value,'assistant initialized')
 next={version:2,action:'add_items',reply:'',payload:{document:{format:'household-import',version:1,metadata:[],items:[{name:'暖宝宝',category:'日用品',quantity:2,unit:'片'}]}}}
 await instance.send('买了2片暖宝宝');ok(!instance.error.value,instance.error.value)
 ok(ai.state.value.items[0].category==='日用品'&&ai.state.value.items[0].purchased_date==='2026-11-14','auto category and purchase date reach real database')
 next={version:2,action:'add_items',reply:'',payload:{document:{format:'household-import',version:1,metadata:[],items:[{name:'电池',category:'电子耗材',quantity:4,unit:'节',purchased_date:'2026-11-01'}]}}}
 await instance.send('买了4节电池，11月1日买的');ok(ai.state.value.metadata.some(m=>m.kind==='category'&&m.value==='电子耗材'),'missing category automatically declared and created');ok(ai.state.value.items.some(i=>i.name==='电池'&&i.purchased_date==='2026-11-01'),'explicit date preserved')
 ok(JSON.stringify(calls[0].request).includes('household_actions')&&JSON.stringify(calls[0].request).includes('自动创建'),'tool and classification instructions reach provider boundary')
 next={version:3,action:'household_query',reply:'',payload:{resource:'history',text:'暖宝宝'}};await instance.send('暖宝宝登记了吗？');ok(instance.messages.value.some(m=>m.id.startsWith('householdanswer_')&&m.content.includes('核对')),'registration followup uses real logs and answer flow')
 const item=ai.state.value.items.find(i=>i.name==='暖宝宝')
 next={version:3,action:'household_actions',reply:'',payload:{operations:[{resource:'items',action:'restock',id:item.id,values:{quantity:3}}]}}
 await instance.send('暖宝宝再补3片');ok(instance.householdPending.value?.preview.can_commit,'business operation staged');ok(history.version===4,'history uses v4 for new tools');ok(ai.state.value.items.find(i=>i.id===item.id).quantity===2,'staging has no writes')
 lost=true;await instance.confirmHousehold();ok(instance.householdPending.value?.confirmed,'lost commit retains original request');instance.dispose()
 const restored=ai.useDailyAi('daily',{unified:true});await restored.init();ok(!restored.householdPending.value,'restart resolves real original receipt');ok(ai.state.value.items.find(i=>i.id===item.id).quantity===5,'restart does not double restock');ok(restored.messages.value.some(m=>m.id.startsWith('householdresult_')),'receipt appears in transcript')
 next={version:3,action:'household_actions',reply:'',payload:{operations:[{resource:'reminders',action:'create',values:{name:'更换滤芯',due_date:'2027-01-01'}}]}};await restored.send('明年元旦换滤芯');await restored.confirmHousehold();ok(ai.state.value.reminders.some(r=>r.name==='更换滤芯'),'assistant creates real reminder')
 next={version:3,action:'household_actions',reply:'',payload:{operations:[{resource:'items',action:'archive',id:item.id}]}};await restored.send('删掉暖宝宝');await restored.cancelHouseholdDraft();ok(!restored.householdPending.value&&!ai.state.value.items.find(i=>i.id===item.id).archived_at,'cancel leaves item active')
 const gen=restored.generation.value;ok(ai.readDailyHistory(history).version===4,'new history roundtrips');assert.throws(()=>ai.dailyHistoryForHost(history,3));count++
 await ai.markInsightConnectionTested(profile)
 next={questions:['最近需要补什么？','电池放在哪里？','怎样整理日用品？'],summary:'家里记录了日用品和耗材，可以关注补货；具体购买习惯还需更多记录。'}
 await ai.refreshInsights();ok(ai.insightState.value.result?.questions.length===3,ai.insightError.value||'insights generated');ok(memory.result?.summary.includes('日用品'),'insights saved through native encrypted-store boundary')
 const last=calls.at(-1);ok(!JSON.stringify(last).includes('member_name')&&!JSON.stringify(last).includes('photo_hash'),'analysis excludes member identities and photo fields')
 const n=calls.length;await ai.refreshInsights(false);ok(calls.length===n,'24-hour throttle');await ai.correctInsights('电池属于电子耗材');ok(memory.correction==='电池属于电子耗材','user correction persists');await ai.setInsightsEnabled(false);ok(memory.enabled===false,'automatic analysis can be disabled');await ai.refreshInsights(false);ok(calls.length===n,'disabled analysis makes no request');await globalThis.__api('/reset-generation','POST');await ai.refreshInsights(false);ok(memory.result===null&&calls.length===n,'data replacement clears cached insights even when automatic analysis is disabled');await ai.clearInsights();ok(memory.result===null&&memory.correction==='','clear removes summary and correction')
 restored.dispose();console.log(count+' shared assistant/real PHP/analysis checks passed')
}
