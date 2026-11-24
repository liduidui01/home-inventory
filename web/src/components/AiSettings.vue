<script setup lang="ts">
import {computed,nextTick,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {Bot,Layers3,MessageCircle,Plus,Trash2,RefreshCw,ArrowLeft,ArrowRight,Check,Eye,EyeOff,PlugZap,Info,TriangleAlert} from 'lucide-vue-next'
import {onBeforeRouteLeave,onBeforeRouteUpdate,useRoute,useRouter} from 'vue-router'
import AiHabitProfile from './AiHabitProfile.vue'
import AppSelect from './AppSelect.vue'
import {useAiConnectionTest} from '../ai/connection-test'
import {pauseInsights,markInsightConnectionTested,invalidateInsightTests,acquireForegroundAi} from '../ai/insights'
import AiGuide from './AiGuide.vue'
import SettingsDisclosure from './SettingsDisclosure.vue'
import {aiCommand,getAiSupport} from '../ai/native'
import {AI_PRESETS,canKeepAiKey,createAiProfile,draftAiProfile,fixedAiConnectionNames,normalizeAiBaseUrl,normalizeAiConfig,parseAiModels,prepareAiConfig,AI_RELAY_PRESETS,AI_PROTOCOL_LABELS,aiRequestUrl,inferredRelayPreset,preferredInitialModel,suggestAiBaseUrl} from '../ai/config'
import {AiError,aiMessage} from '../ai/errors'
import {AI_MODEL_RECOMMENDATIONS,AI_MODELS_VERIFIED_AT,aiModelChoices,aiReasoningOptions,effectiveAiVendor,normalizeAiReasoning} from '../ai/models'
import type {AiConfig,AiModel,AiProfileDraft,AiProvider,AiRawResponse,AiSupport,AiProtocol} from '../ai/types'
import {confirmAction} from '../lib/confirm'
import {useSuccessMessage} from '../lib/feedback'
const emit=defineEmits<{busy:[value:boolean]}>()
const addServices=['deepseek','openai','custom'] as const
const serviceLabel={deepseek:'DeepSeek 官方',openai:'ChatGPT（OpenAI API）',custom:'自定义中转站'}
const busy=ref(false),support=ref<AiSupport>(),loaded=ref(false),profiles=ref<AiProfileDraft[]>([]),activeId=ref<string|null>(null),editingId=ref(''),saved=ref<AiConfig>(),error=ref(''),message=useSuccessMessage(),models=ref<AiModel[]>([]),modelNotice=ref('')
watch(busy,(value,_,cleanup)=>{if(value)cleanup(acquireForegroundAi())},{flush:'sync'})
let closed=false,savedSignature=''
const insightsRouter=useRouter()
const route=useRoute(),mobileDetail=ref(false),keyVisible=ref(false),presetChoice=ref<Record<string,string>>({}),protocolConfirmed=ref<Record<string,boolean>>({}),tested=ref<{id:string;signature:string}|null>(null)
const connectionTester=useAiConnectionTest()
const {result:connectionTest,controller:testing,elapsed:testElapsed,label:testLabel}=connectionTester
const testButton=ref<HTMLButtonElement>()
const keyField=ref<HTMLInputElement>(),replaceKeyButton=ref<HTMLButtonElement>()
const profileTab=computed(()=>route.query.ai==='habits')
function clearTest(){tested.value=null;connectionTester.clear()}
async function selectAiTab(value:string){if(!busy.value)await insightsRouter.push({query:{...route.query,ai:value}})}
const supportsV3=computed(()=>support.value?.capabilities?.features?.includes('relay_v3')??false)
const requestedUrl=computed(()=>{try{return selected.value?aiRequestUrl(selected.value):''}catch{return ''}})
const suggestion=computed(()=>selected.value?suggestAiBaseUrl(selected.value.base_url,selected.value.protocol):null)
const presetInfo=computed(()=>AI_RELAY_PRESETS.find(p=>p.id===presetChoice.value[selected.value?.id??'']))
const codexRelay=computed(()=>{
 const profile=selected.value
 if(!profile||!['custom','openai'].includes(profile.provider))return false
 const preset=inferredRelayPreset(profile)?.id
 return preset==='hx-gpt'||preset==='gptch-gpt'
})
const canUseHxChat=computed(()=>selected.value&&codexRelay.value&&inferredRelayPreset(selected.value)?.id==='hx-gpt'&&
 connectionTest.value?.state==='fail'&&['provider_rejected_request','endpoint_or_model_not_found','model_not_found','stream_unsupported','invalid_response'].includes(connectionTest.value.code??''))
const simpleService=computed(()=>{
 const p=selected.value
 if(!p)return false
 return ['hx-chat','hx-gpt','gptch-gpt','gptch-deepseek'].includes(presetInfo.value?.id??'')||p.provider==='openai'||p.provider==='deepseek'
})
const testedCurrent=computed(()=>!!selected.value&&!dirty.value&&tested.value?.id===selected.value.id&&tested.value.signature===JSON.stringify(selected.value))
const protocolHelp=computed(()=>selected.value?{responses:'教程写 wire_api="responses" 或 /v1/responses 时选择。',chat_completions:'教程写 OpenAI 兼容聊天或 /chat/completions 时选择。',anthropic_messages:'教程写 ANTHROPIC_BASE_URL、Anthropic Messages 或 /v1/messages 时选择。'}[selected.value.protocol]:'')

const selected=computed(()=>profiles.value.find(p=>p.id===editingId.value))
const fixedNames=computed(()=>fixedAiConnectionNames(saved.value?.profiles??[]))
const fixedName=computed(()=>fixedNames.value.get(editingId.value))
const displayedProfiles=computed(()=>{
 const profilesById=new Map(profiles.value.map(profile=>[profile.id,profile]))
 const builtIn=[...fixedNames.value.keys()].flatMap(id=>profilesById.get(id)??[])
 return [...builtIn,...profiles.value.filter(profile=>!fixedNames.value.has(profile.id))]
})
const modelChoices=computed(()=>aiModelChoices(models.value,selected.value?.model))
const serviceChoice=computed(()=>selected.value?(presetChoice.value[selected.value.id]??selected.value.provider):'')
const serviceOptions=computed(()=>{
 const options:{value:string;label:string;disabled?:boolean}[]=[{value:'',label:'选择服务',disabled:true},...addServices.map(service=>({value:service,label:serviceLabel[service]}))]
 if(selected.value&&serviceChoice.value&&!addServices.some(service=>service===serviceChoice.value)){
  options.splice(1,0,{value:serviceChoice.value,label:presetInfo.value?.label??AI_PRESETS[selected.value.provider].label})
 }
 return options
})
const protocolOptions=computed(()=>[
 {value:'',label:'按服务文档明确选择',disabled:true},
 {value:'responses',label:'Responses',disabled:selected.value?.provider==='qwen'},
 {value:'chat_completions',label:'Chat Completions'},
 ...(supportsV3.value?[{value:'anthropic_messages',label:'Anthropic Messages',disabled:selected.value?.provider==='qwen'}]:[]),
])
const supportsV2=computed(()=>support.value?.capabilities?.version===2&&support.value.capabilities.features?.includes('reasoning'))
const reasoningOptions=computed(()=>selected.value?aiReasoningOptions(selected.value):[])
const reasoningChoice=computed({get(){const r=selected.value?.reasoning;return r?.mode==='effort'?'effort:'+r.effort:r?.mode??'default'},set(value:string){if(selected.value)selected.value.reasoning=value.startsWith('effort:')?{mode:'effort',effort:value.slice(7)}:{mode:value as 'default'|'off'|'on'}}})
const configurable=computed(()=>!!support.value?.available&&loaded.value)
const signature=()=>JSON.stringify({active:activeId.value,profiles:profiles.value.map(({api_key:_secret,...fields})=>fields)})
const dirty=computed(()=>loaded.value&&(signature()!==savedSignature||profiles.value.some(p=>p.key_action==='replace'&&p.api_key.length>0)))
const canFetchModels=computed(()=>{
 const p=selected.value,old=saved.value?.profiles.find(x=>x.id===p?.id)
 if(!p||!old?.has_key||p.key_action!=='keep'||!support.value?.capabilities?.actions.includes('models.list'))return false
 try{return normalizeAiBaseUrl(p.base_url)===old.base_url&&p.provider===old.provider&&p.protocol===old.protocol&&(p.auth_type??'bearer')===(old.auth_type??'bearer')&&(p.model_catalog_mode??'standard')===(old.model_catalog_mode??'standard')}catch{return false}
})
watch(busy,value=>emit('busy',value),{flush:'sync'})
watch(editingId,()=>{models.value=selected.value?.model_catalog??[];modelNotice.value='';error.value='';keyVisible.value=false})
watch(()=>selected.value?.key_action,value=>{if(value!=='replace'&&selected.value)selected.value.api_key=''})
watch(()=>[selected.value?.id,selected.value?.base_url,selected.value?.provider,selected.value?.protocol,selected.value?.auth_type,selected.value?.model_catalog_mode],(next,old)=>{
 if(next[0]!==old?.[0]||next.slice(1).every((v,i)=>v===old?.[i+1]))return
 if(selected.value){selected.value.model_catalog=[];selected.value.models_fetched_at=null}models.value=[]
})
watch(()=>[selected.value?.model,selected.value?.protocol,selected.value?.provider,selected.value?.capability_provider],()=>{
 const p=selected.value;if(!p)return
 try{normalizeAiReasoning(p.reasoning,p)}catch{p.reasoning={mode:'default'}}
})
function adopt(config:AiConfig){
 clearTest()
 const previous=editingId.value
 for(const p of profiles.value)p.api_key=''
 saved.value=config;profiles.value=config.profiles.map(draftAiProfile);activeId.value=config.active_profile_id
 editingId.value=config.profiles.some(p=>p.id===previous)?previous:config.active_profile_id||''
 models.value=selected.value?.model_catalog??[];modelNotice.value='';loaded.value=true;savedSignature=signature()
 protocolConfirmed.value=Object.fromEntries(config.profiles.map(p=>[p.id,true]))
 presetChoice.value=Object.fromEntries(config.profiles.map(p=>[p.id,inferredRelayPreset(p)?.id??p.provider]))
 keyVisible.value=false
}
watch(()=>[signature(),editingId.value,...profiles.value.map(p=>p.api_key)],()=>clearTest(),{flush:'sync'})
async function refresh(){
 if(busy.value)return
 if(dirty.value&&!await confirmAction({title:'重新读取 AI 配置',message:'当前尚未保存的连接修改将被放弃。',confirmText:'重新读取'}))return
 busy.value=true;error.value='';message.value=''
 try{
  const available=await getAiSupport();if(closed)return;support.value=available
  if(!available.available){loaded.value=false;return}
  const config=normalizeAiConfig(await aiCommand('config.get'));if(!closed)adopt(config)
 }catch(e){if(!closed)error.value=aiMessage(e)}finally{busy.value=false}
}
async function discardEdits(){
 if(!dirty.value)return true
 if(!await confirmAction({title:'放弃尚未保存的 AI 配置？',message:'当前未保存的连接修改将被放弃，已保存密钥与家庭物品保留。',confirmText:'放弃修改',danger:true}))return false
 if(saved.value)adopt(saved.value)
 return true
}
async function chooseProfile(id:string){if(busy.value||!await discardEdits())return;editingId.value=id;mobileDetail.value=true}
async function addProfile(){
 if(!configurable.value||busy.value||profiles.value.length>=50||!await discardEdits())return
 const p=createAiProfile('custom');p.name='新的 AI 连接';p.auth_type='bearer';p.model_catalog_mode='standard'
 profiles.value.push(p);editingId.value=p.id;mobileDetail.value=true;presetChoice.value[p.id]='';protocolConfirmed.value[p.id]=false;if(!activeId.value)activeId.value=p.id
}
function preset(value:string){
 const p=selected.value
 if(!p)return
 const previous={base_url:p.base_url,provider:p.provider,protocol:p.protocol,auth_type:p.auth_type}
 presetChoice.value[p.id]=value
 const relay=AI_RELAY_PRESETS.find(r=>r.id===value)
 if(relay){p.provider='custom';p.base_url=relay.base_url;p.protocol=relay.protocol;p.auth_type='bearer';p.model_catalog_mode=relay.model_catalog_mode;p.name=relay.label;protocolConfirmed.value[p.id]=true}
 else if(Object.prototype.hasOwnProperty.call(AI_PRESETS,value)){
  const provider=value as AiProvider;p.name=AI_PRESETS[provider].label;p.provider=provider;p.base_url=AI_PRESETS[provider].base_url;p.protocol=AI_PRESETS[provider].protocol;p.auth_type='bearer';p.model_catalog_mode='standard';protocolConfirmed.value[p.id]=provider!=='custom'
 }
 if(!canKeepAiKey(previous,p)){p.api_key='';p.key_action='replace';p.model=''}
 p.capability_provider=['hx-chat','hx-gpt','gptch-gpt'].includes(relay?.id??'')?'openai':null
 p.reasoning={mode:'default'};p.model_catalog=[];p.models_fetched_at=null
 models.value=[];modelNotice.value=''
}
function selectProtocol(choice:string){const p=selected.value;if(!p)return;const value=choice as AiProtocol;if(!Object.prototype.hasOwnProperty.call(AI_PROTOCOL_LABELS,value))return;p.protocol=value;protocolConfirmed.value[p.id]=true;if(value!=='anthropic_messages')p.auth_type='bearer'}
function applySuggestion(){const correction=suggestion.value,p=selected.value;if(p&&correction){p.base_url=correction.base_url;p.protocol=correction.protocol;protocolConfirmed.value[p.id]=true;if(p.protocol!=='anthropic_messages')p.auth_type='bearer'}}
async function backToConnections(){if(busy.value||!await discardEdits())return;mobileDetail.value=false}
async function saveAndFetch(){if(await save())await fetchModels()}
async function editFixedKey(){
 if(!selected.value||!fixedName.value||busy.value)return
 selected.value.key_action='replace';message.value=''
 await nextTick();keyField.value?.focus()
}
async function cancelFixedKey(){
 if(!selected.value||!fixedName.value||busy.value)return
 selected.value.api_key='';selected.value.key_action='keep';error.value='';keyVisible.value=false
 await nextTick();replaceKeyButton.value?.focus()
}
async function saveSettings(){
 if(fixedName.value){
  if(selected.value?.key_action!=='replace'||!selected.value.api_key.trim()||!await save())return
  message.value='密钥已保存。'
  await nextTick();replaceKeyButton.value?.focus()
 }else if(selected.value?.key_action==='replace')await saveAndFetch()
 else await save()
}
async function testConnection(){
 const p=selected.value,stored=saved.value?.profiles.find(value=>value.id===p?.id)
 if(!p||!stored||busy.value||dirty.value||!p.has_key||!p.model)return
 busy.value=true;error.value='';message.value='';tested.value=null
 const signature=JSON.stringify(p)
 try{if(await connectionTester.run(stored,signature)&&!closed&&selected.value?.id===p.id&&signature===JSON.stringify(selected.value)){tested.value={id:p.id,signature};void markInsightConnectionTested(stored).catch(()=>{})}}finally{busy.value=false}
}
async function useHxChat(){
 const p=selected.value
 if(!p||busy.value||dirty.value||!canUseHxChat.value)return
 p.protocol='chat_completions'
 p.model_catalog_mode='standard'
 p.model_catalog=[]
 p.models_fetched_at=null
 presetChoice.value[p.id]='hx-chat'
 if(await save()){
  message.value='已切换到 HX 的 Chat Completions。可在 AI 助手中测试连接。'
  await nextTick()
  const focusTarget=replaceKeyButton.value??testButton.value
  focusTarget?.focus()
 }
}

function dismissDetail(event:Event){if(route.query.section==='ai'&&!profileTab.value&&mobileDetail.value&&window.innerWidth<=760&&!document.querySelector('dialog[open]')){event.preventDefault();void backToConnections()}}
onBeforeRouteLeave(async()=>!busy.value&&await discardEdits())
onBeforeRouteUpdate(async(to,from)=>to.query.section===from.query.section&&to.query.ai===from.query.ai||(!busy.value&&await discardEdits()))
async function removeProfile(){
 const p=selected.value;if(!p||busy.value)return
 if(!await confirmAction({title:'移除此 AI 连接',message:'保存配置后将移除此连接及其本机密钥，已登记的家庭物品保留。',confirmText:'移除连接',danger:true}))return
 p.api_key='';profiles.value=profiles.value.filter(x=>x.id!==p.id)
 if(activeId.value===p.id)activeId.value=profiles.value[0]?.id||null
 editingId.value=profiles.value[0]?.id||''
}
async function save(){
 if(!configurable.value||busy.value)return false
 error.value='';message.value=''
 let body
 try{
  if(profiles.value.some(p=>!protocolConfirmed.value[p.id]))throw new AiError('invalid_configuration','请先选择站点与令牌用途，或明确选择自定义接口类型。')
  const drafts=profiles.value.map(p=>p.key_action==='keep'?p:{...p,model_catalog:[],models_fetched_at:null})
  body=prepareAiConfig(drafts,activeId.value,supportsV3.value?3:supportsV2.value?2:1)
  for(const p of body.profiles){
   const old=saved.value?.profiles.find(x=>x.id===p.id)
   if(old?.has_key&&p.key_action==='keep'&&!canKeepAiKey(old,p))
    throw new AiError('invalid_configuration','服务地址、协议或鉴权已更改，请为这条连接填写密钥。')
  }
 }catch(e){error.value=aiMessage(e);return false}
 busy.value=true
 try{
  await invalidateInsightTests()
  const config=normalizeAiConfig(await aiCommand('config.save',body));if(closed)return
  if(config.active_profile_id!==body.active_profile_id||config.profiles.length!==body.profiles.length||body.profiles.some(p=>{const reply=config.profiles.find(x=>x.id===p.id);return !reply||reply.name!==p.name||reply.base_url!==p.base_url||reply.provider!==p.provider||reply.protocol!==p.protocol||reply.model!==p.model||reply.compatibility_mode!==p.compatibility_mode||(p.key_action==='replace'&&!reply.has_key)||(p.key_action==='clear'&&reply.has_key)||(p.key_action==='keep'&&reply.has_key!==(saved.value?.profiles.find(x=>x.id===p.id)?.has_key??false))}))throw new AiError('invalid_native_response')
  if(body.version>=2&&(config.version!==body.version||body.profiles.some(p=>{const reply=config.profiles.find(x=>x.id===p.id)!;return JSON.stringify(p.reasoning)!==JSON.stringify(reply.reasoning)||p.capability_provider!==reply.capability_provider||JSON.stringify(p.model_catalog)!==JSON.stringify(reply.model_catalog)||p.models_fetched_at!==reply.models_fetched_at})))throw new AiError('invalid_native_response')
  if(body.version===3&&body.profiles.some(p=>{const r=config.profiles.find(x=>x.id===p.id);return r?.auth_type!==p.auth_type||r?.model_catalog_mode!==p.model_catalog_mode}))throw new AiError('invalid_native_response')
  adopt(config);message.value='AI 连接配置已保存。';return true
 }catch(e){if(!closed)error.value=aiMessage(e);return false}finally{busy.value=false}
}
async function fetchModels(){
 const p=selected.value;if(!p||busy.value||!canFetchModels.value)return
 const eligibleForInitialSelection=!dirty.value
 let initialModel:string|undefined
 busy.value=true;error.value='';modelNotice.value='';message.value=''
 try{
  await pauseInsights()
  const result=await aiCommand<AiRawResponse&{config?:unknown}>('models.list',{profile_id:p.id})
  const list=parseAiModels(result.response);if(closed)return
  if(result.config!==undefined){
   const config=normalizeAiConfig(result.config),cached=config.profiles.find(x=>x.id===p.id)
   if(!cached||cached.base_url!==normalizeAiBaseUrl(p.base_url)||cached.protocol!==p.protocol||cached.provider!==p.provider||JSON.stringify(cached.model_catalog)!==JSON.stringify(list))throw new AiError('invalid_configuration','连接配置已变化，请重新读取后获取模型。')
   p.model_catalog=cached.model_catalog;p.models_fetched_at=cached.models_fetched_at
   const prior=saved.value?.profiles.find(x=>x.id===p.id)
   if(prior){prior.model_catalog=cached.model_catalog;prior.models_fetched_at=cached.models_fetched_at}
   const baseline=JSON.parse(savedSignature),entry=baseline.profiles.find((x:{id:string})=>x.id===p.id)
   if(entry){entry.model_catalog=cached.model_catalog;entry.models_fetched_at=cached.models_fetched_at;savedSignature=JSON.stringify(baseline)}
  }
  models.value=list
  initialModel=eligibleForInitialSelection?preferredInitialModel(p,list):undefined
  modelNotice.value=list.length?'已获取模型。可以回到助手选择。':'服务没有返回模型，可手动填写模型编号。'
 }catch(e){if(!closed)error.value=aiMessage(e)}finally{busy.value=false}
 if(initialModel&&!closed&&selected.value===p){
  p.model=initialModel
  const list=models.value
  if(await save()){models.value=list;modelNotice.value=`已选用 ${initialModel}。可在助手中随时切换模型。`}
 }
}
function canRecommend(provider:string){return !!selected.value&&supportsV2.value&&effectiveAiVendor(selected.value)===provider&&(provider==='openai'||selected.value.protocol==='chat_completions')}
function recommend(provider:string,id:string){if(!selected.value||!canRecommend(provider))return;selected.value.model=id;selected.value.reasoning={mode:'off'}}
onMounted(()=>{window.addEventListener('household-dismiss-overlay',dismissDetail);void refresh()})
onBeforeUnmount(()=>{closed=true;testing.value?.abort();window.removeEventListener('household-dismiss-overlay',dismissDetail);for(const p of profiles.value)p.api_key='';emit('busy',false)})
</script>
<template>
 <section class="ai-connection-settings" aria-labelledby="ai-settings-title" :aria-busy="busy&&!testing">
  <header class="relay-heading">
   <h2 id="ai-settings-title" tabindex="-1">AI 设置</h2>
   <div class="relay-heading-tools"><AiGuide/><button type="button" class="icon-button" :disabled="busy" aria-label="重新读取 AI 配置" title="重新读取 AI 配置" @click="refresh"><RefreshCw :size="18" aria-hidden="true"/></button></div>
  </header>
  <nav class="ai-settings-tabs" aria-label="AI 设置内容"><button type="button" :aria-current="!profileTab?'page':undefined" :disabled="busy" @click="selectAiTab('connection')">连接配置</button><button type="button" :aria-current="profileTab?'page':undefined" :disabled="busy" @click="selectAiTab('habits')">习惯偏好</button></nav>
  <AiHabitProfile v-if="profileTab" @busy="busy=$event"/>
  <div v-show="!profileTab">
  <p v-if="support&&!support.available" class="ai-availability muted" role="status">{{support.message}}</p>
  <p v-if="error" class="relay-list-error action-message action-error" :class="{'has-form':selected,'has-detail':mobileDetail}" role="alert">{{error}}</p>
  <div v-if="configurable" class="relay-workspace" :class="{'has-detail':mobileDetail}">
   <aside class="relay-connections" aria-label="AI 连接列表">
    <h3 class="relay-list-heading">我的连接</h3>
    <button v-for="p in displayedProfiles" :key="p.id" type="button" class="relay-profile" :class="{'is-selected':p.id===editingId}" :aria-current="p.id===editingId?'true':undefined" :disabled="busy" @click="chooseProfile(p.id)"><span class="relay-avatar" aria-hidden="true"><Layers3 v-if="fixedNames.get(p.id)==='HX'" :size="19"/><MessageCircle v-else-if="fixedNames.get(p.id)==='Cherry'" :size="19"/><Bot v-else :size="19"/></span><span><strong>{{fixedNames.get(p.id)||p.name||'未命名连接'}}</strong><small>{{p.id===activeId?'当前使用 · ':''}}{{p.has_key?'已保存密钥':'尚未设置密钥'}}</small></span></button>
    <div v-if="!profiles.length" class="relay-list-empty"><Bot :size="30" aria-hidden="true"/><h3>连接你的第一个模型</h3><p>密钥保存在本机。先选择你使用的站点，再按提示填写。</p></div>
    <button type="button" class="button secondary relay-add" :disabled="busy||profiles.length>=50" @click="addProfile"><Plus :size="16" aria-hidden="true"/>添加连接</button>
    <p class="muted small relay-local-note">连接和密钥仅保存在当前设备。</p>
   </aside>
   <form v-if="selected" class="ai-config-form relay-detail" :class="{'relay-fixed':fixedName}" @submit.prevent="saveSettings">
    <button type="button" class="relay-back" :disabled="busy" @click="backToConnections"><ArrowLeft :size="18" aria-hidden="true"/>连接列表</button>
    <header class="relay-detail-heading">
     <h3>{{fixedName||selected.name||'新的 AI 连接'}}</h3>
     <span v-if="!fixedName" class="relay-state" :class="{'is-tested':testedCurrent}"><Check v-if="testedCurrent" :size="14" aria-hidden="true"/>{{testedCurrent?'测试通过':dirty?'未保存':selected.has_key&&selected.model?'尚未测试':selected.has_key?'待选模型':'待填密钥'}}</span>
    </header>
    <fieldset class="plain-fieldset" :disabled="busy">
      <label v-if="!fixedName" class="standalone-field"><span>服务</span><AppSelect name="ai-provider" :model-value="serviceChoice" label="服务" :options="serviceOptions" @change="preset"/></label>
     <details v-if="!fixedName" class="relay-address" :open="!simpleService"><SettingsDisclosure><strong>地址与协议</strong><span class="relay-address-label">{{selected.base_url}}</span></SettingsDisclosure><div class="relay-section">
      <label class="standalone-field"><span>连接名称</span><input v-model="selected.name" name="ai-name" maxlength="80" required autocomplete="off" placeholder="方便你区分的名称"/></label>
      <label class="standalone-field"><span>接口类型</span><AppSelect name="ai-protocol" :model-value="protocolConfirmed[selected.id]?selected.protocol:''" label="接口类型" :options="protocolOptions" @change="selectProtocol"/><small class="muted">{{protocolConfirmed[selected.id]?protocolHelp:'看文档中的请求路径判断；同名模型不代表同一种接口。右上角配置指南有对照表。'}}</small></label>
      <label class="standalone-field"><span>API 前缀</span><input v-model="selected.base_url" name="ai-base-url" type="url" required maxlength="2048" autocomplete="off" spellcheck="false" placeholder="https://example.com/v1"/><small class="muted">填写接入文档中的 API 前缀，保留专用路径；不填写登录页或教程网址。</small></label>
      <div v-if="suggestion" class="relay-address-suggestion"><p>{{suggestion.reason}}</p><code>{{suggestion.base_url}}</code><button type="button" class="button secondary" @click="applySuggestion">应用地址建议 · {{AI_PROTOCOL_LABELS[suggestion.protocol]}}</button></div>
      <div v-if="requestedUrl&&protocolConfirmed[selected.id]" class="relay-request-preview"><span>最终请求地址</span><code>{{requestedUrl}}</code></div>
      <p v-if="selected.provider==='qwen'" class="muted small">从百炼控制台复制所属地域与业务空间的完整兼容地址，保留 /compatible-mode/v1。</p>
     </div></details>
     <div class="relay-section relay-key-fields">
      <div v-if="fixedName&&selected.key_action!=='replace'" class="relay-key-status">
       <div><strong>API 密钥</strong><small>{{selected.has_key?'已保存在这台设备':'尚未设置'}}</small></div>
       <button ref="replaceKeyButton" type="button" class="button secondary" @click="editFixedKey">{{selected.has_key?'更换密钥':'填写密钥'}}</button>
      </div>
      <label v-if="!fixedName&&(selected.has_key||!simpleService)" class="standalone-field"><span>密钥处理</span><AppSelect name="ai-key-action" v-model="selected.key_action" label="密钥处理" :options="[{value:'keep',label:selected.has_key?'保留已保存的密钥':'暂不设置密钥'},{value:'replace',label:'填写或替换密钥'},{value:'clear',label:'清除已保存的密钥'}] as const"/></label>
      <div v-if="selected.key_action==='replace'" class="standalone-field">
       <label class="relay-field-label" for="relay-api-key">API 密钥</label>
       <div class="relay-input-action">
        <input id="relay-api-key" ref="keyField" v-model="selected.api_key" name="ai-api-key" :type="keyVisible?'text':'password'" maxlength="8192" autocomplete="new-password" spellcheck="false" autocapitalize="none" placeholder="粘贴新密钥" required/>
        <button type="button" class="icon-button" :aria-label="keyVisible?'隐藏新输入的密钥':'显示新输入的密钥'" @click="keyVisible=!keyVisible"><EyeOff v-if="keyVisible" :size="18" aria-hidden="true"/><Eye v-else :size="18" aria-hidden="true"/></button>
       </div>
      </div>
      <p v-else-if="selected.key_action==='clear'" class="relay-field-note">保存后清除此连接的本机密钥。</p>
      <div v-if="fixedName&&selected.key_action==='replace'" class="ai-save-actions">
       <button type="button" class="button secondary" @click="cancelFixedKey">取消</button>
       <button type="submit" class="button primary" :disabled="!selected.api_key.trim()">保存密钥</button>
      </div>
      <button type="button" v-else-if="selected.key_action==='replace'" class="button primary relay-fetch" :disabled="!protocolConfirmed[selected.id]||!selected.api_key.trim()" @click="saveAndFetch"><RefreshCw :size="16" aria-hidden="true"/>连接并获取模型</button>

     </div>
     <details v-if="fixedName" :key="selected.id" class="relay-address">
      <SettingsDisclosure>地址与协议</SettingsDisclosure>
      <dl class="relay-readonly"><dt>API 地址</dt><dd>{{selected.base_url}}</dd><dt>接口协议</dt><dd>{{AI_PROTOCOL_LABELS[selected.protocol]}}</dd></dl>
     </details>
     <template v-else>
     <div class="relay-section relay-model-fields">
      <div class="standalone-field">
       <label class="relay-field-label" for="relay-model-choice">模型 <small v-if="models.length">{{models.length}} 个可选</small></label>
       <div class="relay-input-action">
        <AppSelect name="ai-model-choice" v-model="selected.model" label="模型" id="relay-model-choice" :title="selected.model" :options="[{value:'',label:'选择模型'},...modelChoices.map(model=>({value:model.id,label:model.name}))]"/>
        <button type="button" class="icon-button" :disabled="!canFetchModels" aria-label="刷新模型" title="刷新模型" @click="fetchModels"><RefreshCw :size="17" aria-hidden="true"/></button>
       </div>
      </div>
      <label v-if="supportsV2" class="standalone-field"><span>推理强度</span><AppSelect name="ai-reasoning" v-model="reasoningChoice" label="推理强度" :options="reasoningOptions"/></label>
      <p v-if="modelNotice" class="relay-field-note" role="status">{{modelNotice}}</p>
      <p v-else-if="selected.has_key&&!models.length" class="relay-field-note">如果服务未提供目录，可在高级设置填写模型编号。</p>
     </div>
     <details class="relay-advanced"><SettingsDisclosure>高级设置</SettingsDisclosure><div class="relay-section"><label class="standalone-field"><span>手填模型编号</span><input v-model="selected.model" name="ai-model" maxlength="200" autocomplete="off" spellcheck="false" placeholder="服务未返回目录时可手填精确模型 ID"/></label>
      <label v-if="supportsV3&&selected.protocol==='anthropic_messages'" class="standalone-field"><span>令牌鉴权方式</span><AppSelect name="ai-auth-type" v-model="selected.auth_type" label="令牌鉴权方式" :options="[{value:'bearer',label:'Bearer（本站中转预设）'},{value:'x_api_key',label:'x-api-key（文档明确要求时）'}] as const"/></label>
      <label v-if="supportsV3" class="standalone-field"><span>模型目录模式</span><AppSelect name="ai-catalog-mode" v-model="selected.model_catalog_mode" label="模型目录模式" :options="[{value:'standard',label:'标准目录'},{value:'codex',label:'Codex 目录（附客户端版本）'}] as const"/></label>
      <label v-if="selected.provider==='custom'&&supportsV2" class="standalone-field"><span>兼容能力模板</span><AppSelect name="ai-capability-provider" v-model="selected.capability_provider" label="兼容能力模板" :options="[{value:null,label:'服务默认（不猜测参数）'},{value:'openai',label:'OpenAI'},{value:'qwen',label:'千问'},{value:'deepseek',label:'DeepSeek'}] as const"/><small class="muted">仅在中转明确支持对应厂商参数时选择。</small></label>
      <label class="ai-check"><input v-model="selected.compatibility_mode" name="ai-compatibility" type="checkbox"/><span>简化兼容模式<small>{{codexRelay?'此预设默认使用 Codex 流式连接。服务要求一次返回完整回复时可开启。':'服务不接受 JSON 格式参数或流式回复时开启。'}}</small></span></label>
      <details class="relay-recommendations"><SettingsDisclosure>日常整理参考模型</SettingsDisclosure><p class="muted small">以账号实际开放为准，参数核验 {{AI_MODELS_VERIFIED_AT}}。</p><div v-for="r in AI_MODEL_RECOMMENDATIONS" :key="r.id"><span>{{r.label}}<code>{{r.id}}</code></span><button class="button secondary" type="button" :disabled="!canRecommend(r.provider)" :aria-label="'选用 '+r.id" @click="recommend(r.provider,r.id)">选用</button><a :href="r.source" target="_blank" rel="noopener noreferrer">官方说明</a></div></details>
      <p v-if="selected.models_fetched_at" class="muted small">目录获取时间：{{new Date(selected.models_fetched_at).toLocaleString()}}</p>
      <button type="button" class="button danger-quiet" @click="removeProfile"><Trash2 :size="16" aria-hidden="true"/>移除此连接</button>
     </div></details>
     <label class="ai-check"><input :key="selected.id" v-model="activeId" :value="selected.id" name="ai-active" type="radio"/><span>设为当前使用的连接</span></label>
     <div class="ai-save-actions">
      <button class="button" :class="dirty?'primary':'secondary'" type="submit" :disabled="!dirty">保存 AI 配置</button>
      <button ref="testButton" class="button" :class="!dirty&&selected.has_key&&selected.model?'primary':'secondary'" type="button" :disabled="dirty||!selected.has_key||!selected.model" @click="testConnection" aria-describedby="relay-test-note"><PlugZap :size="16" aria-hidden="true"/>测试连接</button>
     </div>
     </template>
    </fieldset>
    <p v-if="error" class="relay-field-error" role="alert"><TriangleAlert :size="16" aria-hidden="true"/>{{error}}</p>
    <p v-if="message" class="relay-field-note relay-save-feedback" role="status">{{message}}</p>
    <div v-if="connectionTest" class="relay-test-result" :class="'is-'+connectionTest.state">
     <div class="relay-test-summary" role="status">
      <Check v-if="connectionTest.state==='pass'" :size="17" aria-hidden="true"/>
      <TriangleAlert v-else-if="connectionTest.state==='fail'" :size="17" aria-hidden="true"/>
      <Info v-else :size="17" aria-hidden="true"/>
      <div><strong>{{testLabel}}</strong><span class="relay-test-time" aria-hidden="true">{{testElapsed}}</span><p>{{connectionTest.detail}}</p></div>
     </div>
     <button v-if="testing" type="button" class="button secondary" @click="testing?.abort()">停止测试</button>
     <button v-else-if="canUseHxChat" type="button" class="button secondary" @click="useHxChat">切换到 HX 兼容接口</button>
    </div>
    <footer v-if="!fixedName" class="relay-footer">
     <p id="relay-test-note" class="relay-test-note">测试只发送固定内容，可能消耗少量模型额度。</p>
     <RouterLink v-if="selected.has_key&&!dirty" class="relay-return" to="/assistant">回到 AI 助手<ArrowRight :size="16" aria-hidden="true"/></RouterLink>
    </footer>
   </form>
   <div v-else class="relay-no-selection"><PlugZap :size="28" aria-hidden="true"/><p>添加连接后可在这里测试模型。</p></div>
  </div>
 </div>
 </section>
</template>
<style scoped>
.ai-connection-settings {
 --relay-control: var(--control-height);
 --relay-control-type: .9375rem;
 --relay-field-gap: 16px;
 min-width: 0;
}
.relay-heading, .relay-heading-tools, .relay-detail-heading {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 8px;
}
.relay-heading { margin-bottom: 12px; }
.relay-heading h2 { margin: 0; font-size: 1.375rem; line-height: 1.3; }
.ai-settings-tabs {
 display: flex;
 gap: 6px;
 margin-bottom: 16px;
 border-bottom: 1px solid var(--line);
 padding-bottom: 8px;
}
.ai-settings-tabs button {
 min-height: var(--relay-control);
 padding: 6px 14px;
 border: 0;
 border-radius: var(--control-radius);
 background: transparent;
 color: var(--muted);
 font-size: .875rem;
}
.ai-settings-tabs button[aria-current='page'] {
 color: var(--green-dark);
 background: var(--green-soft);
 font-weight: 600;
}
.relay-workspace {
 display: grid;
 grid-template-columns: minmax(148px, 188px) minmax(0, 1fr);
 border: 1px solid var(--line);
 border-radius: var(--radius);
 background: var(--surface);
}
.relay-connections {
 padding: 16px 12px;
 border-inline-end: 1px solid var(--line);
 background: var(--canvas);
 border-radius: calc(var(--radius) - 1px) 0 0 calc(var(--radius) - 1px);
}
.relay-list-heading { margin: 0 8px 10px; font-size: .875rem; font-weight: 650; }
.relay-profile {
 display: flex;
 align-items: center;
 gap: 8px;
 width: 100%;
 min-height: 58px;
 padding: 8px;
 border: 1px solid transparent;
 border-radius: 12px;
 background: transparent;
 text-align: start;
 color: var(--ink);
}
.relay-profile:hover, .relay-profile.is-selected { background: var(--surface); border-color: var(--line); }
.relay-profile.is-selected { box-shadow: var(--shadow-soft); }
.relay-profile > span:last-child { min-width: 0; }
.relay-profile strong, .relay-profile small { display: block; overflow-wrap: anywhere; }
.relay-profile strong { font-size: .875rem; font-weight: 650; line-height: 1.4; }
.relay-profile small { margin-top: 2px; font-size: .75rem; line-height: 1.45; color: var(--muted); }
.relay-avatar {
 display: grid;
 flex: none;
 place-items: center;
 width: 32px;
 height: 32px;
 border-radius: 9px;
 background: var(--green-soft);
 color: var(--green-dark);
}
.relay-avatar svg { stroke-width: 1.75; }
.relay-add { width: 100%; margin-top: 12px; }
.relay-local-note, .relay-list-empty p { margin: 12px 8px 0; font-size: .8125rem; line-height: 1.55; }
.relay-list-empty { color: var(--muted); padding-top: 6px; }
.relay-list-empty > svg { margin: 0 8px; color: var(--green); }
.relay-list-empty h3 { margin: 8px 8px 0; color: var(--ink); font-size: .9375rem; }
.relay-list-empty p { margin-top: 4px; }
.relay-no-selection { padding: 40px 24px; text-align: center; align-content: center; color: var(--muted); }
.relay-no-selection > svg { color: var(--green); }
.relay-no-selection p { margin: 4px 0 0; font-size: .875rem; }
.relay-detail {
 min-width: 0;
 padding: 20px clamp(16px, 2.3vw, 28px) 16px;
 container-type: inline-size;
}
.relay-detail-heading {
 flex-wrap: wrap;
 column-gap: 12px;
 margin-bottom: 16px;
}
.relay-detail-heading h3 { min-width: 0; margin: 0; overflow-wrap: anywhere; font-size: 1.25rem; line-height: 1.3; }
.relay-state {
 display: inline-flex;
 align-items: center;
 gap: 4px;
 color: var(--muted);
 font-size: .8125rem;
}
.relay-state.is-tested { color: var(--green-dark); }
.relay-detail fieldset { display: grid; gap: var(--relay-field-gap); }
.relay-fixed .relay-key-fields { padding: 14px 16px; border-radius: var(--control-radius); background: var(--surface-muted); }
.relay-key-status { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 12px; }
.relay-key-status strong, .relay-key-status small { display: block; }
.relay-key-status small { margin-top: 2px; color: var(--muted); font-size: .8125rem; }
.relay-fixed .ai-save-actions { justify-content: flex-end; }
.relay-fixed .relay-address { padding-inline: 4px; }
.relay-readonly { display: grid; grid-template-columns: auto minmax(0,1fr); gap: 8px 14px; margin: 0; padding: 4px 0 14px; font-size: .875rem; }
.relay-readonly dt { color: var(--muted); }
.relay-readonly dd { margin: 0; overflow-wrap: anywhere; }
.relay-section { display: grid; align-items: start; gap: var(--relay-field-gap); min-width: 0; }
.relay-model-fields { padding-top: 16px; border-top: 1px solid var(--line); }
.relay-detail .standalone-field { align-content: start; gap: 6px; min-width: 0; }
.relay-detail .standalone-field > span:first-child, .relay-field-label {
 color: var(--ink);
 font-size: .875rem;
 font-weight: 600;
 line-height: 1.4;
}
.relay-field-label small { margin-inline-start: 5px; color: var(--muted); font-size: .75rem; font-weight: 400; }
.relay-detail input:not([type='radio']):not([type='checkbox']), .relay-detail select {
 display: block;
 min-width: 0;
 width: 100%;
 min-height: var(--relay-control);
 padding: 8px 12px;
 border: 1px solid var(--line-strong);
 border-radius: var(--control-radius);
 background: var(--surface);
 color: var(--ink);
 font-family: inherit;
 font-size: var(--relay-control-type);
 font-weight: 400;
 line-height: 1.4;
}
.relay-detail select { text-overflow: ellipsis; padding-inline-end: 6px; }
.relay-input-action { display: flex; align-items: stretch; gap: 6px; min-width: 0; }
.relay-input-action > input, .relay-input-action > select { flex: 1; }
.relay-input-action > .icon-button {
 width: var(--relay-control);
 height: var(--relay-control);
 border: 1px solid var(--line);
 border-radius: var(--control-radius);
}
.relay-section > p, .relay-field-note { margin: 0; }
.relay-field-note, .relay-detail .standalone-field > small { color: var(--muted); font-size: .8125rem; line-height: 1.55; }
.relay-field-note, .relay-request-preview, .relay-address-suggestion { grid-column: 1 / -1; }
.relay-fetch { justify-self: start; }
.relay-address, .relay-advanced { border-block: 1px solid var(--line); min-width: 0; }
.relay-address[open] > .relay-section, .relay-advanced[open] > .relay-section { padding-bottom: 16px; }
.relay-address strong { flex: none; }
.relay-address-label {
 min-width: 0;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 color: var(--muted);
 font-size: .8125rem;
 font-weight: 400;
}
.relay-request-preview, .relay-address-suggestion {
 display: grid;
 gap: 4px;
 padding: 10px 12px;
 border-radius: var(--control-radius);
 background: var(--canvas);
 color: var(--muted);
 font-size: .8125rem;
}
.relay-request-preview code, .relay-address-suggestion code { color: var(--ink); overflow-wrap: anywhere; }
.relay-address-suggestion p { margin: 0; }
.relay-address-suggestion button, .relay-advanced .danger-quiet { justify-self: start; }
.relay-recommendations > div {
 display: flex;
 align-items: center;
 gap: 8px;
 flex-wrap: wrap;
 padding: 8px 0;
 border-bottom: 1px solid var(--line);
 font-size: .8125rem;
}
.relay-recommendations > div > span { flex: 1; min-width: 100px; }
.relay-recommendations code { display: block; color: var(--muted); overflow-wrap: anywhere; }
.relay-recommendations a { color: var(--green-dark); min-height: var(--relay-control); align-content: center; }
.ai-check {
 display: flex;
 align-items: center;
 gap: 10px;
 min-height: var(--relay-control);
 font-size: .875rem;
}
.ai-check input { width: 18px; height: 18px; margin: 0 2px; flex: none; accent-color: var(--green); }
.ai-check small { display: block; color: var(--muted); font-size: .8125rem; }
.relay-detail fieldset > .ai-check { margin-top: -8px; }
.ai-save-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.relay-detail .button { min-height: var(--relay-control); font-size: .875rem; }
.relay-test-result, .relay-field-error {
 display: flex;
 align-items: flex-start;
 gap: 10px;
 margin: 12px 0 0;
 padding: 12px;
 border: 1px solid var(--line);
 border-radius: var(--control-radius);
 background: var(--canvas);
 font-size: .875rem;
 line-height: 1.5;
 overflow-wrap: anywhere;
}
.relay-test-result { justify-content: space-between; align-items: center; flex-wrap: wrap; }
.relay-test-summary { display: flex; align-items: flex-start; gap: 8px; min-width: 0; }
.relay-test-summary > svg, .relay-field-error > svg { flex: none; margin-top: 2px; }
.relay-test-summary p { margin: 3px 0 0; color: var(--ink); }
.relay-test-time { margin-inline-start: 8px; color: var(--muted); font-size: .8125rem; font-variant-numeric: tabular-nums; }
.relay-test-result.is-pass { color: var(--green-dark); background: var(--green-soft); }
.relay-test-result.is-fail, .relay-field-error { color: var(--red); background: var(--red-soft); }
.relay-save-feedback { margin-top: 8px; }
.relay-footer { display: flex; align-items: center; justify-content: space-between; gap: 6px 12px; flex-wrap: wrap; margin-top: 12px; }
.relay-test-note { margin: 0; color: var(--muted); font-size: .8125rem; }
.relay-return { display: inline-flex; align-items: center; gap: 5px; min-height: var(--relay-control); color: var(--green-dark); font-size: .875rem; }
.relay-return:hover { text-decoration: underline; text-underline-offset: 3px; }
.relay-back, .relay-list-error.has-form { display: none; }
.ai-availability { padding: 16px; border-radius: var(--control-radius); background: var(--canvas); }

@container (min-width: 29rem) {
 .relay-model-fields, .relay-address > .relay-section { grid-template-columns: repeat(2,minmax(0,1fr)); }
}
@media (max-width: 760px) {
 .ai-connection-settings { --relay-control: 48px; --relay-control-type: 1rem; }
 .relay-workspace { display: block; border-radius: 14px; }
 .relay-connections { border: 0; border-radius: inherit; }
 .relay-list-error.has-form:not(.has-detail) { display: block; }
 .relay-workspace.has-detail > .relay-connections { display: none; }
 .relay-workspace:not(.has-detail) > .relay-detail, .relay-no-selection { display: none; }
 .relay-detail { padding: 12px 14px 14px; }
 .relay-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: var(--relay-control);
  padding: 0 4px;
  border: 0;
  background: transparent;
  color: var(--green-dark);
  font-size: .875rem;
 }
 .relay-heading h2 { font-size: 1.25rem; }
 .relay-test-result { align-items: start; }
 .ai-save-actions > .button { flex: 1 1 max-content; justify-content: center; }
}
</style>
