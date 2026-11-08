<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {Bot,Plus,Trash2,RefreshCw} from 'lucide-vue-next'
import {aiCommand,getAiSupport} from '../ai/native'
import {AI_PRESETS,createAiProfile,draftAiProfile,normalizeAiBaseUrl,normalizeAiConfig,parseAiModels,prepareAiConfig} from '../ai/config'
import {AiError,aiMessage} from '../ai/errors'
import {AI_MODEL_RECOMMENDATIONS,AI_MODELS_VERIFIED_AT,aiReasoningOptions,effectiveAiVendor,getAiModelCapability,normalizeAiReasoning} from '../ai/models'
import type {AiConfig,AiModel,AiProfileDraft,AiProvider,AiRawResponse,AiSupport} from '../ai/types'
import {confirmAction} from '../lib/confirm'
import {useSuccessMessage} from '../lib/feedback'
const emit=defineEmits<{busy:[value:boolean]}>()
const busy=ref(false),support=ref<AiSupport>(),loaded=ref(false),profiles=ref<AiProfileDraft[]>([]),activeId=ref<string|null>(null),editingId=ref(''),saved=ref<AiConfig>(),error=ref(''),message=useSuccessMessage(),models=ref<AiModel[]>([]),modelNotice=ref('')
let closed=false,savedSignature=''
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
 try{return normalizeAiBaseUrl(p.base_url)===old.base_url&&p.provider===old.provider&&p.protocol===old.protocol}catch{return false}
})
watch(busy,value=>emit('busy',value),{flush:'sync'})
watch(editingId,()=>{models.value=selected.value?.model_catalog??[];modelNotice.value='';error.value=''})
watch(()=>selected.value?.key_action,value=>{if(value!=='replace'&&selected.value)selected.value.api_key=''})
watch(()=>[selected.value?.id,selected.value?.base_url,selected.value?.provider,selected.value?.protocol],(next,old)=>{
 if(next[0]!==old?.[0]||next.slice(1).every((v,i)=>v===old?.[i+1]))return
 if(selected.value){selected.value.model_catalog=[];selected.value.models_fetched_at=null}models.value=[]
})
watch(()=>[selected.value?.model,selected.value?.protocol,selected.value?.provider,selected.value?.capability_provider],()=>{
 const p=selected.value;if(!p)return
 try{normalizeAiReasoning(p.reasoning,p)}catch{p.reasoning={mode:'default'}}
})
function adopt(config:AiConfig){
 const previous=editingId.value
 for(const p of profiles.value)p.api_key=''
 saved.value=config;profiles.value=config.profiles.map(draftAiProfile);activeId.value=config.active_profile_id
 editingId.value=config.profiles.some(p=>p.id===previous)?previous:config.active_profile_id||''
 models.value=selected.value?.model_catalog??[];modelNotice.value='';loaded.value=true;savedSignature=signature()
}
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
function addProfile(){
 if(!configurable.value||busy.value||profiles.value.length>=50)return
 const p=createAiProfile();profiles.value.push(p);editingId.value=p.id;if(!activeId.value)activeId.value=p.id
}
function preset(event:Event){
 const p=selected.value,provider=(event.target as HTMLSelectElement).value as AiProvider
 if(!p||!Object.prototype.hasOwnProperty.call(AI_PRESETS,provider))return
 p.provider=provider;p.base_url=AI_PRESETS[provider].base_url;p.protocol=AI_PRESETS[provider].protocol
 p.capability_provider=null;p.reasoning={mode:'default'};p.model_catalog=[];p.models_fetched_at=null
 models.value=[];modelNotice.value='模型编号保持原样，请确认此服务支持它。'
}
async function removeProfile(){
 const p=selected.value;if(!p||busy.value)return
 if(!await confirmAction({title:'移除此 AI 连接',message:'保存配置后将移除此连接及其本机密钥，已登记的家庭物品保留。',confirmText:'移除连接',danger:true}))return
 p.api_key='';profiles.value=profiles.value.filter(x=>x.id!==p.id)
 if(activeId.value===p.id)activeId.value=profiles.value[0]?.id||null
 editingId.value=profiles.value[0]?.id||''
}
async function save(){
 if(!configurable.value||busy.value)return
 error.value='';message.value=''
 let body
 try{
  body=prepareAiConfig(profiles.value,activeId.value,supportsV2.value?2:1)
  for(const p of body.profiles){const old=saved.value?.profiles.find(x=>x.id===p.id);if(old?.has_key&&p.key_action==='keep'&&p.base_url!==old.base_url)throw new AiError('invalid_configuration','更换服务地址后，请选择替换密钥或清除原密钥，再保存连接。')}
 }catch(e){error.value=aiMessage(e);return}
 busy.value=true
 try{
  const config=normalizeAiConfig(await aiCommand('config.save',body));if(closed)return
  if(config.active_profile_id!==body.active_profile_id||config.profiles.length!==body.profiles.length||body.profiles.some(p=>{const reply=config.profiles.find(x=>x.id===p.id);return !reply||reply.name!==p.name||reply.base_url!==p.base_url||reply.provider!==p.provider||reply.protocol!==p.protocol||reply.model!==p.model||reply.compatibility_mode!==p.compatibility_mode||(p.key_action==='replace'&&!reply.has_key)||(p.key_action==='clear'&&reply.has_key)||(p.key_action==='keep'&&reply.has_key!==(saved.value?.profiles.find(x=>x.id===p.id)?.has_key??false))}))throw new AiError('invalid_native_response')
  if(body.version===2&&(config.version!==2||body.profiles.some(p=>{const reply=config.profiles.find(x=>x.id===p.id)!;return JSON.stringify(p.reasoning)!==JSON.stringify(reply.reasoning)||p.capability_provider!==reply.capability_provider||JSON.stringify(p.model_catalog)!==JSON.stringify(reply.model_catalog)||p.models_fetched_at!==reply.models_fetched_at})))throw new AiError('invalid_native_response')
  adopt(config);message.value='AI 连接配置已保存。'
 }catch(e){if(!closed)error.value=aiMessage(e)}finally{busy.value=false}
}
async function fetchModels(){
 const p=selected.value;if(!p||busy.value||!canFetchModels.value)return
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
  models.value=list;modelNotice.value=list.length?`已获取 ${list.length} 个模型，请自行选择；当前模型未自动改变。`:'服务没有返回模型，可手动填写模型编号。'
 }catch(e){if(!closed)error.value=aiMessage(e)}finally{busy.value=false}
}
function canRecommend(provider:string){return !!selected.value&&supportsV2.value&&effectiveAiVendor(selected.value)===provider&&(provider==='openai'||selected.value.protocol==='chat_completions')}
function recommend(provider:string,id:string){if(!selected.value||!canRecommend(provider))return;selected.value.model=id;selected.value.reasoning={mode:'off'}}
onMounted(()=>{void refresh()})
onBeforeUnmount(()=>{closed=true;for(const p of profiles.value)p.api_key='';emit('busy',false)})
</script>
<template>
 <section class="panel ai-connection-settings" aria-labelledby="ai-settings-title" :aria-busy="busy">
  <div class="section-heading"><div><h2 id="ai-settings-title"><Bot :size="20" aria-hidden="true"/> AI 连接配置</h2><p class="muted small">选择服务、密钥和模型，配置只保存在这台设备，不随家庭数据同步。</p></div><button type="button" class="button secondary" :disabled="busy" @click="refresh"><RefreshCw :size="16" aria-hidden="true"/>重新读取</button></div>
  <p v-if="busy" class="muted small" role="status">正在处理 AI 连接配置…</p>
  <p v-if="support&&!support.available" class="ai-availability muted" role="status">{{support.message}}</p>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p>
  <p v-if="message" class="action-message action-success" role="status">{{message}}</p>
  <template v-if="configurable">
   <form class="ai-config-form" @submit.prevent="save">
    <fieldset class="plain-fieldset" :disabled="busy">
     <div class="ai-profile-tools"><label v-if="profiles.length" class="standalone-field"><span>编辑连接</span><select v-model="editingId" name="ai-profile"><option v-for="p in profiles" :key="p.id" :value="p.id">{{p.name||'未命名连接'}}{{p.id===activeId?'（当前使用）':''}}</option></select></label><button type="button" class="button secondary" :disabled="profiles.length>=50" @click="addProfile"><Plus :size="16" aria-hidden="true"/>添加连接</button></div>
     <p v-if="!profiles.length" class="muted small">还没有 AI 连接。添加后填写自己的 API 密钥，即可在支持内置 AI 的安装版中使用。</p>
     <div v-if="selected" class="ai-profile-fields">
      <label class="standalone-field"><span>连接名称</span><input v-model="selected.name" name="ai-name" maxlength="80" required autocomplete="off"/></label>
      <div class="ai-config-row"><label class="standalone-field"><span>服务商预设</span><select name="ai-provider" :value="selected.provider" @change="preset"><option v-for="(p,key) in AI_PRESETS" :key="key" :value="key" :disabled="key==='qwen'&&!supportsV2">{{p.label}}</option></select></label><label class="standalone-field"><span>接口类型</span><select v-model="selected.protocol" name="ai-protocol"><option value="responses" :disabled="selected.provider==='qwen'">Responses</option><option value="chat_completions">Chat Completions</option></select></label></div>
      <label v-if="selected.provider==='custom'&&supportsV2" class="standalone-field"><span>兼容能力模板</span><select v-model="selected.capability_provider" name="ai-capability-provider"><option :value="null">服务默认（不猜测参数）</option><option value="openai">OpenAI</option><option value="qwen">千问</option><option value="deepseek">DeepSeek</option></select><small class="muted">仅在中转明确支持对应厂商参数时选择，服务地址和密钥保持你填写的配置。</small></label>
      <label class="standalone-field"><span>API 基础地址</span><input v-model="selected.base_url" name="ai-base-url" type="url" required maxlength="2048" autocomplete="off" spellcheck="false" placeholder="https://example.com/v1"/><small class="muted">填写完整 API 前缀，不包含 /responses、/chat/completions 或 /models。</small></label>
      <p v-if="selected.provider==='qwen'" class="muted small">从百炼控制台复制对应地域和业务空间的完整兼容地址。例如北京：https://你的业务空间ID.cn-beijing.maas.aliyuncs.com/compatible-mode/v1</p>
      <label class="standalone-field"><span>密钥处理</span><select v-model="selected.key_action" name="ai-key-action"><option value="keep">{{selected.has_key?'保留已保存的密钥':'暂不设置密钥'}}</option><option value="replace">填写或替换密钥</option><option value="clear">清除已保存的密钥</option></select></label>
      <label v-if="selected.key_action==='replace'" class="standalone-field"><span>API 密钥</span><input v-model="selected.api_key" name="ai-api-key" type="password" maxlength="8192" autocomplete="new-password" spellcheck="false" placeholder="只填密钥，不含 Bearer 前缀" required/></label>
      <p v-else class="muted small ai-key-state">{{selected.key_action==='clear'?'保存后将清除这台设备上此连接的密钥。':selected.has_key?'此连接已保存密钥，密钥不会在此回显。':'此连接尚未设置密钥。'}}</p>
      <details class="ai-model-recommendations" open><summary>日常整理推荐模型</summary><p class="muted small">选择对应服务商后可选用。优先关闭思考；是否可用以你的服务账号为准。核验：{{AI_MODELS_VERIFIED_AT}}</p><ul><li v-for="r in AI_MODEL_RECOMMENDATIONS" :key="r.id"><div><strong>{{r.label}}</strong><code>{{r.id}}</code><span class="muted small">{{r.description}}</span><a :href="r.source" target="_blank" rel="noopener noreferrer">官方说明</a></div><button class="button secondary" type="button" :disabled="!canRecommend(r.provider)" :aria-label="'选用 '+r.id" @click="recommend(r.provider,r.id)">选用</button></li></ul></details>
      <div class="ai-model-tools"><label class="standalone-field"><span>模型编号</span><input v-model="selected.model" name="ai-model" maxlength="200" autocomplete="off" spellcheck="false" placeholder="例如：gpt-6-luna"/></label><button type="button" class="button secondary" :disabled="!canFetchModels" @click="fetchModels">获取模型</button></div>
      <label v-if="supportsV2" class="standalone-field"><span>思考与推理</span><select v-model="reasoningChoice" name="ai-reasoning"><option v-for="o in reasoningOptions" :key="o.value" :value="o.value">{{o.label}}</option></select><small v-if="!capability" class="muted">此型号尚无已核验的参数配置，使用服务默认。模型名称不会自动替换。</small><small v-else class="muted">只显示此型号已核验的设置。<a :href="capability.source" target="_blank" rel="noopener noreferrer">查看官方说明</a></small></label>
      <p v-else class="muted small">当前本机 AI 组件使用服务默认参数，更新安装版后可设置推理强度。</p>
      <p class="muted small">可先保存地址和密钥，再获取模型；也可直接手动填写模型编号。</p>
      <p v-if="selected.models_fetched_at" class="muted small">模型列表已保存在本机，获取时间：{{new Date(selected.models_fetched_at).toLocaleString()}}</p>
      <label v-if="models.length" class="standalone-field"><span>服务返回的模型</span><select v-model="selected.model" name="ai-model-choice"><option value="">选择模型</option><option v-if="selected.model&&!models.some(m=>m.id===selected?.model)" :value="selected.model">{{selected.model}}（当前手填）</option><option v-for="model in models" :key="model.id" :value="model.id">{{model.id}}</option></select></label>
      <p v-if="modelNotice" class="muted small" role="status">{{modelNotice}}</p>
      <label class="ai-check"><input v-model="selected.compatibility_mode" name="ai-compatibility" type="checkbox"/><span>简化兼容模式<small>服务不接受 JSON 格式参数或流式回复时开启。回答改为完整接收，内容仍会严格检查。</small></span></label>
      <label class="ai-check"><input :key="selected.id" v-model="activeId" :value="selected.id" name="ai-active" type="radio"/><span>设为当前使用的连接</span></label>
      <button type="button" class="button danger-quiet ai-remove-profile" @click="removeProfile"><Trash2 :size="16" aria-hidden="true"/>移除此连接</button>
     </div>
     <div class="ai-save-actions"><button class="button primary" type="submit" :disabled="!dirty">保存 AI 配置</button><span v-if="dirty" class="muted small" role="status">有尚未保存的修改</span></div>
    </fieldset>
   </form>
  </template>
 </section>
</template>
<style scoped>
.ai-availability{padding:16px;background:var(--surface-muted);border-radius:var(--control-radius);font-size:14px;line-height:1.8;overflow-wrap:anywhere}
.ai-config-form{max-width:620px}.ai-profile-tools,.ai-model-tools{display:flex;gap:12px;align-items:flex-end;margin-bottom:18px}.ai-profile-tools>.standalone-field,.ai-model-tools>.standalone-field{flex:1;margin:0;min-width:0}.ai-profile-fields{display:grid;gap:16px}.ai-config-row{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.ai-config-form select{width:100%;min-width:0;min-height:44px;padding:10px 12px;border:1px solid var(--line-strong);border-radius:var(--control-radius);color:var(--ink);background:var(--surface);font:inherit;font-size:var(--control-font-size)}
.ai-profile-fields .standalone-field{margin:0}.ai-profile-fields small{line-height:1.7;overflow-wrap:anywhere}.ai-key-state{margin:0}.ai-model-tools{margin:0}.ai-profile-fields>p{margin:0}.ai-check{display:flex;align-items:center;gap:10px;min-height:44px;font-size:14px}.ai-check input{width:20px;height:20px;flex-shrink:0;accent-color:var(--green);margin:0}.ai-check small{display:block;color:var(--muted);font-size:12px;line-height:1.8;margin-top:4px}.ai-remove-profile{justify-self:start}
.ai-save-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:20px}.ai-config-form :disabled{cursor:not-allowed}.ai-config-form select:disabled,.ai-config-form input:disabled{opacity:.55}
.ai-model-recommendations{border:1px solid var(--line-strong);border-radius:var(--control-radius);padding:12px}.ai-model-recommendations summary{min-height:44px;align-content:center;cursor:pointer;font-weight:600}.ai-model-recommendations ul{padding:0;margin:10px 0 0;list-style:none}.ai-model-recommendations li{display:flex;align-items:center;gap:12px;padding:12px 0;border-top:1px solid var(--line-strong)}.ai-model-recommendations li>div{display:grid;gap:4px;flex:1;min-width:0}.ai-model-recommendations code{overflow-wrap:anywhere;font-size:13px}.ai-model-recommendations a,.ai-profile-fields small>a{color:var(--green);font-size:13px;display:inline-flex;align-items:center;min-height:44px;min-width:44px}.ai-model-recommendations .button{min-height:44px;flex-shrink:0}
@media(max-width:550px){.ai-config-row{grid-template-columns:minmax(0,1fr)}.ai-profile-tools,.ai-model-tools{align-items:stretch;flex-direction:column}.ai-profile-tools>.button,.ai-model-tools>.button,.ai-save-actions>.button{width:100%}.ai-profile-tools>.standalone-field,.ai-model-tools>.standalone-field{width:100%}}
</style>
