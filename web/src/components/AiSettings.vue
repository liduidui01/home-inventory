<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {Bot,Plus,Trash2,RefreshCw,ArrowLeft,Check,Eye,EyeOff,PlugZap} from 'lucide-vue-next'
import {onBeforeRouteLeave,onBeforeRouteUpdate,useRoute,useRouter} from 'vue-router'
import AiHabitProfile from './AiHabitProfile.vue'
import {useAiConnectionTest} from '../ai/connection-test'
import {pauseInsights,markInsightConnectionTested,invalidateInsightTests,foregroundAiBusy} from '../ai/insights'
import AiGuide from './AiGuide.vue'
import {aiCommand,getAiSupport} from '../ai/native'
import {AI_PRESETS,createAiProfile,draftAiProfile,normalizeAiBaseUrl,normalizeAiConfig,parseAiModels,prepareAiConfig,AI_RELAY_PRESETS,AI_PROTOCOL_LABELS,aiRequestUrl,inferredRelayPreset,preferredInitialModel,suggestAiBaseUrl} from '../ai/config'
import {AiError,aiMessage} from '../ai/errors'
import {AI_MODEL_RECOMMENDATIONS,AI_MODELS_VERIFIED_AT,aiReasoningOptions,effectiveAiVendor,getAiModelCapability,normalizeAiReasoning} from '../ai/models'
import type {AiConfig,AiModel,AiProfileDraft,AiProvider,AiRawResponse,AiSupport,AiProtocol} from '../ai/types'
import {confirmAction} from '../lib/confirm'
import {useSuccessMessage} from '../lib/feedback'
const emit=defineEmits<{busy:[value:boolean]}>()
const busy=ref(false),support=ref<AiSupport>(),loaded=ref(false),profiles=ref<AiProfileDraft[]>([]),activeId=ref<string|null>(null),editingId=ref(''),saved=ref<AiConfig>(),error=ref(''),message=useSuccessMessage(),models=ref<AiModel[]>([]),modelNotice=ref('')
watch(busy,value=>{foregroundAiBusy.value=value},{flush:'sync'})
let closed=false,savedSignature=''
const insightsRouter=useRouter()
const route=useRoute(),mobileDetail=ref(false),keyVisible=ref(false),presetChoice=ref<Record<string,string>>({}),protocolConfirmed=ref<Record<string,boolean>>({}),tested=ref<{id:string;signature:string}|null>(null)
const connectionTester=useAiConnectionTest()
const {result:connectionTest,controller:testing,elapsed:testElapsed,label:testLabel}=connectionTester
const profileTab=computed(()=>route.query.ai==='habits')
function clearTest(){tested.value=null;connectionTester.clear()}
async function selectAiTab(value:string){if(!busy.value)await insightsRouter.push({query:{...route.query,ai:value}})}
const supportsV3=computed(()=>support.value?.capabilities?.features?.includes('relay_v3')??false)
const requestedUrl=computed(()=>{try{return selected.value?aiRequestUrl(selected.value):''}catch{return ''}})
const suggestion=computed(()=>selected.value?suggestAiBaseUrl(selected.value.base_url,selected.value.protocol):null)
const presetInfo=computed(()=>AI_RELAY_PRESETS.find(p=>p.id===presetChoice.value[selected.value?.id??'']))
const simpleService=computed(()=>{
 const p=selected.value
 if(!p)return false
 return presetInfo.value?.id==='hx-gpt'||presetInfo.value?.id==='gptch-gpt'||p.provider==='openai'||p.provider==='deepseek'
})
const testedCurrent=computed(()=>!!selected.value&&!dirty.value&&tested.value?.id===selected.value.id&&tested.value.signature===JSON.stringify(selected.value))
const protocolHelp=computed(()=>selected.value?{responses:'教程写 wire_api="responses" 或 /v1/responses 时选择。',chat_completions:'教程写 OpenAI 兼容聊天或 /chat/completions 时选择。',anthropic_messages:'教程写 ANTHROPIC_BASE_URL、Anthropic Messages 或 /v1/messages 时选择。'}[selected.value.protocol]:'')

const selected=computed(()=>profiles.value.find(p=>p.id===editingId.value))
const supportsV2=computed(()=>support.value?.capabilities?.version===2&&support.value.capabilities.features?.includes('reasoning'))
const reasoningOptions=computed(()=>selected.value?aiReasoningOptions(selected.value):[])
const capability=computed(()=>selected.value?getAiModelCapability(selected.value):undefined)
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
function preset(event:Event){
 const p=selected.value,value=(event.target as HTMLSelectElement).value
 if(!p)return
 const previousAddress=p.base_url
 presetChoice.value[p.id]=value
 const relay=AI_RELAY_PRESETS.find(r=>r.id===value)
 if(relay){p.provider='custom';p.base_url=relay.base_url;p.protocol=relay.protocol;p.auth_type='bearer';p.model_catalog_mode=relay.model_catalog_mode;p.name=relay.label;protocolConfirmed.value[p.id]=true}
 else if(Object.prototype.hasOwnProperty.call(AI_PRESETS,value)){
  const provider=value as AiProvider;p.name=AI_PRESETS[provider].label;p.provider=provider;p.base_url=AI_PRESETS[provider].base_url;p.protocol=AI_PRESETS[provider].protocol;p.auth_type='bearer';p.model_catalog_mode='standard';protocolConfirmed.value[p.id]=provider!=='custom'
 }
 if(previousAddress!==p.base_url){p.api_key='';p.key_action='replace';p.model=''}
 p.capability_provider=relay?.id==='hx-gpt'||relay?.id==='gptch-gpt'?'openai':null
 p.reasoning={mode:'default'};p.model_catalog=[];p.models_fetched_at=null
 models.value=[];modelNotice.value=''
}
function selectProtocol(event:Event){const p=selected.value;if(!p)return;const value=(event.target as HTMLSelectElement).value as AiProtocol;if(!Object.prototype.hasOwnProperty.call(AI_PROTOCOL_LABELS,value))return;p.protocol=value;protocolConfirmed.value[p.id]=true;if(value!=='anthropic_messages')p.auth_type='bearer'}
function applySuggestion(){const correction=suggestion.value,p=selected.value;if(p&&correction){p.base_url=correction.base_url;p.protocol=correction.protocol;protocolConfirmed.value[p.id]=true;if(p.protocol!=='anthropic_messages')p.auth_type='bearer'}}
async function backToConnections(){if(busy.value||!await discardEdits())return;mobileDetail.value=false}
async function saveAndFetch(){if(await save())await fetchModels()}
async function testConnection(){
 const p=selected.value,stored=saved.value?.profiles.find(value=>value.id===p?.id)
 if(!p||!stored||busy.value||dirty.value||!p.has_key||!p.model)return
 busy.value=true;error.value='';message.value='';tested.value=null
 const signature=JSON.stringify(p)
 try{if(await connectionTester.run(stored,signature)&&!closed&&selected.value?.id===p.id&&signature===JSON.stringify(selected.value)){tested.value={id:p.id,signature};void markInsightConnectionTested(stored).catch(()=>{})}}finally{busy.value=false}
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
  body=prepareAiConfig(profiles.value,activeId.value,supportsV3.value?3:supportsV2.value?2:1)
  for(const p of body.profiles){
   const old=saved.value?.profiles.find(x=>x.id===p.id)
   if(old?.has_key&&p.key_action==='keep'&&(p.base_url!==old.base_url||p.protocol!==old.protocol||(p.auth_type??'bearer')!==(old.auth_type??'bearer')))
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
  if(await save()){models.value=list;modelNotice.value='已选用 GPT‑6.1 Sol。可在助手中随时切换模型。'}
 }
}
function canRecommend(provider:string){return !!selected.value&&supportsV2.value&&effectiveAiVendor(selected.value)===provider&&(provider==='openai'||selected.value.protocol==='chat_completions')}
function recommend(provider:string,id:string){if(!selected.value||!canRecommend(provider))return;selected.value.model=id;selected.value.reasoning={mode:'off'}}
onMounted(()=>{window.addEventListener('household-dismiss-overlay',dismissDetail);void refresh()})
onBeforeUnmount(()=>{foregroundAiBusy.value=false;closed=true;testing.value?.abort();window.removeEventListener('household-dismiss-overlay',dismissDetail);for(const p of profiles.value)p.api_key='';emit('busy',false)})
</script>
<template>
 <section class="ai-connection-settings" aria-labelledby="ai-settings-title" :aria-busy="busy">
  <header class="relay-heading"><div><span class="relay-eyebrow">只在这台设备使用</span><h2 id="ai-settings-title" tabindex="-1"><PlugZap :size="23" aria-hidden="true"/>AI 设置</h2><p>连接你的模型，让助手记住你的家庭管理习惯。</p></div><div class="relay-heading-tools"><AiGuide/><button type="button" class="icon-button" :disabled="busy" aria-label="重新读取 AI 配置" @click="refresh"><RefreshCw :size="18" aria-hidden="true"/></button></div></header>
  <nav class="ai-settings-tabs" aria-label="AI 设置内容"><button type="button" :aria-current="!profileTab?'page':undefined" :disabled="busy" @click="selectAiTab('connection')">连接配置</button><button type="button" :aria-current="profileTab?'page':undefined" :disabled="busy" @click="selectAiTab('habits')">习惯偏好</button></nav>
  <AiHabitProfile v-if="profileTab" @busy="busy=$event"/>
  <div v-show="!profileTab">
  <p v-if="support&&!support.available" class="ai-availability muted" role="status">{{support.message}}</p>
  <p v-if="busy" class="muted small" role="status">{{testing?'正在测试固定内容请求…':'正在处理 AI 连接…'}}</p>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
  <div v-if="configurable" class="relay-workspace" :class="{'has-detail':mobileDetail}">
   <aside class="relay-connections" aria-label="AI 连接列表">
    <div class="relay-list-heading"><strong>我的连接 <small>{{profiles.length}}</small></strong><button type="button" class="icon-button" :disabled="busy||profiles.length>=50" aria-label="添加连接" @click="addProfile"><Plus :size="18" aria-hidden="true"/></button></div>
    <button v-for="p in profiles" :key="p.id" type="button" class="relay-profile" :class="{'is-selected':p.id===editingId}" :aria-current="p.id===editingId?'true':undefined" :disabled="busy" @click="chooseProfile(p.id)"><span class="relay-avatar"><Bot :size="20" aria-hidden="true"/></span><span><strong>{{p.name||'未命名连接'}}</strong><small>{{p.id===activeId?'当前使用 · ':''}}{{p.has_key?'已保存密钥':'尚未设置密钥'}}</small></span></button>
    <div v-if="!profiles.length" class="relay-list-empty"><Bot :size="30" aria-hidden="true"/><h3>连接你的第一个模型</h3><p>密钥保存在本机。先选择你使用的站点，再按提示填写。</p></div>
    <button type="button" class="button secondary relay-add" :disabled="busy||profiles.length>=50" @click="addProfile"><Plus :size="16" aria-hidden="true"/>添加连接</button>
    <p class="muted small relay-local-note">连接和密钥不随家庭备份或设备联动同步。手机与电脑分别配置。</p>
   </aside>
   <form v-if="selected" class="ai-config-form relay-detail" @submit.prevent="save">
    <button type="button" class="relay-back" :disabled="busy" @click="backToConnections"><ArrowLeft :size="18" aria-hidden="true"/>连接列表</button>
    <div class="relay-detail-heading"><div><h3>{{selected.name||'新的 AI 连接'}}</h3><span class="relay-state" :class="{'is-tested':testedCurrent}"><Check v-if="testedCurrent" :size="14" aria-hidden="true"/>{{testedCurrent?'测试通过':dirty?'有未保存修改':selected.has_key&&selected.model?'已保存配置 · 尚未测试':selected.has_key?'已保存密钥 · 待选模型':'尚未设置密钥'}}</span></div></div>
    <fieldset class="plain-fieldset" :disabled="busy">
      <label class="standalone-field"><span>服务</span><select name="ai-provider" :value="presetChoice[selected.id]??selected.provider" @change="preset"><option disabled value="">选择服务</option><optgroup v-if="supportsV3" label="中转站预设"><option v-for="p in AI_RELAY_PRESETS" :key="p.id" :value="p.id">{{p.label}}</option></optgroup><optgroup label="其他服务"><option v-for="(p,key) in AI_PRESETS" :key="key" :value="key" :disabled="key==='qwen'&&!supportsV2">{{p.label}}</option></optgroup></select></label>
     <details class="relay-address" :open="!simpleService"><summary><strong>地址与协议</strong><span>{{selected.base_url}}</span></summary><div class="relay-section">
      <label class="standalone-field"><span>连接名称</span><input v-model="selected.name" name="ai-name" maxlength="80" required autocomplete="off" placeholder="方便你区分的名称"/></label>
      <label class="standalone-field"><span>接口类型</span><select name="ai-protocol" :value="protocolConfirmed[selected.id]?selected.protocol:''" @change="selectProtocol"><option disabled value="">按服务文档明确选择</option><option value="responses" :disabled="selected.provider==='qwen'">Responses</option><option value="chat_completions">Chat Completions</option><option v-if="supportsV3" value="anthropic_messages" :disabled="selected.provider==='qwen'">Anthropic Messages</option></select><small class="muted">{{protocolConfirmed[selected.id]?protocolHelp:'看文档中的请求路径判断；同名模型不代表同一种接口。右上角配置指南有对照表。'}}</small></label>
      <label class="standalone-field"><span>API 前缀</span><input v-model="selected.base_url" name="ai-base-url" type="url" required maxlength="2048" autocomplete="off" spellcheck="false" placeholder="https://example.com/v1"/><small class="muted">填写接入文档中的 API 前缀，保留专用路径；不填写登录页或教程网址。</small></label>
      <div v-if="suggestion" class="relay-address-suggestion"><p>{{suggestion.reason}}</p><code>{{suggestion.base_url}}</code><button type="button" class="button secondary" @click="applySuggestion">应用地址建议 · {{AI_PROTOCOL_LABELS[suggestion.protocol]}}</button></div>
      <div v-if="requestedUrl&&protocolConfirmed[selected.id]" class="relay-request-preview"><span>最终请求地址</span><code>{{requestedUrl}}</code></div>
      <p v-if="selected.provider==='qwen'" class="muted small">从百炼控制台复制所属地域与业务空间的完整兼容地址，保留 /compatible-mode/v1。</p>
     </div></details>
     <div class="relay-section">
      <label v-if="selected.has_key||!simpleService" class="standalone-field"><span>密钥处理</span><select v-model="selected.key_action" name="ai-key-action"><option value="keep">{{selected.has_key?'保留已保存的密钥':'暂不设置密钥'}}</option><option value="replace">填写或替换密钥</option><option value="clear">清除已保存的密钥</option></select></label>
      <label v-if="selected.key_action==='replace'" class="standalone-field"><span>API 密钥</span><span class="relay-secret"><input v-model="selected.api_key" name="ai-api-key" :type="keyVisible?'text':'password'" maxlength="8192" autocomplete="new-password" spellcheck="false" placeholder="只粘贴完整密钥，不含 Bearer 前缀" required/><button type="button" class="icon-button" :aria-label="keyVisible?'隐藏新输入的密钥':'显示新输入的密钥'" @click="keyVisible=!keyVisible"><EyeOff v-if="keyVisible" :size="18" aria-hidden="true"/><Eye v-else :size="18" aria-hidden="true"/></button></span><small class="muted">在你选用的站点创建 API 令牌后复制，不填写登录密码或环境变量名称。</small></label>
      <p v-else class="muted small ai-key-state">{{selected.key_action==='clear'?'保存后清除此连接的本机密钥。':selected.has_key?'已保存密钥，密钥不会回显。':'尚未设置密钥，填写后才能发送 AI 请求。'}}</p>
      <button type="button" v-if="selected.key_action!=='keep'||!models.length" class="button primary relay-fetch" :disabled="!protocolConfirmed[selected.id]||(selected.key_action==='replace'&&!selected.api_key.trim())" @click="saveAndFetch"><RefreshCw :size="16" aria-hidden="true"/>连接并获取模型</button>

     </div>
     <div class="relay-section">
      <div class="ai-model-tools"><label class="standalone-field"><span>服务返回的模型 · {{models.length}} 个</span><select v-model="selected.model" name="ai-model-choice" :title="selected.model"><option value="">选择模型</option><option v-if="selected.model&&!models.some(m=>m.id===selected?.model)" :value="selected.model">{{selected.model}}（当前选择）</option><option v-for="model in models" :key="model.id" :value="model.id">{{model.name===model.id?model.id:model.name+' · '+model.id}}</option></select></label><button type="button" class="icon-button" :disabled="!canFetchModels" aria-label="刷新模型" title="刷新服务返回的模型" @click="fetchModels"><RefreshCw :size="17" aria-hidden="true"/></button></div>
      <p v-if="modelNotice" class="muted small" role="status">{{modelNotice}}</p><p class="muted small">没有目录时，可在高级设置手填精确编号。</p>
      <label v-if="supportsV2" class="standalone-field"><span>思考与推理</span><select v-model="reasoningChoice" name="ai-reasoning"><option v-for="o in reasoningOptions" :key="o.value" :value="o.value">{{o.label}}</option></select><small class="muted">{{capability?'只显示此型号已核验的设置。':'此型号暂无已核验的参数配置，保持服务默认。'}}</small></label>
     </div>
     <details class="relay-advanced"><summary>高级设置</summary><div class="relay-section"><label class="standalone-field"><span>手填模型编号</span><input v-model="selected.model" name="ai-model" maxlength="200" autocomplete="off" spellcheck="false" placeholder="服务未返回目录时可手填精确模型 ID"/></label>
      <label v-if="supportsV3&&selected.protocol==='anthropic_messages'" class="standalone-field"><span>令牌鉴权方式</span><select v-model="selected.auth_type" name="ai-auth-type"><option value="bearer">Bearer（本站中转预设）</option><option value="x_api_key">x-api-key（文档明确要求时）</option></select></label>
      <label v-if="supportsV3" class="standalone-field"><span>模型目录模式</span><select v-model="selected.model_catalog_mode" name="ai-catalog-mode"><option value="standard">标准目录</option><option value="codex">Codex 目录（附客户端版本）</option></select></label>
      <label v-if="selected.provider==='custom'&&supportsV2" class="standalone-field"><span>兼容能力模板</span><select v-model="selected.capability_provider" name="ai-capability-provider"><option :value="null">服务默认（不猜测参数）</option><option value="openai">OpenAI</option><option value="qwen">千问</option><option value="deepseek">DeepSeek</option></select><small class="muted">仅在中转明确支持对应厂商参数时选择。</small></label>
      <label class="ai-check"><input v-model="selected.compatibility_mode" name="ai-compatibility" type="checkbox"/><span>简化兼容模式<small>服务不接受 JSON 格式参数或流式回复时开启。完整接收，仍严格校验内容；不会转换协议。</small></span></label>
      <details class="relay-recommendations"><summary>日常整理参考模型</summary><p class="muted small">以账号实际开放为准，参数核验 {{AI_MODELS_VERIFIED_AT}}。</p><div v-for="r in AI_MODEL_RECOMMENDATIONS" :key="r.id"><span>{{r.label}}<code>{{r.id}}</code></span><button class="button secondary" type="button" :disabled="!canRecommend(r.provider)" :aria-label="'选用 '+r.id" @click="recommend(r.provider,r.id)">选用</button><a :href="r.source" target="_blank" rel="noopener noreferrer">官方说明</a></div></details>
      <p v-if="selected.models_fetched_at" class="muted small">目录获取时间：{{new Date(selected.models_fetched_at).toLocaleString()}}</p>
      <button type="button" class="button danger-quiet" @click="removeProfile"><Trash2 :size="16" aria-hidden="true"/>移除此连接</button>
     </div></details>
     <label class="ai-check"><input :key="selected.id" v-model="activeId" :value="selected.id" name="ai-active" type="radio"/><span>设为当前使用的连接</span></label>
     <p v-if="error" class="field-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
     <footer class="ai-save-actions"><button class="button primary" type="submit" :disabled="!dirty">保存 AI 配置</button><button type="button" class="button secondary" :disabled="dirty||!selected.has_key||!selected.model" @click="testConnection"><PlugZap :size="16" aria-hidden="true"/>测试连接</button><span v-if="dirty" class="muted small">有尚未保存的修改</span></footer>
    </fieldset>
    <div v-if="connectionTest" class="relay-test-result" :class="'is-'+connectionTest.state" :role="connectionTest.state==='fail'?'alert':'status'" aria-live="polite"><div><strong>{{testLabel}}</strong><span>{{testElapsed}}</span><button v-if="testing" type="button" class="button secondary" @click="testing?.abort()">停止测试</button></div><p>{{connectionTest.detail}}</p></div>
    <p class="relay-test-note">测试可能产生少量用量，只发送固定内容，不携带库存，不写入物品或聊天。</p>
    <RouterLink v-if="selected.has_key&&!dirty" class="button secondary relay-return" to="/assistant">回到 AI 助手 →</RouterLink>
   </form>
   <div v-else class="relay-no-selection"><PlugZap :size="38" aria-hidden="true"/><h3>从一个连接开始</h3><p>添加你使用的服务，选择服务后填写密钥。</p><AiGuide/></div>
  </div>
 </div>
 </section>
</template>
<style scoped>
.ai-settings-tabs{display:flex;gap:8px;margin:0 0 18px;border-bottom:1px solid var(--line);padding-bottom:10px}.ai-settings-tabs button{min-height:44px;padding:10px 18px;border:1px solid transparent;border-radius:9px;background:transparent;color:var(--muted);font:inherit;font-size:14px}.ai-settings-tabs button[aria-current=page]{color:var(--green);background:var(--green-soft);border-color:var(--line-strong);font-weight:600}
.relay-detail>fieldset{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 20px}.relay-detail>fieldset>.relay-section{align-content:start;gap:12px;padding:16px 0}.relay-detail>fieldset>.relay-address>.relay-section{grid-template-columns:repeat(2,minmax(0,1fr))}.relay-detail>fieldset>.relay-address>.relay-section>p,.relay-detail>fieldset>.relay-address>.relay-section>.relay-request-preview,.relay-detail>fieldset>.relay-address>.relay-section>.relay-address-suggestion{grid-column:1/-1}.relay-detail>fieldset>.relay-advanced,.relay-detail>fieldset>.ai-check,.relay-detail>fieldset>.field-error,.relay-detail>fieldset>.action-message,.relay-detail>fieldset>.ai-save-actions{grid-column:1/-1}.relay-detail .ai-save-actions{position:sticky;bottom:0;background:var(--surface);padding-bottom:10px;z-index:1}
@media(max-width:1000px){.relay-detail>fieldset{display:block}.relay-detail>fieldset>.relay-address>.relay-section{display:grid;grid-template-columns:minmax(0,1fr)}}

.relay-test-result{margin-top:16px;padding:14px;border:1px solid var(--line-strong);border-radius:10px;background:var(--surface-muted);font-size:13px;line-height:1.8;overflow-wrap:anywhere}.relay-test-result>div{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.relay-test-result>div>span{color:var(--muted)}.relay-test-result button{margin-left:auto;min-height:44px}.relay-test-result p{margin:6px 0 0}.relay-test-result.is-pass strong{color:var(--green)}.relay-test-result.is-fail strong{color:var(--red)}
.relay-heading{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:24px}.relay-eyebrow{font-size:12px;color:var(--green);letter-spacing:.06em}.relay-heading h2{display:flex;align-items:center;gap:9px;margin:5px 0;font-size:25px}.relay-heading p{margin:0;color:var(--muted);font-size:14px;line-height:1.8}.relay-heading-tools{display:flex;gap:8px;align-items:center}.relay-workspace{display:grid;grid-template-columns:200px minmax(0,1fr);border:1px solid var(--line);border-radius:16px;overflow:hidden;background:var(--surface)}.relay-connections{padding:16px 12px;background:var(--surface-muted);border-right:1px solid var(--line);min-width:0}.relay-list-heading{display:flex;align-items:center;justify-content:space-between;padding-left:8px;margin-bottom:12px;font-size:14px}.relay-list-heading small{color:var(--muted);font-weight:400;margin-left:5px}.relay-profile{display:flex;align-items:center;gap:10px;width:100%;padding:13px 10px;margin:5px 0;border:1px solid transparent;border-radius:10px;background:transparent;text-align:left;color:var(--ink)}.relay-profile:hover{background:var(--green-soft)}.relay-profile.is-selected{border-color:var(--line-strong);background:var(--surface)}.relay-avatar{display:grid;place-items:center;flex-shrink:0;width:34px;height:34px;border-radius:10px;background:var(--green-soft);color:var(--green)}.relay-profile>span:last-child{min-width:0}.relay-profile strong,.relay-profile small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.relay-profile strong{font-size:13px;font-weight:600}.relay-profile small{font-size:11px;color:var(--muted);margin-top:5px}.relay-add{width:100%;margin-top:14px}.relay-local-note{padding:0 8px;margin-top:20px;line-height:1.9;font-size:12px}.relay-detail{padding:28px 32px;min-width:0;max-width:none}.relay-detail-heading h3{font-size:20px;margin:0 0 8px;overflow-wrap:anywhere}.relay-state{display:inline-flex;align-items:center;gap:5px;color:var(--muted);font-size:12px}.relay-state.is-tested{color:var(--green)}.relay-steps{display:flex;gap:18px;padding:0;margin:24px 0;list-style:none;color:var(--muted);font-size:12px}.relay-steps li{display:flex;gap:7px;align-items:center}.relay-steps li>span{display:grid;place-items:center;width:23px;height:23px;border:1px solid var(--line-strong);border-radius:50%;font-size:11px}.relay-steps li.is-done{color:var(--green)}.relay-steps li.is-done>span{background:var(--green-soft);border-color:var(--green)}.relay-section{display:grid;gap:18px;padding:22px 0;border-top:1px solid var(--line)}.relay-section:first-child{padding-top:0;border:0}.relay-section .standalone-field{margin:0}.relay-detail input:not([type=radio]):not([type=checkbox]),.relay-detail select{display:block;width:100%;min-width:0;min-height:46px;padding:11px 12px;border:1px solid var(--line-strong);border-radius:8px;color:var(--ink);background:var(--surface);font:inherit;font-size:14px}.relay-detail .standalone-field>span:first-child{font-size:13px;font-weight:600}.relay-detail small{line-height:1.8}.relay-section p{margin:0;line-height:1.8}.relay-hint{font-size:13px;padding:12px 14px;background:var(--green-soft);border-radius:8px;color:var(--green-dark)}.relay-hint a{color:inherit;display:inline-flex;align-items:center;min-height:44px;text-underline-offset:3px}.relay-request-preview{display:grid;gap:6px;background:var(--surface-muted);padding:12px 14px;border-radius:8px;font-size:12px;color:var(--muted)}.relay-request-preview code,.relay-address-suggestion code{font-size:13px;color:var(--ink);overflow-wrap:anywhere}.relay-address-suggestion{display:grid;justify-items:start;gap:10px;border:1px solid var(--line-strong);padding:14px;border-radius:10px;font-size:13px}.relay-secret{display:flex;gap:6px;align-items:center}.relay-secret>input{flex:1}.relay-secret>.icon-button{flex-shrink:0}.relay-fetch{justify-self:start}.ai-model-tools{display:flex;align-items:flex-end;gap:10px}.ai-model-tools>.standalone-field{flex:1;min-width:0}.ai-check{display:flex;align-items:center;gap:10px;min-height:48px;font-size:14px}.ai-check input{width:19px;height:19px;flex-shrink:0;accent-color:var(--green)}.ai-check small{display:block;color:var(--muted);font-size:12px}.relay-advanced,.relay-recommendations{border-top:1px solid var(--line);margin-bottom:12px}.relay-advanced>summary,.relay-recommendations>summary{padding:16px 0;min-height:48px;cursor:pointer;font-size:13px;font-weight:600}.relay-advanced .relay-section{padding-top:4px;border:0}.relay-recommendations>div{display:flex;gap:10px;align-items:center;padding:12px 0;border-bottom:1px solid var(--line);font-size:13px}.relay-recommendations>div>span{flex:1;min-width:0}.relay-recommendations code{display:block;font-size:12px;overflow-wrap:anywhere;color:var(--muted);margin-top:4px}.relay-recommendations a{color:var(--green);min-height:44px;align-content:center}.ai-save-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding-top:18px}.relay-test-note{font-size:12px;color:var(--muted);line-height:1.9;margin:14px 0 0}.relay-return{margin-top:16px}.relay-back{display:none}.relay-list-empty{padding:24px 10px 12px;color:var(--muted);font-size:13px;line-height:1.8}.relay-list-empty>svg{color:var(--green)}.relay-list-empty h3{color:var(--ink);font-size:16px}.relay-no-selection{padding:70px 32px;text-align:center;color:var(--muted);align-content:center}.relay-no-selection>svg{color:var(--green);margin:auto}.relay-no-selection h3{color:var(--ink);font-size:22px}.relay-no-selection p{font-size:14px;line-height:1.8}.ai-availability{padding:18px;background:var(--surface-muted);border-radius:10px;line-height:1.8}.relay-detail button:disabled{cursor:not-allowed;opacity:.55}
@media(max-width:1100px){.relay-workspace{grid-template-columns:170px minmax(0,1fr)}.relay-detail{padding:24px}.relay-steps{gap:10px}}
@media(max-width:760px){.relay-heading{gap:10px;margin-bottom:18px;align-items:flex-start}.relay-heading h2{font-size:22px}.relay-heading p{font-size:13px}.relay-heading-tools{gap:2px}.relay-heading-tools :deep(.button){font-size:12px;padding:8px}.relay-workspace{display:block;border-radius:12px}.relay-connections{border:0;padding:14px}.relay-workspace.has-detail>.relay-connections{display:none}.relay-workspace:not(.has-detail)>.relay-detail,.relay-no-selection{display:none}.relay-detail{padding:18px 16px}.relay-back{display:flex;align-items:center;gap:7px;min-height:44px;border:0;background:transparent;color:var(--green);padding:0;margin-bottom:12px;font-size:13px}.relay-profile{padding:15px 10px;min-height:72px;border-bottom-color:var(--line)}.relay-avatar{width:40px;height:40px}.relay-profile strong{font-size:15px}.relay-profile small{font-size:12px}.relay-steps{justify-content:space-between;gap:5px;font-size:11px}.relay-steps li{gap:5px}.relay-detail-heading h3{font-size:19px}.relay-section{gap:16px;padding:20px 0}.ai-save-actions>.button{flex:1;min-height:48px;font-size:13px}.relay-detail input:not([type=radio]):not([type=checkbox]),.relay-detail select{font-size:16px;min-height:48px}.ai-model-tools{align-items:stretch;flex-direction:column}.relay-fetch{width:100%}.relay-local-note{margin-bottom:4px}}
.relay-address{grid-column:1/-1;border-top:1px solid var(--line);min-width:0}.relay-address>summary{display:flex;align-items:center;gap:12px;min-height:48px;cursor:pointer;font-size:13px}.relay-address>summary:before{content:'›';color:var(--green)}.relay-address[open]>summary:before{transform:rotate(90deg)}.relay-address>summary span{color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}.relay-address>.relay-section{border-top:0;padding-top:8px}.relay-detail .relay-steps{margin:14px 0}.relay-detail .ai-save-actions{padding-top:12px}.relay-detail .relay-advanced>summary{padding:10px 0;min-height:44px}.relay-heading{margin-bottom:14px}
@media(min-width:761px){.relay-detail{padding:20px 24px}}
@media(max-width:550px){.relay-heading p{display:none}.relay-heading h2{font-size:20px}.relay-heading{margin-bottom:12px}.ai-settings-tabs{margin-bottom:12px}.relay-address>summary span{max-width:180px}}
</style>
