import {api} from '../store'
import type {Item,Reminder} from '../types'
import {validDate} from '../lib/calendar'

export interface HistoryEntry {
 key:string
 kind:'created'|'consume'|'archive'|'restock'|'completed'
 id:number
 date:string
 time:string
 name:string
 detail?:string
 completedDate?:string|null
 logId?:number
 note?:string
 scheduledDate?:string
}
interface TimelineResponse {today:string;dates:string[];entries:HistoryEntry[]}
export const weekdays=['周日','周一','周二','周三','周四','周五','周六']
function utcDate(value:string){return new Date(value+'T00:00:00Z')}
export function addDays(value:string,days:number){
 const date=utcDate(value)
 date.setUTCDate(date.getUTCDate()+days)
 return date.toISOString().slice(0,10)
}
export function weekDays(value:string){
 const offset=(utcDate(value).getUTCDay()+6)%7
 return Array.from({length:7},(_,i)=>addDays(value,i-offset)).filter(validDate)
}
export function weekday(value:string){return weekdays[utcDate(value).getUTCDay()]}
export function shortDate(value:string){return Number(value.slice(5,7))+' 月 '+Number(value.slice(8,10))+' 日'}
export function monthTitle(month:string){return Number(month.slice(0,4))+' 年 '+Number(month.slice(5,7))+' 月'}
export function readTimeline(from:string,to:string,view:'entries'|'markers'){
 return api<TimelineResponse>('/timeline?'+new URLSearchParams({from,to,view}).toString())
}
export function needsAttention(item:Item,date:string,today:string){
 return !item.archived_at&&(item.due_date===date||(date===today&&(item.attention||item.low_stock)))
}
export function onSchedule(reminder:Reminder,date:string,today:string){
 return Boolean(reminder.due_date)&&(reminder.due_date===date||(!reminder.done&&date===today&&reminder.due_date<today))
}
export function markedDates(items:Item[],reminders:Reminder[],recorded:string[],today:string){
 const marked=new Set(recorded)
 for(const reminder of reminders)if(validDate(reminder.due_date)){
  marked.add(reminder.due_date)
  if(!reminder.done&&reminder.due_date<today)marked.add(today)
 }
 for(const item of items)if(!item.archived_at){
  if(validDate(item.due_date))marked.add(item.due_date)
  if(item.low_stock||item.attention)marked.add(today)
 }
 return marked
}
export function newPurchasePrompt(item:Item,quantity:number){
 return '帮我另记一批「'+item.name+'」，数量 '+quantity+' '+item.unit+
  (item.location?'，位置「'+item.location+'」':'')+'。请先核对购买日期和到期日期。'
}

export function due(row:Item){
 if(row.archived_at||row.days_left===null||!row.due_date)return ''
 if(row.days_left<0)return '已过期'
 if(row.days_left===0)return '今天到期'
 return row.attention?shortDate(row.due_date)+'到期':''
}
