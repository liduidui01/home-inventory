import assert from 'node:assert/strict'
export default async function check(ai){
 let count=0
 const test=(label,fn)=>{try{fn();count++}catch(e){throw new Error(label,{cause:e})}}
 const clone=value=>JSON.parse(JSON.stringify(value)),generation='a'.repeat(32)
 const execution={profile_id:'old_profile',model:'no-longer-available',reasoning:{mode:'effort',effort:'high'}}
 const draft={version:1,action:'add_items',reply:'',document:{format:'household-import',version:1,metadata:[],items:[{name:'合成橘子',quantity:5}]}}
 const legacy={version:1,conversations:[{id:'old_daily',mode:'daily',title:'旧登记',messages:[{id:'user_1',role:'user',content:'合成旧问题',generation}]},{id:'old_setup',mode:'setup',title:'旧整理',messages:[{id:'user_1',role:'assistant',content:'请描述房间',generation}]}]}
 test('v1 canonicalizes without mutating original messages and local IDs',()=>{const before=JSON.stringify(legacy),h=ai.readDailyHistory(legacy);assert.equal(h.version,2);assert.deepEqual(h.conversations,legacy.conversations);assert.equal(JSON.stringify(legacy),before)})
 test('pending intent and generation survive migration verbatim',()=>{const h=clone(legacy);h.conversations[0].messages.push({id:'pending',role:'assistant',content:JSON.stringify(draft),action_id:'pending_id',generation});const m=ai.readDailyHistory(h).conversations[0].messages.at(-1);assert.equal(m.content,JSON.stringify(draft));assert.equal(m.action_id,'pending_id');assert.equal(m.generation,generation)})
 test('execution is retained without requiring a live connection',()=>{const h=clone(legacy);h.version=2;h.conversations[0].messages[0].execution=execution;assert.deepEqual(ai.readDailyHistory(h).conversations[0].messages[0].execution,execution)})
 test('v1 cannot smuggle v2 execution',()=>{const h=clone(legacy);h.conversations[0].messages[0].execution=execution;assert.throws(()=>ai.readDailyHistory(h),ai.AiError)})
 test('v2 downgrade cannot silently discard provenance',()=>{const h=clone(legacy);h.version=2;h.conversations[0].messages[0].execution=execution;assert.throws(()=>ai.dailyHistoryForHost(h,1),e=>e.code==='unsupported');assert.equal(ai.dailyHistoryForHost(legacy,1).version,1)})
 test('historical model data has no credentials or permissions',()=>{for(const bad of [{...execution,api_key:'synthetic'},{...execution,owner:true},{...execution,reasoning:{mode:'off',effort:'high'}},{...execution,model:' x '},{...execution,reasoning:{mode:'effort',effort:'ultra'}},{...execution,profile_id:'a b'},null])assert.throws(()=>ai.readDailyExecution(bad),ai.AiError)})
 test('duplicate conversation IDs and local message IDs rejected',()=>{const h=clone(legacy);h.conversations.push(clone(h.conversations[0]));assert.throws(()=>ai.readDailyHistory(h),ai.AiError);const m=clone(legacy);m.conversations[0].messages.push(clone(m.conversations[0].messages[0]));assert.throws(()=>ai.readDailyHistory(m),ai.AiError)})
 test('unknown history versions and size overflow are not empty-history fallbacks',()=>{assert.throws(()=>ai.readDailyHistory({...legacy,version:3}),ai.AiError);const h=clone(legacy);h.conversations[0].messages[0].content='x'.repeat(5*1024*1024);assert.throws(()=>ai.readDailyHistory(h),ai.AiError);assert.throws(()=>ai.readDailyHistory({version:2,conversations:Array.from({length:101},(_,n)=>({id:String(n),mode:'daily',messages:[]}))}),ai.AiError)})
 test('old setup marker remains a non-executed draft',()=>{const h={version:1,conversations:[{id:'s',mode:'setup',messages:[{id:'setupdraft_old',role:'assistant',generation,content:JSON.stringify({...draft,action:'setup_draft'})}]}]};assert.equal(ai.setupMessageDraft(ai.readDailyHistory(h).conversations[0].messages[0]).action,'setup_draft')})

 let history=clone(legacy),currentGeneration=generation,deferred=null,failSelection=false,changeReply=false,legacyHost=false,pendingFailure=false,contextFailure=false,configFailure=false
 const profile={id:'primary',name:'合成连接',provider:'openai',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-6-luna',compatibility_mode:false,has_key:true,reasoning:{mode:'off'},capability_provider:null,model_catalog:[{id:'gpt-6-luna',name:'Luna'},{id:'gpt-6-sol',name:'Sol'}],models_fetched_at:null}
 let config={version:2,active_profile_id:profile.id,profiles:[clone(profile),{...clone(profile),id:'secondary',name:'合成第二连接',model:'gpt-6-sol'}]}
 const calls=[],family=[]
 globalThis.__assistantSupport=async()=>({available:true,platform:'windows',message:'',capabilities:{version:2,actions:['config.get','config.select','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:legacyHost?[]:['history_v2','chat_selection']}})
 globalThis.__assistantNative=async(action,body)=>{
  calls.push({action,body:clone(body??{})})
  if(action==='config.get'){if(configFailure)throw new ai.AiError('storage_error');return clone(config)}
  if(action==='config.select'){
   if(failSelection)throw new ai.AiError('storage_error')
   const p=config.profiles.find(p=>p.id===body.profile_id);p.model=body.model;p.reasoning=clone(body.reasoning);config.active_profile_id=p.id
   const result=clone(config);if(changeReply)result.profiles.find(p=>p.id===result.active_profile_id).model='gpt-6-luna'
   return result
  }
  if(action==='history.load')return clone(history)
  if(action==='history.save'){history=clone(body.document);return clone(history)}
  if(action==='history.clear'){history={version:2,conversations:[]};return clone(history)}
  if(action==='chat.cancel')return {request_id:body.request_id,cancelled:true}
  if(action==='chat.generate'){
   if(deferred)await deferred
   return {request_id:body.request_id,response:{status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:JSON.stringify({version:1,action:'ask',reply:'还需要补充数量吗？',document:null})}]}]}}
  }
  throw Error('Unexpected native action '+action)
 }
 globalThis.__assistantApi=async(path,method='GET',body)=>{
  family.push({path,method})
  if(path==='/ai/context'){if(contextFailure)throw new ai.ApiError('合成本机服务暂不可用',503,'NETWORK_ERROR');return {generation:currentGeneration}}
  if(path.startsWith('/ai/actions/')&&method==='GET')throw new ai.ApiError('合成回执暂未确认',pendingFailure?503:404,pendingFailure?'NETWORK_ERROR':'AI_ACTION_NOT_FOUND')
  throw Error('No family write or hidden operation allowed: '+method+' '+path)
 }
 const instances=[]
 try{
  const page=ai.useDailyAi('daily',{unified:true});instances.push(page);await page.init()
  test('unified history includes both tasks and resumes the newest task',()=>{assert.equal(page.conversations.value.length,2);assert.equal(page.taskMode.value,'setup');assert.equal(page.current.value.id,'old_setup');assert.equal(calls.filter(c=>c.action==='chat.generate').length,0)})
  await page.selectConversation('old_daily')
  test('selecting old history restores its task without replay',()=>{assert.equal(page.taskMode.value,'daily');assert.equal(page.current.value.id,'old_daily');assert.ok(!family.some(c=>c.method==='POST'))})
  page.newConversation('setup');await page.flushHistory()
  test('quick task starts in the same unified history',()=>{assert.equal(page.taskMode.value,'setup');assert.equal(page.conversations.value.length,3);assert.equal(history.version,2)})
  await page.send('合成问答，只追问');await page.flushHistory()
  test('new user and answer messages record the actual selected model',()=>{const m=page.messages.value;assert.equal(m.length,2);assert.equal(m[0].execution.model,'gpt-6-luna');assert.deepEqual(m[0].execution.reasoning,{mode:'off'});assert.deepEqual(m[1].execution,m[0].execution);assert.equal(history.version,2)})
  test('model provenance does not enter provider messages',()=>{const body=calls.findLast(c=>c.action==='chat.generate').body;assert.ok(!JSON.stringify(body.request.body.input).includes('execution'));assert.ok(!JSON.stringify(body).includes('api_key'))})
  const beforeMessages=clone(history)
  const emptySelectionCalls=calls.filter(c=>c.action==='config.select').length
  assert.equal(await page.selectModel({profile_id:'primary',model:'',reasoning:{mode:'default'}}),false)
  test('empty model is rejected before changing native selection',()=>{assert.equal(calls.filter(c=>c.action==='config.select').length,emptySelectionCalls);assert.equal(page.profile.value.model,'gpt-6-luna')})
  assert.equal(await page.selectModel({profile_id:'secondary',model:'gpt-6-sol',reasoning:{mode:'effort',effort:'low'}}),true)
  test('chat selection is a sparse native request and does not replay a turn',()=>{const c=calls.findLast(c=>c.action==='config.select');assert.deepEqual(Object.keys(c.body).sort(),['model','profile_id','reasoning']);assert.equal(page.profile.value.id,'secondary');assert.deepEqual(history,beforeMessages);assert.equal(calls.filter(c=>c.action==='chat.generate').length,1)})
  await page.send('继续合成追问');await page.flushHistory()
  test('subsequent request uses new model while earlier history remains truthful',()=>{const m=page.messages.value;assert.equal(m[0].execution.model,'gpt-6-luna');assert.equal(m[2].execution.model,'gpt-6-sol');assert.equal(calls.findLast(c=>c.action==='chat.generate').body.request.body.model,'gpt-6-sol')})
  failSelection=true
  assert.equal(await page.selectModel({profile_id:'primary',model:'gpt-6-luna',reasoning:{mode:'off'}}),false)
  test('selection failure keeps the previously displayed native selection',()=>{assert.equal(page.profile.value.id,'secondary');assert.ok(page.error.value)})
  failSelection=false;changeReply=true
  assert.equal(await page.selectModel({profile_id:'primary',model:'gpt-6-sol',reasoning:{mode:'off'}}),false)
  test('changed native receipt never produces a false model-selected success',()=>assert.equal(page.profile.value.id,'secondary'))
  changeReply=false
  let release;deferred=new Promise(resolve=>{release=resolve})
  const sending=page.send('延迟的合成请求')
  for(let n=0;n<100&&page.phase.value!=='thinking';n++)await new Promise(r=>setTimeout(r,0))
  const selectionCalls=calls.filter(c=>c.action==='config.select').length
  assert.equal(await page.selectModel({profile_id:'primary',model:'gpt-6-luna',reasoning:{mode:'off'}}),false)
  test('in-flight generation cannot change model or launch a new task',()=>{const id=page.current.value.id;page.newConversation('daily');assert.equal(page.current.value.id,id);assert.equal(calls.filter(c=>c.action==='config.select').length,selectionCalls)})
  page.stop();release();await sending;deferred=null;await page.flushHistory()
  test('stopped late reply adds no completed answer',()=>assert.ok(!page.busy.value))
  page.dispose()

  history={version:2,conversations:[{id:'pending_daily',mode:'daily',messages:[{id:'pending_result',role:'assistant',generation,action_id:'pending_id',content:JSON.stringify(draft),execution}]}]};pendingFailure=true
  const waiting=ai.useDailyAi('setup',{unified:true});instances.push(waiting);await waiting.init()
  const old=JSON.stringify(waiting.history.value),nativeCount=calls.length
  waiting.newConversation('setup');assert.equal(await waiting.clearHistory(),false)
  assert.equal(await waiting.selectModel({profile_id:'primary',model:'gpt-6-luna',reasoning:{mode:'off'}}),false)
  test('unknown receipt blocks new task, clear, and model selection across modes',()=>{assert.ok(waiting.pending.value);assert.equal(JSON.stringify(waiting.history.value),old);assert.equal(calls.slice(nativeCount).filter(c=>c.action==='config.select'||c.action==='history.clear').length,0)})
  currentGeneration='b'.repeat(32);await waiting.refreshContext()
  test('family replacement invalidates old pending intent, not restores it',()=>{assert.equal(waiting.pending.value,null);assert.equal(waiting.history.value.conversations[0].messages[0].generation,generation);assert.equal(waiting.history.value.conversations[0].messages[0].action_id,'pending_id')})
  waiting.dispose();pendingFailure=false

  currentGeneration=generation;contextFailure=true
  const unavailable=ai.useDailyAi('daily',{unified:true});instances.push(unavailable);await unavailable.init()
  const lockedHistory=JSON.stringify(history),lockedCalls=calls.length
  unavailable.newConversation('setup');assert.equal(await unavailable.clearHistory(),false)
  assert.equal(await unavailable.selectModel({profile_id:'primary',model:'gpt-6-luna',reasoning:{mode:'off'}}),false)
  test('failed initial context keeps the original unconfirmed request locked',()=>{assert.equal(unavailable.generation.value,'');assert.equal(unavailable.pending.value.id,'pending_id');assert.equal(JSON.stringify(history),lockedHistory);assert.ok(!calls.slice(lockedCalls).some(c=>['config.select','history.clear','chat.generate'].includes(c.action)))})
  contextFailure=false;await unavailable.refreshContext();await unavailable.refreshReceipts()
  test('recovering the same context preserves the original request identity',()=>{assert.equal(unavailable.pending.value.id,'pending_id');assert.equal(unavailable.pending.value.generation,generation)})
  currentGeneration='b'.repeat(32);await unavailable.refreshContext()
  test('only verified family replacement releases an unconfirmed old request',()=>{assert.equal(unavailable.pending.value,null);assert.equal(history.conversations[0].messages[0].action_id,'pending_id')})
  unavailable.dispose()

  configFailure=true
  const noConfig=ai.useDailyAi('daily',{unified:true});instances.push(noConfig);await noConfig.init()
  assert.equal(await noConfig.clearHistory(),false)
  test('configuration read failure still loads and locks unconfirmed history',()=>{assert.equal(noConfig.pending.value.id,'pending_id');assert.equal(noConfig.history.value.conversations[0].messages[0].content,JSON.stringify(draft));assert.ok(noConfig.error.value)})
  noConfig.dispose();configFailure=false

  history=clone(legacy);legacyHost=true
  const oldHost=ai.useDailyAi('daily');instances.push(oldHost);await oldHost.init();await oldHost.send('旧组件合成追问');await oldHost.flushHistory()
  test('old host keeps v1 write protocol without inventing provenance',()=>{assert.equal(history.version,1);assert.ok(history.conversations.every(c=>c.messages.every(m=>!m.execution)));assert.equal(oldHost.canSelectModel.value,false)})
  oldHost.dispose();legacyHost=false
  history={version:3,conversations:[]}
  const broken=ai.useDailyAi('daily',{unified:true});instances.push(broken);await broken.init();const snapshot=JSON.stringify(history);broken.newConversation('setup');await broken.flushHistory()
  test('corrupt history cannot be overwritten by starting a new task',()=>{assert.equal(JSON.stringify(history),snapshot);assert.ok(broken.error.value)})
  test('all exercised household access remained read-only',()=>assert.ok(family.every(c=>c.method==='GET')))
 }finally{for(const page of instances)page.dispose()}
 return count
}
