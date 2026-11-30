import type {Reminder} from '../types'
import {runUiAction,uiMessage} from './ui-actions'
import {api,load} from '../store'
import {isAndroid} from '../platform'

export interface CompletionRecord {id:number;name:string;note:string;reminder_id?:number;scheduled_date?:string;completed_at?:string}
export async function changeCompletion(record:CompletionRecord,generation:string,edit?:{name:string;note:string}){
 await api('/reminder-completions/'+record.id,edit?'PUT':'DELETE',{
  generation,expected_name:record.name,expected_note:record.note,...edit,
 })
 await load()
}

export const repeatOptions=[
 {value:'none',label:'不重复'}, {value:'day',label:'按天'}, {value:'week',label:'按周'},
 {value:'month',label:'按月'}, {value:'year',label:'按年'},
] as const

export function reminderForm(task?:Reminder){
 return {name:task?.name??'',due_date:task?.due_date??'',reminder_days:task?.reminder_days??0,
  reminder_time:task?.reminder_time??'',period_unit:task?.period_unit??'none',period_interval:task?.period_interval??1,note:task?.note??''}
}
export type ReminderForm=ReturnType<typeof reminderForm>

export function compareReminders(a:Reminder,b:Reminder){
 return a.due_date.localeCompare(b.due_date)||
  (a.sort_order??Number.MAX_SAFE_INTEGER)-(b.sort_order??Number.MAX_SAFE_INTEGER)||
  a.reminder_time.localeCompare(b.reminder_time)||a.id-b.id
}

export async function moveReminder(task:Reminder,anchor:Reminder,position:'before'|'after'){
 await runUiAction('reorder_reminder',[task.id],{anchor:anchor.id,date:task.due_date,position},undefined,false)
 if(!isAndroid)uiMessage.value='待办顺序已更新'
}
