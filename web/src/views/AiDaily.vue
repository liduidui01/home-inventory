<script lang="ts">
import type {PreparedAttachment} from '../ai/attachments'

type ComposerFile = {source:File;prepared:PreparedAttachment}
const sessionDrafts = new Map<string,{text:string;files:ComposerFile[]}>()
const sessionScroll = new Map<string,{top:number;following:boolean}>()
let draftGeneration = ''
</script>
<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {onBeforeRouteLeave,onBeforeRouteUpdate,useRoute,useRouter} from 'vue-router'
import type {LocationQueryRaw} from 'vue-router'
import {CalendarDays,ArrowLeft,Maximize2,MessageSquareText,Search,Plus,ArrowUp,Square,Settings2,Trash2,RotateCcw,Check,MapPin,RefreshCw,PackagePlus,ArrowUpRight,AlertCircle,PanelLeftClose,PanelLeftOpen,PlugZap,Ellipsis,FileText,Image as PhotoIcon,ShieldCheck,Zap,X} from 'lucide-vue-next'
import {useDailyAi} from '../ai/daily'
import type {WriteMode} from '../ai/daily'
import {attachmentAccept,prepareAttachment} from '../ai/attachments'
import {fixedAiConnectionNames} from '../ai/config'
import {isAndroid,hasNativeDictation} from '../platform'
import AiDictation from '../components/AiDictation.vue'
import {useAiConnectionTest} from '../ai/connection-test'
import AiHouseholdTools from '../components/AiHouseholdTools.vue'
import type {HouseholdReceipt} from '../ai/household'
import AiInsights from '../components/AiInsights.vue'
import AndroidConversationList from '../android/AndroidConversationList.vue'
import AndroidAnswerMarkdown from '../android/AndroidAnswerMarkdown.vue'
import AndroidTextAnswer from '../android/AndroidTextAnswer.vue'
import {isReadOnlyAnswer} from '../ai/android-answers'
import {removeTurnUsage} from '../ai/turn-usage'
import {backAndroidPage} from '../lib/android-interaction'
import AiSetupPreview from '../components/AiSetupPreview.vue'
import AiModelPicker from '../components/AiModelPicker.vue'
import {managementMessage} from '../ai/household'
import AiQueryResults from '../components/AiQueryResults.vue'
import AiOperationPreview from '../components/AiOperationPreview.vue'
import AiOrganizeReceipt from '../components/AiOrganizeReceipt.vue'
import Modal from '../components/Modal.vue'
import PageControls from '../components/PageControls.vue'
import {queryMessageResult} from '../ai/query'
import type {AiMode} from '../ai/types'
import type {AiReceipt} from '../ai/business'
import type {DailyConversation} from '../ai/history'
import {confirmAction} from '../lib/confirm'
import homeOrganizer from '../assets/home-tray-line-art.webp'
import setupArt from '../assets/home-shelf-line-art.webp'
import welcomeArt from '../assets/assistant-basket.webp'
import LocalFinder from '../components/LocalFinder.vue'
import attachmentArt from '../assets/assistant-attachments.webp'

const props=withDefaults(defineProps<{mode?:AiMode;androidWorkspace?:boolean}>(),{mode:'daily'})
const route=useRoute(),router=useRouter()
const emit=defineEmits<{'android-create-ready':[ready:boolean]}>()
const androidChat=computed(()=>props.androidWorkspace&&route.path==='/assistant/chat')
const androidList=computed(()=>props.androidWorkspace&&!androidChat.value)
const writeMode=ref<WriteMode>('approve')
try{if(localStorage.getItem('household-assistant-write-mode')==='direct')writeMode.value='direct'}catch{/* Use the default when local preferences are unavailable. */}
watch(writeMode,value=>{try{localStorage.setItem('household-assistant-write-mode',value)}catch{/* The selection still applies to this session. */}})
const ai=useDailyAi(props.mode,{unified:true,preferInitialMode:isAndroid,writeMode:()=>writeMode.value,androidWorkspace:props.androidWorkspace})
const {retryInput,loading,support,profile,config,taskMode,canSelectModel,conversations,current,messages,receipts,error,notice,phase,networkStatus,lastTiming,busy:assistantBusy,canSend:assistantCanSend,canStop,pending,setupDraft,setupPreview,canConfirmSetup,queryEnabled,generation,queryPageBusy,answerMessageId,queryTiming,organizerAvailable}=ai
const connectionTester=useAiConnectionTest()
const {result:connectionTest,controller:testing,elapsed:testElapsed,label:testLabel}=connectionTester
const busy=computed(()=>assistantBusy.value||!!testing.value),canSend=computed(()=>assistantCanSend.value&&!testing.value)
async function testConnection(){if(!profile.value||busy.value||pending.value)return;await connectionTester.run(profile.value)}
watch(profile,()=>connectionTester.clear())
const {text:answerText,status:answerStatus,error:answerError}=ai.answer
const {regenerateId,regeneratingId}=ai
const showSuggestions=computed(()=>!isSetup.value&&(!props.androidWorkspace||androidChat.value&&!current.value?.messages.length))
const separateLiveAnswer=computed(()=>androidChat.value&&!!answerMessageId.value&&!messages.value.some(row=>row.id===answerMessageId.value))
const {householdPending,householdReceipts}=ai
const {visibleReviews,importPending,canAttach}=ai
const conversationMenu=ref<DailyConversation>(),historyMenu=ref(false)
const canClearHistory=computed(()=>!loading.value&&!!support.value?.available&&!busy.value&&!reading.value&&!listening.value&&
 !pending.value&&!householdPending.value&&!importPending.value&&(!!conversations.value.length||!!error.value))
function householdReceiptOf(content?:string):HouseholdReceipt|undefined{try{const r=JSON.parse(content||'null');return r?.version===4?householdReceipts.value[r.request_id]:undefined}catch{return undefined}}
const {operationDraft,operationPreview,operationCandidates,canConfirmOperation,canCancelOperation,operationEnabled}=ai
const queryMessages=computed(()=>new Map(messages.value.map(message=>[message.id,queryMessageResult(message)] as const).filter(([,value])=>value!==null)))
const latestModel=computed(()=>[...messages.value].reverse().find(message=>message.role==='assistant'&&message.execution)?.execution?.model)
const managementMessages=computed(()=>new Map(messages.value.filter(message=>message.id.startsWith('management_')&&message.generation===generation.value).map(message=>{
 const link=managementMessage(message.content)
 return [message.id,androidChat.value&&link?.url==='/settings?section=storage'?undefined:link] as const
})))
const isSetup=computed(()=>taskMode.value!=='daily'),isOrganize=computed(()=>taskMode.value==='organize'),historyOpen=ref(false),startOpen=ref(false),toolsOpen=ref(false)
const resumable=computed(()=>[...conversations.value].reverse().find(conversation=>{
 if(conversation.mode!=='organize')return false
 let boundary=-1;conversation.messages.forEach((row,index)=>{if(row.action_id||row.id.startsWith('boundary_'))boundary=index})
 return conversation.messages.slice(boundary+1).some(row=>row.role==='user'&&row.generation===generation.value)
}))
function organizerIntent(value?:boolean){try{if(value===undefined)return sessionStorage.getItem('household-organizer-start')==='1';if(value)sessionStorage.setItem('household-organizer-start','1');else sessionStorage.removeItem('household-organizer-start')}catch{}return false}
function openOrganizer(){organizerIntent(true);startOpen.value=true}
function closeOrganizer(){startOpen.value=false;organizerIntent(false);if(route.query.start){const query={...route.query};delete query.start;void router.replace({path:route.path,query})}}
async function beginOrganizer(resume=false){
 if(busy.value||pending.value||!connectionReady.value||!organizerAvailable.value)return
 if(resume&&resumable.value){await ai.selectConversation(resumable.value.id);closeOrganizer();syncTaskRoute();focusComposer();return}
 await ai.newConversation('organize')
 if(taskMode.value!=='organize')return
 closeOrganizer();syncTaskRoute();historyOpen.value=false
 await ai.send('开始本次家庭整理，请按技能逐步问答。先问我这次准备整理哪些房间或存放位置。')
 focusComposer()
}
async function organizerShortcut(value:string){if(!canSend.value)return;const previous=setupDraft.value?.id;await ai.send(value);if(setupDraft.value&&setupDraft.value.id!==previous)focusPreview();else focusComposer()}
const text=ref(''),composer=ref<HTMLTextAreaElement>(),pageElement=ref<HTMLElement>(),historyTrigger=ref<HTMLButtonElement>(),historyPanel=ref<HTMLElement>()
const attachmentOpen=ref(false),modeOpen=ref(false),expandedInput=ref(false),suggestionsOpen=ref(false),fileInput=ref<HTMLInputElement>(),imageInput=ref<HTMLInputElement>()
const files=ref<ComposerFile[]>([]),reading=ref(false),composerError=ref('')
const transcript=ref<HTMLElement>(),following=ref(true)
let chatFrame=0,resizeComposer=false,followTranscript=false,userScrolled=false
function rememberComposer(id:string){
 if(text.value||files.value.length)sessionDrafts.set(id,{text:text.value,files:[...files.value]})
 else sessionDrafts.delete(id)
}
watch(()=>current.value?.id,(id,previous)=>{
 if(id===previous)return
 if(previous)rememberComposer(previous)
 resetAttachments()
 text.value=id?sessionDrafts.get(id)?.text||'':''
 files.value=id?sessionDrafts.get(id)?.files||[]:[]
 following.value=id?sessionScroll.get(id)?.following??true:true
},{flush:'sync'})
watch(generation,id=>{
 if(!id)return
 if(draftGeneration&&id!==draftGeneration){
  sessionDrafts.clear();sessionScroll.clear();text.value='';resetAttachments()
 }
 draftGeneration=id
},{flush:'sync'})
const reviewPages=ref<Record<string,number>>({})
const reviewPageSize=12
const listening=ref(false)
watch(()=>route.path==='/assistant'&&!busy.value&&!reading.value&&!listening.value&&!!support.value?.available,value=>{
 if(props.androidWorkspace)emit('android-create-ready',value)
},{immediate:true})
let fileBatch=0
const attachmentService=computed(()=>{
 const selected=profile.value
 return selected?(fixedAiConnectionNames(config.value?.profiles??[]).get(selected.id)??selected.name):''
})
const canSubmit=computed(()=>!reading.value&&!listening.value&&!busy.value&&(files.value.length>0
 ?canAttach.value&&(connectionReady.value||files.value.every(file=>file.prepared.kind!=='extract'))
 :canSend.value&&!!text.value.trim()))
async function chooseFiles(event:Event){
 const input=event.target as HTMLInputElement
 const selection=Array.from(input.files||[])
 input.value=''
 if(!selection.length)return
 attachmentOpen.value=false;composerError.value=''
 if(selection.length+files.value.length>6){composerError.value='一次最多添加 6 份附件。';return}
 const batch=++fileBatch
 reading.value=true
 for(const source of selection){
  try{
   const prepared=await prepareAttachment(source)
   if(batch!==fileBatch)return
   files.value.push({source,prepared})
  }catch(failure){
   if(batch!==fileBatch)return
   composerError.value=[composerError.value,'「'+source.name+'」'+(failure instanceof Error?failure.message:'暂时无法读取。')].filter(Boolean).join(' ')
  }
 }
 reading.value=false
}
function resetAttachments(){fileBatch++;files.value=[];reading.value=false;composerError.value=''}
function acceptSpeech(spoken:string){
 text.value=[text.value.trimEnd(),spoken].filter(Boolean).join(' ').slice(0,12000)
}
const phaseText=computed(()=>({idle:'',loading:'正在读取本机聊天…',thinking:networkStatus.value==='waiting'?'正在等待 AI 服务回复…':networkStatus.value==='validating'?'正在校验完整回复…':'正在准备 AI 请求…',querying:'正在检索本机物品…',answering:answerStatus.value==='receiving'?'正在整理查询回答…':'正在等待 AI 概括查询结果…',previewing:operationDraft.value?'正在检查操作内容…':'正在检查登记内容…',committing:operationDraft.value?'正在执行操作，请稍候…':'正在登记，请稍候…',checking:'正在核对数据库回执…',undoing:'正在撤销这批操作…',saving:'正在保存本机聊天…'}[phase.value]))
const connectionReady=computed(()=>!!profile.value?.has_key&&!!profile.value.model)
function focusComposer(){void nextTick(()=>composer.value?.focus({preventScroll:true}))}
async function toggleHistory(){
 if(historyOpen.value){closeHistory();return}
 historyOpen.value=true
 await nextTick()
 historyPanel.value?.querySelector<HTMLElement>('button:not(:disabled)')?.focus({preventScroll:true})
}
function closeHistory(){historyOpen.value=false;void nextTick(()=>historyTrigger.value?.focus({preventScroll:true}))}
function focusPreview(){void nextTick(()=>{const heading=pageElement.value?.querySelector<HTMLElement>('#setup-preview-title');heading?.focus({preventScroll:true});heading?.scrollIntoView({block:'start',behavior:'auto'})})}
function focusOperation(){void nextTick(()=>{const heading=pageElement.value?.querySelector<HTMLElement>('#operation-preview-title');heading?.focus({preventScroll:true});heading?.scrollIntoView({block:'start',behavior:'auto'})})}
async function send(){
 if(!canSubmit.value)return
 const value=text.value
 if(files.value.length){
  const accepted=await ai.sendAttachments(value,[...files.value])
  files.value=files.value.filter(file=>!accepted.includes(file.source))
  if(!files.value.length&&accepted.length&&text.value===value)text.value=''
  return
 }
 const previous=setupDraft.value?.id,previousOperation=operationDraft.value?.id
 const accepted=await ai.send(value)
 if(accepted&&text.value===value)text.value=''
 if(operationDraft.value&&operationDraft.value.id!==previousOperation)focusOperation()
 else if(isSetup.value&&setupDraft.value&&setupDraft.value.id!==previous)focusPreview()
 else if(!isAndroid)focusComposer()
}
function shortcut(event:KeyboardEvent){if(event.isComposing||event.key!=='Enter'||(!event.ctrlKey&&!event.metaKey))return;event.preventDefault();void send()}
function example(){inventoryExample(androidChat.value&&!isSetup.value?'我买了':isSetup.value?'我住单间，有一个置物架，置物架有两层':'买了五个橘子，放在冰箱冷藏')}
function correct(){focusComposer()}
function addPrompt(value:string){
 if(!value||text.value.split('\n').includes(value))return
 const next=text.value?[text.value,value].join('\n'):value
 if(next.length>12000){composerError.value='草稿已保留。请缩短内容后再添加。';return}
 text.value=next
}
function inventoryExample(value:string){addPrompt(value);focusComposer()}
async function cancelDraft(){await ai.cancelDraft();focusComposer()}
async function confirmSetup(revision:string){await ai.confirmSetup(revision);if(setupDraft.value)focusPreview();else focusComposer()}
async function confirmOperation(id:string){await ai.confirmOperation(id);if(operationDraft.value)focusOperation();else focusComposer()}
async function cancelOperation(){await ai.cancelOperation();focusComposer()}
async function inspectOperation(){await ai.inspectOperation();focusOperation()}
async function chooseOperationTarget(id:number){await ai.chooseOperationTarget(id);focusOperation()}
function operationOf(receipt:AiReceipt){return 'operation' in receipt?receipt.operation:undefined}
function operationLabel(receipt:AiReceipt){return operationOf(receipt)==='update_items'?'修改':operationOf(receipt)==='archive_items'?'移除':'登记'}
function receiptTitle(receipt:AiReceipt){return receipt.status==='undone'?`这批${operationLabel(receipt)}已撤销`:operationOf(receipt)==='update_items'?`已修改 ${receipt.items.length} 条物品`:operationOf(receipt)==='archive_items'?`已移除 ${receipt.items.length} 条物品`:receipt.mode==='organize'?`已保存 ${receipt.items.length} 条物品、${receipt.summary.reminders} 条事项、${receipt.summary.lists} 张清单`:receipt.mode==='setup'?`已新增 ${receipt.summary.metadata} 项收纳资料${receipt.items.length?'、'+receipt.items.length+' 条物品':''}`:`已登记 ${receipt.items.length} 条物品`}
const metadataText=(row:Record<string,unknown>)=>`${({location:'位置',category:'分类',state:'状态',brand:'品牌',tag:'标签'} as Record<string,string>)[String(row.kind)]||'资料'}：${String(row.value)}`
function syncTaskRoute(){if(props.androidWorkspace){if(androidChat.value&&current.value)void router.replace({path:'/assistant/chat',query:{session:current.value.id,...(taskMode.value==='daily'?{}:{task:taskMode.value})}});return}const task=taskMode.value==='daily'?undefined:taskMode.value;if(route.path==='/assistant'&&route.query.task!==task){const query:LocationQueryRaw={...route.query,task};if(!startOpen.value&&!organizerIntent())delete query.start;void router.replace({path:route.path,query})}}
async function fresh(mode:AiMode='daily'){
 toolsOpen.value=false
 if(props.androidWorkspace){
  if(androidChat.value){await reuseEmptyAndroidConversation(mode);syncTaskRoute()}
  else void openAndroidChat(undefined,mode)
  return
 }
 if(busy.value||pending.value||importPending.value){syncTaskRoute();return}
 await ai.newConversation(mode,!!text.value||!!files.value.length);syncTaskRoute();historyOpen.value=false;focusComposer()
}
async function selectConversation(id:string){if(importPending.value||reading.value||listening.value)return;await ai.selectConversation(id);syncTaskRoute();historyOpen.value=false;focusComposer()}
async function clear(){
 if(!canClearHistory.value)return
 historyMenu.value=false;await nextTick()
 if(!await confirmAction({title:'清空这台设备的聊天记录？',message:'所有本机 AI 对话将被清空，已登记的物品、收纳资料和数据库回执仍保留。',confirmText:'清空聊天记录',danger:true}))return
 const cleared=await ai.clearHistory()
 if(cleared){sessionDrafts.clear();sessionScroll.clear();text.value='';resetAttachments();if(props.androidWorkspace)void removeTurnUsage().catch(()=>{})}
 if(!androidList.value)focusComposer()
}
async function removeConversation(conversation:DailyConversation){
 if(busy.value||ai.deletionBlocked(conversation))return
 conversationMenu.value=undefined;await nextTick()
 const title=conversation.title||'新对话'
 if(!await confirmAction({title:`删除「${title}」？`,message:'将删除这条本机对话。家庭数据和操作回执会保留。',confirmText:'删除对话',danger:true}))return
 const wasCurrent=current.value?.id===conversation.id
 if(!await ai.deleteConversation(conversation.id))return
 sessionDrafts.delete(conversation.id);sessionScroll.delete(conversation.id)
 if(props.androidWorkspace){void removeTurnUsage(conversation.id).catch(()=>{})}
 else if(wasCurrent)syncTaskRoute()
 await nextTick()
 const next=historyPanel.value?.querySelector<HTMLElement>('.ai-history-select[aria-current=true],.ai-history-select:not(:disabled)')
 if(next)next.focus({preventScroll:true})
 else if(historyOpen.value)closeHistory()
 else if(!androidList.value)focusComposer()
}
async function undo(id:string){const receipt=receipts.value[id]?.receipt;if(!receipt?.can_undo||busy.value)return;const label=operationLabel(receipt),message=label==='登记'?`将撤销本批新增的 ${receipt.items.length} 条物品、${receipt.summary.metadata} 项专属收纳资料${receipt.mode==='organize'?'、'+receipt.summary.reminders+' 条事项和 '+receipt.summary.lists+' 张清单':''}。其他数据保留；本批已有后续修改时会停止撤销。`:`将恢复本批 ${receipt.items.length} 条物品${label==='移除'?'移除前的状态':'修改前的信息'}，其他物品保留。本批物品已有后续修改时会停止撤销。`;if(!await confirmAction({title:`撤销这批${label}？`,message,confirmText:`撤销这批${label}`}))return;await ai.undo(id);focusComposer()}
const receiptState=(id:string)=>receipts.value[id]
const issueText=(issue:unknown)=>typeof issue==='string'?issue:issue&&typeof issue==='object'&&'message' in issue?String(issue.message):'有选填信息未采用，请查看物品详情。'
function dismissHistory(event:Event){if(route.path==='/assistant'&&historyOpen.value){event.preventDefault();closeHistory()}}
const wantsComposerFocus=ref(false)
function requestComposerFocus(){wantsComposerFocus.value=true}
watch([wantsComposerFocus,loading,canSend],async([requested,isLoading,enabled])=>{
 if(!requested||isLoading)return
 await nextTick()
 const target=enabled?composer.value:pageElement.value?.querySelector<HTMLElement>('[data-assistant-connect],.ai-model-toggle,[name=local-search]')
 if(target){target.focus({preventScroll:true});wantsComposerFocus.value=false}
},{flush:'post'})
let initialized=false
let routeTask=0
async function openAndroidChat(id?:string,mode:AiMode='daily'){
 if(busy.value||reading.value||listening.value)return
 await router.push({path:'/assistant/chat',query:id?{session:id}:{fresh:'1',...(mode==='daily'?{}:{task:mode})}})
}
async function reuseEmptyAndroidConversation(mode:AiMode){
 if(busy.value||reading.value||listening.value)return
 const empty=(row:DailyConversation|null)=>row?.mode===mode&&!row.messages.length&&!row.draft
 if(empty(current.value))return
 const previous=[...conversations.value].reverse().find(empty)
 if(previous)await ai.selectConversation(previous.id)
 else ai.newConversation(mode,!!current.value&&current.value.mode!==mode)
}
async function applyAndroidRoute(){
 const token=++routeTask
 if(!initialized||!androidChat.value)return
 const {session,prompt,start,fresh:isFresh}=route.query
 if(typeof session==='string'&&session!==current.value?.id){
  if(!conversations.value.some(row=>row.id===session)){
   await router.replace('/assistant')
   return
  }
  await ai.selectConversation(session)
  if(token!==routeTask)return
  if(current.value?.id!==session){
   if(current.value&&token===routeTask)syncTaskRoute()
   return
  }
 }else if(!session&&isFresh==='1'){
  await reuseEmptyAndroidConversation(props.mode)
 }else if(!session&&(typeof prompt==='string'||!current.value)){
  ai.newConversation(props.mode,!!text.value||!!files.value.length)
 }
 if(token!==routeTask||!androidChat.value)return
 if(typeof prompt==='string')addPrompt(prompt)
 if(start==='1'){openOrganizer();return}
 const task=taskMode.value==='daily'?undefined:taskMode.value
 if(current.value&&(session!==current.value.id||typeof prompt==='string'||isFresh||route.query.task!==task))syncTaskRoute()
}
watch(()=>route.fullPath,()=>{if(props.androidWorkspace)void applyAndroidRoute()})
function sizeComposer(){
 if(!props.androidWorkspace||!composer.value)return
 const input=composer.value
 input.style.height='auto'
 input.style.height=input.scrollHeight+'px'
}
function scrollLatest(){
 following.value=true
 if(transcript.value)transcript.value.scrollTop=transcript.value.scrollHeight
}
function afterViewportChange(){
 if(!androidChat.value)return
 resizeComposer=true
 scheduleChatFrame(true)
}
function scheduleChatFrame(follow=false){
 followTranscript=followTranscript||follow
 if(chatFrame)return
 chatFrame=requestAnimationFrame(()=>{
  chatFrame=0
  const resize=resizeComposer,follow=followTranscript
  resizeComposer=followTranscript=false
  if(!androidChat.value)return
  if(resize)sizeComposer()
  if(follow&&following.value&&!userScrolled)scrollLatest()
  userScrolled=false
  void markAnswerVisible()
 })
}
function holdTranscript(){userScrolled=true}
function scrollUp(event:WheelEvent){if(event.deltaY<0)holdTranscript()}
function readTranscript(){
 const node=transcript.value
 if(node){
  following.value=node.scrollHeight-node.scrollTop-node.clientHeight<=28
  if(current.value)sessionScroll.set(current.value.id,{top:node.scrollTop,following:following.value})
 }
 if(androidChat.value)scheduleChatFrame();else void markAnswerVisible()
}
function chooseSuggestion(value:string){
 suggestionsOpen.value=false
 inventoryExample(value)
}
function closeExpandedInput(){
 expandedInput.value=false
 focusComposer()
}
watch(showSuggestions,value=>{if(!value)suggestionsOpen.value=false})
async function leaveAssistant(){
 if(busy.value&&!canStop.value||props.androidWorkspace&&(reading.value||listening.value))return false
 if(canStop.value)ai.stop()
 await ai.flushHistory()
 return true
}
function applyDesktopPrompt(){
 const prompt=route.query.prompt
 if(!initialized||props.androidWorkspace||route.path!=='/assistant'||typeof prompt!=='string')return
 addPrompt(prompt)
 const {prompt:_prompt,...query}=route.query
 void router.replace({path:route.path,query})
}
watch(()=>route.query.prompt,applyDesktopPrompt)
onMounted(()=>{
 window.addEventListener('household-focus-assistant',requestComposerFocus)
 window.addEventListener('household-dismiss-overlay',dismissHistory)
 window.addEventListener('resize',afterViewportChange)
 window.visualViewport?.addEventListener('resize',afterViewportChange)
 void ai.init().then(()=>{
  initialized=true
  if(props.androidWorkspace){void applyAndroidRoute();return}
  applyDesktopPrompt()
  if(route.query.start==='1'||organizerIntent())openOrganizer();else syncTaskRoute()
 })
})
onBeforeRouteLeave(leaveAssistant)
onBeforeRouteUpdate((to,from)=>props.androidWorkspace&&from.path==='/assistant/chat'&&to.path!==from.path?leaveAssistant():true)
onBeforeUnmount(()=>{
 if(current.value)rememberComposer(current.value.id)
 testing.value?.abort();fileBatch++
 if(chatFrame)cancelAnimationFrame(chatFrame)
 window.removeEventListener('household-focus-assistant',requestComposerFocus)
 window.removeEventListener('household-dismiss-overlay',dismissHistory)
 window.removeEventListener('resize',afterViewportChange)
 window.visualViewport?.removeEventListener('resize',afterViewportChange)
 ai.dispose()
})
watch(()=>props.mode,(mode,previous)=>{if(!props.androidWorkspace&&mode!==previous&&mode!==taskMode.value)void fresh(mode)})
watch([text,composer],afterViewportChange,{flush:'post'})
watch([transcript,()=>current.value?.id],([node,id])=>{
 if(!node||!id)return
 const saved=sessionScroll.get(id)
 if(saved&&!saved.following){following.value=false;node.scrollTop=saved.top}
 else scrollLatest()
},{flush:'post'})
watch([()=>messages.value.length,()=>visibleReviews.value.length,phase,answerText,androidChat],()=>{
 if(androidChat.value){scheduleChatFrame(true);return}
 if(following.value)scrollLatest()
},{flush:'post'})
async function markAnswerVisible(){
 await nextTick()
 if(!answerMessageId.value||!answerText.value)return
 const element=pageElement.value?.querySelector<HTMLElement>('.ai-query-answer-text[data-answer-for=\"'+answerMessageId.value+'\"]'),transcript=pageElement.value?.querySelector<HTMLElement>('.ai-transcript')
 if(!element||!element.textContent||!androidChat.value&&element.textContent!==answerText.value||!transcript)return
 const rect=element.getBoundingClientRect(),frame=transcript.getBoundingClientRect()
 if(rect.width>0&&rect.height>0&&rect.bottom>Math.max(0,frame.top)&&rect.top<Math.min(window.innerHeight,frame.bottom))ai.answer.markVisible()
}
watch([answerText,answerMessageId],()=>{if(androidChat.value)scheduleChatFrame();else void markAnswerVisible()},{flush:'post'})
</script>

<template>
 <AndroidConversationList v-if="androidList" :conversations="conversations" :loading="loading"
  :available="!!support?.available" :locked="busy||reading||listening" :error="error" :notice="notice"
  :can-manage-history="canClearHistory"
  :can-delete="row=>!ai.deletionBlocked(row)" @create="fresh()" @open="openAndroidChat" @manage="conversationMenu=$event" @manage-history="historyMenu=true"/>
 <section v-else ref="pageElement" class="ai-daily-page ai-assistant-page" :class="{'ai-setup-page':isSetup,'android-assistant':isAndroid,'android-chat-page':androidChat}" aria-label="AI 助手对话" :aria-busy="loading">
  <button v-if="androidChat&&(loading||!support?.available)" type="button" class="android-icon android-chat-loading-back" aria-label="返回" @click="backAndroidPage(router,'/reminders')"><ArrowLeft :size="22" aria-hidden="true"/></button>
  <p v-if="loading" class="ai-status" role="status"><RefreshCw :size="18" class="spin" aria-hidden="true"/>正在读取本机 AI 连接和聊天…</p>
  <LocalFinder v-else-if="!isAndroid&&support&&!support.available" :message="support.message"/>
  <div v-else-if="support&&!support.available" class="ai-availability" role="status">
   <AlertCircle v-if="isAndroid" :size="23" aria-hidden="true"/>
   <div>
    <h2>此设备暂不支持内置 AI</h2><p>{{support.message}}</p>
    <RouterLink class="button primary" to="/items">打开物品</RouterLink>
    <RouterLink class="button secondary" to="/settings?section=data">文件导入<ArrowUpRight :size="16" aria-hidden="true"/></RouterLink>
   </div>
   <img class="ai-availability-image" :src="homeOrganizer" width="960" height="640" alt="" decoding="async"/>
  </div>
  <div v-if="!loading&&support?.available" class="ai-workspace">
   <aside v-if="!androidChat" ref="historyPanel" id="ai-history-panel" class="ai-history" :class="{'is-open':historyOpen}" aria-label="本机对话" @keydown.esc.stop="closeHistory">
    <div class="ai-history-heading"><h2>对话</h2><div><button class="icon-button subtle" aria-label="新对话" title="新对话" :disabled="busy||!!pending||!support?.available" @click="fresh()"><Plus :size="17" aria-hidden="true"/></button><button v-if="canClearHistory" class="icon-button subtle" type="button" aria-label="管理聊天记录" title="管理聊天记录" @click="historyMenu=true"><Ellipsis :size="18" aria-hidden="true"/></button><button class="icon-button ai-history-close" aria-label="收起历史" @click="closeHistory"><PanelLeftClose :size="18" aria-hidden="true"/></button></div></div>
    <ul class="ai-history-list"><li v-for="conversation in conversations" :key="conversation.id"><button type="button" class="ai-history-select" :aria-current="conversation.id===current?.id?'true':undefined" :disabled="busy" @click="selectConversation(conversation.id)"><MessageSquareText :size="16" aria-hidden="true"/><span>{{conversation.title||'新对话'}}<small>{{conversation.mode==='organize'?'家庭整理':conversation.mode==='setup'?'整理房间':'登记物品'}}</small></span></button><button v-if="!ai.deletionBlocked(conversation)" type="button" class="ai-history-delete" :aria-label="'更多操作：'+(conversation.title||'新对话')" title="更多操作" :disabled="busy" @click="conversationMenu=conversation"><Ellipsis :size="18" aria-hidden="true"/></button></li></ul>
    <p class="ai-history-note">对话保存于本机。</p>
   </aside>
   <div class="ai-chat" :class="{'is-new-chat':!messages.length&&connectionReady&&!householdPending}">
    <header class="ai-connection">
     <button v-if="androidChat" type="button" class="android-icon" aria-label="返回" @click="backAndroidPage(router,'/reminders')"><ArrowLeft :size="22" aria-hidden="true"/></button>
     <button v-else ref="historyTrigger" class="icon-button ai-history-toggle" aria-label="本机对话历史" :aria-expanded="historyOpen" aria-controls="ai-history-panel" @click="toggleHistory">
      <PanelLeftOpen :size="19" aria-hidden="true"/>
     </button>
     <div class="ai-conversation-caption"><h2>{{current?.title||(isOrganize?'家庭整理':isSetup?'整理房间':'新对话')}}</h2></div>
     <div class="ai-toolbar-actions">
      <AiModelPicker v-if="androidChat" android :profile="profile" :profiles="config?.profiles||[]" :can-select="canSelectModel" :busy="busy" :apply="ai.selectModel" :refresh-models="ai.refreshModels"/>
      <button type="button" class="icon-button ai-tools-trigger" aria-label="更多助手工具" :aria-expanded="toolsOpen" @click="toolsOpen=true"><Ellipsis :size="22" aria-hidden="true"/></button>
     </div>
    </header>

    <p v-if="isOrganize" class="organizer-flow-hint">房间与柜层 → 物品 → 按需整理事项和清单 → 核对保存<span>可以跳过，也可以按已答内容提前生成。</span></p><div ref="transcript" class="ai-transcript" role="log" aria-label="家庭助手对话" aria-live="polite" aria-relevant="additions" @scroll.passive="readTranscript" @wheel.passive="scrollUp" @touchmove.passive="holdTranscript">
     <div v-if="!connectionReady||!messages.length" class="ai-empty" :class="{'ai-reconnect':messages.length,'has-welcome-art':!messages.length}">
      <div class="ai-welcome-copy">
      <template v-if="!connectionReady">
       <h3>{{profile?.has_key?'选择模型，开始对话':'先连接 AI 服务'}}</h3>
       <p>{{profile?.has_key?(androidChat?'点上方的模型按钮选择。':'在下方选择可用的模型和推理强度。'):'连接后可以查库存、记购买和准备清单。'}}</p>
       <RouterLink v-if="!profile?.has_key" class="button primary" data-assistant-connect to="/settings?section=ai">连接 AI 服务</RouterLink>
      </template>
      <template v-else>
       <h3>{{isOrganize?'先选一个房间整理':isSetup?'说说要整理的收纳空间':'今天想查什么、记什么？'}}</h3>
       <p v-if="isSetup">{{isOrganize?'告诉助手要整理哪里。':'从房间、柜子或层数说起。'}}</p>
       <div class="ai-query-shortcuts" role="group" aria-label="填写对话示例">
        <button type="button" class="ai-example" :disabled="!canSend" @click="example"><PackagePlus :size="17" aria-hidden="true"/>{{isSetup?'描述房间':'记一笔购买'}}</button>
        <template v-if="queryEnabled&&!isSetup">
         <template v-if="androidChat">
          <button type="button" :disabled="!canSend" @click="inventoryExample('帮我找一下')"><Search :size="17" aria-hidden="true"/>找物品</button>
          <button type="button" :disabled="!canSend" @click="inventoryExample('帮我安排待办')"><CalendarDays :size="17" aria-hidden="true"/>安排待办</button>
         </template>
         <button v-else type="button" :disabled="!canSend" @click="inventoryExample('家里还有哪些吃的？')"><Search :size="17" aria-hidden="true"/>有什么吃的</button>
        </template>
       </div>
      </template>
      </div>
      <img v-if="!messages.length" class="ai-welcome-art" :src="isOrganize?homeOrganizer:isSetup?setupArt:welcomeArt" width="648" height="550" alt="" decoding="async"/>
     </div>
     <article v-for="message in messages" :key="message.id" class="ai-message" :data-role="message.role">
      <p class="ai-speaker" :class="{'sr-only':androidChat&&(message.role==='user'||isReadOnlyAnswer(message))}">{{message.role==='user'?'我':message.action_id||message.id.startsWith('householdresult_')||message.id.startsWith('importresult_')?'操作结果':message.id.startsWith('queryresult_')?'本机库存':'助手'}}</p>
      <AiHouseholdTools v-if="message.id.startsWith('householdresult_')&&householdReceiptOf(message.content)" :receipt="householdReceiptOf(message.content)" :busy="busy" @undo="ai.undoHouseholdResult"/>
      <p v-else-if="message.id.startsWith('householdresult_')" class="muted small" role="status">正在核对数据库操作回执；若未显示结果，请刷新后重试。</p>
      <AiQueryResults v-else-if="queryMessages.get(message.id)" :result="queryMessages.get(message.id)!.result" :current-generation="generation" :busy="busy||queryPageBusy===message.id" @page="ai.queryPage(message.id,$event)"/>
      <div v-else-if="message.id.startsWith('management_')" class="ai-message-text">
       <template v-if="managementMessages.get(message.id)">
        <p>请前往对应页面核对并确认。本轮未修改数据。</p>
        <RouterLink class="button secondary" :to="managementMessages.get(message.id)!.url">{{managementMessages.get(message.id)!.label}}<ArrowUpRight :size="16" aria-hidden="true"/></RouterLink>
       </template>
       <p v-else>这条入口已失效，请按当前数据重新描述操作。</p>
      </div>
      <p v-else-if="message.id.startsWith('queryresult_')" class="ai-query-old-record">这条旧查询结果格式不完整，请重新描述要查找的物品。</p>
      <p v-else-if="message.id.startsWith('operationdraft_')" class="ai-query-old-record">这份操作草稿仅作本机记录，执行前须核对当前物品。</p>
      <AndroidTextAnswer v-else-if="androidChat&&current&&isReadOnlyAnswer(message)"
       :conversation="current.id" :message="message.id" :content="message.content!"
       :can-regenerate="regenerateId===message.id&&!reading&&!listening" :regenerating="regeneratingId===message.id" @regenerate="ai.regenerate(message.id)"/>
      <p v-else-if="!message.action_id" class="ai-message-text" data-android-selectable>{{message.content}}</p>
      <section v-else class="ai-receipt" :data-action-id="message.action_id" :data-status="receiptState(message.action_id)?.state==='ready'?receiptState(message.action_id)?.receipt?.status:receiptState(message.action_id)?.state" aria-label="数据库操作回执">
       <template v-if="receiptState(message.action_id)?.state==='ready'&&receiptState(message.action_id)?.receipt">
        <header class="ai-receipt-heading"><Check :size="19" aria-hidden="true"/><strong>{{receiptTitle(receiptState(message.action_id)!.receipt!)}}</strong><small>数据库回执</small></header>
        <template v-if="receiptState(message.action_id)!.receipt!.status==='committed'">
         <ul class="ai-receipt-items"><li v-for="item in receiptState(message.action_id)!.receipt!.items.slice(0,12)" :key="item.id"><div><strong>{{item.name}}</strong><span>{{item.quantity}} {{item.unit}}</span></div><p><MapPin :size="14" aria-hidden="true"/>{{item.location||'未填写位置'}}<span>· {{item.category||'未分类'}}</span></p><p v-if="item.purchased_date||item.due_date" class="ai-saved-dates"><span v-if="item.purchased_date">购买 {{item.purchased_date}}</span><span v-if="item.due_date">到期 {{item.due_date}}</span></p><RouterLink :to="{path:'/items',query:{item:String(item.id)}}">查看或编辑<ArrowUpRight :size="15" aria-hidden="true"/></RouterLink></li></ul>
         <RouterLink v-if="receiptState(message.action_id)!.receipt!.items.length>12" class="button secondary" to="/items">前往物品查看全部 {{receiptState(message.action_id)!.receipt!.items.length}} 条</RouterLink>
         <ul v-if="receiptState(message.action_id)!.receipt!.mode!=='daily'" class="ai-setup-saved-metadata"><li v-for="(row,index) in receiptState(message.action_id)!.receipt!.metadata.slice(0,60)" :key="index">{{metadataText(row)}}</li></ul><RouterLink v-if="!androidChat&&receiptState(message.action_id)!.receipt!.mode!=='daily'&&receiptState(message.action_id)!.receipt!.metadata.length>60" class="button secondary" to="/settings?section=storage">到收纳管理查看全部资料</RouterLink>
         <p v-if="receiptState(message.action_id)!.receipt!.summary.metadata&&receiptState(message.action_id)!.receipt!.mode==='daily'" class="ai-receipt-note">同时新增 {{receiptState(message.action_id)!.receipt!.summary.metadata}} 项收纳资料。</p>
         <details v-if="receiptState(message.action_id)!.receipt!.warnings.length" class="ai-receipt-warnings"><summary>部分选填信息未采用（{{receiptState(message.action_id)!.receipt!.warnings.length}}）</summary><ul><li v-for="(warning,index) in receiptState(message.action_id)!.receipt!.warnings" :key="index">{{issueText(warning)}}</li></ul></details>
         <AiOrganizeReceipt v-if="receiptState(message.action_id)!.receipt!.mode==='organize'" :receipt="receiptState(message.action_id)!.receipt!" :busy="busy"/><footer class="ai-receipt-actions"><button v-if="isSetup" class="button secondary" :disabled="busy||!!pending" @click="correct">继续补充</button><button v-if="receiptState(message.action_id)!.receipt!.can_undo" class="button secondary" :disabled="busy" @click="undo(message.action_id)"><RotateCcw :size="16" aria-hidden="true"/>撤销这批{{operationLabel(receiptState(message.action_id)!.receipt!)}}</button><p v-else>{{receiptState(message.action_id)!.receipt!.undo_reason||'仅最近一批可撤销，已有后续修改的物品请在详情中编辑。'}}</p></footer>
        </template>
        <p v-else class="ai-receipt-note">{{operationOf(receiptState(message.action_id)!.receipt!)?'本批操作已撤销，物品已恢复操作前状态，其他物品保留。':'本批新增内容已撤销，其他物品保留。'}}</p>
       </template>
       <template v-else><p class="ai-receipt-note">{{receiptState(message.action_id)?.message||(receiptState(message.action_id)?.state==='stale'?'家庭数据已被替换，这条旧回执已失效。':'正在核对登记结果，尚未确认保存成功。')}}</p><button v-if="!busy&&receiptState(message.action_id)?.state!=='stale'" class="button secondary" @click="pending?.id===message.action_id?ai.retryPending():ai.refreshReceipts()"><RefreshCw :size="16" aria-hidden="true"/>重新核对登记结果</button></template>
      </section>
      <section v-if="answerMessageId===message.id" class="ai-query-answer" aria-label="AI 查询概括">
       <AndroidAnswerMarkdown v-if="androidChat&&answerText" class="ai-query-answer-text" :data-answer-for="message.id" :content="answerText"/>
       <p v-else-if="answerText" class="ai-query-answer-text ai-message-text" :data-answer-for="message.id">{{answerText}}</p>
       <p v-if="answerStatus==='cancelled'||answerStatus==='error'" class="ai-query-answer-incomplete">{{answerStatus==='cancelled'?'本次概括已停止，以上文字尚未完成。':'本次概括未完成。'}} 本机查询结果仍可查看。{{answerError}}</p>
      </section>
     </article>
     <article v-if="separateLiveAnswer&&(answerText||answerStatus==='cancelled'||answerStatus==='error')" class="ai-message" data-role="assistant" aria-label="助手回答">
      <AndroidAnswerMarkdown v-if="answerText" class="ai-query-answer-text" :data-answer-for="answerMessageId" :content="answerText"/>
      <p v-if="answerStatus==='cancelled'||answerStatus==='error'" class="ai-query-answer-incomplete">{{answerStatus==='cancelled'?'本次回答已停止。':'本次回答未完成。'}} {{answerError}}</p>
     </article>
    <AiSetupPreview v-if="isSetup&&setupDraft" :draft="setupDraft" :preview="setupPreview" :busy="busy" :can-confirm="canConfirmSetup" :full="isOrganize" @confirm="confirmSetup" @cancel="cancelDraft" @inspect="ai.inspectDraft()" @correct="correct"/>
    <AiOperationPreview v-if="operationDraft" :draft="operationDraft" :preview="operationPreview" :candidates="operationCandidates" :busy="busy" :can-confirm="canConfirmOperation" :can-cancel="canCancelOperation" :pending="!!pending?.operation" @confirm="confirmOperation" @cancel="cancelOperation" @inspect="inspectOperation" @choose="chooseOperationTarget" @correct="correct"/>
    <section v-for="review in visibleReviews" :key="review.id" class="ai-inline-review" aria-label="待批准的写入">
     <header><ShieldCheck :size="19" aria-hidden="true"/><strong>{{review.label}}</strong></header>
     <p>{{review.rows.length}} 条物品待写入</p>
     <ul v-if="review.rows.length" class="ai-inline-items"><li v-for="(row,index) in review.rows.slice(((reviewPages[review.id]||1)-1)*reviewPageSize,(reviewPages[review.id]||1)*reviewPageSize)" :key="index"><span>{{row.name}}</span><span>{{row.quantity}} {{row.unit}}</span></li></ul>
     <PageControls :page="reviewPages[review.id]||1" :total="review.rows.length" :page-size="reviewPageSize" :disabled="busy" label="待写入物品" @update:page="reviewPages[review.id]=$event"/>
     <details v-if="review.warnings.length"><summary>核对提示</summary><ul><li v-for="(warning,index) in review.warnings" :key="index">{{warning}}</li></ul></details>
     <footer><button type="button" class="button secondary" :disabled="busy||!!importPending" @click="ai.dismissReview(review.id)">取消</button><button type="button" class="button primary" :disabled="busy||!!pending||!!householdPending||!!importPending" @click="ai.confirmReview(review.id)">批准写入</button></footer>
    </section>
    <section v-if="importPending&&!busy" class="ai-inline-review" aria-label="导入结果待核对">
     <strong>导入结果待核对</strong><p>{{importPending.marker.content}}</p>
     <footer><button type="button" class="button secondary" @click="ai.retryImport(true)">关闭待核对请求</button><button type="button" class="button primary" @click="ai.retryImport()">核对结果</button></footer>
    </section>
  <div v-if="error" class="ai-error action-message action-error" role="alert">
   <div><AlertCircle :size="18" aria-hidden="true"/><span>{{error}}</span></div>
   <button v-if="!busy&&pending" class="button secondary" @click="ai.retryPending()">重新核对结果</button>
   <button v-else-if="retryInput&&text.trim()===retryInput&&canSubmit" class="button secondary" @click="send">重试此条消息</button>
  </div>
  <p v-if="notice" class="ai-notice" role="status">{{notice}}</p>
  <button v-if="!error&&retryInput&&text.trim()===retryInput&&canSubmit" type="button" class="button secondary ai-retry-turn" @click="send">重试此条消息</button>
  <div v-if="pending&&!busy" class="ai-pending" role="status"><p>{{pending.operation?'有一批操作尚待核对。先确认数据库结果，再继续操作或清空聊天。取消会先核对，已执行的操作需另外撤销。':'有一批登记尚待核对。先确认它的结果，再继续登记或清空聊天。'}}</p><button class="button secondary" @click="ai.retryPending()"><RefreshCw :size="16" aria-hidden="true"/>{{pending.operation?'重新核对操作结果':'重新核对登记结果'}}</button></div>
    <p v-if="phaseText&&!loading" class="ai-status motion-reveal" role="status"><RefreshCw :size="17" class="spin" aria-hidden="true"/>{{phaseText}}</p>
         <AiHouseholdTools v-if="householdPending" :preview="householdPending.preview" :busy="busy" :uncertain="householdPending.confirmed" @confirm="ai.confirmHousehold" @cancel="ai.cancelHouseholdDraft" @check="ai.retryHousehold"/>
    </div>
    <button v-if="!following" type="button" class="android-jump-latest button secondary compact" @click="scrollLatest">回到最新消息</button>
    <button v-if="androidChat&&showSuggestions" class="android-compact-suggestions android-text-button" type="button" @click="suggestionsOpen=true">猜你想问</button>
    <AiInsights v-if="showSuggestions" :class="{'android-wide-suggestions':androidChat}" :generation="generation" :disabled="busy||listening" @question="inventoryExample"/>
    <form v-if="profile?.has_key||!isSetup" class="ai-composer" @submit.prevent="send">
     <div v-if="isOrganize&&!setupDraft" class="organizer-question-actions"><button type="button" class="button secondary compact" :disabled="!canSend" @click="organizerShortcut('这项先跳过；如果必要信息不全，请暂不纳入并列明原因。继续下一项。')">跳过这一项</button><button type="button" class="button secondary compact" :disabled="!canSend" @click="organizerShortcut('结束本轮问答，请按已回答内容生成待核对的完整整理草稿；必要信息缺少的记录暂不纳入，并在 excluded 中列出原因。不要猜测信息。')">按已答内容生成草稿</button></div><div class="ai-composer-frame">
      <div v-if="files.length" class="ai-attachments-list" aria-label="待发送附件">
       <div v-for="(file,index) in files" :key="index" class="ai-attachment-chip"><FileText :size="18" aria-hidden="true"/><span><strong>{{file.source.name}}</strong><small>{{file.prepared.kind==='extract'?attachmentService?'发送给 '+attachmentService:'请先选择 AI 服务':'本机导入'}}</small></span><button type="button" class="icon-button" :disabled="busy" :aria-label="'移除 '+file.source.name" @click="files.splice(index,1)"><X :size="16" aria-hidden="true"/></button></div>
      </div>
      <label for="ai-message" class="sr-only">{{isSetup?'补充整理内容':'给 AI 助手发消息'}}</label>
      <textarea id="ai-message" ref="composer" v-model="text" name="ai-message" :class="{'android-input-expandable':androidChat&&text.length>55}" rows="2" maxlength="12000" autocomplete="off"
       :placeholder="isSetup?'补充房间、位置或物品…':'想查什么，或记一笔？'" :readonly="busy||(!canSend&&!canAttach)" aria-describedby="ai-message-hint" @keydown="shortcut"/>
      <button v-if="androidChat&&text.length>55" type="button" class="android-icon android-expand-input" aria-label="全屏编辑消息" @click="expandedInput=true"><Maximize2 :size="16" aria-hidden="true"/></button>
      <p v-if="reading||listening" class="ai-composer-note" role="status">{{reading?'正在读取附件…':'正在听写…'}}</p>
      <p v-if="composerError" class="ai-composer-note field-error motion-reveal" role="alert">{{composerError}}</p>
      <div class="ai-composer-actions">
       <button v-if="!isSetup" type="button" class="icon-button ai-composer-icon" aria-label="添加图片或文件" title="添加图片或文件" :disabled="!canAttach||reading" @click="attachmentOpen=true"><Plus :size="22" aria-hidden="true"/></button>
       <button v-if="!isSetup" type="button" class="ai-write-mode" :class="{'android-inline-write':androidChat}" :aria-label="'写入模式：'+(writeMode==='approve'?'先批准':'直接写入')" title="写入模式" :disabled="busy" @click="modeOpen=true"><component :is="writeMode==='approve'?ShieldCheck:Zap" :size="17" aria-hidden="true"/><span>{{writeMode==='approve'?'先批准':'直接写入'}}</span></button>
       <AiModelPicker v-if="!androidChat" :profile="profile" :profiles="config?.profiles||[]" :can-select="canSelectModel" :busy="busy" :apply="ai.selectModel" :refresh-models="ai.refreshModels"/>
       <AiDictation v-if="hasNativeDictation" :key="current?.id??taskMode" v-model="listening" :disabled="busy" @transcript="acceptSpeech" @failure="composerError=$event"/>
       <p id="ai-message-hint" class="sr-only">Ctrl／⌘ + Enter 发送</p>
       <button class="button primary ai-send-button" :class="{'is-stopping':canStop}" :disabled="!canStop&&!canSubmit"
        :type="canStop?'button':'submit'" :aria-label="canStop?'停止':'发送'" :title="canStop?'停止':'发送'" @click="canStop&&ai.stop()">
        <Square v-if="canStop" class="motion-icon" :size="16" aria-hidden="true"/><ArrowUp v-else class="motion-icon" :size="21" aria-hidden="true"/>
       </button>
      </div>
     </div>
    </form>
   </div>
  </div>
  <Transition name="panel"><Modal v-if="suggestionsOpen&&showSuggestions" title="猜你想问" @close="suggestionsOpen=false">
   <AiInsights :generation="generation" :disabled="busy||listening" @question="chooseSuggestion"/>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="expandedInput" class="android-compose-full" title="编辑消息" @close="closeExpandedInput">
   <textarea v-model="text" maxlength="12000" aria-label="编辑消息" :readonly="busy"/>
   <footer><button type="button" class="button primary" @click="closeExpandedInput">完成</button></footer>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="toolsOpen" title="助手工具" @close="toolsOpen=false">
   <div class="assistant-tools"><button v-if="androidChat&&!isSetup" class="button secondary" :disabled="busy" @click="toolsOpen=false;modeOpen=true"><ShieldCheck :size="19" aria-hidden="true"/>写入模式</button><button class="button secondary" aria-label="开始家庭整理" :disabled="busy||!!pending" @click="toolsOpen=false;openOrganizer()"><MessageSquareText :size="19" aria-hidden="true"/>家庭整理</button><button class="button secondary" :disabled="busy||!!pending||!support?.available" @click="fresh('daily')"><Plus :size="19" aria-hidden="true"/>新对话</button><button class="button secondary ai-legacy-setup" :disabled="busy||!!pending||!support?.available" @click="fresh('setup')"><Plus :size="19" aria-hidden="true"/>整理房间与柜层</button><button class="button secondary ai-test-connection" :disabled="busy||!!pending||!connectionReady" @click="testConnection"><PlugZap :size="19" aria-hidden="true"/>测试连接</button><RouterLink class="button secondary" to="/settings?section=ai" @click="toolsOpen=false"><Settings2 :size="19" aria-hidden="true"/>连接设置</RouterLink></div>
    <div v-if="connectionTest" class="ai-connection-result" :class="'is-'+connectionTest.state" :role="connectionTest.state==='fail'?'alert':'status'"><div><strong>{{testLabel}}</strong><span>{{testElapsed}}</span><button v-if="testing" class="button secondary" @click="testing.abort()">停止测试</button><button v-else class="icon-button" aria-label="收起连接测试结果" @click="connectionTester.clear">×</button></div><p>{{connectionTest.detail}}</p></div>
   <p v-if="latestModel" class="muted small">上轮模型 <span class="ai-message-model">{{latestModel}}</span></p>
   <p v-if="lastTiming&&!busy" class="muted small">最近一次请求 {{(lastTiming.total_ms/1000).toFixed(1)}} 秒<span v-if="queryTiming"> · 本机检索 {{(queryTiming.local_ms/1000).toFixed(2)}} 秒</span></p>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="attachmentOpen" title="添加附件" @close="attachmentOpen=false">
   <div class="ai-attachment-sheet">
    <img :src="attachmentArt" width="636" height="550" alt=""/>
    <div><button type="button" class="button secondary" @click="imageInput?.click()"><PhotoIcon :size="20" aria-hidden="true"/>选择图片</button><button type="button" class="button secondary" @click="fileInput?.click()"><FileText :size="20" aria-hidden="true"/>选择文件</button></div>
   </div>
   <p class="muted small">支持 Excel、CSV、JSON、PDF 和文本。</p>
  </Modal></Transition>
  <input ref="imageInput" type="file" accept="image/*" aria-label="选择图片" hidden multiple @change="chooseFiles"/>
  <input ref="fileInput" type="file" :accept="attachmentAccept" aria-label="选择文件" hidden multiple @change="chooseFiles"/>
  <Transition name="panel"><Modal v-if="modeOpen" title="写入模式" @close="modeOpen=false">
   <div class="ai-write-options">
    <button type="button" :aria-pressed="writeMode==='approve'" @click="writeMode='approve';modeOpen=false"><ShieldCheck :size="20" aria-hidden="true"/><span><strong>先批准</strong><small>看过要保存的内容，再写入。</small></span><Check v-if="writeMode==='approve'" :size="18" aria-hidden="true"/></button>
    <button type="button" :aria-pressed="writeMode==='direct'" @click="writeMode='direct';modeOpen=false"><Zap :size="20" aria-hidden="true"/><span><strong>直接写入</strong><small>明确的增改、移除和导入会直接完成。</small></span><Check v-if="writeMode==='direct'" :size="18" aria-hidden="true"/></button>
   </div>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="startOpen" title="开始家庭整理" :busy="busy" @close="closeOrganizer"><div class="organizer-intro"><p>从这次想整理的一个房间开始，助手会依次询问柜层、物品，再按需整理家庭事项和清单。</p><ol><li>每次只答一小组问题，可以连续口述。</li><li>不知道的选填信息可以跳过，也能提前按已答内容生成。</li><li>回答完成后自动生成草稿；核对并确认后才保存。</li></ol><p class="muted small">本次回答和必要收纳资料会发送给所选 AI 服务，可能产生用量。不会自动上传整份库存或照片。</p><p v-if="!support?.available||!organizerAvailable" class="action-message" role="status">此安装组件暂不支持完整整理，请更新应用，或使用数据管理中的技能包文件导入。</p><p v-else-if="!connectionReady" class="action-message" role="status">先保存 AI 连接、密钥和模型。返回助手后仍可从这里开始。</p><footer><RouterLink v-if="!support?.available||!organizerAvailable" class="button secondary" to="/settings?section=data" @click="closeOrganizer">技能包与文件导入</RouterLink><RouterLink v-else-if="!connectionReady" class="button primary" to="/settings?section=ai" @click="startOpen=false">设置 AI 连接</RouterLink><template v-else><button v-if="resumable" class="button secondary" :disabled="busy||!!pending" @click="beginOrganizer(true)">继续上次整理</button><button class="button primary" :disabled="busy||!!pending" @click="beginOrganizer()">{{resumable?'开始新的整理':'确认开始问答'}}</button></template><button v-if="support?.available" class="button secondary" :disabled="busy||!!pending" @click="closeOrganizer();fresh('setup')">只建收纳位置</button><button class="button secondary" :disabled="busy" @click="closeOrganizer">暂不开始</button></footer></div></Modal></Transition>
 </section>
 <Transition name="panel"><Modal v-if="conversationMenu" :title="conversationMenu.title||'新对话'" @close="conversationMenu=undefined">
  <footer><button type="button" class="button danger-quiet" :disabled="busy||ai.deletionBlocked(conversationMenu)" @click="removeConversation(conversationMenu)"><Trash2 :size="17" aria-hidden="true"/>删除对话</button></footer>
 </Modal></Transition>
 <Transition name="panel"><Modal v-if="historyMenu" title="管理聊天记录" @close="historyMenu=false">
  <footer><button type="button" class="button danger-quiet" :disabled="!canClearHistory" @click="clear"><Trash2 :size="17" aria-hidden="true"/>清空聊天记录</button></footer>
 </Modal></Transition>
</template>

<style scoped>
.ai-query-shortcuts{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}.ai-query-shortcuts>button{border:1px solid var(--line);border-radius:7px;background:var(--surface);color:var(--green);padding:8px 12px;min-height:44px;font-size:12px}.ai-query-shortcuts>button:hover{background:var(--green-soft)}.ai-query-answer{margin-top:14px;padding:2px 0}.ai-query-answer-incomplete,.ai-query-old-record{font-size:12px;line-height:1.8;color:var(--amber);padding:8px 0;margin:0}.ai-query-answer-text{white-space:pre-wrap;overflow-wrap:anywhere}

.ai-mode-nav{display:flex;gap:8px;margin:0 0 20px;flex-wrap:wrap}.ai-mode-nav>a{display:flex;align-items:center;justify-content:center;min-height:48px;padding:10px 18px;text-decoration:none;font-size:14px;border:1px solid var(--line);border-radius:8px;color:var(--muted);background:var(--surface)}.ai-mode-nav>a.selected{background:var(--green-soft);border-color:var(--green);color:var(--green-dark);font-weight:600}.ai-mode-nav>a:hover{background:var(--surface-muted)}.ai-setup-saved-metadata{list-style:none;padding:0;margin:14px 0;font-size:13px;line-height:1.9}.ai-setup-saved-metadata>li{padding:6px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}.ai-setup-page .ai-receipt-actions{display:flex;gap:8px;flex-wrap:wrap}.ai-setup-page .ai-receipt-actions>p{width:100%}

.ai-pending{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;padding:16px;margin-bottom:18px;background:var(--amber-soft);border:1px solid var(--line-strong);border-radius:10px;color:var(--amber)}.ai-pending>p{margin:0;font-size:13px;line-height:1.8;flex:1;min-width:180px}.ai-pending>.button{min-height:48px}

.ai-daily-page{max-width:1180px!important;margin:0 auto}.ai-page-top{display:flex;align-items:center;justify-content:space-between;gap:24px;margin-bottom:22px}.ai-page-intro{display:flex;align-items:center;gap:14px;min-width:0}.ai-page-symbol,.ai-empty-symbol{display:grid;place-items:center;flex-shrink:0;color:var(--green);background:var(--green-soft);border-radius:12px;width:48px;height:48px}.ai-page-intro h2{font-size:20px;margin:0 0 4px}.ai-page-intro p{font-size:13px;color:var(--muted);margin:0;line-height:1.8}.ai-page-actions{display:flex;gap:8px;flex-shrink:0}.ai-availability{display:flex;align-items:flex-start;gap:14px;padding:24px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface);margin-bottom:20px}.ai-availability>svg{color:var(--green);flex-shrink:0;margin-top:4px}.ai-availability h3{font-size:17px;margin:0 0 8px}.ai-availability p{font-size:14px;color:var(--muted);line-height:1.8}.ai-workspace{display:grid;grid-template-columns:210px minmax(0,1fr);border:1px solid var(--line);border-radius:var(--radius);background:var(--surface);overflow:hidden}.ai-history{min-width:0;padding:16px 14px;background:var(--surface-muted);border-right:1px solid var(--line)}.ai-history-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px}.ai-history-heading h3{font-size:14px;margin:0}.ai-history-list{list-style:none;padding:0;margin:0}.ai-history-list li{margin:4px 0}.ai-history-list button{display:flex;align-items:center;gap:8px;width:100%;min-height:48px;padding:12px 10px;text-align:left;border:1px solid transparent;border-radius:8px;font-size:13px;color:var(--muted);background:transparent}.ai-history-list button>svg{flex-shrink:0}.ai-history-list button>span{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.ai-history-list button:hover:not(:disabled){background:var(--green-soft)}.ai-history-list button[aria-current=true]{background:var(--surface);color:var(--green-dark);border-color:var(--line)}.ai-history-list button:disabled{cursor:not-allowed;opacity:.65}.ai-history-note{font-size:12px;line-height:1.9;color:var(--muted);margin:24px 8px 4px}.ai-history-choice{display:none}.ai-chat{min-width:0}.ai-connection{display:flex;align-items:center;gap:9px;padding:14px 24px;border-bottom:1px solid var(--line);font-size:12px;color:var(--muted);overflow-wrap:anywhere}.ai-connection>span:nth-child(2){min-width:0}.ai-connection strong{font-weight:600;color:var(--ink)}.ai-model{margin-left:12px;overflow-wrap:anywhere}.ai-transcript{max-height:65vh;min-height:280px;overflow-y:auto;padding:24px;scroll-padding:20px;overscroll-behavior:contain}.ai-empty{padding:20px 0 12px;max-width:570px;margin:auto}.ai-empty-symbol{margin-bottom:20px;width:56px;height:56px}.ai-empty h3{font-size:22px;line-height:1.5;margin:0 0 10px}.ai-empty>p{color:var(--muted);font-size:14px;line-height:1.8}.ai-example{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;text-align:left;width:100%;margin:20px 0;padding:16px 18px;border:1px solid var(--line-strong);border-radius:10px;background:var(--surface-muted);color:var(--ink);line-height:1.8}.ai-example:hover:not(:disabled){border-color:var(--green);background:var(--green-soft)}.ai-example>span{font-size:12px;color:var(--muted)}.ai-example>strong{grid-row:2;font-size:14px;font-weight:500}.ai-example>svg{grid-column:2;grid-row:1 / 3;align-self:center;color:var(--green)}.ai-empty .ai-empty-note{font-size:12px;margin-bottom:0}.ai-message{margin:0 0 24px;min-width:0}.ai-message[data-role=user]{margin-left:12%;padding:14px 18px;background:var(--surface-muted);border-radius:12px 12px 3px 12px}.ai-speaker{color:var(--muted);font-size:12px;line-height:1.6;margin:0 0 6px}.ai-message-text{margin:0;line-height:1.85;white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px}.ai-receipt{border:1px solid var(--line-strong);border-radius:10px;padding:18px;overflow-wrap:anywhere}.ai-receipt-heading{display:flex;align-items:center;flex-wrap:wrap;gap:8px;color:var(--green-dark);font-size:15px}.ai-receipt-heading small{color:var(--muted);font-size:11px;margin-left:auto;font-weight:400}.ai-receipt-items{padding:0;margin:14px 0;list-style:none}.ai-receipt-items>li{position:relative;padding:12px 0;border-top:1px solid var(--line)}.ai-receipt-items>li>div{display:flex;justify-content:space-between;align-items:baseline;gap:12px;font-size:15px}.ai-receipt-items>li>div>span{flex-shrink:0;font-variant-numeric:tabular-nums;font-weight:600}.ai-receipt-items p{display:flex;align-items:center;flex-wrap:wrap;gap:5px;margin:7px 0 0;color:var(--muted);font-size:12px;line-height:1.8}.ai-receipt-items p>svg{flex-shrink:0}.ai-receipt-items a{display:inline-flex;align-items:center;gap:5px;min-height:44px;font-size:13px;color:var(--green);text-underline-offset:3px}.ai-receipt-items .ai-saved-dates{gap:12px}.ai-receipt-note{font-size:13px;line-height:1.8;margin:12px 0;color:var(--muted)}.ai-receipt-actions{padding-top:12px;border-top:1px solid var(--line)}.ai-receipt-actions>p{font-size:12px;color:var(--muted);margin:0;line-height:1.8}.ai-receipt-warnings{margin:12px 0;color:var(--amber);font-size:13px;line-height:1.8}.ai-receipt-warnings>summary{cursor:pointer;min-height:44px;display:flex;align-items:center}.ai-receipt-warnings ul{padding-left:20px;margin:0 0 12px}.ai-transcript-end{height:1px}.ai-composer{padding:18px 24px 20px;border-top:1px solid var(--line);background:var(--surface)}.ai-composer>label{display:block;font-size:13px;font-weight:600;margin-bottom:9px}.ai-composer textarea{display:block;resize:vertical;width:100%;min-height:96px;max-height:240px;padding:12px 14px;font-size:15px;line-height:1.8}.ai-composer textarea:disabled{background:var(--surface-muted)}.ai-composer-actions{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-top:12px}.ai-composer-actions>p{font-size:12px;color:var(--muted);line-height:1.8;margin:0}.ai-composer-actions>p>span{display:block;font-size:11px}.ai-composer-actions>.button{flex-shrink:0;min-width:88px;min-height:48px}.ai-status{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px;padding:12px 24px;margin:0}.ai-error{display:flex;align-items:center;flex-wrap:wrap;gap:12px}.ai-error>span{flex:1;min-width:180px}.ai-error>svg{flex-shrink:0}.ai-notice{padding:12px 16px;background:var(--green-soft);color:var(--green-dark);border-radius:8px;font-size:13px;line-height:1.8;overflow-wrap:anywhere}
@media(max-width:1050px){.ai-page-top{align-items:flex-start;flex-direction:column;gap:16px}.ai-workspace{grid-template-columns:180px minmax(0,1fr)}}
@media(max-width:700px){.ai-page-intro{align-items:flex-start}.ai-page-intro h2{font-size:18px}.ai-page-intro p{font-size:13px}.ai-page-actions{width:100%;flex-wrap:wrap}.ai-page-actions>.button{flex:1;min-height:48px}.ai-workspace{display:block}.ai-history{padding:12px 16px;border-right:0;border-bottom:1px solid var(--line)}.ai-history-heading{margin:0 0 6px}.ai-history-heading>.icon-button{width:48px;height:48px}.ai-history-choice{display:grid;gap:4px;margin:0;font-size:12px}.ai-history-choice select{width:100%;min-width:0;min-height:48px;padding:10px 12px;font-size:14px}.ai-history-list,.ai-history-note{display:none}.ai-connection{padding:12px 16px;align-items:flex-start}.ai-connection .activity-dot{margin-top:7px}.ai-model{display:block;margin-left:0;margin-top:3px;line-height:1.7}.ai-transcript{padding:18px 16px;min-height:240px;max-height:none;overflow:visible}.ai-empty{padding:2px 0}.ai-empty-symbol{display:none}.ai-empty h3{margin-bottom:8px}.ai-empty>p{font-size:13px;margin-bottom:10px}.ai-empty .ai-example{margin:12px 0;padding:12px 14px}.ai-empty .ai-empty-note{display:none}.ai-empty h3{font-size:20px}.ai-message[data-role=user]{margin-left:5%;padding:12px 14px}.ai-receipt{padding:14px}.ai-receipt-heading small{width:100%;margin-left:27px}.ai-receipt-items a{min-height:48px}.ai-composer{padding:16px 16px max(18px,env(safe-area-inset-bottom))}.ai-composer-actions{align-items:flex-end;gap:12px}.ai-composer-actions>p>span{display:none}.ai-status{padding:12px 16px}.ai-availability{padding:18px}.ai-availability .button{min-height:48px}}
.ai-assistant-page .ai-history-list li{display:grid;grid-template-columns:minmax(0,1fr) 44px;align-items:center;gap:2px}
.ai-assistant-page .ai-history-list .ai-history-select{min-width:0}
.ai-assistant-page .ai-history-list .ai-history-delete{display:grid;place-items:center;padding:0;width:44px;height:44px;min-height:44px}
.ai-assistant-page .ai-history-list .ai-history-delete:hover:not(:disabled){color:var(--red)}
.ai-assistant-page .ai-history-list .ai-history-delete:focus-visible{outline-offset:-2px}
</style>

<style scoped>
.organizer-flow-hint{flex-shrink:0;margin:10px 28px 0;color:var(--green-dark);font-size:12px;line-height:1.8}.organizer-flow-hint>span{display:block;color:var(--muted)}.organizer-question-actions{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}.organizer-question-actions>.button{min-height:44px;font-size:12px}.organizer-intro{line-height:1.9}.organizer-intro>p{margin-top:0}.organizer-intro ol{padding-left:22px}.organizer-intro footer{display:flex;flex-wrap:wrap;gap:8px;margin-top:20px}.organizer-intro footer>.button{min-height:44px}
@media(max-width:760px){.ai-toolbar-actions>.ai-legacy-setup{display:none}.organizer-flow-hint{margin:7px 14px 0;font-size:11px}.organizer-intro footer>.button{flex:1 1 45%}.organizer-question-actions{gap:6px;margin-bottom:7px}.organizer-question-actions>.button{font-size:11px;padding:6px 8px}}
@media(max-height:550px){.organizer-flow-hint{display:none}.organizer-question-actions{margin-bottom:4px}.organizer-question-actions>.button{min-height:40px}}
</style>

<style scoped>
.assistant-tools{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.assistant-tools .button{min-height:56px;justify-content:flex-start;white-space:normal;text-align:left}@media(max-width:420px){.assistant-tools{grid-template-columns:minmax(0,1fr)}}
.ai-connection-result{padding:10px 14px;background:var(--surface-muted);border-bottom:1px solid var(--line);flex-shrink:0;font-size:12px}.ai-connection-result>div{display:flex;align-items:center;gap:12px}.ai-connection-result>div>button{margin-left:auto;min-height:44px}.ai-connection-result span,.ai-connection-result p{color:var(--muted)}.ai-connection-result p{margin:4px 0;line-height:1.7}.ai-connection-result.is-pass strong{color:var(--green)}.ai-connection-result.is-fail strong{color:var(--red)}
</style>
