<script setup lang="ts">
import DateTimeField from "../components/DateTimeField.vue"
import ReminderScheduleFields from "../components/ReminderScheduleFields.vue"
import {compareReminders,moveReminder,reminderForm} from "../lib/reminders"
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import {onBeforeRouteLeave,useRoute,useRouter} from 'vue-router'
import {rememberReminderView,takeReminderView} from '../lib/reminder-view'
import {localDateText,validDate} from '../lib/calendar'
import RestockControl from '../components/RestockControl.vue'
import ItemCalendar from '../components/ItemCalendar.vue'
import {confirmAction} from '../lib/confirm'
import { ArrowDown,ArrowUp,Check,Ellipsis,Pencil,RefreshCw,Trash2,Search,MessageSquareText } from 'lucide-vue-next'
import { api,state,load,messageOf,daysText,dateText } from '../store'
import type { Reminder } from '../types'
import Modal from '../components/Modal.vue'
import PageControls from '../components/PageControls.vue'
import IllustratedEmpty from '../components/IllustratedEmpty.vue'
import reminderArt from '../assets/reminder-clock-line-art.webp'
import { useSuccessMessage } from '../lib/feedback'
import {useFormDraft,saveUiForm} from '../lib/drafts'
import {matchesText} from '../lib/search'
import {runUiAction,uiMessage,uiBusy,uiPending,uiReceipt,matchesUiForm} from '../lib/ui-actions'
const props=defineProps<{androidEditor?:boolean}>()
const emit=defineEmits<{'task-saved':[result:{date:string;requestId:string}];'calendar-selected':[date:string]}>()
const route=useRoute(),router=useRouter(),restored=takeReminderView(route.fullPath)
const query=ref(restored?.query??''),completed=ref(restored?.completed??false),show=ref(false),editing=ref<Reminder>(),busy=ref(false),error=ref(''),formError=ref('')
const message=useSuccessMessage()
const calendarView=computed(()=>route.query.view==='calendar')
const calendarDate=ref(''),preferredDate=ref<string>()
function selectCalendarDate(date:string){calendarDate.value=date;emit('calendar-selected',date)}
function changeView(calendar:boolean,keepFocus=false){
 const next={...route.query}
 if(calendar)next.view='calendar';else delete next.view
 if(!keepFocus)delete next.focus
 void router.replace({path:'/reminders',query:next})
}
function editCalendarReminder(id:number){const r=state.value.reminders.find(r=>r.id===id);if(r)open(r)}
const form=reactive(reminderForm())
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
const sortedReminders=computed(()=>[...reminders.value].sort(compareReminders))
const reminderRows=computed(()=>sortedReminders.value.slice((reminderPage.value-1)*pageSize,reminderPage.value*pageSize))
const menuTarget=ref<Reminder>()
const movePeers=computed(()=>{
 const task=menuTarget.value
 if(!task||task.done||searchQuery.value)return []
 const rows=sortedReminders.value.filter(row=>!row.done&&row.due_date===task.due_date)
 const index=rows.findIndex(row=>row.id===task.id)
 return index<0?[]:[rows[index-1],rows[index+1]]
})
const taskBusy=computed(()=>busy.value||uiBusy.value||!!uiPending.value)
function taskDetails(task:Reminder){
 return [task.due_date,task.reminder_time&&task.reminder_time+' 提醒',task.period_unit!=='none'&&'每 '+task.period_interval+' '+({day:'天',week:'周',month:'月',year:'年'} as Record<string,string>)[task.period_unit]].filter(Boolean).join(' · ')
}
async function focusReminder(id:number,scroll=true){
 await nextTick()
 const row=document.querySelector<HTMLElement>(`[data-reminder-id="${id}"]`)
 row?.focus({preventScroll:true})
 if(scroll)row?.scrollIntoView({block:'nearest'})
}
async function moveFromMenu(direction:'before'|'after'){
 const task=menuTarget.value,anchor=movePeers.value[direction==='before'?0:1]
 if(!task||!anchor||taskBusy.value)return
 menuTarget.value=undefined
 try{
  await moveReminder(task,anchor,direction)
  const index=sortedReminders.value.findIndex(row=>row.id===task.id)
  if(index>=0)reminderPage.value=Math.floor(index/pageSize)+1
  await focusReminder(task.id)
 }catch{/* The shared operation feedback reports the failure. */}
}

watch([query,completed],()=>{duePage.value=lowPage.value=reminderPage.value=1})
onBeforeRouteLeave(to=>{
 const id=to.query.item
 if(to.path!=='/items'||typeof id!=='string'||!/^[1-9]\d*$/.test(id))return
 rememberReminderView(id,{path:route.fullPath,query:query.value,completed:completed.value,duePage:duePage.value,lowPage:lowPage.value,reminderPage:reminderPage.value,scrollX:window.scrollX,scrollY:window.scrollY})
 if(to.query.source!=='reminders')return {path:'/items',query:{...to.query,source:'reminders'},hash:to.hash}
})
onMounted(async()=>{if(!restored)return;await nextTick();requestAnimationFrame(()=>requestAnimationFrame(()=>window.scrollTo({left:restored.scrollX,top:restored.scrollY,behavior:'instant'})))})
const draft=useFormDraft('reminder',show,()=>({...form}),payload=>Object.assign(form,payload))
watch(uiPending,async(value,previous)=>{
 const receipt=uiReceipt.value
 if(value||previous?.action!=='save_reminder'||!show.value||busy.value||!matchesUiForm(previous,'reminder',editing.value?.id,{...form})||receipt?.request_id!==previous.request_id||receipt.status!=='committed')return
 if(props.androidEditor||calendarView.value)emit('task-saved',{date:form.due_date,requestId:receipt.request_id})
 show.value=false;await draft.discard();void clearFormRoute()
})
let initial='',formSession=0,closingForm=false
function open(r?:Reminder){
 formSession++;editing.value=r;formError.value=''
 const routeDate=validDate(route.query.date)?route.query.date:undefined
 const selected=calendarView.value?(calendarDate.value||routeDate||localDateText()):undefined
 preferredDate.value=selected??routeDate
 Object.assign(form,reminderForm(r))
 if(!r&&selected)form.due_date=selected
 initial=JSON.stringify(form);show.value=true
 void draft.begin(r?.id,r,!r&&selected?payload=>payload.due_date===selected:undefined)
}
async function close(){if(busy.value||closingForm)return;const session=formSession;closingForm=true;try{if(JSON.stringify(form)!==initial&&!await draft.flush()&&!await confirmAction({title:'草稿未能保存',message:'离开会丢失本次输入。',confirmText:'放弃修改',danger:true}))return;if(session!==formSession)return;show.value=false;await clearFormRoute()}finally{closingForm=false}}
async function clearFormRoute(){if(props.androidEditor){const {edit:_edit,...query}=route.query;await router.replace({path:'/reminders',query});return}if(route.query.add||route.query.edit){const q={...route.query};delete q.add;delete q.edit;await router.replace({path:route.path,query:q})}}
let formRoute=''
watch([()=>route.fullPath,()=>state.value.reminders],async()=>{
 if(route.path!=='/reminders'&&!props.androidEditor)return
 if(formRoute===route.fullPath)return
 if(route.query.add==='1'&&!props.androidEditor){
  formRoute=route.fullPath;open();return
 }
 const target=state.value.reminders.find(row=>String(row.id)===route.query.edit)
 if(route.query.edit&&!target){formRoute='';return}
 const focused=state.value.reminders.find(row=>String(row.id)===route.query.focus)
 if(route.query.focus&&!focused&&!target){formRoute='';return}
 formRoute=route.fullPath
 if(target)open(target)
 if(focused){
  if(calendarView.value){changeView(false,true);return}
  query.value='';typeFilter.value='reminders';completed.value=Boolean(focused.done)
  await nextTick()
  const index=sortedReminders.value.findIndex(row=>row.id===focused.id)
  if(index<0)return
  reminderPage.value=Math.floor(index/pageSize)+1
  await focusReminder(focused.id)
 }
},{immediate:true})
onBeforeRouteLeave(async()=>{if(busy.value)return false;if(show.value&&JSON.stringify(form)!==initial&&!await draft.flush())return confirmAction({title:'草稿未能保存',message:'离开会丢失输入。',confirmText:'放弃修改'});return true})
async function save(){
 if(taskBusy.value||!form.name)return
 busy.value=true;formError.value=''
 let saved=false
 try{
  const receipt=await saveUiForm('reminder',editing.value?.id,{...form},editing.value,draft.context.value?.generation)
  if(props.androidEditor||calendarView.value)emit('task-saved',{date:form.due_date,requestId:receipt.request_id})
  await draft.discard();show.value=false;uiMessage.value=editing.value?'待办已保存':'待办已新增';saved=true
 }catch(e){formError.value=messageOf(e)}finally{busy.value=false}
 if(saved)await clearFormRoute()
}
async function complete(task:Reminder){
 if(taskBusy.value)return
 try{
  const receipt=await runUiAction('complete',[task.id],{},undefined,false)
  const next=receipt.results[0]?.next_date
  uiMessage.value=next?'已完成本次，下次 '+next:'待办已完成'
 }catch{/* The shared operation feedback reports the failure. */}
}
const renewTarget=ref<Reminder>(),renewDate=ref('')
async function renew(){
 if(!renewTarget.value||taskBusy.value)return
 busy.value=true;formError.value=''
 try{
  await api('/reminders/'+renewTarget.value.id+'/complete','POST',{renew_date:renewDate.value})
  renewTarget.value=undefined;message.value='已续期，原待办保留在已完成中';await load()
 }catch(e){formError.value=messageOf(e)}finally{busy.value=false}
}
async function remove(task:Reminder){
 if(taskBusy.value)return
 menuTarget.value=undefined
 await nextTick()
 if(!await confirmAction({title:'删除待办',message:`删除「${task.name}」及其${task.period_unit==='none'?'完成记录':'后续安排和完成记录'}？此操作无法撤销。`,confirmText:'删除待办',danger:true})||taskBusy.value)return
 busy.value=true
 try{await api('/reminders/'+task.id,'DELETE');message.value='待办已删除';await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
</script>
<template>
 <p v-if="props.androidEditor&&!show" class="android-note">请选择要编辑的待办。</p>
 <template v-if="!props.androidEditor">
 <div class="reminder-workbar">
  <div class="section-tabs" role="group" aria-label="待办展示方式">
   <button :aria-pressed="!calendarView" @click="changeView(false)">待处理</button>
   <button :aria-pressed="calendarView" @click="changeView(true)">日历</button>
  </div>
  <RouterLink class="utility-link" :to="{path:'/assistant',query:{prompt:'根据家里的到期物品、低库存和家庭事项，帮我安排接下来的待办。'}}">
   <MessageSquareText :size="17" aria-hidden="true"/>让助手安排
  </RouterLink>
 </div>
 <ItemCalendar v-if="calendarView" @select-date="selectCalendarDate" @edit-reminder="editCalendarReminder"/>
 <template v-else>
  <div class="reminder-filters">
   <label class="search-field"><Search :size="18" aria-hidden="true"/><span class="sr-only">搜索待办</span>
    <input v-model="query" name="reminder-search" type="search" placeholder="搜索物品或待办…" autocomplete="off"/>
   </label>
   <div class="section-tabs" role="group" aria-label="待办类型">
    <button v-for="(label,key) in {all:'全部',due:'物品到期',low:'需要补充',reminders:'家庭待办'}" :key="key"
     :aria-pressed="!completed&&typeFilter===key" @click="typeFilter=key;completed=false">{{label}}</button>
    <button :aria-pressed="completed" @click="typeFilter='reminders';completed=true">已完成</button>
   </div>
  </div>
<p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
<section v-if="!completed&&(typeFilter==='due'||(typeFilter==='all'&&due.length))" class="panel reminder-section"><div class="section-heading"><h2>物品到期<span class="section-count">{{due.length}}</span></h2><RouterLink to="/items">管理物品</RouterLink></div><article v-for="i in dueRows" :key="i.id" class="reminder-row reminder-item-row"><div class="reminder-main"><h3>{{i.name}}</h3><p>{{i.location||'未填写位置'}} · {{dateText(i.due_date)}} · {{i.quantity}} {{i.unit}}</p></div><RouterLink class="button secondary compact reminder-item-link" :to="{path:'/items',query:{item:String(i.id),source:'reminders'}}" :aria-label="`查看／编辑${i.name}`">查看／编辑</RouterLink><span class="status-badge" :class="i.days_left!==null&&i.days_left<0?'status-overdue':'status-today'">{{daysText(i.days_left)}}</span></article><p v-if="!due.length" class="muted small">目前没有到提醒时间的物品。</p><PageControls v-model:page="duePage" :total="due.length" :page-size="pageSize" :disabled="busy" label="到期物品"/></section>
<section v-if="!completed&&(typeFilter==='low'||(typeFilter==='all'&&low.length))" class="panel reminder-section"><div class="section-heading"><h2>需要补充<span class="section-count">{{low.length}}</span></h2><RouterLink to="/items">查看物品</RouterLink></div><article v-for="i in lowRows" :key="i.id" class="reminder-row reminder-item-row"><div class="reminder-main"><h3>{{i.name}}</h3><p>{{i.location||'未填写位置'}} · 剩余 {{i.quantity}} {{i.unit}} · 库存下限 {{i.min_quantity}}</p></div><RestockControl :id="i.id" :name="i.name" :unit="i.unit" @done="message=$event"/><RouterLink class="button secondary compact reminder-item-link" :to="{path:'/items',query:{item:String(i.id),source:'reminders'}}" :aria-label="`查看／编辑${i.name}`">查看／编辑</RouterLink></article><p v-if="!low.length" class="muted small">没有低于库存下限的物品，可在登记时设置下限。</p><PageControls v-model:page="lowPage" :total="low.length" :page-size="pageSize" :disabled="busy" label="补充物品"/></section>
<section v-if="typeFilter==='reminders'||(typeFilter==='all'&&reminders.length)" class="panel reminder-section">
 <div class="section-heading"><h2>{{completed?'已完成待办':'家庭待办'}}<span class="section-count">{{reminders.length}}</span></h2></div>
 <article v-for="r in reminderRows" :key="r.id" :data-reminder-id="r.id" class="reminder-row" tabindex="-1">
  <div class="reminder-main">
   <h3><span class="task-when">{{r.done?'已完成':!r.due_date?'未安排日期':r.days_left!==null&&r.days_left<0?'已逾期':r.days_left===0?'今天':'接下来'}}</span>{{r.name}}</h3>
   <p v-if="taskDetails(r)">{{taskDetails(r)}}</p><p v-if="r.note">{{r.note}}</p>
  </div>
  <button v-if="!r.done" class="button secondary compact" :disabled="taskBusy" :aria-label="`完成${r.name}`" @click="complete(r)"><Check :size="16" aria-hidden="true"/>{{r.period_unit==='none'?'完成':'完成本次'}}</button>
  <button class="icon-button subtle" :disabled="taskBusy" :aria-label="`更多操作：${r.name}`" @click="menuTarget=r"><Ellipsis :size="18" aria-hidden="true"/></button>
 </article>
 <p v-if="!reminders.length" class="muted small">{{searchQuery?'没有匹配的待办。':completed?'还没有已完成的待办。':'还没有待处理的待办。'}}</p>
 <PageControls v-model:page="reminderPage" :total="reminders.length" :page-size="pageSize" :disabled="busy" label="家庭待办"/>
</section>
  <template v-if="typeFilter==='all'&&!due.length&&!low.length&&!reminders.length">
   <div v-if="searchQuery" class="empty-state reminder-empty">
    <h2>没有匹配的待办</h2><p>换个关键词再试。</p>
    <button class="button secondary" type="button" @click="query=''">清除搜索</button>
   </div>
   <IllustratedEmpty v-else :art="reminderArt" title="暂无待处理待办" description="到期物品、低库存和家庭待办会显示在这里。">
    <RouterLink class="button secondary" :to="{path:'/reminders',query:{add:'1'}}">新增待办</RouterLink>
   </IllustratedEmpty>
  </template>
 </template>
 </template>
 <Transition name="panel"><Modal v-if="menuTarget" :title="menuTarget.name" @close="menuTarget=undefined">
 <div class="reminder-menu">
  <button v-if="!menuTarget.done" type="button" class="button secondary" @click="open(menuTarget);menuTarget=undefined"><Pencil :size="17" aria-hidden="true"/>编辑待办</button>
  <button v-if="movePeers[0]" type="button" class="button secondary" @click="moveFromMenu('before')"><ArrowUp :size="17" aria-hidden="true"/>上移</button>
  <button v-if="movePeers[1]" type="button" class="button secondary" @click="moveFromMenu('after')"><ArrowDown :size="17" aria-hidden="true"/>下移</button>
  <button v-if="!menuTarget.done&&!!menuTarget.due_date&&menuTarget.period_unit==='none'" type="button" class="button secondary" @click="renewTarget=menuTarget;menuTarget=undefined;renewDate='';formError=''"><RefreshCw :size="17" aria-hidden="true"/>续期</button>
  <button type="button" class="button danger-quiet" @click="remove(menuTarget)"><Trash2 :size="17" aria-hidden="true"/>删除待办</button>
 </div>
</Modal></Transition>
<Transition name="panel"><Modal v-if="show" :title="editing?'编辑待办':'新增待办'" :busy="busy||uiBusy" @close="close">
 <form class="task-form" @submit.prevent="save">
  <p v-if="draft.restored.value" class="draft-notice">已恢复上次草稿 <button type="button" @click="draft.discard(true)">清空草稿</button></p>
  <p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}}<button type="button" @click="draft.restoreConflict">恢复上次草稿</button></p>
  <p v-if="draft.error.value" class="field-error">{{draft.error.value}}</p>
  <fieldset class="plain-fieldset task-form-fields" :disabled="taskBusy">
   <label class="standalone-field"><span>名称</span><input v-model.trim="form.name" name="name" required placeholder="例如：更换净水器滤芯"/></label>
   <ReminderScheduleFields :form="form" :preferred-date="preferredDate"/>
  </fieldset>
  <p v-if="formError" class="field-error" role="alert">{{formError}}</p>
  <footer><button class="button secondary" type="button" :disabled="busy" @click="close">取消</button><button class="button primary" :disabled="taskBusy||!form.name">{{busy?'正在保存…':'保存'}}</button></footer>
 </form>
</Modal></Transition>
<Transition name="panel"><Modal v-if="renewTarget" :title="'续期'+renewTarget.name" :busy="busy" @close="renewTarget=undefined"><form @submit.prevent="renew"><label class="standalone-field"><span>新的到期日期 *</span><DateTimeField v-model="renewDate" label="新的到期日期" name="renew-date" required :disabled="busy"/></label><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button primary" :disabled="busy">保存新日期</button></footer></form></Modal></Transition>
</template>

<style scoped>
.task-form-fields{display:grid;gap:12px}
.reminder-menu{display:flex;flex-wrap:wrap;gap:8px}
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
