<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue'
import {onBeforeRouteLeave,onBeforeRouteUpdate} from 'vue-router'
import {insightState,insightAvailable,insightProfile,initInsights,saveInsightProfile,insightBusy,insightError,insightErrorTitle,foregroundAiBusy,refreshInsights,setInsightsEnabled,clearInsights} from '../ai/insights'
import {aiMessage} from '../ai/errors'
import {confirmAction} from '../lib/confirm'
import {isAndroid} from '../platform'
import SettingsDisclosure from './SettingsDisclosure.vue'
const emit=defineEmits<{busy:[value:boolean]}>()
const text=ref(''),baseline=ref(''),saving=ref(false),error=ref(''),message=ref('')
const dirty=computed(()=>text.value!==baseline.value)
watch(insightProfile,value=>{if(!dirty.value){text.value=value;baseline.value=value}},{immediate:true})
async function discard(){return !dirty.value||await confirmAction({title:'放弃尚未保存的画像修改？',message:'已保存的画像保留。',confirmText:'放弃修改'})}
onBeforeRouteLeave(()=>!saving.value&&discard())
onBeforeRouteUpdate((to,from)=>to.query.ai===from.query.ai&&to.query.section===from.query.section||(!saving.value&&discard()))
onMounted(()=>{void initInsights()})
async function save(){
 if(saving.value)return
 saving.value=true;emit('busy',true);error.value='';message.value=''
 try{await saveInsightProfile(text.value);text.value=insightProfile.value;baseline.value=text.value;message.value='画像已保存。后续对话与分析会优先采用你的修订。'}catch(failure){error.value=aiMessage(failure)}finally{saving.value=false;emit('busy',false)}
}
async function automatic(event:Event){
 const control=event.target as HTMLInputElement
 try{await setInsightsEnabled(control.checked)}
 catch(failure){error.value=aiMessage(failure)}
 finally{control.checked=insightState.value.enabled}
}
async function clear(){try{await clearInsights()}catch(failure){error.value=aiMessage(failure)}}
</script>
<template>
 <section class="habit-profile" aria-labelledby="habit-profile-title">
  <header><div><span class="habit-eyebrow">越用，越懂你的习惯</span><h3 id="habit-profile-title">习惯与偏好</h3></div><span class="habit-source">{{insightState.profile_override!==null?'你保存的修订':'AI 自动画像'}}</span></header>
  <p class="muted small">根据家庭记录整理，也可以直接写下你的习惯。保存的修订会保留，自动分析不会覆盖。</p>
  <form @submit.prevent="save"><label class="standalone-field"><span>我的家庭管理画像</span><textarea v-model="text" name="ai-habit-profile" rows="7" maxlength="6000" :disabled="saving||!insightAvailable" placeholder="例如：纸巾和暖宝宝归日用品；少量补货，不囤太多。"/></label>
   <div class="habit-meta"><span>{{text.length}} / 6000</span><span v-if="insightState.profile_updated_at">保存于 {{new Date(insightState.profile_updated_at).toLocaleString()}}</span></div>
   <p v-if="error" class="field-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
   <footer><button class="button primary" :disabled="saving||!dirty||!insightAvailable">{{saving?'正在保存…':'保存画像'}}</button><button type="button" class="button secondary" :disabled="saving||!dirty" @click="text=baseline">放弃修改</button><span class="muted small">清空并保存，可恢复采用 AI 自动画像。</span></footer>
  </form>
  <div class="habit-automation"><label><input class="ui-switch" type="checkbox" :role="isAndroid?undefined:'switch'" :checked="insightState.enabled" :disabled="saving||!insightAvailable" @change="automatic"/>自动更新建议与习惯摘要</label><p class="muted small">{{isAndroid?'结合近期物品、待办与家庭画像生成建议。打开应用时更新一次，有变化时至少间隔 15 分钟活跃时间再更新。':'打开应用后先分析近期记录。数据或话题变化时，近期更新至少间隔 15 分钟活跃时间。每累计一小时活跃使用，按本机全库汇总更新一次。'}}分析可能产生当前 AI 服务的模型用量。</p><p v-if="insightError" class="field-error habit-analysis-error" role="alert"><strong>{{insightErrorTitle}}</strong><br/>{{insightError}}</p><div><button class="button secondary" :disabled="insightBusy||foregroundAiBusy||saving" @click="refreshInsights()">{{insightBusy?'正在分析…':insightError?'重试分析':'立即分析'}}</button><button class="button secondary" :disabled="insightBusy||saving||!insightAvailable" @click="clear">清除自动摘要</button></div></div>
  <details v-if="insightState.result" class="habit-reference"><SettingsDisclosure>最近的 AI 摘要与分析来源</SettingsDisclosure><p>{{insightState.result.summary}}</p><p class="muted small">{{new Date(insightState.result.generated_at).toLocaleString()}} · {{insightState.result.source}}<br/>{{insightState.result.coverage}}</p></details>
 </section>
</template>
<style scoped>
.habit-profile{padding:24px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}.habit-profile header,.habit-profile footer,.habit-meta{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.habit-eyebrow{color:var(--green);font-size:12px}.habit-profile h3{margin:6px 0;font-size:22px}.habit-source{padding:6px 10px;background:var(--green-soft);color:var(--green);border-radius:8px;font-size:12px}.habit-profile textarea{display:block;resize:vertical;width:100%;min-height:170px;max-height:45vh;box-sizing:border-box;padding:14px;font:inherit;line-height:1.8}.habit-meta{font-size:12px;color:var(--muted);margin:8px 0 16px}.habit-profile footer{justify-content:flex-start}.habit-automation{margin-top:24px;padding-top:18px;border-top:1px solid var(--line)}.habit-automation label{display:flex;align-items:center;gap:10px;min-height:44px}.habit-automation input{width:20px;height:20px;accent-color:var(--green)}.habit-automation>div{display:flex;gap:8px;flex-wrap:wrap}.habit-analysis-error{overflow-wrap:anywhere;line-height:1.65}.habit-reference{margin-top:18px}.habit-reference p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.8}@media(max-width:550px){.habit-profile{padding:16px}.habit-profile h3{font-size:20px}.habit-profile footer>span{flex-basis:100%}.habit-profile textarea{min-height:150px}}
</style>
