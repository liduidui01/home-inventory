<script setup lang="ts">
import {computed} from 'vue'
import AppSelect from './AppSelect.vue'
import DateTimeField from './DateTimeField.vue'
import {repeatOptions,type ReminderForm} from '../lib/reminders'
import {isAndroid} from '../platform'

const props=defineProps<{form:ReminderForm;preferredDate?:string}>()
const date=computed({
 get:()=>props.form.due_date,
 set:value=>{
  props.form.due_date=value
  if(value)return
  props.form.reminder_time=''
  props.form.reminder_days=0
  props.form.period_unit='none'
  props.form.period_interval=1
 },
})
const time=computed({
 get:()=>props.form.reminder_time,
 set:value=>{
  props.form.reminder_time=value
  if(!value)props.form.reminder_days=0
 },
})
const period=computed({
 get:()=>props.form.period_unit,
 set:value=>{
  props.form.period_unit=value
  if(value==='none')props.form.period_interval=1
 },
})
</script>

<template>
 <div class="task-options">
  <DateTimeField v-if="isAndroid" v-model="date" label="安排日期" name="due_date" :start-date="preferredDate" inline-label/>
  <div v-else class="task-date">
   <label class="standalone-field"><span>安排日期</span><DateTimeField v-model="date" label="安排日期" name="due_date" :start-date="preferredDate"/></label>
   <button v-if="date" class="task-clear" type="button" @click="date=''">清除日期</button>
  </div>
  <details :open="Boolean(form.reminder_time||form.period_unit!=='none'||form.note)||undefined" @invalid.capture="($event.currentTarget as HTMLDetailsElement).open=true">
   <summary>{{date?'提醒、重复和备注':'备注'}}</summary>
   <div class="task-option-fields">
    <template v-if="date">
     <div class="task-date">
      <label class="standalone-field"><span>提醒时间 <small>选填</small></span><DateTimeField v-model="time" label="提醒时间" name="reminder_time" type="time" blank-time/></label>
      <button v-if="time" class="task-clear" type="button" @click="time=''">取消提醒</button>
     </div>
     <label v-if="time" class="standalone-field"><span>提前提醒天数</span><input v-model.number="form.reminder_days" name="reminder_days" type="number" min="0" step="1" required/></label>
     <label class="standalone-field"><span>重复</span><AppSelect v-model="period" label="重复" name="period_unit" :options="repeatOptions"/></label>
     <label v-if="form.period_unit!=='none'" class="standalone-field"><span>间隔</span><input v-model.number="form.period_interval" name="period_interval" type="number" min="1" step="1" required/></label>
    </template>
    <label class="standalone-field"><span>备注</span><textarea v-model="form.note" name="note" rows="2"/></label>
   </div>
  </details>
 </div>
</template>

<style scoped>
.task-options,.task-option-fields{display:grid;gap:12px;min-width:0}
.task-options label{display:grid;gap:5px;min-width:0}
.task-options label small{font-weight:400;color:var(--muted)}
.task-date{display:flex;align-items:end;gap:8px}
.task-date>label{flex:1}
.task-clear{min-height:44px;padding:4px 8px;border:0;background:transparent;color:var(--muted)}
.task-clear:hover,.task-clear:active{color:var(--ink)}
.task-options summary{display:list-item;align-content:center;min-height:44px;cursor:pointer;color:var(--muted)}
.task-option-fields{padding:4px 0 0}
</style>
