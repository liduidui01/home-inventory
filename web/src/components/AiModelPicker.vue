<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onDeactivated,onMounted,ref,watch} from 'vue'
import {ChevronDown,RefreshCw} from 'lucide-vue-next'
import {aiModelChoices,aiReasoningLabel,aiReasoningOptions} from '../ai/models'
import {fixedAiConnectionNames,preferredInitialModel} from '../ai/config'
import type {AiProfile,AiReasoning} from '../ai/types'
const props=defineProps<{profile:AiProfile|null;profiles:AiProfile[];canSelect:boolean;busy:boolean;apply:(selection:{profile_id:string;model:string;reasoning:AiReasoning})=>Promise<boolean>;refreshModels:(profileId:string)=>Promise<boolean>}>()
const open=ref(false),profileId=ref(''),model=ref(''),reasoning=ref('default'),applying=ref(false)
const trigger=ref<HTMLButtonElement>(),panelHeight=ref(320)
const selected=computed(()=>props.profiles.find(value=>value.id===profileId.value)??null)
const options=computed(()=>selected.value?aiReasoningOptions({...selected.value,model:model.value}):[])
const fixedNames=computed(()=>fixedAiConnectionNames(props.profiles))
const fixedProfiles=computed(()=>props.profiles.filter(value=>fixedNames.value.has(value.id)))
const otherProfiles=computed(()=>props.profiles.filter(value=>!fixedNames.value.has(value.id)))
const models=computed(()=>aiModelChoices(selected.value?.model_catalog??[],selected.value?.model))
function connectionName(profile:AiProfile){return fixedNames.value.get(profile.id)??profile.name}
function modelName(profile:AiProfile){
 if(profile.model==='deepseek-v4.1-flash')return 'DeepSeek'
 if(profile.model==='gpt-6.1-sol')return 'GPT‑6.1 Sol'
 return profile.model||connectionName(profile)
}
const description=computed(()=>selected.value&&({Cherry:'适合日常查找、登记和分类。',HX:'适合复杂整理与多步骤任务。'}[fixedNames.value.get(selected.value.id)??'Cherry']))

function adopt(){profileId.value=props.profile?.id??props.profiles[0]?.id??'';changeProfile()}
function fitPanel(){const transcript=trigger.value?.closest('.ai-chat')?.querySelector('.ai-transcript');if(transcript)panelHeight.value=Math.max(44,Math.floor(transcript.getBoundingClientRect().height)-12)}
function toggle(){if(!open.value){adopt();fitPanel()}open.value=!open.value;if(open.value)fetchUncached()}
function close(){open.value=false;void nextTick(()=>trigger.value?.focus({preventScroll:true}))}
function changeProfile(){
 const p=selected.value
 model.value=p?.model||(p&&preferredInitialModel(p,p.model_catalog??[]))||''
 const r=p?.reasoning
 reasoning.value=r?.mode==='effort'?'effort:'+r.effort:r?.mode??'default'
}
function chooseProfile(){changeProfile();fetchUncached()}
function fetchUncached(){const p=selected.value;if(p?.has_key&&!p.models_fetched_at&&!p.model_catalog?.length)void refresh()}
watch(options,value=>{if(!value.some(option=>option.value===reasoning.value))reasoning.value='default'})
watch(()=>props.profile,()=>{if(!open.value)adopt()})
function dismissPanel(event:Event){if(open.value){event.preventDefault();if(!applying.value)close()}}
onMounted(()=>{window.addEventListener('resize',fitPanel);window.addEventListener('household-dismiss-overlay',dismissPanel)})
onDeactivated(()=>{open.value=false})
onBeforeUnmount(()=>{window.removeEventListener('resize',fitPanel);window.removeEventListener('household-dismiss-overlay',dismissPanel)})
async function apply(){
 if(!props.canSelect||applying.value||!selected.value?.has_key||!models.value.some(choice=>choice.id===model.value))return
 const value:AiReasoning=reasoning.value.startsWith('effort:')?{mode:'effort',effort:reasoning.value.slice(7)}:{mode:reasoning.value as 'default'|'off'|'on'}
 applying.value=true
 try{if(await props.apply({profile_id:profileId.value,model:model.value,reasoning:value}))close()}finally{applying.value=false}
}
async function refresh(){
 const id=profileId.value
 if(!selected.value?.has_key||props.busy)return
 if(await props.refreshModels(id)&&profileId.value===id){
  const p=selected.value
  if(p&&!models.value.some(choice=>choice.id===model.value)){
   const catalog=p.model_catalog??[]
   model.value=p.model||preferredInitialModel(p,catalog)||(catalog.length===1?catalog[0]!.id:'')
  }
 }
}
</script>
<template>
 <div class="ai-model-picker">
  <button ref="trigger" type="button" class="ai-model-toggle" aria-controls="ai-model-panel" :aria-label="profile?.model?'选择模型与推理强度，当前 '+modelName(profile):'选择模型与推理强度'" :aria-expanded="open" :title="profile?.model" @click="toggle"><span><strong>{{profile?modelName(profile):'选择模型'}}</strong><span v-if="profile?.model">{{connectionName(profile)}}<template v-if="aiReasoningLabel(profile)"> · {{aiReasoningLabel(profile)}}</template></span></span><ChevronDown :size="14" aria-hidden="true"/></button>
  <section v-if="open" id="ai-model-panel" class="ai-model-panel" :style="{'--ai-model-panel-height':panelHeight+'px'}" aria-label="选择连接与模型" @keydown.esc.stop="close">
   <template v-if="profiles.length&&(canSelect||busy)">
    <label>服务<select v-model="profileId" name="ai-chat-profile" :disabled="busy||applying" @change="chooseProfile"><option v-for="value in fixedProfiles" :key="value.id" :value="value.id">{{connectionName(value)}}{{value.has_key?'':'（待填密钥）'}}</option><optgroup v-if="otherProfiles.length" label="更多连接"><option v-for="value in otherProfiles" :key="value.id" :value="value.id">{{connectionName(value)}}{{value.has_key?'':'（待填密钥）'}}</option></optgroup></select></label>
    <p v-if="selected&&fixedNames.has(selected.id)">{{description}}</p>
    <div class="ai-model-row">
     <label>模型<select v-model="model" name="ai-chat-model" :disabled="busy||applying||!models.length"><option value="" disabled>{{models.length?'选择模型':'暂无可选模型'}}</option><option v-for="value in models" :key="value.id" :value="value.id">{{value.name}}</option></select></label>
     <button v-if="selected?.has_key" type="button" class="icon-button ai-model-refresh" :disabled="busy||applying" aria-label="刷新模型目录" title="刷新模型目录" @click="refresh"><RefreshCw :size="17" aria-hidden="true"/></button>
    </div>
    <label v-if="options.length>1">推理强度<select v-model="reasoning" name="ai-chat-reasoning" :disabled="busy||applying"><option v-for="option in options" :key="option.value" :value="option.value">{{option.label}}</option></select></label>
    <p v-if="selected&&!selected.has_key" class="ai-model-note">此连接尚未设置密钥，请到连接设置补充后再发送。</p>
    <footer><button type="button" class="button secondary" :disabled="applying" @click="close">取消</button><button type="button" class="button primary" :disabled="!canSelect||applying||!selected?.has_key||!models.some(choice=>choice.id===model)" @click="apply">{{applying?'正在应用…':'应用选择'}}</button></footer>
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
.ai-model-panel{position:absolute;z-index:12;bottom:calc(100% + 8px);left:0;display:grid;gap:10px;width:min(340px,calc(100vw - 60px));max-height:min(360px,var(--ai-model-panel-height));overflow-y:auto;padding:16px;border:1px solid var(--line);border-radius:18px;background:var(--surface);box-shadow:0 10px 30px #12234323}
.ai-model-panel label{display:grid;gap:4px;min-width:0;font-size:13px;font-weight:600}
.ai-model-panel select{width:100%;min-width:0;min-height:44px;padding:8px 10px;border:1px solid var(--line-strong);border-radius:9px;color:var(--ink);background:var(--surface);font-size:14px}
.ai-model-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:end;gap:6px}
.ai-model-row .ai-model-refresh{width:44px;height:44px;color:var(--green-dark)}
.ai-model-panel p{margin:0;font-size:13px;color:var(--muted)}
.ai-model-panel footer{display:flex;justify-content:flex-end;gap:6px;margin-top:4px}
.ai-model-settings{display:inline-flex;align-items:center;justify-self:start;min-height:44px;font-size:13px;color:var(--green-dark);text-underline-offset:3px}
@media(max-width:700px){
 .ai-model-toggle>span{display:grid;gap:0}
 .ai-model-toggle strong,.ai-model-toggle>span>span{max-width:100%;font-size:12px}
 .ai-model-panel select{font-size:16px}
}
</style>
