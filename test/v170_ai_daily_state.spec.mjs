import assert from 'node:assert/strict'

/** Boundary fault/race tests; native crypto and SQLite have separate real tests. */
export default async function check({useDailyAi}){
 let count=0
 const test=(label,value)=>{assert.ok(value,label);count++}
 const clone=value=>JSON.parse(JSON.stringify(value))
 let generation='a'.repeat(32),history={version:1,conversations:[]},database={}
 let commits=0,cancels=0,queryFailed=false,commitMode='',deferred=null,failIntentSaves=0
 const requests=[],commitIds=[],savedIntents=[],instances=[]
 const profile={id:'fixture',name:'合成连接',provider:'custom',protocol:'chat_completions',base_url:'https://example.invalid/v1',model:'exact-model',compatibility_mode:false,has_key:true}
 const draft={version:1,action:'add_items',reply:'模型谎称已保存（不可作为成功文案）',document:{format:'household-import',version:1,metadata:[],items:[{name:'橘子',quantity:5,unit:'个',price:'invalid optional'}]}}
 let response=draft
 const fault=(code,status=409)=>Object.assign(new Error(code),{code,status})
 const receipt=(id,document)=>({id,request_id:id,generation,mode:'daily',document_hash:'b'.repeat(64),status:'committed',created_at:'2026-11-06',undone_at:null,item_ids:[commits],metadata_ids:[],items:[{id:commits,name:document.items[0].name,quantity:document.items[0].quantity,unit:'个',location:'',category:'',purchased_date:null,due_date:null,note:'',custom_values:{}}],metadata:[],summary:{items:1,metadata:0,total_quantity:5},warnings:[{section:'items',row:1,field:'price',message:'无效价格未采用'}],can_undo:true,undo_reason:null})
 globalThis.__dailyNative=async(action,body)=>{
  if(action==='config.get')return {version:1,active_profile_id:profile.id,profiles:[profile]}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){
   const intents=body.document.conversations.flatMap(conversation=>conversation.messages.filter(message=>message.action_id&&message.content))
   if(intents.length){savedIntents.push(clone(intents));if(failIntentSaves>0){failIntentSaves--;throw new Error('synthetic history failure')}}
   history=clone(body.document);return history
  }
  if(action==='history.clear'){history={version:1,conversations:[]};return history}
  if(action==='chat.cancel'){cancels++;return {request_id:body.request_id,cancelled:true}}
  if(action==='chat.generate'){
   requests.push(clone(body))
   const raw={request_id:body.request_id,response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:JSON.stringify(response)}}]}}
   if(deferred)return new Promise(resolve=>{deferred.resolve=()=>resolve(raw)})
   return raw
  }
  throw Error('Unexpected synthetic native action '+action)
 }
 globalThis.__dailyBusiness=async(path,method,body)=>{
  if(path==='/ai/context')return {generation}
  if(body?.generation&&body.generation!==generation)throw fault('AI_STALE_GENERATION')
  if(path==='/ai/actions/preview')return {generation,mode:'daily',hash:'c'.repeat(64),can_commit:true,errors:[],warnings:[]}
  if(path==='/ai/actions/commit'){
   commitIds.push(body.request_id)
   if(commitMode==='before')throw Error('synthetic transport failure before write')
   if(!database[body.request_id]){
    commits++;for(const entry of Object.values(database))entry.can_undo=false
    database[body.request_id]=receipt(body.request_id,body.document)
   }
   if(commitMode==='after')throw Error('synthetic lost response after write')
   return clone(database[body.request_id])
  }
  const match=path.match(/^\/ai\/actions\/([^/?]+)(\/undo|\?generation=.*)?$/)
  if(match){
   if(queryFailed)throw Error('synthetic query unavailable')
   const value=database[match[1]]
   if(!value)throw fault('AI_ACTION_NOT_FOUND',404)
   if(value.generation!==generation)throw fault('AI_STALE_GENERATION')
   if(match[2]==='/undo'){value.status='undone';value.can_undo=false}
   return clone(value)
  }
  throw Error('Unexpected synthetic business route '+path)
 }
 const create=()=>{const value=useDailyAi();instances.push(value);return value}
 const tick=async()=>{for(let index=0;index<45;index++)await Promise.resolve()}
 try{
  let ai=create();await ai.init()
  test('configuration, history and generation enable the composer',ai.canSend.value)
  response={version:1,action:'ask',reply:'实际有几个橘子？',document:null}
  await ai.send('买了一些橘子')
  test('a question is displayed without a database write',commits===0&&ai.messages.value[1].content==='实际有几个橘子？')
  response=draft;await ai.send('五个')
  test('the answer retains only the unfinished conversation',requests[1].request.body.messages.some(message=>message.content==='实际有几个橘子？'))
  test('the completed daily purchase writes once',commits===1)
  test('result messages use receipts and discard model success prose',ai.messages.value[ai.messages.value.length-1].content==='')
  const firstId=Object.keys(database)[0]
  test('the receipt keeps unknown dates empty',ai.receipts.value[firstId].receipt.items[0].purchased_date===null)
  test('tolerated optional errors remain exact in the durable intent',JSON.parse(savedIntents[0][0].content).document.items[0].price==='invalid optional')
  test('receipt warnings remain visible to the client',ai.receipts.value[firstId].receipt.warnings[0].field==='price')
  await ai.send('又买五个橘子')
  test('same contents in a new purchase get an independent request',commits===2&&new Set(commitIds).size===2)
  const lastRequest=requests[requests.length-1]
  test('the previous saved purchase is excluded from the next prompt',lastRequest.request.body.messages.filter(message=>message.role==='user').length===1)
  test('the selected model stays exact',requests.every(value=>value.request.body.model==='exact-model'))
  test('inventory, photos and members never enter the provider context',requests.every(value=>!JSON.stringify(value).includes('DO_NOT_SEND_ITEM_PHOTO_OR_MEMBER')))

  deferred={};const stopped=ai.send('取消这一笔');await tick()
  test('the provider request can be stopped',ai.canStop.value)
  ai.stop();deferred.resolve();await stopped;deferred=null
  test('a stopped late response cannot write',commits===2&&cancels===1)

  commitMode='after';const beforeLostCalls=commitIds.length;await ai.send('回包丢失')
  test('a lost successful commit response is resolved by querying',commits===3&&!ai.pending.value&&commitIds.length===beforeLostCalls+1)
  commitMode='before';queryFailed=true;await ai.send('连接失败待核对')
  test('an unknown commit outcome retains a pending intent',!!ai.pending.value&&commits===3)
  const pendingId=ai.pending.value.id,historyBefore=JSON.stringify(ai.history.value)
  ai.newConversation();await ai.clearHistory()
  test('an unresolved intent blocks new chats and history clearing',JSON.stringify(ai.history.value)===historyBefore&&!ai.canSend.value)
  queryFailed=false;commitMode='';await ai.retryPending()
  test('explicit retry uses the original request identifier',commits===4&&!ai.pending.value&&!!database[pendingId]&&commitIds[commitIds.length-1]===pendingId)

  commitMode='before';await ai.send('重启后核对')
  test('a confirmed missing receipt still waits for explicit retry',!!ai.pending.value)
  ai.dispose();let before=commits;ai=create();await ai.init()
  test('restart only queries a stored pending intent',commits===before&&!!ai.pending.value)
  commitMode='';await ai.retryPending()
  test('restart retry appends exactly one batch',commits===before+1&&!ai.pending.value)

  failIntentSaves=2;before=commits;await ai.send('聊天落盘失败')
  test('a failed initial durable intent save prevents the write',commits===before&&!!ai.pending.value)
  await ai.retryPending()
  test('retry cannot bypass a failed durable intent save',commits===before&&!!ai.pending.value)
  await ai.retryPending()
  test('retry succeeds only after the intent is saved',commits===before+1&&!ai.pending.value)

  deferred={};before=commits;const late=ai.send('旧数据请求');await tick()
  generation='d'.repeat(32);await ai.refreshContext();deferred.resolve();await late;deferred=null
  test('household generation rotation rejects a late provider result',commits===before)
  test('old result cards become stale after replacement',Object.values(ai.receipts.value).every(value=>value.state==='stale'))
  ai.dispose()

  history={version:1,conversations:[{id:'bad',mode:'daily',messages:[{id:'x',role:'assistant',action_id:'forged',generation,content:'not a draft'}]}]}
  ai=create();await ai.init()
  test('a corrupt pending message does not become authority to write',!ai.canSend.value&&!!ai.error.value&&commits===before)
  const damaged=JSON.stringify(history);ai.newConversation()
  test('a new chat cannot silently overwrite unreadable history',JSON.stringify(history)===damaged)
  await ai.clearHistory()
  test('explicit history clearing repairs the local history and context',history.conversations.length===0&&ai.canSend.value)
  return count
 }finally{for(const instance of instances)instance.dispose()}
}
