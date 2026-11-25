<script setup lang="ts">
import DateTimeField from "../components/DateTimeField.vue"
import AppSelect from "../components/AppSelect.vue"
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import {onBeforeRouteLeave,useRoute,useRouter} from 'vue-router'
import {rememberReminderView,takeReminderView} from '../lib/reminder-view'
import RestockControl from '../components/RestockControl.vue'
import ItemCalendar from '../components/ItemCalendar.vue'
import {confirmAction} from '../lib/confirm'
import { Check,Pencil,RefreshCw,Trash2,Search,MessageSquareText } from 'lucide-vue-next'
import { api,state,load,messageOf,daysText,dateText } from '../store'
import type { Reminder } from '../types'
import Modal from '../components/Modal.vue'
import PageControls from '../components/PageControls.vue'
import IllustratedEmpty from '../components/IllustratedEmpty.vue'
import reminderArt from '../assets/reminder-clock-line-art.webp'
import { useSuccessMessage } from '../lib/feedback'
import {useFormDraft,saveUiForm} from '../lib/drafts'
import {matchesText} from '../lib/search'
import {runUiAction,uiMessage,uiPending,uiReceipt,matchesUiForm} from '../lib/ui-actions'
const props=defineProps<{androidEditor?:boolean}>()
const route=useRoute(),router=useRouter(),restored=takeReminderView(route.fullPath)
const query=ref(restored?.query??''),completed=ref(restored?.completed??false),show=ref(false),editing=ref<Reminder>(),busy=ref(false),error=ref(''),formError=ref('')
const message=useSuccessMessage()
const calendarView=computed(()=>route.query.view==='calendar')
function changeView(calendar:boolean){const next={...route.query};if(calendar)next.view='calendar';else delete next.view;void router.replace({path:'/reminders',query:next})}
function editCalendarReminder(id:number){const r=state.value.reminders.find(r=>r.id===id);if(r)open(r)}
const form=reactive({name:'',due_date:'',reminder_days:7,reminder_time:'09:00',period_unit:'none',period_interval:1,note:''})
const searchQuery = computed(() => query.value.trim().toLowerCase())
const typeFilter=ref<'all'|'due'|'low'|'reminders'>('all')
const matches = (name:string) => matchesText(name,searchQuery.value)
const dueItems = computed(() => state.value.items.filter(item => !item.archived_at && item.attention).sort((a,b) => (a.days_left??0)-(b.days_left??0)))
const lowItems = computed(() => state.value.items.filter(item => !item.archived_at && item.low_stock))
const due = computed(() => dueItems.value.filter(item => matches(item.name)))
const low = computed(() => lowItems.value.filter(item => matches(item.name)))
const reminders = computed(() => state.value.reminders.filter(reminder => Boolean(reminder.done)===completed.value && matches(reminder.name)))
const duePage=ref(restored?.duePage??1),lowPage=ref(restored?.lowPage??1),reminderPage=ref(restored?.reminderPage??1),pageSize=30
const dueRows=computed(()=>due.value.slice((duePage.value-1)*pageSize,duePage.value*pageSize))
const lowRows=computed(()=>low.value.slice((lowPage.value-1)*pageSize,lowPage.value*pageSize))
const reminderRows=computed(()=>[...reminders.value].sort((a,b)=>a.due_date.localeCompare(b.due_date)||a.id-b.id).slice((reminderPage.value-1)*pageSize,reminderPage.value*pageSize))
watch([query,completed],()=>{duePage.value=lowPage.value=reminderPage.value=1})
onBeforeRouteLeave(to=>{
 const id=to.query.item
 if(to.path!=='/items'||typeof id!=='string'||!/^[1-9]\d*$/.test(id))return
 rememberReminderView(id,{path:route.fullPath,query:query.value,completed:completed.value,duePage:duePage.value,lowPage:lowPage.value,reminderPage:reminderPage.value,scrollX:window.scrollX,scrollY:window.scrollY})
 if(to.query.source!=='reminders')return {path:'/items',query:{...to.query,source:'reminders'},hash:to.hash}
})
onMounted(async()=>{if(!restored)return;await nextTick();requestAnimationFrame(()=>requestAnimationFrame(()=>window.scrollTo({left:restored.scrollX,top:restored.scrollY,behavior:'instant'})))})
const draft=useFormDraft('reminder',show,()=>({...form}),payload=>Object.assign(form,payload))
watch(uiPending,async(value,previous)=>{if(!value&&previous?.action==='save_reminder'&&show.value&&!busy.value&&matchesUiForm(previous,'reminder',editing.value?.id,{...form})&&uiReceipt.value?.request_id===previous.request_id&&uiReceipt.value.status==='committed'){show.value=false;await draft.discard();void clearFormRoute()}})
let initial='',formSession=0,closingForm=false
function open(r?:Reminder){formSession++;editing.value=r;formError.value='';Object.assign(form,{name:r?.name||'',due_date:r?.due_date||'',reminder_days:r?.reminder_days??state.value.reminder_days,reminder_time:r?.reminder_time||'09:00',period_unit:r?.period_unit||'none',period_interval:r?.period_interval||1,note:r?.note||''});initial=JSON.stringify(form);show.value=true;void draft.begin(r?.id,r)}
async function close(){if(busy.value||closingForm)return;const session=formSession;closingForm=true;try{if(JSON.stringify(form)!==initial&&!await draft.flush()&&!await confirmAction({title:'草稿未能保存',message:'离开会丢失本次输入。',confirmText:'放弃修改',danger:true}))return;if(session!==formSession)return;show.value=false;await clearFormRoute()}finally{closingForm=false}}
async function clearFormRoute(){if(props.androidEditor){const {edit:_edit,...query}=route.query;await router.replace({path:'/reminders',query});return}if(route.query.add||route.query.edit){const q={...route.query};delete q.add;delete q.edit;await router.replace({path:route.path,query:q})}}
let formRoute=''
watch(()=>route.fullPath,async()=>{if(formRoute===route.fullPath)return;formRoute=route.fullPath;if(route.query.add==='1')open();else if(route.query.edit){const r=state.value.reminders.find(r=>String(r.id)===route.query.edit);if(r)open(r)}if(route.query.focus){const r=state.value.reminders.find(r=>String(r.id)===route.query.focus);if(r){completed.value=Boolean(r.done);await nextTick();document.querySelector(`[data-reminder-id="${r.id}"]`)?.scrollIntoView({block:'center'})}}},{immediate:true})
onBeforeRouteLeave(async()=>{if(busy.value)return false;if(show.value&&JSON.stringify(form)!==initial&&!await draft.flush())return confirmAction({title:'草稿未能保存',message:'离开会丢失输入。',confirmText:'放弃修改'});return true})
async function save(){
 if(busy.value)return
 busy.value=true;formError.value=''
 let saved=false
 try{
  await saveUiForm('reminder',editing.value?.id,{...form},editing.value,draft.context.value?.generation)
  await draft.discard();show.value=false;message.value='事项已保存';saved=true
  await load()
 }catch(e){formError.value=messageOf(e)}finally{busy.value=false}
 if(saved)await clearFormRoute()
}
async function complete(r:Reminder){if(busy.value)return;busy.value=true;error.value='';try{const receipt=await runUiAction('complete',[r.id]);const next=receipt.results[0]?.next_date;uiMessage.value=next?'已完成本次，下次日期：'+next:'事项已完成';message.value=uiMessage.value}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
const renewTarget=ref<Reminder>(),renewDate=ref('')
async function renew(){if(!renewTarget.value||busy.value)return;busy.value=true;formError.value='';try{await api('/reminders/'+renewTarget.value.id+'/complete','POST',{renew_date:renewDate.value});renewTarget.value=undefined;message.value='已续期，原记录保留在已完成事项中';await load()}catch(e){formError.value=messageOf(e)}finally{busy.value=false}}
async function remove(r:Reminder){if(busy.value||!await confirmAction({title:'删除家庭事项',message:`删除“${r.name}”及其完成记录？此操作无法撤销。`,confirmText:'删除事项',danger:true})||busy.value)return;busy.value=true;try{await api('/reminders/'+r.id,'DELETE');message.value='事项已删除';await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
</script>
<template>
 <p v-if="props.androidEditor&&!show" class="android-note">请选择要编辑的待办。</p>
 <template v-if="!props.androidEditor">
 <div class="reminder-workbar">
  <div class="section-tabs" role="group" aria-label="提醒展示方式">
   <button :aria-pressed="!calendarView" @click="changeView(false)">待处理</button>
   <button :aria-pressed="calendarView" @click="changeView(true)">日历</button>
  </div>
  <RouterLink class="utility-link" :to="{path:'/assistant',query:{prompt:'根据家里的到期物品、低库存和家庭事项，帮我安排接下来的待办。'}}">
   <MessageSquareText :size="17" aria-hidden="true"/>让助手安排
  </RouterLink>
 </div>
 <ItemCalendar v-if="calendarView" @edit-reminder="editCalendarReminder"/>
 <template v-else>
  <div class="reminder-filters">
   <label class="search-field"><Search :size="18" aria-hidden="true"/><span class="sr-only">搜索提醒</span>
    <input v-model="query" name="reminder-search" type="search" placeholder="搜索物品或事项…" autocomplete="off"/>
   </label>
   <div class="section-tabs" role="group" aria-label="待办类型">
    <button v-for="(label,key) in {all:'全部',due:'物品到期',low:'需要补充',reminders:'家庭事项'}" :key="key"
     :aria-pressed="!completed&&typeFilter===key" @click="typeFilter=key;completed=false">{{label}}</button>
    <button :aria-pressed="completed" @click="typeFilter='reminders';completed=true">已完成</button>
   </div>
  </div>
<p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
<section v-if="!completed&&(typeFilter==='due'||(typeFilter==='all'&&due.length))" class="panel reminder-section"><div class="section-heading"><h2>物品到期<span class="section-count">{{due.length}}</span></h2><RouterLink to="/items">管理物品</RouterLink></div><article v-for="i in dueRows" :key="i.id" class="reminder-row reminder-item-row"><div class="reminder-main"><h3>{{i.name}}</h3><p>{{i.location||'未填写位置'}} · {{dateText(i.due_date)}} · {{i.quantity}} {{i.unit}}</p></div><RouterLink class="button secondary compact reminder-item-link" :to="{path:'/items',query:{item:String(i.id),source:'reminders'}}" :aria-label="`查看／编辑${i.name}`">查看／编辑</RouterLink><span class="status-badge" :class="i.days_left!==null&&i.days_left<0?'status-overdue':'status-today'">{{daysText(i.days_left)}}</span></article><p v-if="!due.length" class="muted small">目前没有到提醒时间的物品。</p><PageControls v-model:page="duePage" :total="due.length" :page-size="pageSize" :disabled="busy" label="到期物品"/></section>
<section v-if="!completed&&(typeFilter==='low'||(typeFilter==='all'&&low.length))" class="panel reminder-section"><div class="section-heading"><h2>需要补充<span class="section-count">{{low.length}}</span></h2><RouterLink to="/items">查看物品</RouterLink></div><article v-for="i in lowRows" :key="i.id" class="reminder-row reminder-item-row"><div class="reminder-main"><h3>{{i.name}}</h3><p>{{i.location||'未填写位置'}} · 剩余 {{i.quantity}} {{i.unit}} · 库存下限 {{i.min_quantity}}</p></div><RestockControl :id="i.id" :name="i.name" :unit="i.unit" @done="message=$event"/><RouterLink class="button secondary compact reminder-item-link" :to="{path:'/items',query:{item:String(i.id),source:'reminders'}}" :aria-label="`查看／编辑${i.name}`">查看／编辑</RouterLink></article><p v-if="!low.length" class="muted small">没有低于库存下限的物品，可在登记时设置下限。</p><PageControls v-model:page="lowPage" :total="low.length" :page-size="pageSize" :disabled="busy" label="补充物品"/></section>
<section v-if="typeFilter==='reminders'||(typeFilter==='all'&&reminders.length)" class="panel reminder-section"><div class="section-heading"><h2>{{completed?'已完成事项':'家庭事项'}}<span class="section-count">{{reminders.length}}</span></h2></div><article v-for="r in reminderRows" :key="r.id" :data-reminder-id="r.id" class="reminder-row"><div class="reminder-main"><h3><span class="task-when">{{r.done?'已完成':r.days_left<0?'已逾期':r.days_left===0?'今天':'接下来'}}</span>{{r.name}}</h3><p>{{r.due_date}} · {{r.reminder_time||'09:00'}} 提醒<span v-if="!r.done"> · {{daysText(r.days_left)}}</span><span v-if="r.period_unit!=='none'"> · 每 {{r.period_interval}} {{({day:'天',week:'周',month:'月',year:'年'} as Record<string,string>)[r.period_unit]}}</span></p><p v-if="r.note">{{r.note}}</p></div><template v-if="!r.done"><button class="icon-button subtle" :disabled="busy" :aria-label="`编辑${r.name}`" @click="open(r)"><Pencil :size="16" aria-hidden="true"/></button><button v-if="r.period_unit==='none'" class="button secondary compact" :disabled="busy" @click="renewTarget=r;renewDate='';formError=''"><RefreshCw :size="16" aria-hidden="true"/>续期</button><button class="button secondary compact" :disabled="busy" :aria-label="`完成${r.name}`" @click="complete(r)"><Check :size="16" aria-hidden="true"/>{{r.period_unit==='none'?'完成':'完成本次'}}</button></template><button class="icon-button subtle" :disabled="busy" :aria-label="`删除${r.name}`" @click="remove(r)"><Trash2 :size="16" aria-hidden="true"/></button></article><p v-if="!reminders.length" class="muted small">没有{{completed?'已完成的':'待处理的'}}事项。</p><PageControls v-model:page="reminderPage" :total="reminders.length" :page-size="pageSize" :disabled="busy" label="家庭事项"/></section>
  <template v-if="typeFilter==='all'&&!due.length&&!low.length&&!reminders.length">
   <div v-if="searchQuery" class="empty-state reminder-empty">
    <h2>没有匹配的待办</h2><p>换个关键词再试。</p>
    <button class="button secondary" type="button" @click="query=''">清除搜索</button>
   </div>
   <IllustratedEmpty v-else :art="reminderArt" title="暂无待处理事项" description="到期物品、低库存和家庭事项会显示在这里。">
    <RouterLink class="button secondary" :to="{path:'/reminders',query:{add:'1'}}">添加事项</RouterLink>
   </IllustratedEmpty>
  </template>
 </template>
 </template>
 <Transition name="panel"><Modal v-if="show" :title="editing?'编辑事项':'添加事项'" :busy="busy" @close="close"><form @submit.prevent="save"><p v-if="draft.restored.value" class="draft-notice">已恢复本机草稿，尚未保存。<button type="button" @click="draft.discard(true)">清空草稿</button></p><p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}}<button type="button" @click="draft.restoreConflict">恢复旧草稿并核对</button></p><p v-if="draft.error.value" class="field-error">{{draft.error.value}}</p><fieldset class="plain-fieldset" :disabled="busy"><div class="form-grid"><label class="full"><span>要记住什么 *</span><input v-model.trim="form.name" name="name" required placeholder="例如：更换滤芯"/></label><label><span>日期 *</span><DateTimeField v-model="form.due_date" label="到期日期" name="due-date" required/></label><label><span>提前提醒天数</span><input v-model.number="form.reminder_days" name="reminder-days" type="number" min="0" step="1" required/></label><label><span>每天提醒时刻</span><DateTimeField v-model="form.reminder_time" label="提醒时间" name="reminder-time" type="time" required/></label><label class="full"><span>重复</span><AppSelect v-model="form.period_unit" label="重复" name="period-unit" :options="[{value:'none',label:'不重复'}, {value:'day',label:'每隔几天'}, {value:'week',label:'每隔几周'}, {value:'month',label:'每隔几个月'}, {value:'year',label:'每隔几年'}] as const" /></label><label v-if="form.period_unit!=='none'"><span>间隔</span><input v-model.number="form.period_interval" name="period-interval" type="number" min="1" step="1" required/></label><label class="full"><span>备注</span><textarea v-model="form.note" rows="2"/></label></div></fieldset><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button secondary" type="button" :disabled="busy" @click="close">取消</button><button class="button primary" :disabled="busy">保存</button></footer></form></Modal></Transition>
<Transition name="panel"><Modal v-if="renewTarget" :title="'续期'+renewTarget.name" :busy="busy" @close="renewTarget=undefined"><form @submit.prevent="renew"><label class="standalone-field"><span>新的到期日期 *</span><DateTimeField v-model="renewDate" label="新的到期日期" name="renew-date" required :disabled="busy"/></label><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button primary" :disabled="busy">保存新日期</button></footer></form></Modal></Transition>
</template>

<style scoped>
.task-when{display:inline-block;margin-right:8px;padding:2px 7px;border-radius:6px;background:var(--surface-muted);color:var(--muted);font-size:12px;font-weight:400}
.reminder-item-link{min-height:44px;flex-shrink:0;text-decoration:none}
@media(max-width:480px){.reminder-item-row{flex-wrap:wrap;gap:10px}.reminder-item-row .reminder-main{flex-basis:100%}.reminder-item-link{margin-right:auto}}
</style>

<style scoped>
.reminder-workbar,.reminder-filters{display:flex;align-items:center;flex-wrap:wrap;gap:10px 16px;margin:0 0 14px}
.reminder-workbar{justify-content:space-between}
.reminder-filters .search-field{flex:1 1 230px;min-height:44px}
.reminder-filters .section-tabs{flex-wrap:wrap}
.reminder-empty{margin-top:12px}
</style>
