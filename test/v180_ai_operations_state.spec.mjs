import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
export default async function check(ai){
 let count=0
 const test=(name,fn)=>{try{fn();count++}catch(e){throw new Error(name,{cause:e})}},copy=v=>JSON.parse(JSON.stringify(v)),hash=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex')
 const originalGen='a'.repeat(32),profile={id:'test',name:'合成连接',provider:'openai',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-6-luna',has_key:true,reasoning:{mode:'off'},compatibility_mode:false}
 const seed=[{id:1,name:'合成充电线',location:'书房 / 抽屉',quantity:1},{id:2,name:'合成充电线',location:'客厅 / 抽屉',quantity:2},{id:3,name:'合成橘子',location:'厨房',quantity:5}].map(row=>({...row,category:row.id===3?'食品':'电子产品',state:'',brand:'',unit:row.id===3?'个':'条',min_quantity:null,purchased_date:null,due_date:null,reminder_days:7,reminder_time:'09:00',tags:[],custom_values:{warranty:'2028-01-01'},note:'LOCAL PRIVATE',archived_at:null,photo_hash:null}))
 let rows=copy(seed),generation=originalGen,revision=0,history={version:2,conversations:[]},supportWrites=true,intent,commitMode='',queryFail=false,saveFail=false,deferCommit=null,effects=0,receipts=new Map(),beforeUndo=new Map(),cancelled=new Set(),cancelResponseLost=false
 const calls=[],native=[],instances=[]
 const setIntent=(target,changes={quantity:3},action='update_items')=>{intent={version:2,action,reply:'',payload:{target,...(action==='update_items'?{changes}:{})}}}
 setIntent({name:'合成充电线'})
 const currentRevision=()=>hash(revision),planIds=p=>p.operation==='archive_items'?p.ids:p.updates.map(r=>r.id)
 function preview(plan){
  const records=[]
  for(const id of planIds(plan)){
   const before=rows.find(r=>r.id===id);if(!before||before.archived_at)throw new ai.ApiError('目标变化',409,'AI_TARGET_CHANGED')
   const changes=plan.operation==='update_items'?plan.updates.find(v=>v.id===id).changes:{}
   const after=plan.operation==='archive_items'?null:{...copy(before),...copy(changes)}
   if(after&&JSON.stringify(before)===JSON.stringify(after))continue
   records.push({id,before:copy(before),after,changes:copy(changes)})
  }
  return {version:2,generation,operation:plan.operation,revision:currentRevision(),hash:hash({plan,revision,rows}),can_commit:records.length>0,errors:[],warnings:[],summary:{items:records.length,metadata:0,total_quantity:records.reduce((n,r)=>n+r.before.quantity,0)},records:{items:records,metadata:[]}}
 }
 const brief=r=>{const {custom_values,note,archived_at,photo_hash,...s}=r;return s}
 function inventory(body){
  let found=rows.filter(r=>body.query.scope==='all'||!r.archived_at)
  if(body.query.ids)found=found.filter(r=>body.query.ids.includes(r.id))
  if(body.query.text)found=found.filter(r=>r.name.includes(body.query.text))
  if(body.query.location)found=found.filter(r=>r.location===body.query.location||r.location.startsWith(body.query.location+' / '))
  const page=body.page??1,size=body.page_size??60,quantity=Object.fromEntries([...new Set(found.map(r=>r.unit))].map(u=>[u,found.filter(r=>r.unit===u).reduce((n,r)=>n+r.quantity,0)]))
  return {version:1,generation,revision:currentRevision(),local_date:'2026-11-07',matched_count:found.length,page,page_size:size,items:found.slice((page-1)*size,page*size).map(r=>({...brief(r),archived_at:r.archived_at,photo_hash:r.photo_hash})),quantity_by_unit:quantity,provider_context:{local_date:'2026-11-07',matched_count:found.length,quantity_by_unit:quantity,shown_count:Math.min(50,found.length),truncated:found.length>50,items:found.slice(0,50).map(brief)}}
 }
 globalThis.__assistantSupport=async()=>({available:true,platform:'windows',capabilities:{version:2,actions:['config.get','config.select','history.load','history.save','history.clear','chat.generate','chat.cancel'],features:['history_v2','chat_selection','streaming','timing']}})
 globalThis.__assistantNative=async(action,body={})=>{
  native.push({action,body:copy(body)})
  if(action==='config.get')return {version:2,active_profile_id:profile.id,profiles:[copy(profile)]}
  if(action==='history.load')return copy(history)
  if(action==='history.save'){if(saveFail)throw new ai.AiError('storage_error');history=copy(body.document);return copy(history)}
  if(action==='history.clear'){history={version:2,conversations:[]};return copy(history)}
  if(action==='chat.cancel')return {request_id:body.request_id,cancelled:true}
  if(action==='chat.generate')return {request_id:body.request_id,response:{status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:JSON.stringify(intent)}]}]}}
  throw Error('Unexpected native '+action)
 }
 globalThis.__assistantApi=async(path,method='GET',body={})=>{
  calls.push({path,method,body:copy(body)})
  if(path==='/ai/context')return {generation,intent_version:2,supported_operations:['ask','query','add_items','setup_draft',...(supportWrites?['update_items','archive_items']:[])]}
  if(path==='/ai/query')return inventory(body)
  if(path==='/ai/actions/preview')return preview(body)
  if(path==='/ai/actions/commit'){
   if(deferCommit)await deferCommit
   if(receipts.has(body.request_id))return copy(receipts.get(body.request_id))
   if(cancelled.has(body.request_id))throw new ai.ApiError('原请求已取消',409,'AI_REQUEST_CANCELLED')
   if(commitMode==='reject')throw new ai.ApiError('提交前目标变化',409,'AI_TARGET_CHANGED')
   if(commitMode==='before')throw new ai.ApiError('合成响应丢失',503)
   const plan={...body};delete plan.request_id;delete plan.preview_hash
   const p=preview(plan);if(p.hash!==body.preview_hash)throw new ai.ApiError('预览变化',409,'AI_TARGET_CHANGED')
   beforeUndo.set(body.request_id,copy(rows));effects++
   for(const r of p.records.items){const index=rows.findIndex(v=>v.id===r.id);rows[index]=plan.operation==='archive_items'?{...rows[index],archived_at:'2026-11-07 10:00:00'}:r.after}
   revision++
   const items=p.records.items.map(r=>copy(rows.find(v=>v.id===r.id)))
   const receipt={version:2,operation:plan.operation,id:body.request_id,request_id:body.request_id,generation,mode:'daily',document_hash:hash(plan),status:'committed',created_at:'2026-11-07T10:00:00Z',undone_at:null,item_ids:items.map(r=>r.id),metadata_ids:[],items,metadata:[],summary:{items:items.length,metadata:0,total_quantity:items.reduce((n,r)=>n+r.quantity,0)},warnings:[],can_undo:true,undo_reason:null}
   receipts.set(body.request_id,receipt)
   if(commitMode==='after')throw new ai.ApiError('合成已提交但响应丢失',503)
   return copy(receipt)
  }
  const match=/^\/ai\/actions\/([^/?]+)(\/undo|\/cancel)?/.exec(path)
  if(match){
   if(match[2]==='/cancel'){
    if(receipts.has(match[1]))return {cancelled:false,request_id:match[1],generation,operation:body.operation,receipt:copy(receipts.get(match[1]))}
    cancelled.add(match[1]);if(cancelResponseLost)throw new ai.ApiError('取消回执丢失',503)
    return {cancelled:true,request_id:match[1],generation,operation:body.operation}
   }
   if(queryFail)throw new ai.ApiError('回执暂不可读',503)
   if(cancelled.has(match[1]))throw new ai.ApiError('原请求已取消',409,'AI_REQUEST_CANCELLED')
   const receipt=receipts.get(match[1]);if(!receipt)throw new ai.ApiError('尚无回执',404,'AI_ACTION_NOT_FOUND')
   if(match[2]==='/undo'){rows=copy(beforeUndo.get(match[1]));revision++;receipt.status='undone';receipt.can_undo=false;receipt.undone_at='2026-11-07T10:01:00Z'}
   return copy(receipt)
  }
  throw Error('Unexpected API '+method+' '+path)
 }
 const commits=()=>calls.filter(c=>c.path==='/ai/actions/commit'),modelCalls=()=>native.filter(c=>c.action==='chat.generate')
 const create=async()=>{const p=ai.useDailyAi('daily',{unified:true});instances.push(p);await p.init();return p}
 const wait=async fn=>{for(let i=0;i<200;i++){if(fn())return;await new Promise(r=>setTimeout(r,0))}throw Error('wait failed')}
 try{
  let page=await create();const original=JSON.stringify(rows)
  await page.send('把合成充电线改成3条')
  test('ambiguous name gives real candidates without preview commit',()=>{assert.equal(page.operationCandidates.value.length,2);assert.equal(page.operationPreview.value,null);assert.equal(commits().length,0);assert.equal(modelCalls().length,1);assert.equal(JSON.stringify(rows),original)})
  await page.chooseOperationTarget(1)
  test('explicit target creates local before/after preview without more model calls',()=>{assert.equal(page.operationPreview.value.records.items[0].before.quantity,1);assert.equal(page.operationPreview.value.records.items[0].after.quantity,3);assert.equal(page.canConfirmOperation.value,true);assert.equal(modelCalls().length,1);assert.equal(commits().length,0)})
  assert.equal(await page.cancelOperation(),true)
  test('cancel clears only encrypted draft and keeps all inventory rows',()=>{assert.equal(page.operationDraft.value,null);assert.equal(JSON.stringify(rows),original);assert.equal(commits().length,0);assert.ok(ai.readDailyHistory(history))})
  setIntent({name:'合成充电线',location:'书房 / 抽屉'});await page.send('修改书房抽屉的合成充电线为3条')
  const firstDraft=page.operationDraft.value.id
  assert.equal(await page.confirmOperation('wrong'),false)
  test('wrong draft ID cannot confirm an operation',()=>assert.equal(commits().length,0))
  const beforeModel=modelCalls().length
  assert.equal(await page.confirmOperation(firstDraft),true)
  let receipt=[...receipts.values()].at(-1)
  test('confirmed operation uses one durable request and database receipt',()=>{assert.equal(rows[0].quantity,3);assert.equal(rows[1].quantity,2);assert.equal(commits().length,1);assert.equal(modelCalls().length,beforeModel);assert.equal(page.operationDraft.value,null);assert.ok(page.notice.value.includes('已修改 1'));assert.equal(page.pending.value,null);assert.equal(receipt.operation,'update_items')})
  assert.equal(await page.confirmOperation(firstDraft),false)
  test('double confirmation cannot repeat the completed operation',()=>assert.equal(effects,1))
  await page.undo(receipt.id)
  test('mutation undo keeps records and reports the actual undo receipt',()=>{assert.equal(rows[0].quantity,1);assert.equal(rows.length,3);assert.ok(page.notice.value.includes('修改已撤销'));assert.equal(page.receipts.value[receipt.id].receipt.status,'undone')})
  setIntent({name:'合成充电线',location:'客厅 / 抽屉'}, {}, 'archive_items');await page.send('归档客厅抽屉的合成充电线')
  test('archive preview is distinct from deletion and does not write',()=>{assert.equal(page.operationPreview.value.operation,'archive_items');assert.equal(page.operationPreview.value.records.items[0].after,null);assert.equal(rows[1].archived_at,null)})
  await page.confirmOperation(page.operationDraft.value.id)
  receipt=[...receipts.values()].at(-1)
  test('archive preserves the row and uses archive success wording',()=>{assert.equal(rows.length,3);assert.ok(rows[1].archived_at);assert.ok(page.notice.value.includes('已归档 1'))})
  await page.undo(receipt.id)
  setIntent({name:'合成充电线',location:'书房 / 抽屉'},{quantity:4});await page.send('书房的数量改为4')
  let draftId=page.operationDraft.value.id,beforeCommit=commits().length
  rows[0].quantity=7;revision++
  assert.equal(await page.confirmOperation(draftId),false)
  test('concurrent changes require re-preview and cannot be silently confirmed',()=>{assert.equal(commits().length,beforeCommit);assert.equal(rows[0].quantity,7);assert.equal(page.canConfirmOperation.value,false);assert.ok(page.notice.value.includes('重新预览'))})
  await page.inspectOperation();assert.equal(page.operationPreview.value.records.items[0].before.quantity,7)
  test('explicit inspect binds the new before-values without any model request',()=>assert.equal(page.canConfirmOperation.value,true))
  await page.cancelOperation()
  setIntent({ids:[3]},{quantity:2});await page.send('模型猜测尚未查询的编号')
  test('unknown model-supplied ID is rejected before preview or write',()=>{assert.equal(page.operationDraft.value,null);assert.equal(rows[2].quantity,5);assert.ok(page.error.value.includes('未核对'))})
  supportWrites=false;setIntent({name:'合成橘子'},{quantity:2});await page.send('安卓不具备写能力')
  test('unsupported device never falls back to ordinary per-item writes',()=>{assert.ok(page.error.value.includes('不支持'));assert.equal(rows[2].quantity,5);assert.equal(page.operationDraft.value,null)})
  supportWrites=true;await page.send('仅保存预览再重启');await page.flushHistory();page.dispose()
  const beforeRestartModel=modelCalls().length;page=await create()
  test('restored draft re-previews locally without replaying a model or commit',()=>{assert.ok(page.operationDraft.value);assert.equal(page.canConfirmOperation.value,true);assert.equal(modelCalls().length,beforeRestartModel);assert.equal(rows[2].quantity,5)})
  saveFail=true;beforeCommit=commits().length;assert.equal(await page.confirmOperation(page.operationDraft.value.id),false)
  test('failed durable journal prevents the business commit',()=>{assert.equal(commits().length,beforeCommit);assert.equal(rows[2].quantity,5);assert.ok(page.pending.value)})
  saveFail=false;await page.retryPending()
  test('missing receipt after journal failure only shows a new preview',()=>{assert.equal(commits().length,beforeCommit);assert.equal(page.canConfirmOperation.value,true)})
  const retryId=page.pending.value.id
  await page.confirmOperation(page.operationDraft.value.id)
  test('manual recovery retains the original request ID',()=>assert.equal(commits().at(-1).body.request_id,retryId))
  setIntent({name:'合成橘子'},{quantity:8});await page.send('响应丢失也不能重复改');commitMode='after';beforeCommit=commits().length
  await page.confirmOperation(page.operationDraft.value.id);commitMode=''
  test('lost successful response queries the same receipt without a second commit',()=>{assert.equal(commits().length,beforeCommit+1);assert.equal(rows[2].quantity,8);assert.equal(page.pending.value,null);assert.ok(page.notice.value.includes('已修改'))})
  setIntent({name:'合成橘子'},{quantity:9});await page.send('结果暂不确定');commitMode='before';beforeCommit=commits().length
  await page.confirmOperation(page.operationDraft.value.id);commitMode=''
  const unknownId=page.pending.value.id
  assert.equal(page.canCancelOperation.value,true);assert.equal(await page.clearHistory(),false)
  const convo=page.current.value.id;page.newConversation()
  test('unknown result locks clear, new conversation and writes while allowing authoritative cancellation',()=>{assert.equal(page.current.value.id,convo);assert.equal(rows[2].quantity,8);assert.equal(page.pending.value.id,unknownId)})
  await page.retryPending()
  test('unknown missing result requires user reconfirmation, never auto-commits',()=>{assert.equal(commits().length,beforeCommit+1);assert.equal(page.canConfirmOperation.value,true);assert.equal(rows[2].quantity,8)})
  await page.confirmOperation(page.operationDraft.value.id)
  test('reconfirming unknown work uses one ID and produces one effect',()=>{assert.equal(commits().at(-1).body.request_id,unknownId);assert.equal(rows[2].quantity,9);assert.equal(page.pending.value,null)})
  setIntent({name:'合成橘子'},{quantity:10});await page.send('提交期间禁止离开或重发')
  let release;deferCommit=new Promise(resolve=>{release=resolve});const confirming=page.confirmOperation(page.operationDraft.value.id)
  await wait(()=>page.phase.value==='committing');const during=commits().length
  assert.equal(await page.confirmOperation(page.operationDraft.value.id),false);page.stop();page.newConversation()
  test('in-flight database commit is not cancellable or repeatable',()=>{assert.equal(page.phase.value,'committing');assert.equal(page.canStop.value,false);assert.equal(commits().length,during);assert.ok(history.conversations.flatMap(c=>c.messages).some(m=>m.action_id&&ai.operationPendingDraft(m)))})
  release();await confirming;deferCommit=null
  setIntent({name:'合成橘子'},{quantity:12});await page.send('请求未知后目标已手动变为相同值');commitMode='before'
  await page.confirmOperation(page.operationDraft.value.id);commitMode=''
  const abandonedId=page.pending.value.id,abandonedBody=copy(commits().at(-1).body),beforeCancelEffects=effects
  rows[2].quantity=12;revision++;await page.retryPending()
  test('unknown no-op plan remains cancellable without creating an empty success receipt',()=>{assert.equal(page.canConfirmOperation.value,false);assert.equal(page.canCancelOperation.value,true);assert.equal(page.pending.value.id,abandonedId)})
  assert.equal(await page.cancelOperation(),true)
  test('server nonce cancellation releases an otherwise stuck pending lock without data writes',()=>{assert.equal(effects,beforeCancelEffects);assert.equal(page.pending.value,null);assert.equal(page.operationDraft.value,null);assert.equal(page.canSend.value,true);assert.equal(page.receipts.value[abandonedId].state,'cancelled')})
  await assert.rejects(globalThis.__assistantApi('/ai/actions/commit','POST',abandonedBody),e=>e.code==='AI_REQUEST_CANCELLED')
  test('late cancelled commit cannot revive even when preview data changes again',()=>assert.equal(effects,beforeCancelEffects))
  setIntent({name:'合成橘子'},{quantity:13});await page.send('取消回执丢失也先查原编号');commitMode='before'
  await page.confirmOperation(page.operationDraft.value.id);commitMode='';cancelResponseLost=true
  assert.equal(await page.cancelOperation(),true);cancelResponseLost=false
  test('lost cancellation reply is resolved from the durable cancelled nonce',()=>{assert.equal(page.pending.value,null);assert.equal(rows[2].quantity,12)})
  setIntent({name:'合成橘子'},{quantity:14});await page.send('取消与已提交交错不能假装取消');commitMode='after';queryFail=true
  await page.confirmOperation(page.operationDraft.value.id);commitMode='';queryFail=false
  assert.ok(page.pending.value);assert.equal(await page.cancelOperation(),false)
  test('cancelling an already committed request shows the real receipt and never silently undoes',()=>{assert.equal(rows[2].quantity,14);assert.equal(page.pending.value,null);assert.ok(page.notice.value.includes('已经执行'))})
  setIntent({name:'合成橘子'},{quantity:15});await page.send('取消后立刻退出尚未写回历史');commitMode='before'
  await page.confirmOperation(page.operationDraft.value.id);commitMode=''
  const crashId=page.pending.value.id,crashBody=copy(commits().at(-1).body);delete crashBody.request_id;delete crashBody.preview_hash
  const journalBeforeCancel=copy(history)
  await globalThis.__assistantApi('/ai/actions/'+crashId+'/cancel','POST',crashBody)
  page.dispose();history=journalBeforeCancel;page=await create();await page.flushHistory()
  test('restart can resolve durable cancellation even when the old journal was never cleared',()=>{assert.equal(page.pending.value,null);assert.equal(page.operationDraft.value,null);assert.equal(page.receipts.value[crashId].state,'cancelled');assert.equal(rows[2].quantity,14)})
  test('reopened cleared cancellation records remain cancelled rather than unknown',()=>assert.equal(page.receipts.value[abandonedId].state,'cancelled'))
  setIntent({name:'合成橘子'},{quantity:16});await page.send('明确拒绝也关闭旧请求再重做预览');commitMode='reject'
  await page.confirmOperation(page.operationDraft.value.id);commitMode=''
  const declined=copy(commits().at(-1).body)
  test('definitive rejection closes the server nonce before releasing the journal lock',()=>{assert.equal(page.pending.value,null);assert.ok(cancelled.has(declined.request_id));assert.ok(page.operationDraft.value);assert.equal(page.canConfirmOperation.value,false);assert.equal(rows[2].quantity,14)})
  await assert.rejects(globalThis.__assistantApi('/ai/actions/commit','POST',declined),e=>e.code==='AI_REQUEST_CANCELLED')
  await page.inspectOperation()
  test('rejected plan can be explicitly re-previewed without reviving a delayed old attempt',()=>assert.equal(page.canConfirmOperation.value,true))
  await page.cancelOperation()
  setIntent({name:'合成橘子'},{quantity:11});await page.send('覆盖后旧草稿不能确认')
  draftId=page.operationDraft.value.id;generation='b'.repeat(32);await page.refreshContext();beforeCommit=commits().length
  assert.equal(await page.confirmOperation(draftId),false)
  test('household replacement invalidates the old preview and target plan',()=>{assert.equal(commits().length,beforeCommit);assert.equal(page.operationDraft.value.stale,true);assert.equal(page.canConfirmOperation.value,false)})
  test('all mutation effects use only the versioned batch commit endpoint',()=>assert.ok(calls.filter(c=>c.method!=='GET').every(c=>['/ai/query','/ai/actions/preview','/ai/actions/commit'].includes(c.path)||c.path.endsWith('/undo')||c.path.endsWith('/cancel'))))
 }finally{for(const page of instances)page.dispose()}
 return count
}
