import {computed,ref,watch} from 'vue'
import {load,state,today} from '../store'
import {normalizeAiConfig} from './config'
import {AiError,aiMessage} from './errors'
import {aiCommand,getAiSupport} from './native'
import {buildAiGenerationRequest,parseAiResponse} from './protocol'
import {businessMessage,commitDaily,errorCode,errorStatus,previewDaily,queryDaily,readGeneration,undoDaily} from './business'
import {newAiId,pendingDraft,readDailyHistory,isSetupDraftMessage,setupMessageDraft} from './history'
import type {AiReceipt,AiReceiptState,AiPreview} from './business'
import type {DailyConversation,DailyHistory,DailyMessage} from './history'
import type {AiGenerateResponse,AiImportDocument,AiOrganizerContext,AiProfile,AiSupport,AiMode,AiDraft} from './types'
export type {AiReceipt,AiReceiptState} from './business'
export type {DailyConversation,DailyHistory,DailyMessage} from './history'
export type DailyPhase='idle'|'loading'|'thinking'|'previewing'|'committing'|'checking'|'undoing'|'saving'

// Mode pages share one encrypted history file. Finish earlier queued saves before
// a newly mounted mode reads it, rather than letting a stale snapshot win later.
let historyOperations:Promise<unknown>=Promise.resolve()
function historyCommand<T=unknown>(action:'history.load'|'history.save'|'history.clear',body?:unknown):Promise<T>{
 const next=historyOperations.catch(()=>{}).then(()=>aiCommand<T>(action,body))
 historyOperations=next
 return next
}

/** A page-local coordinator. Only database receipts can produce a saved result. */
export function useDailyAi(mode:AiMode='daily'){
 const loading=ref(true),support=ref<AiSupport|null>(null),profile=ref<AiProfile|null>(null)
 const history=ref<DailyHistory>({version:1,conversations:[]}),currentId=ref('')
 const receipts=ref<Record<string,AiReceiptState>>({}),error=ref(''),notice=ref(''),phase=ref<DailyPhase>('idle'),generation=ref('')
 const conversations=computed(()=>history.value.conversations.filter(value=>value.mode===mode))
 const current=computed(()=>conversations.value.find(value=>value.id===currentId.value)||null)
 const messages=computed(()=>(current.value?.messages||[]).filter(value=>!isSetupDraftMessage(value)))
 const setupPreview=ref<AiPreview|null>(null),setupReview=ref<{id:string;generation:string;hash:string}|null>(null)
 const setupDraft=computed(()=>{
  if(mode!=='setup'||!current.value)return null
  for(let index=current.value.messages.length-1;index>=0;index--){
   const message=current.value.messages[index]!
   if(message.action_id||message.id.startsWith('boundary_'))break
   if(isSetupDraftMessage(message)&&message.content){const draft=setupMessageDraft(message)!;return {id:message.id,message_id:message.id,generation:message.generation!,document:draft.document!,stale:message.generation!==generation.value,needs_revision:current.value.messages.slice(index+1).some(value=>value.role==='user'&&value.generation===message.generation)}}
  }
  return null
 })
 const busy=computed(()=>loading.value||phase.value!=='idle')
 const canStop=computed(()=>phase.value==='thinking'||phase.value==='previewing')
 const historyReady=ref(false)
 let disposed=false,epoch=0,work=0,requestId='',activeConversation:DailyConversation|null=null
 let saveTail:Promise<unknown>=Promise.resolve(),contextRead:Promise<void>|undefined,receiptRead:Promise<void>|undefined
 let refreshTimer:ReturnType<typeof setTimeout>|undefined
 const pending=computed(()=>{
  for(const conversation of history.value.conversations){
   for(const marker of conversation.messages){
    if(!marker.action_id||!marker.content||marker.generation!==generation.value)continue
    const result=receipts.value[marker.action_id]
    if(result?.state==='ready'||result?.state==='stale')continue
    return {id:marker.action_id,generation:marker.generation,conversation_id:conversation.id}
   }
  }
  return null
 })
 const canSend=computed(()=>!busy.value&&historyReady.value&&support.value?.available===true&&!!profile.value?.has_key&&!!profile.value.model&&!!generation.value&&!pending.value)
 const canConfirmSetup=computed(()=>mode==='setup'&&!busy.value&&!pending.value&&!!setupDraft.value&&!setupDraft.value.stale&&!setupDraft.value.needs_revision&&!!setupPreview.value?.can_commit&&setupReview.value?.id===setupDraft.value.id&&setupReview.value.generation===generation.value&&setupReview.value.hash===setupPreview.value.hash)
 const alive=(token:number)=>!disposed&&token===epoch
 function result(id:string,value:AiReceiptState){receipts.value={...receipts.value,[id]:value}}
 function touch(conversation:DailyConversation){conversation.updated_at=new Date().toISOString()}
 function persist():Promise<void>{
  // Capture before enqueueing; later operations cannot mutate an in-flight save.
  let document:DailyHistory
  try{document=readDailyHistory(JSON.parse(JSON.stringify(history.value)))}catch(error){return Promise.reject(error)}
  const saved=historyCommand('history.save',{document})
  saveTail=saved
  return saved.then(()=>{})
 }
 async function flushHistory(){await saveTail.catch(()=>{})}
 function remember(){void persist().catch(()=>{if(!disposed)notice.value='本次聊天记录未能保存，请稍后重试；家庭物品不受影响。'})}
 function boundary(conversation:DailyConversation,content:string){
  conversation.messages.push({id:newAiId('boundary'),role:'assistant',content,created_at:new Date().toISOString(),generation:generation.value});touch(conversation)
 }
 function cancelNetwork(){if(requestId){const id=requestId;requestId='';void aiCommand('chat.cancel',{request_id:id}).catch(()=>{})}}
 function stop(){
  if(disposed||!canStop.value)return
  epoch++;cancelNetwork()
  if(activeConversation&&!(mode==='setup'&&setupDraft.value)){boundary(activeConversation,'已停止本次请求，未开始登记。');remember()}
  phase.value='idle';notice.value='已停止本次请求，未开始登记。';error.value=''
 }
 function invalidated(next:string){
  const old=generation.value;generation.value=next
  if(!old||old===next)return
  epoch++;cancelNetwork();setupPreview.value=null;setupReview.value=null
  if(canStop.value)phase.value='idle'
  for(const [id,value] of Object.entries(receipts.value))result(id,{...value,state:'stale',message:'家庭数据已被替换，此结果仅作聊天记录保留。'})
  notice.value='家庭数据已被替换，旧对话结果和撤销已失效。请重新描述要登记的物品。'
 }
 async function refreshContext(){
  if(disposed)return
  if(contextRead)return contextRead
  contextRead=(async()=>{const previous=generation.value,next=await readGeneration();invalidated(next);if(previous&&previous!==next)await load()})()
  try{await contextRead}finally{contextRead=undefined}
 }
 async function refreshConfig(){
  if(disposed)return
  const value=normalizeAiConfig(await aiCommand('config.get'))
  profile.value=value.profiles.find(profile=>profile.id===value.active_profile_id)||null
 }
 function accept(receipt:AiReceipt){
  if(receipt.generation!==generation.value){result(receipt.id,{state:'stale',message:'家庭数据已被替换，此结果已失效。'});return}
  result(receipt.id,{state:'ready',receipt})
  for(const conversation of history.value.conversations){
   const index=conversation.messages.findIndex(value=>value.action_id===receipt.id),marker=conversation.messages[index]
   if(marker?.content){marker.content='';touch(conversation)}
   if(index>=0&&receipt.mode==='setup'){for(const value of conversation.messages.slice(0,index))if(isSetupDraftMessage(value))value.content='';if(conversation.id===currentId.value&&!setupDraft.value){setupPreview.value=null;setupReview.value=null}}
  }
 }
 async function query(id:string,gen:string):Promise<AiReceipt|null>{
  if(gen!==generation.value){result(id,{state:'stale',message:'此结果属于替换前的家庭数据。'});return null}
  result(id,{...receipts.value[id],state:'loading'})
  try{
   const receipt=await queryDaily(id,gen)
   if(!disposed)accept(receipt)
   return receipt
  }catch(failure){
   if(disposed)return null
   const code=errorCode(failure)
   if(code==='AI_STALE_GENERATION'){
    result(id,{state:'stale',message:'此结果属于替换前的家庭数据。'});await refreshContext().catch(()=>{})
   }else if(code==='AI_ACTION_NOT_FOUND'||errorStatus(failure)===404)result(id,{state:'missing',message:'尚未找到登记回执，请重新核对登记结果。'})
   else result(id,{state:'unknown',message:businessMessage(failure)})
   return null
  }
 }
 async function refreshReceipts(){
  if(disposed||!generation.value)return
  if(receiptRead)return receiptRead
  receiptRead=(async()=>{
   const wanted=new Map<string,string>()
   // Query visible results and every unresolved draft, rather than all old chats.
   for(const conversation of history.value.conversations){
    if(conversation!==current.value&&!conversation.messages.some(value=>value.action_id&&value.content))continue
    for(const message of conversation.messages)if(message.action_id&&message.generation)wanted.set(message.action_id,message.generation)
   }
   let changed=false
   for(const [id,gen] of wanted){if(disposed)break;await query(id,gen);if(receipts.value[id]?.state==='ready')changed=true}
   if(changed&&!disposed)remember()
  })()
  try{await receiptRead}finally{receiptRead=undefined}
 }
 function createConversation():DailyConversation|null{
  if(history.value.conversations.length>=100){error.value='本机最多保留 100 个对话。请先清空不再需要的聊天记录。';return null}
  const conversation:DailyConversation={id:newAiId(mode),mode,title:'新对话',updated_at:new Date().toISOString(),messages:[]}
  history.value.conversations.push(conversation);currentId.value=conversation.id;setupPreview.value=null;setupReview.value=null
  return current.value
 }
 function newConversation(){if(disposed||busy.value)return;if(!historyReady.value){error.value='聊天记录未能读取，请先重试或清空聊天记录。';return}if(pending.value){notice.value='请先核对上一批登记结果，再开始新对话。';return}error.value='';notice.value='';if(current.value?.messages.length===0)return;if(createConversation())remember()}
 async function selectConversation(id:string){
  if(disposed||busy.value||!conversations.value.some(value=>value.id===id))return
  currentId.value=id;error.value='';notice.value='';setupPreview.value=null;setupReview.value=null;await refreshReceipts();if(mode==='setup')await inspectDraft()
 }
 async function clearHistory(){
  if(disposed||busy.value)return false
  if(pending.value){notice.value='请先核对上一批登记结果，避免清空后重复添加。';return false}
  const owned=++work;phase.value='saving';error.value=''
  try{
   await saveTail.catch(()=>{})
   await historyCommand('history.clear')
   if(disposed)return false
   history.value={version:1,conversations:[]};currentId.value='';receipts.value={};setupPreview.value=null;setupReview.value=null;historyReady.value=true
   notice.value='已清空这台设备的聊天记录，家庭物品仍保留。'
   await refreshConfig();await refreshContext();return true
  }catch(failure){if(!disposed)error.value=failure instanceof AiError?aiMessage(failure):businessMessage(failure);return false}
  finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 function context():AiOrganizerContext{
  return {mode,local_date:today(),locations:state.value.metadata.filter(value=>value.kind==='location').map(value=>value.value),units:[...state.value.units],categories:state.value.metadata.filter(value=>value.kind==='category').map(value=>({value:value.value,fields:[...value.fields],custom_fields:value.custom_fields.filter(field=>typeof field.key==='string').map(field=>({key:field.key!,label:field.label,type:field.type}))}))}
 }
 function conversationInput(conversation:DailyConversation,gen:string){
  let start=0
  conversation.messages.forEach((value,index)=>{if(value.action_id||value.id.startsWith('boundary_'))start=index+1})
  const relevant=conversation.messages.slice(start).filter(value=>value.generation===gen&&!!value.content)
  const lastDraft=[...relevant].reverse().find(isSetupDraftMessage)
  return relevant.filter(value=>!isSetupDraftMessage(value)||value===lastDraft).map(value=>({role:value.role,content:value.content!}))
 }
 async function completed(receipt:AiReceipt){
  accept(receipt);remember()
  if(receipt.generation===generation.value)notice.value=receipt.status==='undone'?'这批登记已撤销。':receipt.mode==='setup'?`已新增 ${receipt.summary.metadata} 项收纳资料、${receipt.summary.items} 条物品记录。`:`已登记 ${receipt.summary.items} 条物品记录。`
  try{await load();await refreshContext();await refreshReceipts()}
  catch{if(!disposed)error.value='登记回执已确认，但页面数据刷新未完成。请刷新数据后查看。'}
 }
 async function commit(id:string,gen:string,document:AiImportDocument,hash:string,token:number,actionMode:AiMode=mode){
  if(!alive(token))return
  phase.value='committing'
  try{
   const receipt=await commitDaily(id,gen,document,hash,actionMode)
   if(alive(token))await completed(receipt)
  }catch(failure){
   if(!alive(token))return
   phase.value='checking'
   const receipt=await query(id,gen)
   if(!alive(token))return
   if(receipt)await completed(receipt)
   else if(receipts.value[id]?.state!=='stale')error.value='登记结果尚未确认，请点击“重新核对登记结果”。不会使用新编号重复添加。'
   else error.value=businessMessage(failure)
  }
 }
 async function send(text:string):Promise<boolean>{
  if(disposed||!canSend.value)return false
  const input=text.trim()
  if(!input)return false
  if(input.length>12000){error.value='一次请填写不超过 12000 字，可分几次整理。';return false}
  const owned=++work,token=++epoch;phase.value='loading';error.value='';notice.value='';if(mode==='setup')setupReview.value=null
  let accepted=false,conversation:DailyConversation|null=null
  try{
   await refreshConfig();await refreshContext()
   if(!alive(token))return false
   const selected=profile.value
   if(!selected?.has_key||!selected.model)throw new AiError('invalid_configuration','请先设置 AI 连接、密钥和模型编号。')
   conversation=current.value||createConversation();if(!conversation)return false
   activeConversation=conversation
   const gen=generation.value
   conversation.messages.push({id:newAiId('user'),role:'user',content:input,created_at:new Date().toISOString(),generation:gen})
   if(conversation.title==='新对话')conversation.title=input.slice(0,36)
   touch(conversation);accepted=true;await persist()
   if(!alive(token))return accepted
   const id=newAiId('generate');requestId=id;phase.value='thinking'
   const response=await aiCommand<AiGenerateResponse>('chat.generate',{profile_id:selected.id,request_id:id,request:buildAiGenerationRequest(selected,conversationInput(conversation,gen),context())})
   if(!alive(token))return accepted
   requestId=''
   if(response.request_id!==id)throw new AiError('invalid_native_response')
   await refreshContext();if(!alive(token))return accepted
   const draft=parseAiResponse(selected.protocol,response.response,mode)
   if(draft.action==='ask'){
    conversation.messages.push({id:newAiId('ask'),role:'assistant',content:draft.reply,created_at:new Date().toISOString(),generation:gen});touch(conversation);await persist();return accepted
   }
   if(mode==='setup'){
    // The business preview rejects forbidden/nested fields before any draft is
    // journaled. A failed correction keeps the last valid draft as reference.
    phase.value='previewing'
    const preview=await previewDaily(gen,draft.document!,'setup')
    if(!alive(token))return accepted
    const noNewRecords=preview.summary?.metadata===0&&preview.summary.items===0&&preview.errors.every(issue=>issue.section==='document'&&issue.row===0)
    if(preview.errors.length&&!noNewRecords)throw new Error(preview.errors.map(issue=>issue.message).join('；'))
    phase.value='saving'
    const marker:DailyMessage={id:newAiId('setupdraft'),role:'assistant',content:JSON.stringify(draft),generation:gen,created_at:new Date().toISOString()}
    conversation.messages.push(marker);touch(conversation)
    try{await persist()}catch(failure){const index=conversation.messages.findIndex(value=>value.id===marker.id);if(index>=0)conversation.messages.splice(index,1);throw failure}
    if(!alive(token))return accepted
    setupPreview.value=preview;setupReview.value={id:marker.id,generation:gen,hash:preview.hash}
    notice.value='草稿尚未写入。请核对收纳路径，需要更正时继续描述，确认后再新增。'
    return accepted
   }
   const document=draft.document!;phase.value='previewing'
   const preview=await previewDaily(gen,document)
   if(!alive(token))return accepted
   if(!preview.can_commit)throw new Error(preview.errors.map(issue=>issue.message).join('；')||'物品信息不完整，请补充后重新登记。')
   // A durable intent precedes the write, so a lost response/restart can query it.
   const actionId=newAiId('action');phase.value='saving'
   // Text preserves tolerated optional errors verbatim; native Draft is intentionally
   // stricter. This text is never rendered or sent back to the provider.
   conversation.messages.push({id:newAiId('result'),role:'assistant',content:JSON.stringify(draft),action_id:actionId,generation:gen,created_at:new Date().toISOString()});touch(conversation)
   await persist()
   if(!alive(token))return accepted
   await commit(actionId,gen,document,preview.hash,token)
  }catch(failure){
   if(alive(token)){
    cancelNetwork()
    if(errorCode(failure)==='AI_STALE_GENERATION')await refreshContext().catch(()=>{})
    error.value=failure instanceof AiError?aiMessage(failure):businessMessage(failure)
    if(conversation&&!(mode==='setup'&&setupDraft.value)&&!conversation.messages.some(value=>value.action_id&&value.content)){boundary(conversation,'本次未开始登记，可重新描述物品。');remember()}
   }
  }finally{
   if(!disposed&&owned===work){phase.value='idle';activeConversation=null;requestId=''}
  }
  return accepted
 }
 async function retryPending(){
  const target=pending.value;if(disposed||busy.value||!target)return
  const owned=++work,token=++epoch;phase.value='checking';error.value='';notice.value=''
  try{
   await refreshContext();if(!alive(token))return
   const receipt=await query(target.id,target.generation)
   if(!alive(token))return
   if(receipt){await completed(receipt);return}
   if(receipts.value[target.id]?.state!=='missing'){error.value='仍未能确认登记结果，请检查本机服务后重试。';return}
   const conversation=history.value.conversations.find(value=>value.id===target.conversation_id),marker=conversation?.messages.find(value=>value.action_id===target.id)
   const document=marker&&conversation?pendingDraft(marker,conversation.mode)?.document:null
   if(!document){error.value='缺少原登记草稿，请保留聊天记录并重新核对结果。';return}
   const preview=await previewDaily(target.generation,document,conversation!.mode)
   if(!alive(token))return
   if(!preview.can_commit){error.value=preview.errors.map(issue=>issue.message).join('；')||'原草稿未通过检查，请核对后重试。';return}
   phase.value='saving';await persist();if(!alive(token))return
   await commit(target.id,target.generation,document,preview.hash,token,conversation!.mode)
  }catch(failure){if(alive(token))error.value=businessMessage(failure)}
  finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 async function undo(id:string){
  const existing=receipts.value[id]
  if(disposed||busy.value||pending.value||existing?.state!=='ready'||!existing.receipt?.can_undo||existing.receipt.generation!==generation.value)return
  const owned=++work,token=++epoch;phase.value='undoing';error.value='';notice.value=''
  try{
   const receipt=await undoDaily(id,existing.receipt.generation)
   if(alive(token))await completed(receipt)
  }catch(failure){
   if(!alive(token))return
   const receipt=await query(id,existing.receipt.generation)
   if(!alive(token))return
   if(receipt?.status==='undone')await completed(receipt)
   else error.value=businessMessage(failure)
  }finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 /** Preview is read-only and tied to one visible draft revision and generation. */
 async function readSetupPreview(token?:number){
  const target=setupDraft.value
  if(mode!=='setup'||!target||target.stale)return
  const preview=await previewDaily(target.generation,target.document,'setup')
  if(disposed||(token!==undefined&&!alive(token))||setupDraft.value?.id!==target.id||setupDraft.value.stale)return
  setupPreview.value=preview;setupReview.value=target.needs_revision?null:{id:target.id,generation:target.generation,hash:preview.hash}
 }
 async function inspectDraft(){
  if(disposed||mode!=='setup'||busy.value||pending.value||!setupDraft.value)return
  const owned=++work,token=++epoch;phase.value='previewing';error.value='';setupReview.value=null
  try{
   await refreshContext();if(!alive(token))return
   if(setupDraft.value?.stale){error.value='家庭数据已被替换，请重新描述收纳结构，旧草稿不能提交。';return}
   if(setupDraft.value?.needs_revision){error.value='更正尚未完成，当前保留上一份草稿作参考。请继续回答问题，生成新草稿后再确认。';return}
   await readSetupPreview(token)
  }catch(failure){if(alive(token))error.value=businessMessage(failure)}
  finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 async function confirmSetup(expectedRevision?:string):Promise<boolean>{
  const target=setupDraft.value,review=setupReview.value
  if(disposed||!canConfirmSetup.value||!target||!review||(expectedRevision!==undefined&&expectedRevision!==target.id))return false
  const owned=++work,token=++epoch;phase.value='previewing';error.value='';notice.value=''
  try{
   await refreshContext();if(!alive(token)||setupDraft.value?.id!==target.id||setupDraft.value.stale)return false
   const preview=await previewDaily(target.generation,target.document,'setup')
   if(!alive(token)||setupDraft.value?.id!==target.id||setupDraft.value.stale)return false
   setupPreview.value=preview;setupReview.value={id:target.id,generation:target.generation,hash:preview.hash}
   if(preview.hash!==review.hash){notice.value='收纳资料在核对期间有变化，已更新预览。请重新核对后再次确认新增。';return false}
   if(!preview.can_commit){error.value=preview.errors.map(issue=>issue.message).join('；')||'没有可新增的收纳资料。';return false}
   const conversation=current.value
   if(!conversation)return false
   const draft:AiDraft={version:1,action:'setup_draft',reply:'',document:target.document}
   const id=newAiId('action');phase.value='saving'
   conversation.messages.push({id:newAiId('result'),role:'assistant',content:JSON.stringify(draft),action_id:id,generation:target.generation,created_at:new Date().toISOString()});touch(conversation)
   await persist();if(!alive(token))return false
   await commit(id,target.generation,target.document,preview.hash,token,'setup')
   return receipts.value[id]?.state==='ready'
  }catch(failure){if(alive(token)){if(errorCode(failure)==='AI_STALE_GENERATION')await refreshContext().catch(()=>{});error.value=failure instanceof AiError?aiMessage(failure):businessMessage(failure)}return false}
  finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 async function cancelDraft():Promise<boolean>{
  const conversation=current.value
  if(disposed||mode!=='setup'||busy.value||pending.value||!setupDraft.value||!conversation)return false
  const owned=++work;phase.value='saving';error.value=''
  const previous=JSON.parse(JSON.stringify(conversation.messages)) as DailyMessage[],oldPreview=setupPreview.value,oldReview=setupReview.value
  try{
   for(const message of conversation.messages)if(isSetupDraftMessage(message))message.content=''
   boundary(conversation,'这份初始化草稿已取消，未新增家庭数据。')
   await persist();if(disposed)return false
   setupPreview.value=null;setupReview.value=null;notice.value='已取消草稿，家庭数据没有变化。';return true
  }catch(failure){if(!disposed){conversation.messages=previous;setupPreview.value=oldPreview;setupReview.value=oldReview;error.value=aiMessage(failure)}return false}
  finally{if(!disposed&&owned===work)phase.value='idle'}
 }
 async function init(){
  if(disposed)return
  loading.value=true;error.value=''
  try{
   support.value=await getAiSupport()
   if(disposed||!support.value.available)return
   const actions=support.value.capabilities?.actions||[]
   if(!['chat.generate','chat.cancel','history.load','history.save','history.clear'].every(value=>actions.includes(value as typeof actions[number]))){support.value={...support.value,available:false,message:'此安装版暂不支持对话登记，请使用文件导入。'};return}
   await refreshConfig()
   const document=readDailyHistory(await historyCommand('history.load'))
   if(disposed)return
   history.value=document;historyReady.value=true;currentId.value=conversations.value[conversations.value.length-1]?.id||''
   await refreshContext();await refreshReceipts();if(mode==='setup')await readSetupPreview()
  }catch(failure){if(!disposed)error.value=failure instanceof AiError?aiMessage(failure):businessMessage(failure)}
  finally{if(!disposed)loading.value=false}
 }
 function scheduledRefresh(){
  if(disposed||!historyReady.value||document.hidden)return
  if(refreshTimer)clearTimeout(refreshTimer)
  refreshTimer=setTimeout(()=>{void refreshContext().then(()=>refreshReceipts()).catch(failure=>{if(!disposed)error.value=businessMessage(failure)})},60)
 }
 function hidden(){if(document.hidden)stop();else scheduledRefresh()}
 const unwatch=watch(state,scheduledRefresh)
 window.addEventListener('focus',scheduledRefresh)
 document.addEventListener('visibilitychange',hidden)
 window.addEventListener('household-ai-paused',stop)
 window.addEventListener('pagehide',stop)
 // An identical full restore can leave State/ETag unchanged while rotating the
 // local AI generation. Check only the lightweight context on a visible page.
 const contextTimer=setInterval(()=>{
  if(disposed||!historyReady.value||document.hidden)return
  void refreshContext().catch(()=>{/* Focus, refresh, send and undo report actionable failures. */})
 },10000)
 function dispose(){
  disposed=true;epoch++;cancelNetwork();unwatch()
  clearInterval(contextTimer)
  if(refreshTimer)clearTimeout(refreshTimer)
  window.removeEventListener('focus',scheduledRefresh);document.removeEventListener('visibilitychange',hidden)
  window.removeEventListener('household-ai-paused',stop);window.removeEventListener('pagehide',stop)
 }
 return {loading,support,profile,history,conversations,current,messages,receipts,error,notice,phase,busy,canSend,canStop,pending,generation,init,send,stop,newConversation,selectConversation,clearHistory,refreshConfig,refreshContext,refreshReceipts,retryPending,undo,dispose,flushHistory,setupDraft,setupPreview,canConfirmSetup,inspectDraft,confirmSetup,cancelDraft}
}
