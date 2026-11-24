<script setup lang="ts">
import {computed,useId} from 'vue'
import {insightState} from '../ai/insights'
import {fallbackQuestions} from '../ai/insight-data'
import {state} from '../store'
import {isAndroid} from '../platform'

const props=defineProps<{generation:string;disabled:boolean}>()
defineEmits<{question:[text:string]}>()
const headingId=useId()
const questions=computed(()=>{
 const saved=insightState.value.result
 const fallback=fallbackQuestions(state.value,!isAndroid)
 if(!props.generation||insightState.value.generation!==props.generation||!saved?.scope||saved.questions.length!==3||(isAndroid&&saved.scope!=='recent'))return fallback
 if(!isAndroid)return saved.questions
 return [...new Set([...saved.questions.filter(question=>!/(清单|穿搭|搭配)/u.test(question)),...fallback])].slice(0,3)
})
</script>

<template>
 <section class="ai-insights" :aria-labelledby="headingId">
  <h3 :id="headingId">猜你想问</h3>
  <div class="insight-questions">
   <button v-for="question in questions" :key="question" type="button" :disabled="disabled" @click="$emit('question',question)">{{question}}</button>
  </div>
 </section>
</template>

<style scoped>
.ai-insights{width:min(calc(100% - 32px),800px);margin:0 auto 10px;flex-shrink:0;min-width:0}
.ai-insights h3{font-size:12px;font-weight:600;color:var(--muted);margin:0 0 5px}
.insight-questions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.insight-questions button{display:block;min-width:0;min-height:40px;padding:6px 9px;border:1px solid var(--line);border-radius:10px;background:var(--surface-muted);color:var(--ink);font:inherit;font-size:13px;text-align:left;overflow-wrap:anywhere;line-height:1.35}
.insight-questions button:hover:not(:disabled){border-color:var(--line-strong);background:var(--green-soft)}
.insight-questions button:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
@media(max-width:620px){
 .ai-insights{width:calc(100% - 16px);margin-bottom:6px}
 .insight-questions button{min-height:44px;padding:5px 6px;font-size:12px}
}
@media(max-height:500px){
 .ai-insights{max-height:28vh;overflow-y:auto;overscroll-behavior:contain}
}
</style>
