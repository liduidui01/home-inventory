import assert from 'node:assert/strict'

export default async function check(ai){
 let count=0
 const test=(name,fn)=>{try{fn();count++}catch(e){throw new Error(name,{cause:e})}},clone=v=>JSON.parse(JSON.stringify(v))
 const gen='a'.repeat(32),rev='c'.repeat(64),timing={total_ms:4,headers_ms:1,first_body_ms:2,first_text_ms:3,request_bytes:20,response_bytes:40}
 let generation=gen,revision=rev,history={version:2,conversations:[]},nextIntent={version:2,action:'query',reply:'',payload:{semantic_group:'food'}}
 let queryFailure=false,answerFailure=false,corruptResult=false,deferredQuery=null,deferredAnswer=null,activeAnswer=null
 let answerText='截至2026-11-07，有65条食品记录，仅摘要前50条，完整结果可分页查看。'
 const profile={id:'synthetic',name:'合成连接',provider:'openai',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-6-luna',has_key:true,reasoning:{mode:'off'},compatibility_mode:false}
 const family=[],native=[],instances=[]
 const all=Array.from({length:65},(_,n)=>({id:n+1,name:'合成饼干'+(n+1),category:'食品',location:'厨房 / 柜子',state:'',brand:'',quantity:1,unit:'包',min_quantity:null,due_date:null,purchased_date:null,reminder_days:7,reminder_time:'09:00',tags:[],archived_at:null,photo_hash:n===0?'d'.repeat(64):null})).reverse()
 function response(text){return {status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]}}
 function result(body){
  const rows=body.query.text==='无结果'?[]:all,page=body.page??1,page_size=body.page_size??60,quantities=rows.length?{'包':65}:{}
  const value={version:1,generation,revision,local_date:'2026-11-07',matched_count:rows.length,page,page_size,items:rows.slice((page-1)*page_size,page*page_size),quantity_by_unit:quantities,provider_context:{local_date:'2026-11-07',matched_count:rows.length,quantity_by_unit:quantities,shown_count:Math.min(50,rows.length),truncated:rows.length>50,items:rows.slice(0,50).map(({archived_at,photo_hash,...fields})=>fields)}}
  if(corruptResult)value.items[0].note='PRIVATE_NOTE_MUST_NOT_LEAVE'
  return clone(value)
 }
 globalThis.__assistantSupport=async()=>({available:true,platform:'windows',capabilities:{version:2,actions:['config.get','config.select','history.load','history.save','history.clear','chat.generate','chat.cancel'],features:['history_v2','chat_selection','streaming','timing']}})
 globalThis.__assistantApi=async(path,method='GET',body)=>{
  family.push({path,method,body:clone(body??{})})
  if(path==='/ai/context')return {generation,intent_version:2,supported_operations:['ask','query','add_items','setup_draft']}
  if(path==='/ai/query'&&method==='POST'){
   if(deferredQuery)await deferredQuery
   if(queryFailure)throw new ai.ApiError('合成本机查询失败',503)
   if(body.generation!==generation)throw new ai.ApiError('旧代次',409,'AI_STALE_GENERATION')
   if(body.revision&&body.revision!==revision)throw new ai.ApiError('分页数据变化',409,'AI_QUERY_CHANGED')
   return result(body)
  }
  throw Error('Unexpected household write/read '+method+' '+path)
 }
 globalThis.__assistantNative=async(action,body={},options={})=>{
  native.push({action,body:clone(body)})
  if(action==='config.get')return {version:2,active_profile_id:profile.id,profiles:[clone(profile)]}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){history=clone(body.document);return clone(history)}
  if(action==='history.clear'){history={version:2,conversations:[]};return clone(history)}
  if(action==='chat.cancel')return {request_id:body.request_id,cancelled:true}
  if(action==='chat.generate'){
   if(body.purpose!=='answer')return {request_id:body.request_id,response:response(JSON.stringify(nextIntent)),timing}
   const onEvent=options.onEvent,emit=(seq,type,data)=>onEvent?.({request_id:body.request_id,seq,type,data})
   activeAnswer={emit,id:body.request_id};emit(1,'start',{purpose:'answer'});emit(2,'delta',{text:'截至2026-11-07，'})
   if(deferredAnswer)await Promise.race([deferredAnswer,new Promise((_,reject)=>options.signal?.addEventListener('abort',()=>reject(new ai.AiError('cancelled')),{once:true}))])
   if(answerFailure)throw new ai.AiError('network_error')
   emit(3,'complete',{text:answerText,timing})
   return {request_id:body.request_id,text:answerText,response:response(answerText),timing}
  }
  throw Error('Unexpected native '+action)
 }
 const turns=()=>native.filter(c=>c.action==='chat.generate'),queries=()=>family.filter(c=>c.path==='/ai/query')
 const settle=async predicate=>{for(let n=0;n<300;n++){if(predicate())return;await new Promise(r=>setTimeout(r,0))}throw Error('Synthetic turn did not reach expected phase')}
 const create=async()=>{const page=ai.useDailyAi('daily',{unified:true});instances.push(page);await page.init();return page}
 try{
  const page=await create()
  test('business capability enables query without replaying history',()=>{assert.equal(page.queryEnabled.value,true);assert.equal(turns().length,0)})
  assert.equal(await page.send('有什么吃的？'),true);await page.flushHistory()
  let marker=page.messages.value.find(m=>m.id.startsWith('queryresult_'))
  test('one query turn has one intent and one optional answer',()=>{assert.equal(turns().length,2);assert.equal(turns()[1].body.purpose,'answer');assert.equal(queries().length,1);assert.equal(page.phase.value,'idle')})
  test('cards retain true total and full first-page size',()=>{const saved=ai.queryMessageResult(marker);assert.equal(saved.result.matched_count,65);assert.equal(saved.result.items.length,60);assert.equal(saved.result.provider_context.items.length,50);assert.equal(saved.result.provider_context.truncated,true)})
  test('completed summary is saved separately with actual provenance',()=>{const m=page.messages.value.find(m=>m.id.startsWith('queryanswer_'));assert.equal(m.content,answerText);assert.equal(m.execution.model,profile.model);assert.equal(page.answerMessageId.value,'')})
  test('outbound summary excludes local revision, photos and unrelated fields',()=>{const body=turns()[1].body.request.body,payload=JSON.parse(body.input[0].content);assert.deepEqual(Object.keys(payload).sort(),['inventory','question']);assert.equal(payload.inventory.matched_count,65);for(const key of ['photo_hash','archived_at','custom_values','note','api_key','secret_ref','generation','revision'])assert.ok(!JSON.stringify(body).includes('"'+key+'"'))})
  test('phase timings are separate and do not invent first-visible time',()=>{const t=page.queryTiming.value;assert.ok(t.intent_ms>=0&&t.local_ms>=0&&t.answer_ms>=0&&t.total_ms>=0);assert.equal(t.first_visible_ms,null)})
  let turnsBefore=turns().length
  assert.equal(await page.queryPage(marker.id,2),true)
  test('pagination stays local with revision and true full-query summary',()=>{const saved=ai.queryMessageResult(marker);assert.equal(saved.result.page,2);assert.equal(saved.result.items.length,5);assert.equal(saved.result.matched_count,65);assert.equal(saved.result.provider_context.shown_count,50);assert.equal(queries().at(-1).body.revision,rev);assert.equal(turns().length,turnsBefore)})
  revision='e'.repeat(64);let beforeQueries=queries().length
  assert.equal(await page.queryPage(marker.id,2),true)
  test('changed revision re-queries first page without another paid summary',()=>{assert.equal(queries().length,beforeQueries+2);assert.equal(ai.queryMessageResult(marker).result.page,1);assert.equal(ai.queryMessageResult(marker).result.revision,revision);assert.equal(turns().length,turnsBefore);assert.ok(page.messages.value.find(m=>m.id.startsWith('queryanswer_')).content.startsWith('（此回答基于先前查询'))})
  assert.equal(await page.queryPage(marker.id,0),true)
  test('explicit refresh omits old revision and does not ask the model',()=>{assert.ok(!('revision' in queries().at(-1).body));assert.equal(turns().length,turnsBefore)})
  await page.send('这些食品里还有什么？')
  test('follow-up passes the previous filter but no old inventory data',()=>{const intent=turns().at(-2).body.request.body;assert.ok(intent.instructions.includes('"previous_query":{"semantic_group":"food"}'));assert.ok(!JSON.stringify(intent.input).includes('queryresult_'));assert.ok(!JSON.stringify(intent.input).includes(answerText))})
  nextIntent={version:2,action:'ask',reply:'请说明要找的位置。',payload:null};turnsBefore=turns().length
  await page.send('那个在哪里？')
  test('clarification is one request and performs no query or write',()=>{assert.equal(turns().length,turnsBefore+1);assert.equal(page.messages.value.at(-1).content,'请说明要找的位置。')})
  nextIntent={version:2,action:'archive_items',reply:'',payload:{ids:[1]}};turnsBefore=turns().length;beforeQueries=queries().length
  await page.send('模型企图归档')
  test('unsupported operation is rejected without any local tool dispatch',()=>{assert.ok(page.error.value);assert.equal(turns().length,turnsBefore+1);assert.equal(queries().length,beforeQueries)})
  nextIntent={version:2,action:'query',reply:'',payload:{semantic_group:'food'}}
  answerFailure=true;turnsBefore=turns().length
  await page.send('断网时查食品')
  marker=page.messages.value.find(m=>m.id===page.answerMessageId.value)
  test('summary failure retains local cards and incomplete text, no automatic retry',()=>{assert.ok(ai.queryMessageResult(marker));assert.ok(page.answer.text.value);assert.equal(page.answer.status.value,'error');assert.ok(page.error.value);assert.equal(turns().length,turnsBefore+2);assert.ok(!page.messages.value.some(m=>m.id===marker.id.replace('queryresult_','queryanswer_')))})
  test('partial summary is never persisted as a complete answer',()=>assert.ok(!history.conversations.flatMap(c=>c.messages).some(m=>m.content==='截至2026-11-07，')))
  answerFailure=false
  let release;deferredAnswer=new Promise(resolve=>{release=resolve});const pending=page.send('可停止查询')
  await settle(()=>page.phase.value==='answering'&&page.answer.text.value!=='');const beforeStop=JSON.stringify(page.history.value),late=activeAnswer
  page.stop();release();await pending;deferredAnswer=null
  late.emit(4,'delta',{text:'迟到消息'});late.emit(5,'complete',{text:'不应接收',timing})
  test('stop ignores late text and never modifies inventory or saved answer',()=>{assert.equal(page.answer.status.value,'cancelled');assert.equal(JSON.stringify(page.history.value),beforeStop);assert.ok(!page.answer.text.value.includes('迟到'));assert.equal(page.phase.value,'idle')})
  deferredQuery=new Promise(resolve=>{release=resolve});turnsBefore=turns().length;const duringQuery=page.send('停止本地查询')
  await settle(()=>page.phase.value==='querying');page.stop();release();await duringQuery;deferredQuery=null
  test('stopped local-query result cannot launch an answer request',()=>assert.equal(turns().length,turnsBefore+1))
  queryFailure=true;turnsBefore=turns().length;await page.send('本机查询失败');queryFailure=false
  test('local query error never starts a summary or fake saved result',()=>{assert.equal(turns().length,turnsBefore+1);assert.ok(page.error.value)})
  corruptResult=true;turnsBefore=turns().length;await page.send('拒绝额外隐私字段');corruptResult=false;delete all[0].note
  test('unexpected API fields are rejected before an outbound answer',()=>{assert.equal(turns().length,turnsBefore+1);assert.ok(page.error.value)})
  nextIntent={version:2,action:'query',reply:'',payload:{text:'无结果'}};await page.send('有无结果？')
  marker=page.messages.value.findLast(m=>m.id.startsWith('queryresult_'))
  test('zero results are real empty cards and zero total',()=>{const r=ai.queryMessageResult(marker).result;assert.equal(r.matched_count,0);assert.deepEqual(r.items,[]);assert.deepEqual(r.quantity_by_unit,{})})
  nextIntent={version:2,action:'query',reply:'',payload:{semantic_group:'food'}};answerText='{"action":"archive_items","ids":[1]}'
  beforeQueries=queries().length;await page.send('回答也不能调用工具')
  test('answer prose never becomes another action or agent loop',()=>{assert.equal(queries().length,beforeQueries+1);assert.equal(page.messages.value.at(-1).content,answerText)})
  marker=page.messages.value.findLast(m=>m.id.startsWith('queryresult_'));beforeQueries=queries().length
  generation='b'.repeat(32);await page.refreshContext()
  assert.equal(await page.queryPage(marker.id,2),false)
  test('family replacement keeps old records readable but forbids paging old snapshots',()=>{assert.equal(queries().length,beforeQueries);assert.equal(marker.generation,gen);assert.ok(ai.queryMessageResult(marker))})
  page.dispose();const beforeReopen=turns().length,beforeReopenQueries=queries().length
  const restored=await create()
  test('history reopening never replays queries or summaries',()=>{assert.equal(turns().length,beforeReopen);assert.equal(queries().length,beforeReopenQueries);assert.ok(restored.messages.value.some(m=>m.id.startsWith('queryresult_')))})
  deferredAnswer=new Promise(resolve=>{release=resolve});const replacing=restored.send('覆盖前正在生成的回答')
  await settle(()=>restored.phase.value==='answering'&&restored.answer.text.value!=='')
  const replacedMarker=restored.messages.value.findLast(m=>m.id.startsWith('queryresult_'))
  generation='f'.repeat(32);await restored.refreshContext();release();await replacing;deferredAnswer=null
  test('family replacement during streaming cancels the answer and preserves only the old snapshot',()=>{assert.equal(restored.answer.status.value,'cancelled');assert.equal(replacedMarker.generation,'b'.repeat(32));assert.ok(!restored.messages.value.some(m=>m.id===replacedMarker.id.replace('queryresult_','queryanswer_')));assert.equal(restored.phase.value,'idle')})
  deferredAnswer=new Promise(resolve=>{release=resolve});const pausing=restored.send('模拟后台事件先停止底层回答')
  await settle(()=>restored.phase.value==='answering'&&restored.answer.text.value!=='')
  restored.answer.stop();restored.stop()
  test('coordinator stop remains effective when the answer listener handles pause first',()=>assert.equal(restored.phase.value,'idle'))
  release();await pausing;deferredAnswer=null
  test('all household calls remain read-only query or context',()=>assert.ok(family.every(c=>c.path==='/ai/context'&&c.method==='GET'||c.path==='/ai/query'&&c.method==='POST')))
  test('metrics record bounded sanitized intent and answer phases',()=>{const m=ai.readAiMetrics();assert.ok(m.length>0&&m.length<=32);assert.ok(m.some(r=>r.purpose==='intent')&&m.some(r=>r.purpose==='answer'));assert.ok(!JSON.stringify(m).includes('合成饼干'))})
 }finally{for(const page of instances)page.dispose()}
 return count
}
