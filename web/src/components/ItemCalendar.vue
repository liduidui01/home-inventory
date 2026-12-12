<script setup lang="ts">
import { vCalendarSwipe } from '../lib/calendar-swipe'
import { vStateMotion } from '../lib/state-motion'
import {computed,nextTick,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {ChevronLeft,ChevronRight,ChevronDown,CalendarDays,Package,BellRing} from 'lucide-vue-next'
import {state} from '../store'
import {calendarEvents,dateInMonth,localDateText,monthCells,monthMove,validDate} from '../lib/calendar'
import type {CalendarEvent} from '../lib/calendar'
import PageControls from './PageControls.vue'
import Modal from './Modal.vue'
const emit=defineEmits<{editReminder:[id:number];selectDate:[date:string]}>(),route=useRoute(),router=useRouter()
type CalendarMode='due'|'purchase'
const readMode=(value:unknown):CalendarMode=>value==='purchase'?'purchase':'due'
const readPage=(value:unknown)=>typeof value==='string'&&/^[1-9]\d*$/.test(value)?Math.min(10000,Number(value)):1
const today=ref(localDateText()),selected=ref(validDate(route.query.date)?route.query.date:today.value),month=ref(selected.value.slice(0,7)),mode=ref(readMode(route.query.mode))
const page=ref(readPage(route.query.calendar_page)),pageSize=30
const contentMode=computed({get:()=>mode.value,set:(value:CalendarMode)=>selectDate(selected.value,value)})
const pickingMonth=ref(false),draftYear=ref(''),draftMonth=ref(1),yearError=ref('')
const events=computed(()=>calendarEvents(state.value.items,state.value.reminders,mode.value))
const groups=computed(()=>{const map=new Map<string,CalendarEvent[]>();for(const event of events.value){const existing=map.get(event.date);if(existing)existing.push(event);else map.set(event.date,[event])}return map})
const cells=computed(()=>monthCells(month.value)),daily=computed(()=>groups.value.get(selected.value)||[]),visible=computed(()=>daily.value.slice((page.value-1)*pageSize,page.value*pageSize))
const count=computed(()=>events.value.filter(event=>event.date.startsWith(month.value)).length)
watch(selected,date=>emit('selectDate',date),{immediate:true,flush:'sync'})
watch(()=>route.query,query=>{
 if(route.path!=='/reminders'||query.view!=='calendar')return
 if(validDate(query.date)&&query.date!==selected.value){selected.value=query.date;month.value=query.date.slice(0,7)}
 mode.value=readMode(query.mode);page.value=readPage(query.calendar_page)
})
function selectPage(value:number){
 page.value=value
 void router.replace({path:'/reminders',query:{...route.query,date:selected.value,mode:mode.value,calendar_page:value>1?String(value):undefined}})
}
function selectDate(date:string,nextMode=mode.value){
 if(date===selected.value&&nextMode===mode.value)return
 selected.value=date;mode.value=nextMode;selectPage(1)
}
function move(delta:number){
 const next=monthMove(month.value,delta)
 if(next===month.value)return
 month.value=next
 selectDate(next===today.value.slice(0,7)?today.value:next+'-01')
}
async function navigateDate(event:KeyboardEvent){
 if(event.altKey||event.metaKey||event.ctrlKey||event.isComposing)return
 const offsets:Record<string,number>={ArrowLeft:-1,ArrowRight:1,ArrowDown:7,ArrowUp:-7}
 const delta=offsets[event.key]
 if(!delta||!(event.target instanceof HTMLButtonElement))return
 event.preventDefault()
 const grid=event.currentTarget as HTMLElement
 const date=new Date(selected.value+'T00:00:00Z')
 date.setUTCDate(date.getUTCDate()+delta)
 const next=date.toISOString().slice(0,10)
 if(!validDate(next))return
 month.value=next.slice(0,7)
 selectDate(next)
 await nextTick()
 grid.querySelector<HTMLElement>('.selected')?.focus()
}
function goToday(){today.value=localDateText();month.value=today.value.slice(0,7);selectDate(today.value)}
function chooseMonth(){draftYear.value=String(Number(month.value.slice(0,4)));draftMonth.value=Number(month.value.slice(5));yearError.value='';pickingMonth.value=true}
function quickYear(offset:number){draftYear.value=String(Math.max(1,new Date().getFullYear()+offset));yearError.value=''}
function applyMonth(){
 const year=draftYear.value.trim()
 if(!/^\d{1,4}$/.test(year)||Number(year)<1||Number(year)>9999){yearError.value='请输入 1 至 9999 之间的整数年份';return}
 const target=`${year.padStart(4,'0')}-${String(draftMonth.value).padStart(2,'0')}`
 month.value=target;selectDate(dateInMonth(selected.value,target));pickingMonth.value=false
}
function open(event:CalendarEvent){if(event.kind==='reminder')emit('editReminder',event.id);else void router.push({path:'/items',query:{item:String(event.id),...(event.archived?{scope:'archive'}:{})}})}
</script>
<template><section class="calendar-panel panel" aria-label="物品日历"><div class="calendar-heading"><div><h2><CalendarDays :size="21" aria-hidden="true"/> 物品日历</h2><p class="muted small">{{mode==='due'?'查看物品到期和待办事项，周期事项显示当前下一次日期。':'按购买日期回顾物品，已归档记录也会保留。'}}</p></div><label class="select-field"><span>日历内容</span><select v-model="contentMode" name="calendar-mode"><option value="due">到期与事项</option><option value="purchase">购买记录</option></select></label></div><div class="calendar-layout"><div><div class="calendar-navigation"><button class="icon-button" aria-label="上个月" :disabled="month==='0001-01'" @click="move(-1)"><ChevronLeft aria-hidden="true"/></button><h3 aria-live="polite"><button class="calendar-month-trigger" aria-label="选择年月" aria-haspopup="dialog" :aria-expanded="pickingMonth" @click="chooseMonth"><span>{{Number(month.slice(0,4))}} 年</span><span>{{Number(month.slice(5))}} 月</span><ChevronDown :size="16" aria-hidden="true"/></button></h3><button class="icon-button" aria-label="下个月" :disabled="month==='9999-12'" @click="move(1)"><ChevronRight aria-hidden="true"/></button><button class="button secondary compact" @click="goToday">今天</button></div><p class="muted small calendar-total">本月 {{count}} 条记录 · 点击日期查看</p><div v-calendar-swipe="move" v-state-motion.local="month" class="calendar-grid date-swipe" @keydown="navigateDate" role="group" aria-label="选择日期"><span v-for="day in ['一','二','三','四','五','六','日']" :key="day" class="calendar-weekday">{{day}}</span><template v-for="(date,index) in cells" :key="index"><button v-if="date" class="calendar-day" :tabindex="date===selected?0:-1" :class="{today:date===today,selected:date===selected}" :aria-pressed="date===selected" :aria-label="`${date}，${groups.get(date)?.length||0}条记录`" @click="selectDate(date)"><strong>{{Number(date.slice(8))}}</strong><span v-if="groups.has(date)" class="calendar-count">{{groups.get(date)!.length}}<span class="sr-only">条记录</span></span></button><span v-else class="calendar-day calendar-blank" aria-hidden="true"/></template></div></div><section v-state-motion.local.subtle="selected+mode" class="calendar-detail" aria-label="所选日期记录"><h3>{{selected}} <span class="section-count">{{daily.length}}</span></h3><ul v-if="daily.length"><li v-for="event in visible" :key="event.key"><span class="calendar-event-kind" :class="{reminder:event.kind==='reminder'}"><component :is="event.kind==='reminder'?BellRing:Package" :size="18" aria-hidden="true"/></span><button @click="open(event)"><strong>{{event.name}}</strong><small>{{event.kind==='reminder'?'家庭事项':event.kind==='purchase'?'购买记录':'物品到期'}}<template v-if="event.archived"> · 已归档</template></small><small>{{event.detail}}</small></button></li></ul><p v-else class="calendar-empty muted">这一天没有{{mode==='due'?'到期物品或家庭事项':'购买记录'}}。</p><PageControls :page="page" @update:page="selectPage" :total="daily.length" :page-size="pageSize" label="当天记录"/></section></div><Transition name="panel"><Modal v-if="pickingMonth" title="选择年月" class="adaptive-sheet" @close="pickingMonth=false"><form class="calendar-month-picker" novalidate @submit.prevent="applyMonth"><p class="muted small">选择要查看的年月，仅切换日历视图。</p><label class="calendar-year-field"><span>年份</span><input v-model="draftYear" name="calendar-year" inputmode="numeric" maxlength="4" autocomplete="off" :aria-invalid="!!yearError" :aria-describedby="yearError?'calendar-year-error':'calendar-year-hint'" @input="yearError=''"></label><p v-if="yearError" id="calendar-year-error" class="calendar-year-error" role="alert">{{yearError}}</p><p v-else id="calendar-year-hint" class="muted small">可输入 1 至 9999 年</p><div class="calendar-year-shortcuts"><button type="button" class="button secondary" @click="quickYear(0)">今年</button><button type="button" class="button secondary" @click="quickYear(-1)">去年</button></div><fieldset class="calendar-month-options"><legend>月份</legend><div><button v-for="number in 12" :key="number" type="button" :aria-pressed="draftMonth===number" :class="{selected:draftMonth===number}" @click="draftMonth=number">{{number}} 月</button></div></fieldset><footer class="calendar-picker-actions"><button type="button" class="button secondary" @click="pickingMonth=false">取消</button><button type="submit" class="button primary">查看该月</button></footer></form></Modal></Transition></section></template>
<style scoped>
.calendar-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}.calendar-heading h2{display:flex;align-items:center;gap:8px}.calendar-heading .select-field{flex-shrink:0}.calendar-layout{display:grid;grid-template-columns:minmax(300px,1.25fr) minmax(240px,1fr);gap:24px}.calendar-navigation{display:flex;align-items:center;gap:6px}.calendar-navigation h3{flex:1;min-width:0;margin:0;font-size:18px;text-align:center}.calendar-month-trigger{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:4px;min-height:44px;width:100%;border:0;border-radius:8px;background:transparent;color:var(--ink);font:inherit;cursor:pointer;padding:6px 2px}.calendar-month-trigger span{white-space:nowrap}.calendar-month-trigger svg{flex-shrink:0}.calendar-month-trigger:hover{background:var(--surface-muted)}.calendar-total{margin:10px 0}.calendar-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:5px}.calendar-weekday{text-align:center;padding:8px 0;color:var(--muted);font-size:13px}.calendar-day{display:flex;min-width:0;min-height:60px;flex-direction:column;align-items:center;justify-content:center;gap:2px;border:0;border-radius:12px;background:transparent;color:var(--ink)}.calendar-day:hover:not(.calendar-blank){background:var(--surface-muted)}.calendar-day strong{font-size:15px;font-weight:500}.calendar-day.today strong{color:var(--green);font-weight:700;text-decoration:underline;text-underline-offset:3px}.calendar-day.selected,.calendar-day.selected:hover{background:var(--green-soft);color:var(--green-dark)}.calendar-day.selected strong{font-weight:700}.calendar-count{line-height:1.5;padding:0 3px;background:var(--green-soft);color:var(--green-dark);min-width:20px;border-radius:5px;font-size:12px}.calendar-detail{min-width:0;border-left:1px solid var(--line);padding-left:24px}.calendar-detail h3{font-size:16px;margin:12px 0}.calendar-detail ul{list-style:none;padding:0;margin:0}.calendar-detail li{display:flex;align-items:flex-start;gap:10px;padding:12px 0;border-bottom:1px solid var(--line)}.calendar-event-kind{display:grid;place-items:center;width:36px;height:36px;border-radius:8px;background:var(--green-soft);color:var(--green);flex-shrink:0}.calendar-event-kind.reminder{background:var(--amber-soft);color:var(--amber)}.calendar-detail li button{flex:1;min-width:0;min-height:44px;text-align:left;border:0;background:none;color:var(--ink);padding:0}.calendar-detail strong{display:block;font-size:14px;overflow-wrap:anywhere}.calendar-detail small{display:block;color:var(--muted);font-size:12px;line-height:1.8}.calendar-empty{padding:32px 4px;line-height:1.8}@media(max-width:1000px){.calendar-layout{grid-template-columns:minmax(0,1fr)}.calendar-detail{border-left:0;border-top:1px solid var(--line);padding:16px 0 0}}@media(max-width:500px){.calendar-heading{flex-direction:column}.calendar-heading .select-field{width:100%;margin-bottom:14px}.calendar-day{min-height:52px}.calendar-grid{gap:3px}.calendar-navigation{gap:0}.calendar-navigation h3{font-size:16px}.calendar-navigation .button{padding:6px;font-size:12px}.calendar-navigation .icon-button{width:44px}.calendar-count{font-size:12px}}
@media(max-width:500px){.calendar-panel{padding:16px 0}.calendar-heading,.calendar-navigation,.calendar-total,.calendar-detail{padding-left:14px;padding-right:14px}.calendar-layout{gap:16px}}
@media(max-width:360px){.calendar-panel{margin-left:-14px;margin-right:-14px}.calendar-grid{gap:0}.calendar-day{border-radius:5px}}
.calendar-month-picker{min-width:0}.calendar-month-picker>p:first-child{margin-top:0}.calendar-year-field{display:flex;flex-direction:column;gap:8px}.calendar-year-field input{box-sizing:border-box;width:100%;min-width:0;min-height:44px;padding:10px 12px;font:inherit;font-size:var(--control-font-size)}.calendar-year-error{color:var(--red);font-size:14px;overflow-wrap:anywhere}.calendar-year-shortcuts{display:flex;gap:8px;margin:16px 0}.calendar-year-shortcuts .button{min-height:44px;min-width:72px}.calendar-month-options{padding:0;border:0;margin:0;min-width:0}.calendar-month-options legend{padding:0;margin-bottom:8px}.calendar-month-options>div{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.calendar-month-options button{min-width:0;min-height:44px;border:0;border-radius:10px;background:var(--surface-muted);color:var(--ink);font:inherit;padding:8px 4px;cursor:pointer}.calendar-month-options button.selected{background:var(--green-soft);color:var(--green-dark);font-weight:700}.calendar-picker-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:24px;flex-wrap:wrap}.calendar-picker-actions .button{min-height:44px}
@media(max-width:360px){.calendar-month-options>div{grid-template-columns:repeat(3,minmax(0,1fr))}}

.calendar-grid { grid-template-rows: auto repeat(6, minmax(56px,auto)); }
.calendar-grid .calendar-day {
 position: relative; justify-content: flex-start; min-height: 56px; padding: 4px 0;
 border-radius: 16px; transition: background-color var(--motion-fast),color var(--motion-fast);
}
.calendar-day strong { font-size: 16px; font-weight: 750; font-variant-numeric: tabular-nums; }
.calendar-count { min-width: 19px; line-height: 18px; border-radius: var(--radius-pill); }
.calendar-grid .calendar-day.selected { color: var(--on-accent); background: var(--accent); }
.calendar-day.selected strong { color: inherit; text-decoration: none; }
.calendar-day.selected .calendar-count { background: var(--surface); color: var(--accent-strong); }
.calendar-event-kind { border-radius: 12px; width: 40px; height: 40px; }
.calendar-detail h3 { font-size: 19px; font-weight: 800; }
@media(max-width:500px) {
 .calendar-heading h2 { font-size: 19px; margin: 0; }
 .calendar-heading p { margin: 6px 0; }
 .calendar-heading { gap: 4px; }
 .calendar-heading .select-field { display: flex; gap: 12px; align-items: center; margin-bottom: 6px; }
 .calendar-heading select { flex: 1; }
 .calendar-grid { grid-template-rows: auto repeat(6,50px); gap: 2px; }
 .calendar-grid .calendar-day { min-height: 50px; padding: 2px 0; border-radius: 13px; }
}
</style>
