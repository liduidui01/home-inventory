<script setup lang="ts">
import {insightState,insightAvailable,insightBusy,insightNotice,refreshInsights,foregroundAiBusy} from '../ai/insights'
defineEmits<{question:[text:string]}>()
</script>
<template>
 <details v-if="insightAvailable" class="ai-insights"><summary><span>猜你想问</span><span class="muted small" role="status">{{insightBusy?'正在分析…':insightState.result?'已更新 · 展开看看':'根据你的家庭记录生成'}}</span></summary>
  <div class="insight-body"><template v-if="insightState.result"><div class="insight-questions"><button v-for="q in insightState.result.questions" :key="q" type="button" class="button secondary" @click="$emit('question',q)">{{q}}</button></div><p class="muted small">{{new Date(insightState.result.generated_at).toLocaleString()}} · {{insightState.result.source}}</p></template><p v-else class="muted small">保存 AI 配置后，打开应用会自动生成建议，也可以立即分析。</p>
   <div class="insight-actions"><button class="button secondary" :disabled="insightBusy||foregroundAiBusy" @click="refreshInsights()">{{insightBusy?'正在分析…':'刷新建议'}}</button><RouterLink class="button secondary" to="/settings?section=ai&amp;ai=habits">习惯画像与自动更新</RouterLink></div><p v-if="insightNotice" class="muted small" role="status">{{insightNotice}}</p>
  </div>
 </details>
</template>
<style scoped>
.ai-insights{padding:0 14px;border-bottom:1px solid var(--line);min-width:0;flex-shrink:0}.ai-insights summary{display:flex;justify-content:space-between;align-items:center;gap:12px;cursor:pointer;min-height:44px;font-weight:600}.ai-insights summary:before{content:'›';color:var(--green)}.ai-insights summary>span:first-child{flex:1}.ai-insights[open] summary:before{transform:rotate(90deg)}.insight-body{max-height:27vh;overflow:auto;padding:0 0 12px}.insight-questions,.insight-actions{display:flex;flex-wrap:wrap;gap:8px}.insight-questions button{min-height:44px;white-space:normal;text-align:left;font-size:13px}.insight-actions .button{font-size:12px;min-height:44px}.insight-body p{line-height:1.7}
</style>
