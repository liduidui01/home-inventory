<script setup lang="ts">
import {onBeforeUnmount,ref} from 'vue'
import {ChartNoAxesColumn,Copy,RotateCcw} from 'lucide-vue-next'
import {readTurnUsage} from '../ai/turn-usage'
import type {AiTurnUsage} from '../ai/turn-usage'
import AndroidAnswerMarkdown from './AndroidAnswerMarkdown.vue'
import Modal from '../components/Modal.vue'

const props=defineProps<{conversation:string;message:string;content:string;canRegenerate:boolean;regenerating:boolean}>()
defineEmits<{regenerate:[]}>()
const body=ref<HTMLElement>(),feedback=ref(''),usageOpen=ref(false),loading=ref(false),usage=ref<AiTurnUsage>()
let timer:number|undefined,request=0

async function copy(){
 const value=body.value?.innerText.trim()
 if(!value)return
 let copied=false
 try{await navigator.clipboard.writeText(value);copied=true}catch{
  const active=document.activeElement as HTMLElement|null
  const field=document.createElement('textarea')
  field.value=value;field.readOnly=true
  field.style.cssText='position:fixed;top:0;left:0;opacity:0;pointer-events:none'
  document.body.append(field)
  try{field.select();copied=document.execCommand('copy')}catch{/* Show a selection hint. */}
  finally{field.remove();active?.focus({preventScroll:true})}
 }
 feedback.value=copied?'已复制':'复制失败，可长按选择正文。'
 window.clearTimeout(timer);timer=window.setTimeout(()=>{feedback.value=''},2000)
}
async function openUsage(){
 const token=++request
 usageOpen.value=true;loading.value=true;usage.value=undefined
 try{const value=await readTurnUsage(props.conversation,props.message);if(token===request)usage.value=value}
 catch{/* Answers remain readable if optional local metering is unavailable. */}
 finally{if(token===request)loading.value=false}
}
function closeUsage(){request++;usageOpen.value=false}
onBeforeUnmount(()=>{request++;window.clearTimeout(timer)})
</script>

<template>
 <div ref="body"><AndroidAnswerMarkdown :content="content"/></div>
 <div class="android-answer-actions">
  <button type="button" class="android-icon" aria-label="复制答案" title="复制答案" @click="copy"><Copy :size="16" aria-hidden="true"/></button>
  <button v-if="canRegenerate||regenerating" type="button" class="android-icon" aria-label="重新生成" title="重新生成" :disabled="regenerating" @click="$emit('regenerate')"><RotateCcw :size="17" aria-hidden="true"/></button>
  <button type="button" class="android-icon android-usage-button" aria-label="查看用量" :disabled="regenerating" @click="openUsage"><ChartNoAxesColumn :size="16" aria-hidden="true"/>用量</button>
  <span class="android-answer-feedback" role="status">{{feedback||(regenerating?'正在重新生成…':'')}}</span>
 </div>
 <Transition name="panel"><Modal v-if="usageOpen" title="本轮用量" @close="closeUsage">
  <p v-if="loading" role="status">正在读取用量…</p>
  <template v-else-if="usage">
   <dl class="android-token-usage"><div><dt>输入 Token</dt><dd>{{usage.input_tokens.toLocaleString()}}</dd></div><div><dt>输出 Token</dt><dd>{{usage.output_tokens.toLocaleString()}}</dd></div></dl>
   <p v-if="!usage.complete" class="muted small">部分调用未回传用量，这里显示已回传的计数。</p>
  </template>
  <p v-else>无用量记录。服务未回传计数，或这条回答来自较早版本。</p>
 </Modal></Transition>
</template>

<style scoped>
.android-answer-actions {display:flex;align-items:center;flex-wrap:wrap;gap:2px;margin:1px 0 0 -4px;color:var(--android-muted);}
.android-answer-actions .android-icon {min-height:44px;min-width:44px;cursor:pointer;}
.android-answer-actions .android-icon:disabled {cursor:default;}
.android-answer-actions .android-usage-button {display:inline-flex;justify-content:center;gap:5px;padding:0 9px;font-size:.78rem;}
.android-answer-feedback {font-size:.78rem;max-width:100%;overflow-wrap:anywhere;}
.android-token-usage {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:16px 0;}
.android-token-usage div {padding:.65rem .75rem;background:var(--surface-muted);border-radius:10px;}
.android-token-usage dt {color:var(--muted);font-size:.85rem;}
.android-token-usage dd {margin:0;font-size:1.2rem;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}
</style>
