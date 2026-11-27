<script setup lang="ts">
import {computed,ref} from 'vue'
import {CalendarDays,ChevronLeft,ChevronRight,Clock3} from 'lucide-vue-next'
import {isAndroid} from '../platform'
import {localDateText,monthCells,monthMove,validDate} from '../lib/calendar'
import Modal from './Modal.vue'

defineOptions({inheritAttrs:false})
const props=withDefaults(defineProps<{label:string;type?:'date'|'time';required?:boolean;disabled?:boolean;startDate?:string;blankTime?:boolean;inlineLabel?:boolean}>(),{type:'date'})
const model=defineModel<string>({required:true})
const open=ref(false),manual=ref(false),month=ref(''),selected=ref('')
const year=ref(''),monthNumber=ref(''),day=ref(''),hours=ref(''),minutes=ref('')
const weekdays=['一','二','三','四','五','六','日']
const days=computed(()=>monthCells(month.value))
const display=computed(()=>props.type==='time'?model.value:validDate(model.value)?`${Number(model.value.slice(0,4))} 年 ${Number(model.value.slice(5,7))} 月 ${Number(model.value.slice(8))} 日`:'')
const pad=(value:string,width=2)=>value.padStart(width,'0')
const validNumber=(value:string,maximum:number,minimum=0)=>/^\d+$/.test(value)&&Number(value)>=minimum&&Number(value)<=maximum
const value=computed(()=>{
 if(props.type==='time')return validNumber(hours.value,23)&&validNumber(minutes.value,59)?`${pad(hours.value)}:${pad(minutes.value)}`:''
 if(!manual.value)return selected.value
 if(!validNumber(year.value,9999,1)||!validNumber(monthNumber.value,12,1)||!validNumber(day.value,31,1))return ''
 const date=`${pad(year.value,4)}-${pad(monthNumber.value)}-${pad(day.value)}`
 return validDate(date)?date:''
})
function dateParts(date:string){[year.value,monthNumber.value,day.value]=date.split('-') as [string,string,string]}
function show(){
 const date=validDate(model.value)?model.value:validDate(props.startDate)?props.startDate:localDateText()
 selected.value=validDate(model.value)?model.value:''
 month.value=date.slice(0,7);dateParts(date);manual.value=false
 const time=props.type==='time'&&/^\d\d:\d\d$/.test(model.value)?model.value:props.blankTime?'':'09:00'
 hours.value=time.slice(0,2);minutes.value=time.slice(3)
 open.value=true
}
function toggleManual(){
 if(!manual.value){dateParts(selected.value&&selected.value.startsWith(month.value)?selected.value:`${month.value}-01`);manual.value=true;return}
 if(value.value){selected.value=value.value;month.value=value.value.slice(0,7)}
 manual.value=false
}
function choose(next:string){model.value=next;open.value=false}
</script>

<template>
 <template v-if="isAndroid">
  <button v-bind="$attrs" type="button" class="android-field-trigger" aria-haspopup="dialog" :aria-expanded="open" :aria-label="display?`${label}，${display}`:label" :disabled="disabled" @click="show">
   <span v-if="inlineLabel" class="date-field-caption"><span>{{label}}</span><span>{{display||'未安排'}}</span></span>
   <span v-else>{{display||'选择'+label}}</span><component :is="type==='date'?CalendarDays:Clock3" :size="18" aria-hidden="true"/>
  </button>
  <Teleport to="body">
   <Transition name="panel"><Modal v-if="open" :title="label" :show-pending="false" @close="open=false">
    <template v-if="type==='date'&&!manual">
     <div class="android-picker-month">
      <button class="android-icon" type="button" aria-label="上个月" :disabled="month==='0001-01'" @click="month=monthMove(month,-1)"><ChevronLeft :size="20" aria-hidden="true"/></button>
      <button class="android-pill" type="button" aria-label="输入年月日" @click="toggleManual">{{Number(month.slice(0,4))}} 年 {{Number(month.slice(5))}} 月</button>
      <button class="android-icon" type="button" aria-label="下个月" :disabled="month==='9999-12'" @click="month=monthMove(month,1)"><ChevronRight :size="20" aria-hidden="true"/></button>
     </div>
     <div class="android-picker-days" role="group" :aria-label="label">
      <span v-for="name in weekdays" :key="name" aria-hidden="true">{{name}}</span>
      <template v-for="(date,index) in days" :key="index">
       <button v-if="date" type="button" :aria-label="date" :aria-pressed="selected===date" @click="selected=date">{{Number(date.slice(8))}}</button>
       <span v-else aria-hidden="true"/>
      </template>
     </div>
    </template>
    <form v-else class="android-picker-numbers" @submit.prevent="value&&choose(value)">
     <template v-if="type==='time'">
      <label>小时<input v-model="hours" inputmode="numeric" maxlength="2" required/></label>
      <label>分钟<input v-model="minutes" inputmode="numeric" maxlength="2" required/></label>
     </template>
     <template v-else>
      <label>年<input v-model="year" inputmode="numeric" maxlength="4" required/></label>
      <label>月<input v-model="monthNumber" inputmode="numeric" maxlength="2" required/></label>
      <label>日<input v-model="day" inputmode="numeric" maxlength="2" required/></label>
     </template>
    </form>
    <p v-if="(type==='time'?(!blankTime||Boolean(hours||minutes)):manual)&&!value" class="field-error" role="status">{{type==='time'?'小时为 0–23，分钟为 0–59。':'请输入有效的年月日。'}}</p>
    <footer>
     <button v-if="type==='date'&&manual" type="button" class="button secondary" @click="toggleManual">查看日历</button>
     <button v-else-if="type==='date'&&!required&&model" type="button" class="button secondary" @click="choose('')">清除日期</button>
     <button v-else-if="type==='date'" type="button" class="button secondary" @click="choose(localDateText())">今天</button>
     <button type="button" class="button primary" :disabled="!value" @click="choose(value)">确定</button>
    </footer>
   </Modal></Transition>
  </Teleport>
 </template>
 <input v-else v-bind="$attrs" v-model="model" :type="type" :required="required" :disabled="disabled"/>
</template>

<style scoped>
.date-field-caption{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;column-gap:12px}
.date-field-caption span:first-child{color:var(--android-muted);font-size:.875rem}
.date-field-caption span:last-child{font-weight:650;font-variant-numeric:tabular-nums}
</style>
