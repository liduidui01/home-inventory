<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {ArrowDown,ArrowUp,CalendarDays,Check,ChevronDown,ChevronLeft,ChevronRight,Ellipsis,GripVertical,MessageCircle,Pencil,Trash2} from 'lucide-vue-next'
import {api,businessRevision,load,loadError,messageOf,reloadAfterExternalChange,state,today as deviceToday} from '../store'
import {monthCells,monthMove,validDate} from '../lib/calendar'
import {confirmAction} from '../lib/confirm'
import {getUiContext,runUiAction,uiBusy,uiError,uiPending,uiMessage,uiReceipt,undoUiAction} from '../lib/ui-actions'
import Modal from '../components/Modal.vue'
import {vCalendarSwipe} from '../lib/calendar-swipe'
import {vStateMotion} from '../lib/state-motion'
import {changeCompletion,compareReminders,moveReminder,type CompletionRecord} from '../lib/reminders'
import {useTaskReorder} from '../lib/task-reorder'
import ItemGlyph from '../components/ItemGlyph.vue'
import QuantitySheet from '../components/QuantitySheet.vue'
import ReminderCompletionEditor from '../components/ReminderCompletionEditor.vue'
import reminderArt from '../assets/reminder-clock-line-art.webp'
import {addDays,markedDates,monthTitle,needsAttention,newPurchasePrompt,onSchedule,readTimeline,shortDate,weekDays,weekday} from './timeline'
import type {HistoryEntry} from './timeline'
import type {Item,Reminder} from '../types'

const route=useRoute(),router=useRouter()
const emit=defineEmits<{'android-calendar-context':[context:{date:string;range:'day'|'week'}]}>()
const today=computed(()=>state.value.today||deviceToday())
const active=computed(()=>route.path==='/reminders')
const selected=ref(validDate(route.query.date)?route.query.date:today.value)
const scope=ref<'day'|'week'>(route.query.range==='week'?'week':'day')
const calendarOpen=ref(route.query.view==='calendar'),month=ref(selected.value.slice(0,7)),jumpOpen=ref(false)
const yearInput=ref(Number(month.value.slice(0,4)))
const week=computed(()=>weekDays(selected.value))
const weekEnd=computed(()=>week.value[week.value.length-1]!)
const range=computed(()=>scope.value==='week'?week.value:[selected.value])
let assistPress:{pointer:number;x:number;y:number;started:number}|undefined
const monthDays=computed(()=>monthCells(month.value))
const headers=['一','二','三','四','五','六','日']
const records=ref<HistoryEntry[]>([]),recordDates=ref<string[]>([]),monthDates=ref<string[]>([])
const expanded=ref(new Set<string>())
const justCompleted=ref<{task:Reminder;date:string;requestId:string;historyKey?:string}>()
const historyError=ref(''),markersError=ref(''),operationError=ref(''),loading=ref(false)
const quantity=ref<Item>()
const menuCard=ref<TaskCard>(),deleting=ref(false)
const historyEdit=ref<CompletionRecord>()
const remindersById=computed(()=>new Map(state.value.reminders.map(task=>[task.id,task])))
const menuTask=computed(()=>menuCard.value?.editable)
const moveGroups=computed(()=>{
 const groups=new Map<string,Reminder[]>()
 for(const task of [...state.value.reminders].sort(compareReminders)){
  if(task.done)continue
  const peers=groups.get(task.due_date)
  if(peers)peers.push(task)
  else groups.set(task.due_date,[task])
 }
 return groups
})
const canMove=(task:Reminder)=>!task.done&&(moveGroups.value.get(task.due_date)?.length??0)>1
const menuPeers=computed(()=>{
 const task=menuTask.value
 if(!task||menuCard.value?.done)return []
 const rows=moveGroups.value.get(task.due_date)??[]
 const index=rows.findIndex(row=>row.id===task.id)
 return index<0?[]:[rows[index-1],rows[index+1]]
})
const taskBusy=computed(()=>deleting.value||uiBusy.value||!!uiPending.value||sortSaving.value)
const {placeholder,dragging,saving:sortSaving,project,start,context,suppressClick,preventScroll,cancel}=useTaskReorder(async move=>{
 const task=remindersById.value.get(move.id),anchor=remindersById.value.get(move.anchor)
 if(!task||task.done||!anchor||anchor.done||task.due_date!==move.group||anchor.due_date!==move.group)throw new Error('待办安排已变化')
 await moveReminder(task,anchor,move.position)
},()=>taskBusy.value)
function sortGroup(task:TaskCard){return !task.done&&task.editable?task.scheduled:undefined}
function pressTarget(task:TaskCard){
 return {key:task.key,id:task.id,group:sortGroup(task),menu:()=>openTaskMenu(task)}
}

let recordRequest=0,markerRequest=0,lastRange=''
const recordsByRange=new Map<string,{entries:HistoryEntry[];dates:string[]}>()
const labels={created:'新增',consume:'用掉',archive:'移除',restock:'补货'}
const marked=computed(()=>markedDates(state.value.items,state.value.reminders,[...monthDates.value,...recordDates.value],today.value))

function routeQuery(){return {date:selected.value,range:scope.value==='week'?'week':undefined}}
function publishDate(){if(active.value)void router.replace({path:'/reminders',query:routeQuery()})}
function pickDate(date:string){
 selected.value=date
 scope.value='day'
 month.value=date.slice(0,7)
 publishDate()
}
function moveWeek(by:number){
 const next=addDays(selected.value,by*7)
 if(!validDate(next))return
 selected.value=next
 month.value=selected.value.slice(0,7)
 publishDate()
}
function goToday(){pickDate(today.value);calendarOpen.value=false;jumpOpen.value=false}
function changeMonth(by:number){month.value=monthMove(month.value,by);jumpOpen.value=false}
function changeScope(){scope.value=scope.value==='day'?'week':'day';publishDate()}
function startAssist(event:PointerEvent){
 if(event.isPrimary&&event.button===0)
  assistPress={pointer:event.pointerId,x:event.clientX,y:event.clientY,started:event.timeStamp}
}
function clearAssist(){assistPress=undefined}
function moveAssist(event:PointerEvent){
 const press=assistPress
 if(press?.pointer===event.pointerId&&Math.hypot(event.clientX-press.x,event.clientY-press.y)>=10)clearAssist()
}
function releaseAssist(event:PointerEvent){
 moveAssist(event)
 const press=assistPress
 if(press?.pointer!==event.pointerId)return
 const bounds=(event.currentTarget as HTMLButtonElement).getBoundingClientRect()
 if(event.timeStamp-press.started>=380||event.clientX<bounds.left||event.clientX>bounds.right||
    event.clientY<bounds.top||event.clientY>bounds.bottom)clearAssist()
}
function interruptTouch(event:PointerEvent){
 clearAssist()
 if(event.pointerType==='touch'&&!event.isPrimary)cancel()
}
function askAssistant(event:MouseEvent){
 const pressed=assistPress
 clearAssist()
 // Keyboard and assistive technology activate the native button without a pointer.
 if(event.detail!==0&&(!pressed||event.timeStamp-pressed.started>=380))return
 const prompt=scope.value==='week'
  ?'请帮我安排 '+week.value[0]+' 至 '+weekEnd.value+' 的家庭待办。'
  :'请帮我安排 '+selected.value+' 的家庭待办。'
 void router.push({path:'/assistant',query:{prompt}})
}
function toggleCalendar(){calendarOpen.value=!calendarOpen.value;month.value=selected.value.slice(0,7);jumpOpen.value=false}
function jumpMonth(value:number){
 const year=Number(yearInput.value)
 if(!Number.isInteger(year)||year<1||year>9999)return
 month.value=String(year).padStart(4,'0')+'-'+String(value).padStart(2,'0')
 jumpOpen.value=false
}
function toggleRecords(day:string){
 const next=new Set(expanded.value)
 if(next.has(day))next.delete(day);else next.add(day)
 expanded.value=next
}
watch(today,(value,old)=>{if(selected.value===old&&active.value)goToday()})
watch(()=>route.fullPath,()=>{
 if(!active.value)return
 if(route.query.notification==='today'){goToday();return}
 if(validDate(route.query.date)&&route.query.date!==selected.value){
  selected.value=route.query.date
  month.value=selected.value.slice(0,7)
 }
 if(validDate(route.query.date))scope.value=route.query.range==='week'?'week':'day'
 if(route.query.view==='calendar')calendarOpen.value=true
})
watch([active,selected,scope],([visible,date,range])=>{
 if(visible)emit('android-calendar-context',{date,range})
},{immediate:true,flush:'sync'})

async function loadRecords(){
 const token=++recordRequest
 if(!active.value){loading.value=false;return}
 const from=range.value[0]!,to=range.value[range.value.length-1]!,key=from+':'+to
 if(key!==lastRange){
  const saved=recordsByRange.get(key)
  records.value=saved?.entries??[];recordDates.value=saved?.dates??[];lastRange=key
 }
 loading.value=true;historyError.value=''
 try{
  const result=await readTimeline(from,to,'entries')
  if(token===recordRequest){
   if(recordsByRange.size>=12&&!recordsByRange.has(key))recordsByRange.delete(recordsByRange.keys().next().value!)
   recordsByRange.set(key,result)
   records.value=result.entries;recordDates.value=result.dates
   const local=justCompleted.value
   if(local&&!local.historyKey){
    const logged=result.entries.find(entry=>entry.kind==='completed'&&entry.id===local.task.id&&entry.date===local.date)
    if(logged)local.historyKey=logged.key
   }
  }
 }catch(e){if(token===recordRequest)historyError.value=messageOf(e)}
 finally{if(token===recordRequest)loading.value=false}
}
async function loadMarkers(){
 const token=++markerRequest
 if(!active.value||!calendarOpen.value)return
 markersError.value=''
 const days=monthDays.value.filter((day):day is string=>day!==null)
 try{
  const result=await readTimeline(days[0]!,days[days.length-1]!,'markers')
  if(token===markerRequest)monthDates.value=result.dates
 }catch(e){if(token===markerRequest)markersError.value=messageOf(e)}
}
watch(businessRevision,()=>{
 recordsByRange.clear()
 if(!active.value){
  records.value=[];recordDates.value=[];monthDates.value=[];lastRange=''
  justCompleted.value=undefined
 }
},{flush:'sync'})
watch([()=>range.value.join(','),active,businessRevision],loadRecords,{immediate:true})
watch([month,calendarOpen,active,businessRevision],loadMarkers,{immediate:true})

type TaskCard={key:string;id:number;name:string;time:string;scheduled:string;done:boolean;completedDate?:string|null;editable?:Reminder;logId?:number;note?:string}
function pendingCard(row:Reminder):TaskCard{
 return {key:'task:'+row.id,id:row.id,name:row.name,time:row.reminder_time,scheduled:row.due_date,done:!!row.done,editable:row}
}
const groups=computed(()=>range.value.map(date=>{
 const logs=records.value.filter(entry=>entry.date===date)
 const completed=logs.filter(entry=>entry.kind==='completed')
 const completedById=new Set<number>()
 const completedTasks=completed.map((row):TaskCard=>{
  const key=completedById.has(row.id)?row.key:'task:'+row.id
  completedById.add(row.id)
  return {key,id:row.id,name:row.name,time:row.time,scheduled:row.scheduledDate??row.date,done:true,completedDate:row.completedDate,editable:remindersById.value.get(row.id),logId:row.logId,note:row.note}
 })
 const local=justCompleted.value
 if(local?.date===date&&!local.historyKey&&!completedById.has(local.task.id)){
  const {id,name}=local.task
  completedById.add(id);completedTasks.push({key:'task:'+id,id,name,time:'',scheduled:date,done:true,completedDate:today.value})
 }
 const planned=state.value.reminders.filter(row=>onSchedule(row,date,today.value)&&!completedById.has(row.id)
  &&(scope.value==='day'||date!==today.value||row.due_date===date||row.due_date<range.value[0]!)).sort(compareReminders)
 const attention=state.value.items.filter(item=>needsAttention(item,date,today.value))
  .sort((a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999')||a.id-b.id)
 return {date,tasks:[...planned.filter(row=>!row.done).map(pendingCard),...planned.filter(row=>row.done).map(pendingCard),...completedTasks],attention,records:logs.filter((row):row is HistoryEntry&{kind:keyof typeof labels}=>row.kind!=='completed')}
}))
const unscheduled=computed(()=>({
 date:'',tasks:(moveGroups.value.get('')??[]).map(pendingCard),attention:[],records:[],
}))
const dateGroups=computed(()=>scope.value==='day'?groups.value:groups.value.filter(group=>group.tasks.length||group.attention.length||group.records.length))
const unscheduledOpen=ref(true)
watch(()=>unscheduled.value.tasks.length,(count,old)=>{if(count>old)unscheduledOpen.value=true})
const visibleGroups=computed(()=>[...dateGroups.value,...(unscheduled.value.tasks.length?[unscheduled.value]:[])])
const hasContent=computed(()=>visibleGroups.value.some(group=>group.tasks.length||group.attention.length||group.records.length))
const canGoToday=computed(()=>selected.value!==today.value||scope.value==='week'||calendarOpen.value)
function taskSubtitle(task:{time:string;scheduled:string;done:boolean;completedDate?:string|null},date:string){
 if(task.done)return [task.time,'已完成'+(task.completedDate&&task.completedDate!==date?'于 '+shortDate(task.completedDate):'')].filter(Boolean).join(' · ')
 return [task.scheduled&&task.scheduled<date?'已逾期 · '+shortDate(task.scheduled):'',task.time].filter(Boolean).join(' · ')
}
function itemLink(id:number){return {path:'/items/'+id,query:{source:'reminders',...routeQuery()}}}
function editLink(task:Reminder){return {path:'/reminders/edit',query:{...routeQuery(),edit:String(task.id)}}}
function openTaskMenu(card:TaskCard){
 if(active.value&&!taskBusy.value&&(card.logId||card.editable))menuCard.value=card
}
watch([active,selected,scope],()=>{cancel();clearAssist();menuCard.value=undefined;historyEdit.value=undefined})
function completionFor(card:TaskCard):CompletionRecord|undefined{
 return card.logId?{id:card.logId,name:card.name,note:card.note??card.editable?.note??''}:undefined
}
function editTask(card:TaskCard){
 menuCard.value=undefined
 const history=completionFor(card)
 if(history)historyEdit.value=history
 else if(card.editable)void router.push(editLink(card.editable))
}
async function moveFromMenu(position:'before'|'after'){
 const task=menuTask.value,anchor=menuPeers.value[position==='before'?0:1]
 if(!task||!anchor||taskBusy.value)return
 menuCard.value=undefined
 try{await moveReminder(task,anchor,position)}
 catch{/* The shared operation feedback reports the failure. */}
}
async function deleteFromMenu(){
 const card=menuCard.value,task=card?.editable
 if(!card||(!card.logId&&!task)||taskBusy.value)return
 deleting.value=true;operationError.value='';menuCard.value=undefined
 try{
  const {generation}=await getUiContext();await nextTick()
  if(!active.value)return
  const title=card.logId?'删除完成记录':'删除待办'
  const effect=card.logId?'这次完成记录将被移除。':task?.period_unit==='none'?'这条待办及其完成记录将被删除。':'这条待办的后续安排和完成记录将被删除。'
  if(!await confirmAction({title,message:`确认删除「${card.name}」？${effect}`,confirmText:title,danger:true}))return
  if((await getUiContext()).generation!==generation||!card.logId&&remindersById.value.get(card.id)?.name!==card.name)throw new Error('待办已变化，请重新核对。')
  try{
   const history=completionFor(card)
   if(history){
    await changeCompletion(history,generation)
    records.value=records.value.filter(entry=>entry.logId!==history.id)
   }else{await api('/reminders/'+card.id,'DELETE');await load()}
  }catch(failure){
   await reloadAfterExternalChange()
   if(card.logId||loadError.value||remindersById.value.has(card.id))throw failure
  }
  uiReceipt.value=null;uiError.value='';uiMessage.value=card.logId?'完成记录已删除':'待办已删除'
 }catch(failure){operationError.value=messageOf(failure)}
 finally{deleting.value=false}
}
function dueLabel(item:Item,date:string){
 if(item.due_date===date)return '当天到期'
 if(date!==today.value||!item.attention||!item.due_date)return ''
 if(item.days_left!==null&&item.days_left<0)return '已过期'
 return shortDate(item.due_date)+'到期'
}
watch(uiReceipt,receipt=>{
 const local=justCompleted.value
 if(!local||receipt?.status!=='undone'||receipt.request_id!==local.requestId)return
 justCompleted.value=undefined
 if(local.historyKey)records.value=records.value.filter(entry=>entry.key!==local.historyKey)
 recordsByRange.clear()
},{flush:'sync'})
async function complete(id:number,date:string){
 const task=remindersById.value.get(id)
 if(!task)return
 operationError.value=''
 try{
  const receipt=await runUiAction('complete',[id],{},undefined,committed=>{
   if(committed.status==='committed')justCompleted.value={task,date:date||today.value,requestId:committed.request_id}
  })
  const next=receipt.results[0]?.next_date
  uiMessage.value=typeof next==='string'?'已完成本次，下次 '+next:'待办已完成'
 }catch{/* The shared operation feedback reports the failure. */}
}
function purchase(amount:number){
 if(!quantity.value)return
 const prompt=newPurchasePrompt(quantity.value,amount)
 quantity.value=undefined
 void router.push({path:'/assistant',query:{prompt}})
}
</script>

<template>
 <div class="android-today" @pointerdown.capture="interruptTouch" @touchmove="preventScroll">
  <header class="android-topbar">
   <h1>待办</h1>
   <button class="android-assist-action" type="button" @pointerdown="startAssist" @pointermove="moveAssist"
    @pointerup="releaseAssist" @pointercancel="clearAssist" @contextmenu.prevent="clearAssist" @click="askAssistant">
    <MessageCircle :size="17" aria-hidden="true"/>让助手安排
   </button>
  </header>
  <section class="android-calendar" aria-label="日历">
   <div class="android-calendar-top">
    <button type="button" class="android-calendar-title" :aria-expanded="calendarOpen" aria-controls="android-month" @click="toggleCalendar">
     <CalendarDays :size="18" aria-hidden="true"/><span>{{monthTitle(calendarOpen?month:selected.slice(0,7))}}</span>
     <ChevronDown class="motion-chevron" :class="{expanded:calendarOpen}" :size="16" aria-hidden="true"/>
    </button>
    <button v-if="canGoToday" type="button" class="android-text-button" @click="goToday">回到今天</button>
   </div>
   <div v-if="!calendarOpen" class="android-week-line">
    <button type="button" class="android-icon" aria-label="上一周" @click="moveWeek(-1)"><ChevronLeft :size="17"/></button>
    <div v-calendar-swipe="moveWeek" v-state-motion.local="week[0]" class="android-week date-swipe"
     :style="{'--chosen-day':week.indexOf(selected)}">
     <button v-for="date in week" :key="date" type="button" :class="{chosen:date===selected,today:date===today}" :aria-pressed="date===selected" :aria-label="date+' '+weekday(date)" @click="pickDate(date)">
      <small>{{weekday(date).slice(1)}}</small><b>{{Number(date.slice(8))}}</b><i :class="{marked:marked.has(date)}" aria-hidden="true"/>
     </button>
    </div>
    <button type="button" class="android-icon" aria-label="下一周" @click="moveWeek(1)"><ChevronRight :size="17"/></button>
   </div>
   <section v-if="calendarOpen" id="android-month" class="android-month motion-reveal" aria-label="月历">
    <div class="android-month-top">
     <button class="android-icon" type="button" aria-label="上个月" @click="changeMonth(-1)"><ChevronLeft :size="20"/></button>
     <button class="android-text-button" type="button" :aria-expanded="jumpOpen" @click="jumpOpen=!jumpOpen;yearInput=Number(month.slice(0,4))">{{jumpOpen?'返回月历':'跳转年月'}} <ChevronDown class="motion-chevron" :class="{expanded:jumpOpen}" :size="14" aria-hidden="true"/></button>
     <button class="android-icon" type="button" aria-label="下个月" @click="changeMonth(1)"><ChevronRight :size="20"/></button>
    </div>
    <div v-if="jumpOpen" class="android-month-jump motion-reveal">
     <label>年份 <input v-model.number="yearInput" type="number" min="1" max="9999" inputmode="numeric"/></label>
     <div><button v-for="n in 12" :key="n" type="button" class="android-pill" :disabled="!Number.isInteger(yearInput)||yearInput<1||yearInput>9999" @click="jumpMonth(n)">{{n}} 月</button></div>
    </div>
    <div v-else v-calendar-swipe="changeMonth" v-state-motion.local="month" class="android-month-grid date-swipe motion-reveal">
     <span v-for="header in headers" :key="header" class="weekday">{{header}}</span>
     <template v-for="(date,index) in monthDays" :key="date||'blank-'+index">
      <button v-if="date" type="button" :class="{chosen:date===selected,today:date===today}" :aria-pressed="date===selected" :aria-label="date+(marked.has(date)?' 有记录':'')" @click="pickDate(date);calendarOpen=false">
       {{Number(date.slice(8))}}<i :class="{marked:marked.has(date)}" aria-hidden="true"/>
      </button><span v-else aria-hidden="true"/>
     </template>
    </div>
    <button v-if="markersError" class="android-text-button" type="button" @click="loadMarkers">日历标记未能读取，重试</button>
   </section>
  </section>
  <div class="android-section-bar">
   <div class="agenda-title">
    <h2 v-state-motion.local.subtle="selected+scope">{{scope==='week'?shortDate(week[0]!)+' – '+shortDate(weekEnd):selected===today?'今天':shortDate(selected)}}</h2>
    <span class="android-kicker">{{scope==='week'?'一周安排':weekday(selected)}}</span>
   </div>
   <button type="button" class="android-pill" :aria-pressed="scope==='week'" @click="changeScope">{{scope==='week'?'看当天':'看整周'}}</button>
  </div>
  <p v-if="operationError" class="android-note field-error" role="alert">{{operationError}}</p>
  <div v-if="historyError" class="android-error motion-reveal" role="alert"><span>未能读取记录。{{historyError}}</span><button class="android-text-button" type="button" @click="loadRecords">重试</button></div>
  <span class="sr-only" role="status">{{dragging?'拖到想放的位置，松开保存顺序':''}}</span>
  <div v-if="hasContent" class="android-day-stream">
   <article v-for="group in visibleGroups" :key="group.date" class="android-day" :class="{'week-group':scope==='week'&&group.date}">
    <aside v-if="scope==='week'&&group.date" class="android-date-stub"><strong>{{Number(group.date.slice(8))}}</strong><small>{{weekday(group.date)}}</small></aside>
    <div class="android-day-content">
     <section v-if="group.tasks.length" class="android-group">
      <h3 v-if="group.date">待办</h3>
      <h3 v-else>
       <button class="unscheduled-toggle" type="button" :aria-expanded="unscheduledOpen" :disabled="dragging" @click="unscheduledOpen=!unscheduledOpen">
        未安排日期 <span>{{group.tasks.length}}</span><ChevronDown class="motion-chevron" :class="{expanded:unscheduledOpen}" :size="17" aria-hidden="true"/>
       </button>
      </h3>
      <TransitionGroup v-if="group.date||unscheduledOpen" tag="div" class="task-reorder-list" move-class="task-reorder-move" :css="false">
      <div v-for="task in project(group.tasks,row=>row.id,sortGroup)" :key="task.key" class="android-row android-task-row"
       :data-sort-id="sortGroup(task)!==undefined?task.id:undefined" :data-sort-group="sortGroup(task)" :data-sort-key="task.key"
       :class="{'task-reorder-placeholder':placeholder?.dataset.sortKey===task.key,'task-row-completed':task.done}"
       @pointerdown="start($event,pressTarget(task))" @click.capture="suppressClick($event,task.key)" @contextmenu="context($event,pressTarget(task))">
       <button v-if="!task.done" class="android-check" type="button" :disabled="taskBusy" :aria-label="'完成'+task.name" @click="complete(task.id,group.date)"><span/></button>
       <button v-else-if="justCompleted?.task.id===task.id&&justCompleted.date===group.date&&uiReceipt?.request_id===justCompleted.requestId&&uiReceipt?.can_undo" class="android-check completed" type="button" :disabled="taskBusy" :aria-label="'撤销完成'+task.name" @click="undoUiAction"><Check class="motion-check" :size="15" aria-hidden="true"/></button>
       <span v-else class="android-check completed" aria-label="已完成"><Check class="motion-check" :size="15" aria-hidden="true"/></span>
       <RouterLink v-if="task.editable&&!task.done" :to="editLink(task.editable)" class="android-row-copy" :draggable="false"><strong>{{task.name}}</strong><small v-if="taskSubtitle(task,group.date)">{{taskSubtitle(task,group.date)}}</small></RouterLink>
       <button v-else-if="task.logId||task.editable" class="android-row-copy android-history-task" type="button" data-reorder-menu @click="editTask(task)"><strong>{{task.name}}</strong><small>{{taskSubtitle(task,group.date)}}</small></button>
       <div v-else class="android-row-copy"><strong>{{task.name}}</strong><small>{{taskSubtitle(task,group.date)}}</small></div>
       <button v-if="task.editable||task.logId" class="android-icon android-task-more" :class="{'android-task-grip':!task.done&&task.editable&&canMove(task.editable)}" data-reorder-menu type="button" :disabled="taskBusy" :aria-label="'更多操作：'+task.name" :title="!task.done&&task.editable&&canMove(task.editable)?'按住拖动，轻点打开操作':'更多操作'" @click="openTaskMenu(task)"><component :is="!task.done&&task.editable&&canMove(task.editable)?GripVertical:Ellipsis" :size="18" aria-hidden="true"/></button>
      </div>
      </TransitionGroup>
     </section>
     <section v-if="group.attention.length" class="android-group">
      <h3>库存提醒</h3>
      <div v-for="item in group.attention" :key="item.id" class="android-row">
       <ItemGlyph :category="item.category" style="--glyph-size:36px"/>
       <RouterLink :to="itemLink(item.id)" class="android-row-copy"><strong>{{item.name}}</strong><small>{{[dueLabel(item,group.date),item.location,'剩 '+item.quantity+' '+item.unit].filter(Boolean).join(' · ')}}</small></RouterLink>
       <button v-if="group.date===today&&item.low_stock" type="button" class="android-pill" :disabled="uiBusy||!!uiPending" @click="quantity=item">补货</button>
       <ChevronRight v-else :size="16" aria-hidden="true"/>
      </div>
     </section>
     <section v-if="group.records.length" class="android-group">
      <h3>物品记录</h3>
      <RouterLink v-for="entry in (expanded.has(group.date)?group.records:group.records.slice(0,3))" :key="entry.key" :to="itemLink(entry.id)" class="android-row android-record-row">
       <time>{{entry.time}}</time><div class="android-row-copy"><strong>{{entry.name}}</strong><small v-if="entry.detail">{{entry.detail}}</small></div><span class="android-record-kind">{{labels[entry.kind]}}</span>
      </RouterLink>
      <button v-if="group.records.length>3" class="android-text-button" type="button" :aria-expanded="expanded.has(group.date)" @click="toggleRecords(group.date)">{{expanded.has(group.date)?'收起记录':'展开其余 '+(group.records.length-3)+' 条'}}</button>
     </section>
    </div>
   </article>
  </div>
  <div v-else-if="!historyError" class="android-empty" role="status">
   <img v-if="!loading&&scope==='day'" class="android-empty-art illustrated-empty-art-image" :src="reminderArt" alt="" width="96" height="72"/>
   <p>{{loading?'正在读取记录…':scope==='week'?'这周还没有安排或记录。':'这天还没有待办或记录。'}}</p>
  </div>
  <Transition name="panel"><QuantitySheet v-if="active&&quantity" :item="state.items.find(item=>item.id===quantity?.id)||quantity" mode="restock" @close="quantity=undefined" @purchase="purchase"/></Transition>
  <Transition name="panel"><Modal v-if="active&&menuCard" :title="menuCard.name" @close="menuCard=undefined">
   <div class="android-task-actions">
    <button type="button" class="button secondary" @click="editTask(menuCard)"><Pencil :size="17" aria-hidden="true"/>编辑待办</button>
    <button v-if="menuPeers[0]" type="button" class="button secondary" @click="moveFromMenu('before')"><ArrowUp :size="17" aria-hidden="true"/>上移</button>
    <button v-if="menuPeers[1]" type="button" class="button secondary" @click="moveFromMenu('after')"><ArrowDown :size="17" aria-hidden="true"/>下移</button>
    <button type="button" class="button danger-quiet" :disabled="deleting||uiBusy||!!uiPending" @click="deleteFromMenu"><Trash2 :size="17" aria-hidden="true"/>{{menuCard.logId?'删除完成记录':'删除待办'}}</button>
   </div>
  </Modal></Transition>
  <Transition name="panel"><ReminderCompletionEditor v-if="active&&historyEdit" :record="historyEdit" @close="historyEdit=undefined" @saved="historyEdit=undefined"/></Transition>
 </div>
</template>
