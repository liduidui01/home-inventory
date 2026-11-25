<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onDeactivated,onMounted,ref,useId,watch} from 'vue'
import {ArrowLeft,Check,ChevronDown,ChevronRight,RefreshCw,Search} from 'lucide-vue-next'
import {aiModelChoices,aiReasoningLabel,aiReasoningOptions} from '../ai/models'
import {fixedAiConnectionNames,preferredInitialModel} from '../ai/config'
import type {AiProfile,AiReasoning} from '../ai/types'
import Modal from './Modal.vue'
import {vStateMotion} from '../lib/state-motion'
const props=defineProps<{profile:AiProfile|null;profiles:AiProfile[];canSelect:boolean;busy:boolean;android?:boolean;apply:(selection:{profile_id:string;model:string;reasoning:AiReasoning})=>Promise<boolean>;refreshModels:(profileId:string)=>Promise<boolean>}>()
const open=ref(false),profileId=ref(''),model=ref(''),reasoning=ref('default'),applying=ref(false)
const trigger=ref<HTMLButtonElement>(),panelHeight=ref(320),paneContent=ref<HTMLElement>()
const panelId=useId(),pane=ref<'models'|'connections'|'reasoning'>('models'),search=ref(''),issue=ref(''),refreshing=ref(false)
const sheetTitle=computed(()=>pane.value==='connections'?'选择服务':pane.value==='reasoning'?'推理强度':'选择模型')
const selected=computed(()=>props.profiles.find(value=>value.id===profileId.value)??null)
const options=computed(()=>selected.value?aiReasoningOptions({...selected.value,model:model.value}):[])
const fixedNames=computed(()=>fixedAiConnectionNames(props.profiles))
const fixedProfiles=computed(()=>props.profiles.filter(value=>fixedNames.value.has(value.id)))
const otherProfiles=computed(()=>props.profiles.filter(value=>!fixedNames.value.has(value.id)))
const models=computed(()=>aiModelChoices(selected.value?.model_catalog??[],selected.value?.model))
const visibleModels=computed(()=>{
 const term=search.value.trim().toLocaleLowerCase()
 return term?models.value.filter(option=>option.name.toLocaleLowerCase().includes(term)||option.id.toLocaleLowerCase().includes(term)):models.value
})
const currentModel=computed(()=>!!props.profile&&props.profile.id===profileId.value&&props.profile.model===model.value)
function connectionName(profile:AiProfile){return fixedNames.value.get(profile.id)??profile.name}
function modelName(profile:AiProfile){
 if(profile.model==='deepseek-v4.1-flash')return 'DeepSeek'
 if(profile.model==='gpt-6.1-sol')return 'GPT‑6.1 Sol'
 if(props.android&&profile.model_catalog?.length){
  const label=aiModelChoices(profile.model_catalog,profile.model).find(choice=>choice.id===profile.model)?.name
  if(label)return label
 }
 return profile.model||connectionName(profile)
}
const description=computed(()=>selected.value&&({Cherry:'适合日常查找、登记和分类。',HX:'适合复杂整理与多步骤任务。'}[fixedNames.value.get(selected.value.id)??'Cherry']))

function adopt(){profileId.value=props.profile?.id??props.profiles[0]?.id??'';changeProfile()}
function fitPanel(){const transcript=trigger.value?.closest('.ai-chat')?.querySelector('.ai-transcript');if(transcript)panelHeight.value=Math.max(44,Math.floor(transcript.getBoundingClientRect().height)-12)}
function toggle(){
 if(open.value){close();return}
 adopt();pane.value='models';search.value='';issue.value=''
 if(!props.android)fitPanel()
 open.value=true;fetchUncached()
}
function close(){open.value=false;void nextTick(()=>trigger.value?.focus({preventScroll:true}))}
function showModels(){pane.value='models';issue.value=''}
function back(){if(pane.value==='models')close();else showModels()}
function changeProfile(){
 const p=selected.value
 model.value=p?.model||(p&&preferredInitialModel(p,p.model_catalog??[]))||''
 const r=p?.reasoning
 reasoning.value=r?.mode==='effort'?'effort:'+r.effort:r?.mode??'default'
}
function chooseProfile(id?:string){
 if(id!==undefined)profileId.value=id
 changeProfile();pane.value='models';search.value='';issue.value='';fetchUncached()
}
function fetchUncached(){const p=selected.value;if(p?.has_key&&!p.models_fetched_at&&!p.model_catalog?.length)void refresh()}
watch(pane,(value,previous)=>{
 if(!open.value||!props.android)return
 const origin=value==='models'?paneContent.value?.querySelector<HTMLElement>('[data-model-pane="'+previous+'"]:not(:disabled)'):null
 const destination=origin||paneContent.value
 const panel=paneContent.value?.closest('dialog')
 if(panel?.open)panel.scrollTop=0
 destination?.focus({preventScroll:true})
 origin?.scrollIntoView({block:'nearest'})
},{flush:'post'})
watch(options,value=>{if(!value.some(option=>option.value===reasoning.value))reasoning.value='default'})
watch(()=>props.profile,()=>{if(!open.value)adopt()})
function dismissPanel(event:Event){if(open.value){event.preventDefault();if(!applying.value)close()}}
onMounted(()=>{window.addEventListener('resize',fitPanel);window.addEventListener('household-dismiss-overlay',dismissPanel)})
onDeactivated(()=>{open.value=false})
onBeforeUnmount(()=>{window.removeEventListener('resize',fitPanel);window.removeEventListener('household-dismiss-overlay',dismissPanel)})
async function apply(){
 const target=selected.value
 if(!props.canSelect||applying.value||!target?.has_key||!models.value.some(choice=>choice.id===model.value))return
 if(!aiReasoningOptions({...target,model:model.value}).some(option=>option.value===reasoning.value))reasoning.value='default'
 const value:AiReasoning=reasoning.value.startsWith('effort:')?{mode:'effort',effort:reasoning.value.slice(7)}:{mode:reasoning.value as 'default'|'off'|'on'}
 applying.value=true;issue.value=''
 try{
  if(await props.apply({profile_id:profileId.value,model:model.value,reasoning:value}))close()
  else issue.value='未能确认模型切换结果，请重试。'
 }finally{applying.value=false}
}
function pickModel(id:string){model.value=id;void apply()}
function pickReasoning(value:string){reasoning.value=value;void apply()}
function selectDesktopProfile(){
 chooseProfile()
 if(model.value&&selected.value?.has_key&&!refreshing.value)void apply()
}
async function refresh(){
 const id=profileId.value
 if(!selected.value?.has_key||props.busy||refreshing.value)return
 refreshing.value=true;issue.value=''
 try{
  const loaded=await props.refreshModels(id)
  if(profileId.value!==id)return
  if(!loaded){issue.value='未能刷新模型目录，请稍后重试。';return}
  const p=selected.value
  if(p&&!models.value.some(choice=>choice.id===model.value)){
   const catalog=p.model_catalog??[]
   model.value=p.model||preferredInitialModel(p,catalog)||(catalog.length===1?catalog[0]!.id:'')
  }
 }finally{refreshing.value=false}
}
</script>
<template>
 <div class="ai-model-picker">
  <button ref="trigger" type="button" class="ai-model-toggle" :class="{'android-model-toggle':android}" :aria-controls="open?panelId:undefined" :aria-haspopup="android?'dialog':undefined" :aria-label="profile?.model?'选择模型与推理强度，当前 '+modelName(profile):'选择模型与推理强度'" :aria-expanded="open" :title="profile?.model" @click="toggle"><span><strong>{{profile?modelName(profile):'选择模型'}}</strong><span v-if="profile?.model&&!android">{{connectionName(profile)}}<template v-if="aiReasoningLabel(profile)"> · {{aiReasoningLabel(profile)}}</template></span></span><ChevronDown :size="14" aria-hidden="true"/></button>
  <Transition name="panel"><Modal v-if="open&&android" :panel-id="panelId" class="android-model-sheet" :title="sheetTitle" :busy="applying" :show-pending="false" :back="back" @close="close">
   <template v-if="pane!=='models'" #header-start><button type="button" class="icon-button" aria-label="返回模型" :disabled="applying" @click="showModels"><ArrowLeft aria-hidden="true"/></button></template>
   <div ref="paneContent" v-state-motion.local="pane" class="android-detail-content" tabindex="-1">
   <div v-if="pane==='connections'" class="android-model-options" role="group" aria-label="AI 服务">
    <button v-for="connection in [...fixedProfiles,...otherProfiles]" :key="connection.id" type="button" class="android-option" :aria-pressed="profileId===connection.id" :disabled="busy||applying||refreshing" @click="chooseProfile(connection.id)">
     <span>{{connectionName(connection)}}<small v-if="!connection.has_key">待设置密钥</small></span><Check class="motion-check" v-if="profileId===connection.id" :size="18" aria-hidden="true"/>
    </button>
   </div>
   <div v-else-if="pane==='reasoning'" class="android-model-options" role="group" aria-label="推理强度">
    <button v-for="choice in options" :key="choice.value" type="button" class="android-option" :aria-pressed="choice.value===reasoning" :disabled="!canSelect||busy||applying" @click="pickReasoning(choice.value)">
     <span>{{choice.label.replace('推理强度：','')}}</span><Check class="motion-check" v-if="choice.value===reasoning" :size="18" aria-hidden="true"/>
    </button>
   </div>
   <template v-else>
    <button v-if="selected" type="button" class="android-option android-model-service" data-model-pane="connections" :disabled="busy||applying||refreshing" @click="pane='connections';issue='' ">
     <span><small>服务</small>{{connectionName(selected)}}</span><ChevronRight :size="18" aria-hidden="true"/>
    </button>
    <label v-if="selected?.has_key&&models.length>7" class="android-search android-model-search"><Search :size="17" aria-hidden="true"/><input v-model="search" type="search" aria-label="搜索模型" placeholder="搜索模型" autocomplete="off"/></label>
    <div v-if="selected?.has_key&&visibleModels.length" class="android-model-options" role="group" aria-label="可选模型">
     <button v-for="choice in visibleModels" :key="choice.id" type="button" class="android-option" :aria-pressed="profile?.id===profileId&&profile.model===choice.id" :disabled="!canSelect||busy||applying||refreshing" @click="pickModel(choice.id)">
      <span>{{choice.name}}</span><Check class="motion-check" v-if="profile?.id===profileId&&profile.model===choice.id" :size="18" aria-hidden="true"/>
     </button>
    </div>
    <p v-else class="android-model-note muted" role="status">{{!selected?'连接一个 AI 服务后即可选用模型。':!selected.has_key?'请在连接设置中填写此服务的密钥。':refreshing?'正在读取模型…':search?'没有匹配的模型。':'暂无可选模型，可以刷新目录。'}}</p>
    <p v-if="busy&&!refreshing&&!applying" class="android-model-note muted" role="status">当前操作完成后可以切换模型。</p>
    <footer class="android-model-footer">
     <button v-if="currentModel&&options.length>1" type="button" class="android-option" data-model-pane="reasoning" :disabled="!canSelect||busy||applying" @click="pane='reasoning';issue='' "><span>推理强度<small>{{options.find(option=>option.value===reasoning)?.label.replace('推理强度：','')}}</small></span><ChevronRight :size="18" aria-hidden="true"/></button>
     <div><RouterLink class="android-text-button" to="/settings?section=ai" @click="close">连接设置</RouterLink><button v-if="selected?.has_key" type="button" class="android-text-button" :disabled="busy||applying||refreshing" @click="refresh"><RefreshCw :size="15" aria-hidden="true"/>{{refreshing?'刷新中…':'刷新目录'}}</button></div>
    </footer>
   </template>
   <p v-if="issue" class="field-error android-model-note motion-reveal" role="alert">{{issue}}</p>
   </div>
  </Modal></Transition>
  <section v-if="open&&!android" :id="panelId" class="ai-model-panel" :style="{'--ai-model-panel-height':panelHeight+'px'}" aria-label="选择连接与模型" @keydown.esc.stop="close">
   <template v-if="profiles.length&&(canSelect||busy)">
    <label>服务<select v-model="profileId" name="ai-chat-profile" :disabled="busy||applying" @change="selectDesktopProfile"><option v-for="value in fixedProfiles" :key="value.id" :value="value.id">{{connectionName(value)}}{{value.has_key?'':'（待填密钥）'}}</option><optgroup v-if="otherProfiles.length" label="更多连接"><option v-for="value in otherProfiles" :key="value.id" :value="value.id">{{connectionName(value)}}{{value.has_key?'':'（待填密钥）'}}</option></optgroup></select></label>
    <p v-if="selected&&fixedNames.has(selected.id)">{{description}}</p>
    <div class="ai-model-row">
     <label>模型<select v-model="model" name="ai-chat-model" @change="apply" :disabled="busy||applying||!models.length"><option value="" disabled>{{models.length?'选择模型':'暂无可选模型'}}</option><option v-for="value in models" :key="value.id" :value="value.id">{{value.name}}</option></select></label>
     <button v-if="selected?.has_key" type="button" class="icon-button ai-model-refresh" :disabled="busy||applying" aria-label="刷新模型目录" title="刷新模型目录" @click="refresh"><RefreshCw :size="17" aria-hidden="true"/></button>
    </div>
    <label v-if="options.length>1">推理强度<select v-model="reasoning" name="ai-chat-reasoning" @change="apply" :disabled="busy||applying"><option v-for="option in options" :key="option.value" :value="option.value">{{option.label}}</option></select></label>
    <p v-if="selected&&!selected.has_key" class="ai-model-note">此连接尚未设置密钥，请到连接设置补充后再发送。</p>
    <p v-if="applying||refreshing" role="status">{{applying?'正在切换模型…':'正在读取模型…'}}</p>
    <p v-if="issue" class="field-error" role="alert">{{issue}} <button v-if="model&&!refreshing" type="button" class="button secondary" @click="apply">重试切换</button></p>
   </template>
   <p v-else>{{profiles.length?'当前暂不能切换模型，请先处理正在进行的操作。':'添加连接后即可选择模型。'}}</p>
   <RouterLink class="ai-model-settings" to="/settings?section=ai">管理连接</RouterLink>
  </section>
 </div>
</template>
<style scoped>
.ai-model-picker{position:relative;min-width:0;flex:1}
.ai-model-toggle{display:flex;align-items:center;gap:8px;min-height:44px;max-width:100%;padding:6px 10px;border:0;border-radius:var(--control-radius);background:transparent;color:var(--ink);text-align:left}
.ai-model-toggle>span{display:flex;align-items:center;gap:8px;min-width:0}
.ai-model-toggle strong,.ai-model-toggle>span>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:260px;font-size:13px}
.ai-model-toggle>span>span{color:var(--muted)}
.ai-model-toggle>svg{flex-shrink:0;color:var(--muted)}
.ai-model-toggle:hover,.ai-model-toggle[aria-expanded=true]{background:var(--surface-muted)}
.ai-model-panel{position:absolute;z-index:12;bottom:calc(100% + 8px);left:0;display:grid;gap:10px;width:min(340px,calc(100vw - 60px));max-height:min(360px,var(--ai-model-panel-height));overflow-y:auto;padding:16px;border:1px solid var(--line);border-radius:18px;background:var(--surface);box-shadow:0 10px 30px var(--panel-shadow)}
.ai-model-panel label{display:grid;gap:4px;min-width:0;font-size:13px;font-weight:600}
.ai-model-panel select{width:100%;min-width:0;min-height:44px;padding:8px 10px;border:1px solid var(--line-strong);border-radius:9px;color:var(--ink);background:var(--surface);font-size:14px}
.ai-model-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:end;gap:6px}
.ai-model-row .ai-model-refresh{width:44px;height:44px;color:var(--green-dark)}
.ai-model-panel p{margin:0;font-size:13px;color:var(--muted)}
.ai-model-panel footer{display:flex;justify-content:flex-end;gap:6px;margin-top:4px}
.ai-model-settings{display:inline-flex;align-items:center;justify-self:start;min-height:44px;font-size:13px;color:var(--green-dark);text-underline-offset:3px}
.ai-model-toggle.android-model-toggle{min-width:44px;min-height:44px;max-width:42vw;max-width:min(42vw,200px);gap:5px;padding:4px 10px;border-radius:24px;background:var(--android-tint);color:var(--android-selected)}
.ai-model-toggle.android-model-toggle strong{display:block;min-width:0;font-size:.85rem}
.android-model-options{display:grid;gap:3px}
.android-model-service{margin-bottom:8px;background:var(--android-surface)}
.android-model-service small{margin:0 0 2px}
.android-model-search{margin:0 0 8px}
.android-model-search input{border:0!important;background:transparent!important}
.android-model-note{margin:8px 12px;font-size:.875rem}
.android-app .android-model-sheet .android-model-footer{display:grid;grid-template-columns:minmax(0,1fr);padding-top:4px;gap:0}
.android-model-footer>div{display:flex;flex-wrap:wrap;justify-content:space-between}
@media(max-width:700px){
 .ai-model-toggle>span{display:grid;gap:0}
 .ai-model-toggle strong,.ai-model-toggle>span>span{max-width:100%;font-size:12px}
 .ai-model-panel select{font-size:16px}
}
</style>
