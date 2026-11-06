import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'

/** Real setup coordinator; only network, native files and business data are synthetic. */
export default async function check({useDailyAi}){
 let count=0
 const test=(label,value)=>{assert.ok(value,label);count++},clone=value=>JSON.parse(JSON.stringify(value))
 let generation='a'.repeat(32),history={version:1,conversations:[]},database={},metadata=[{id:1,kind:'location',value:'单间',fields:[],custom_fields:[]}]
 let commits=0,nextMetadata=2,lastId=null,cancels=0,hold=null,holdSave=null,commitFailure='',queryFailure=false,intentFailure=false,previewFailure=false
 const calls=[],business=[],instances=[],intents=[]
 const profile={id:'fixture',name:'合成初始化连接',provider:'custom',protocol:'chat_completions',base_url:'https://example.invalid/v1',model:'setup-exact-model',compatibility_mode:false,has_key:true}
 const doc=paths=>({format:'household-import',version:1,metadata:paths.map(value=>({kind:'location',value})),items:[]})
 const rack=layers=>['单间','单间 / 置物架',...Array.from({length:layers},(_,n)=>'单间 / 置物架 / 第'+(n+1)+'层')]
 const setup=document=>({version:1,action:'setup_draft',reply:'模型不可以宣称已保存',document}),ask=reply=>({version:1,action:'ask',reply,document:null})
 let response=setup(doc(rack(2)))
 const fault=(code,status=409)=>Object.assign(new Error(code),{code,status})
 function preview(body){
  const records={metadata:body.document.metadata.filter(row=>!metadata.some(existing=>existing.kind===row.kind&&existing.value===row.value)).map(row=>({...row,fields:row.fields||[],custom_fields:row.custom_fields||[]})),items:[],reminders:[],lists:[]}
  const summary={metadata:records.metadata.length,items:0,reminders:0,lists:0,list_entries:0,total_quantity:0}
  const hash=createHash('sha256').update(JSON.stringify({document:body.document,records,mode:body.mode})).digest('hex')
  return {generation,mode:body.mode,hash,source_hash:'f'.repeat(64),can_commit:records.metadata.length>0,duplicate:false,errors:records.metadata.length?[]:[{section:'document',row:0,field:'',message:'没有可新增的记录'}],warnings:[],records,summary}
 }
 globalThis.__setupVisibleMetadata=clone(metadata)
 globalThis.__setupNative=async(action,body)=>{
  if(action==='config.get')return {version:1,active_profile_id:profile.id,profiles:[profile]}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){
   const pending=body.document.conversations.flatMap(conversation=>conversation.messages.filter(message=>message.action_id&&message.content))
   if(pending.length){intents.push(clone(pending));if(intentFailure)throw Error('synthetic intent persistence failure')}
   if(holdSave)await new Promise(resolve=>{holdSave.resolve=resolve})
   history=clone(body.document);return clone(history)
  }
  if(action==='history.clear'){history={version:1,conversations:[]};return clone(history)}
  if(action==='chat.cancel'){cancels++;return {request_id:body.request_id,cancelled:true}}
  if(action==='chat.generate'){
   calls.push(clone(body));const answer={request_id:body.request_id,response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:JSON.stringify(response)}}]}}
   if(hold)return new Promise(resolve=>{hold.resolve=()=>resolve(answer)})
   return answer
  }
  throw Error('Unexpected setup native action '+action)
 }
 globalThis.__setupBusiness=async(path,method,body)=>{
  business.push({path,method,body:clone(body||null)})
  if(path==='/ai/context')return {generation}
  if(body?.generation&&body.generation!==generation)throw fault('AI_STALE_GENERATION')
  if(path==='/ai/actions/preview'){if(previewFailure)throw fault('SYNTHETIC_PREVIEW_REJECTION',422);return preview(body)}
  if(path==='/ai/actions/commit'){
   if(commitFailure==='before')throw Error('synthetic interrupted request before write')
   if(!database[body.request_id]){
    const prepared=preview(body);if(body.preview_hash!==prepared.hash)throw fault('AI_PREVIEW_CHANGED')
    commits++;const created=prepared.records.metadata.map(row=>({...row,id:nextMetadata++}));metadata.push(...created);globalThis.__setupVisibleMetadata=clone(metadata)
    for(const receipt of Object.values(database))receipt.can_undo=false
    lastId=body.request_id
    database[lastId]={id:lastId,request_id:lastId,generation,mode:body.mode,document_hash:'b'.repeat(64),status:'committed',created_at:'2026-11-06',undone_at:null,item_ids:[],items:[],metadata_ids:created.map(row=>row.id),metadata:created,summary:{metadata:created.length,items:0,total_quantity:0},warnings:[],can_undo:true,undo_reason:null}
   }
   if(commitFailure==='after')throw Error('synthetic lost successful response')
   return clone(database[body.request_id])
  }
  const match=path.match(/^\/ai\/actions\/([^/?]+)(\/undo|\?generation=.*)?$/)
  if(match){
   if(queryFailure)throw Error('synthetic receipt unavailable')
   const receipt=database[match[1]];if(!receipt)throw fault('AI_ACTION_NOT_FOUND',404)
   if(receipt.generation!==generation)throw fault('AI_STALE_GENERATION')
   if(match[2]==='/undo'){
    if(lastId!==receipt.id)throw fault('AI_NOT_LATEST')
    metadata=metadata.filter(row=>!receipt.metadata_ids.includes(row.id));globalThis.__setupVisibleMetadata=clone(metadata)
    receipt.status='undone';receipt.can_undo=false;lastId=null
   }
   return clone(receipt)
  }
  throw Error('Unexpected setup business route '+path)
 }
 const create=(mode='setup')=>{const instance=useDailyAi(mode);instances.push(instance);return instance}
 const tick=async()=>{for(let n=0;n<60;n++)await Promise.resolve()}
 try{
  let ai=create();await ai.init();test('setup configuration and data generation enable asking',ai.canSend.value)
  response=ask('家里有哪些房间？');await ai.send('初始化收纳位置');test('setup asks for missing rooms before drafting',ai.messages.value.some(row=>row.content==='家里有哪些房间？')&&commits===0)
  response=setup(doc(rack(2)));await ai.send('单间，一个两层置物架')
  test('setup creates a review draft with no write',ai.setupDraft.value?.document.metadata.length===4&&commits===0)
  test('backend preview only contains the three missing locations',ai.setupPreview.value?.records.metadata.length===3)
  test('human confirmation becomes available only after preview',ai.canConfirmSetup.value)
  response=setup(doc(rack(3)));await ai.send('其实有三层')
  test('a correction replaces the unconfirmed draft',ai.setupDraft.value.document.metadata.some(row=>row.value.endsWith('第3层'))&&commits===0)
  test('corrections include the prior draft as explicit context',JSON.stringify(calls[calls.length-1]).includes('第2层'))
  test('the provider always receives setup mode and exact chosen model',calls.every(call=>call.request.body.model==='setup-exact-model'&&JSON.stringify(call).includes('setup_draft')))
  test('full inventory and member identity stay outside model context',calls.every(call=>!JSON.stringify(call).includes('DO_NOT_SEND_ITEM_PHOTO_OR_MEMBER')))
  response=ask('你想改成几层？');await ai.send('还想更正一下置物架的层数')
  test('an unresolved correction cannot confirm the old draft',!ai.canConfirmSetup.value&&commits===0)
  ai.dispose();ai=create();await ai.init()
  test('reopening an unresolved correction cannot re-authorize old paths',!ai.canConfirmSetup.value&&commits===0)
  await ai.inspectDraft()
  test('a read-only refresh does not authorize an unanswered correction',!ai.canConfirmSetup.value&&commits===0)
  response=setup(doc(rack(3)));await ai.send('确认还是三层')
  const validRevision=ai.setupDraft.value.id;previewFailure=true;response=setup(doc(['不应保存 / 未通过业务校验']))
  await ai.send('这次返回的资料不符合业务校验');previewFailure=false
  test('backend rejection keeps the previous valid draft as reference',ai.setupDraft.value.id===validRevision&&ai.setupDraft.value.document.metadata.some(row=>row.value.endsWith('第3层')))
  test('a rejected correction cannot authorize or write the prior draft',!ai.canConfirmSetup.value&&commits===0)
  test('a rejected candidate is never persisted as a setup draft',!JSON.stringify(history).includes('不应保存 / 未通过业务校验'))
  response=setup(doc(rack(3)));await ai.send('核对无误，仍采用三层')
  ai.dispose();ai=create();await ai.init()
  test('reopening the saved draft never auto-commits',commits===0&&ai.setupDraft.value?.document.metadata.length===5)
  test('reopened draft is re-previewed before confirmation',ai.canConfirmSetup.value&&ai.setupPreview.value?.records.metadata.length===4)
  await ai.confirmSetup();test('explicit confirmation appends only four absent paths',commits===1&&metadata.length===5)
  test('metadata-only receipt contains actual records and no invented items',Object.values(ai.receipts.value).some(value=>value.receipt?.summary.metadata===4&&value.receipt.items.length===0))
  test('confirmed setup no longer exposes an unconfirmed draft',!ai.setupDraft.value&&!ai.canConfirmSetup.value)
  const first=lastId;test('setup persists a mode-correct original intent before writing',intents.some(batch=>batch.some(message=>JSON.parse(message.content).action==='setup_draft')))
  const wardrobe=['单间 / 衣柜','单间 / 衣柜 / 第1层','单间 / 衣柜 / 第2层'];response=setup(doc([...rack(3),...wardrobe]));await ai.send('再补充一个两层衣柜')
  test('continuation previews only newly missing paths',ai.setupPreview.value.records.metadata.length===3&&commits===1)
  await ai.confirmSetup();test('continuation preserves the original rack',commits===2&&metadata.some(row=>row.value==='单间 / 置物架 / 第3层'))
  const wardrobeId=lastId;await ai.undo(wardrobeId)
  test('metadata-only undo removes the last addition while retaining original data',metadata.length===5&&metadata.some(row=>row.id===1)&&metadata.some(row=>row.value.endsWith('第3层')))
  test('undo does not restore an earlier undo opportunity',!ai.receipts.value[first].receipt.can_undo)
  response=setup(doc(['取消 / 花架']));await ai.send('想建一个花架');await ai.cancelDraft()
  test('cancelling a draft never changes the household',!ai.setupDraft.value&&commits===2&&!metadata.some(row=>row.value==='取消 / 花架'))
  response=setup(doc(['变化 / 已有人创建','变化 / 仍待创建']));await ai.send('创建两个变化位置')
  metadata.push({id:nextMetadata++,kind:'location',value:'变化 / 已有人创建',fields:[],custom_fields:[]});globalThis.__setupVisibleMetadata=clone(metadata)
  await ai.confirmSetup();test('changed preview stops the first confirmation without a write',commits===2&&ai.canConfirmSetup.value&&ai.setupPreview.value.records.metadata.length===1)
  await ai.confirmSetup();test('fresh stable confirmation writes the remaining location',commits===3&&metadata.some(row=>row.value==='变化 / 仍待创建'))
  response=setup(doc(['持久化 / 箱子']));await ai.send('创建持久化箱子');intentFailure=true;await ai.confirmSetup()
  test('failed durable intent save prevents setup writes',commits===3&&!!ai.pending.value)
  await ai.retryPending();test('retry cannot skip failed intent persistence',commits===3&&!!ai.pending.value)
  intentFailure=false;await ai.retryPending();test('repaired persistence retries the original setup exactly once',commits===4&&!ai.pending.value)
  response=setup(doc(['待核对 / 鞋柜']));await ai.send('创建鞋柜');commitFailure='after';queryFailure=true;await ai.confirmSetup()
  test('lost setup response retains a pending action instead of reporting failure',commits===5&&!!ai.pending.value)
  const pendingId=ai.pending.value.id;ai.dispose();ai=create('daily');await ai.init()
  test('unresolved setup action blocks a new daily purchase after restart',!!ai.pending.value&&!ai.canSend.value)
  commitFailure='';queryFailure=false;const before=business.filter(row=>row.path==='/ai/actions/commit').length;await ai.retryPending()
  test('cross-mode recovery queries the original setup receipt without reposting',!ai.pending.value&&!!database[pendingId]&&business.filter(row=>row.path==='/ai/actions/commit').length===before)
  ai.dispose();ai=create();await ai.init();response=setup(doc(['失效 / 未确认架子']));await ai.send('创建未确认架子');generation='d'.repeat(32);await ai.refreshContext()
  test('data replacement invalidates unconfirmed setup execution',!ai.canConfirmSetup.value&&!!ai.setupDraft.value?.stale)
  const writes=commits;await ai.confirmSetup();test('stale confirmation never uses the new household generation',commits===writes&&!metadata.some(row=>row.value==='失效 / 未确认架子'))
  await ai.newConversation();hold={};response=setup(doc(['迟到 / 柜子']));const stopped=ai.send('停止这次初始化');await tick();ai.stop();hold.resolve();await stopped;hold=null
  test('a stopped late setup response cannot create a review or write',commits===writes&&!ai.setupDraft.value&&cancels>0)
  response=setup(doc(['已离开页面 / 书架']));await ai.send('生成一份用于关闭页测试的草稿');await ai.flushHistory();const disposedPage=ai;disposedPage.dispose()
  const active=create('daily');await active.init();holdSave={};active.newConversation();await tick();let flushed=false;const flushing=active.flushHistory().then(()=>{flushed=true});await tick()
  test('mode navigation waits for queued history to reach durable storage',!flushed&&typeof holdSave.resolve==='function')
  holdSave.resolve();holdSave=null;await flushing;const activeHistory=JSON.stringify(history)
  test('history flush completes after the saved write returns',flushed&&history.conversations.some(conversation=>conversation.mode==='daily'))
  await disposedPage.clearHistory();test('a late clear confirmation from a disposed page cannot erase current history',JSON.stringify(history)===activeHistory)
  await disposedPage.cancelDraft();test('a late cancel confirmation cannot overwrite newer mode history',JSON.stringify(history)===activeHistory)
  await disposedPage.confirmSetup();test('a late setup confirmation from an old page cannot write',commits===writes&&JSON.stringify(history)===activeHistory)
  return count
 }finally{for(const instance of instances)instance.dispose()}
}
