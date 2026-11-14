<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ChevronDown,Settings2} from 'lucide-vue-next'
import {aiReasoningOptions} from '../ai/models'
import type {AiProfile,AiReasoning} from '../ai/types'
const props=defineProps<{profile:AiProfile|null;profiles:AiProfile[];canSelect:boolean;busy:boolean;apply:(selection:{profile_id:string;model:string;reasoning:AiReasoning})=>Promise<boolean>}>()
const open=ref(false),profileId=ref(''),model=ref(''),reasoning=ref('default'),manual=ref(false),applying=ref(false),search=ref('')
const trigger=ref<HTMLButtonElement>(),panelHeight=ref(320)
const selected=computed(()=>props.profiles.find(value=>value.id===profileId.value)??null)
const options=computed(()=>selected.value?aiReasoningOptions({...selected.value,model:model.value}):[])
const models=computed(()=>{const p=selected.value;return p?[...new Set([p.model,...(p.model_catalog??[]).map(value=>value.id)].filter(Boolean))]:[]})
const filteredModels=computed(()=>models.value.filter(id=>{const name=selected.value?.model_catalog?.find(m=>m.id===id)?.name??'';return (id+' '+name).toLowerCase().includes(search.value.toLowerCase())}))
function adopt(){profileId.value=props.profile?.id??props.profiles[0]?.id??'';model.value=selected.value?.model??'';const r=selected.value?.reasoning;reasoning.value=r?.mode==='effort'?'effort:'+r.effort:r?.mode??'default';manual.value=false}
function fitPanel(){const transcript=trigger.value?.closest('.ai-chat')?.querySelector('.ai-transcript');if(transcript)panelHeight.value=Math.max(44,Math.floor(transcript.getBoundingClientRect().height)-12)}
function toggle(){if(!open.value){adopt();fitPanel()}open.value=!open.value}
function close(){open.value=false;void nextTick(()=>trigger.value?.focus({preventScroll:true}))}
function changeProfile(){search.value='';model.value=selected.value?.model??'';const r=selected.value?.reasoning;reasoning.value=r?.mode==='effort'?'effort:'+r.effort:r?.mode??'default';manual.value=false}
watch(options,value=>{if(!value.some(option=>option.value===reasoning.value))reasoning.value='default'})
watch(()=>props.profile,()=>{if(!open.value)adopt()})
function dismissPanel(event:Event){if(open.value){event.preventDefault();if(!applying.value)close()}}
onMounted(()=>{window.addEventListener('resize',fitPanel);window.addEventListener('household-dismiss-overlay',dismissPanel)})
onBeforeUnmount(()=>{window.removeEventListener('resize',fitPanel);window.removeEventListener('household-dismiss-overlay',dismissPanel)})
async function apply(){
 if(!props.canSelect||applying.value||!selected.value||!model.value.trim())return
 const value:AiReasoning=reasoning.value.startsWith('effort:')?{mode:'effort',effort:reasoning.value.slice(7)}:{mode:reasoning.value as 'default'|'off'|'on'}
 applying.value=true
 try{if(await props.apply({profile_id:profileId.value,model:model.value,reasoning:value}))close()}finally{applying.value=false}
}
</script>
<template>
 <div class="ai-model-picker">
  <button ref="trigger" type="button" class="ai-model-toggle" aria-controls="ai-model-panel" :aria-expanded="open" @click="toggle"><Settings2 :size="17" aria-hidden="true"/><span><strong>{{profile?.name||'选择连接'}}</strong><span>{{profile?.model||'尚未选择模型'}}</span></span><ChevronDown :size="16" aria-hidden="true"/></button>
  <section v-if="open" id="ai-model-panel" class="ai-model-panel" :style="{'--ai-model-panel-height':panelHeight+'px'}" aria-label="选择连接与模型" @keydown.esc.stop="close">
   <template v-if="canSelect||busy">
    <p>应用后用于下一次发送。已发出的请求保持原模型。</p>
    <label>AI 连接<select v-model="profileId" name="ai-chat-profile" :disabled="busy||applying" @change="changeProfile"><option v-for="value in profiles" :key="value.id" :value="value.id">{{value.name}}{{value.has_key?'':' · 尚未设置密钥'}}</option></select></label>
    <label v-if="!manual">搜索此连接的模型<input v-model="search" name="ai-chat-model-search" type="search" placeholder="模型名称或精确编号" :disabled="busy||applying"/></label>
    <label v-if="!manual">模型<select v-model="model" name="ai-chat-model" :disabled="busy||applying"><option v-if="!models.length" value="">请选择或手填模型</option><option v-if="model&&!filteredModels.includes(model)" :value="model">{{model}}（当前选择）</option><optgroup :label="selected?.name||'当前连接'"><option v-for="value in filteredModels" :key="value" :value="value">{{value}}</option></optgroup></select></label>
    <label v-else>模型编号<input v-model="model" name="ai-chat-model-manual" maxlength="200" autocomplete="off" :disabled="busy||applying"/></label>
    <button type="button" class="ai-model-manual" :disabled="busy||applying" @click="manual=!manual">{{manual?'返回已缓存模型':'手填其他模型编号'}}</button>
    <label>思考设置<select v-model="reasoning" name="ai-chat-reasoning" :disabled="busy||applying"><option v-for="option in options" :key="option.value" :value="option.value">{{option.label}}</option></select></label>
    <p v-if="selected&&!selected.has_key" class="ai-model-note">此连接尚未设置密钥，请到连接设置补充后再发送。</p>
    <footer><button type="button" class="button secondary" :disabled="applying" @click="close">取消</button><button type="button" class="button primary" :disabled="!canSelect||applying||!model.trim()" @click="apply">{{applying?'正在应用…':'应用选择'}}</button></footer>
   </template>
   <p v-else>当前暂不能切换模型。若有待核对的登记，请先核对结果；旧版 AI 组件可在连接设置中选择模型。</p>
   <RouterLink class="ai-model-settings" to="/settings?section=ai">管理连接与配置指南 →</RouterLink>
  </section>
 </div>
</template>
<style scoped>
.ai-model-picker{position:relative;min-width:0;flex:1}.ai-model-toggle{display:flex;align-items:center;gap:9px;min-height:48px;max-width:100%;border:0;background:transparent;color:var(--ink);padding:7px 10px;text-align:left;border-radius:8px}.ai-model-toggle>span{display:flex;gap:10px;min-width:0;align-items:center}.ai-model-toggle strong,.ai-model-toggle>span>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:270px;font-size:12px}.ai-model-toggle>span>span{color:var(--muted);font-weight:400}.ai-model-toggle>svg{flex-shrink:0;color:var(--green)}.ai-model-toggle:hover{background:var(--green-soft)}.ai-model-panel{position:absolute;z-index:12;top:100%;left:0;width:min(420px,100%);min-width:280px;max-height:min(420px,var(--ai-model-panel-height));overflow-y:auto;padding:18px;background:var(--surface);border:1px solid var(--line-strong);border-radius:12px;box-shadow:0 12px 32px #20352620}.ai-model-panel p{margin:0 0 12px;font-size:12px;color:var(--muted);line-height:1.8}.ai-model-panel label{display:grid;gap:6px;font-size:12px;font-weight:600;margin-top:12px}.ai-model-panel select,.ai-model-panel input{width:100%;min-width:0;min-height:44px;padding:9px 10px;border:1px solid var(--line-strong);border-radius:7px;color:var(--ink);background:var(--surface);font-size:14px}.ai-model-manual,.ai-model-settings{display:inline-flex;align-items:center;min-height:44px;font-size:12px;color:var(--green);background:none;border:0;padding:5px 0;text-underline-offset:3px}.ai-model-panel footer{display:flex;justify-content:flex-end;gap:8px;margin:14px 0 2px}.ai-model-panel footer .button{min-height:44px}.ai-model-panel .ai-model-note{margin-top:10px;color:var(--amber)}
@media(max-width:700px){.ai-model-toggle>span{display:block}.ai-model-toggle strong,.ai-model-toggle>span>span{display:block;max-width:210px}.ai-model-toggle strong{font-size:11px}.ai-model-panel{min-width:0;width:min(360px,calc(100vw - 72px));max-height:min(420px,var(--ai-model-panel-height));left:0;right:auto}}
</style>
