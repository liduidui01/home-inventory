import type {Item,Reminder} from '../types'
export interface CalendarEvent {key:string;id:number;kind:'item_due'|'reminder'|'purchase';date:string;name:string;archived:boolean;detail:string}
export function localDateText(date=new Date()):string{return `${String(date.getFullYear()).padStart(4,'0')}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`}
export function validDate(value:unknown):value is string{
 if(typeof value!=='string'||!/^\d{4}-\d\d-\d\d$/.test(value))return false
 const [y,m,d]=value.split('-').map(Number);if(!y||m<1||m>12||d<1)return false
 const date=new Date(0);date.setFullYear(y,m-1,d);return localDateText(date)===value
}
export function monthMove(month:string,delta:number):string{
 const [y,m]=month.split('-').map(Number),index=y*12+m-1+delta
 if(index<12||index>=120000)return month
 return `${String(Math.floor(index/12)).padStart(4,'0')}-${String(index%12+1).padStart(2,'0')}`
}
/** Change only the viewed month, keeping the selected day when it exists. */
export function dateInMonth(date:string,month:string):string{
 if(!validDate(date)||!validDate(month+'-01'))throw new RangeError('请选择有效的年月和日期')
 const [year,number]=month.split('-').map(Number)
 const leap=year%4===0&&(year%100!==0||year%400===0)
 const days=number===2?(leap?29:28):[4,6,9,11].includes(number)?30:31
 return `${month}-${String(Math.min(Number(date.slice(8)),days)).padStart(2,'0')}`
}
export function monthCells(month:string):Array<string|null>{
 const [y,m]=month.split('-').map(Number),first=new Date(0);first.setFullYear(y,m-1,1)
 const end=new Date(0);end.setFullYear(y,m,0)
 const offset=(first.getDay()+6)%7,days=end.getDate()
 return Array.from({length:42},(_,i)=>i>=offset&&i<offset+days?`${month}-${String(i-offset+1).padStart(2,'0')}`:null)
}
export function calendarEvents(items:Item[],reminders:Reminder[],mode:'due'|'purchase'):CalendarEvent[]{
 const rows:CalendarEvent[]=[]
 for(const item of items){const date=mode==='purchase'?item.purchased_date:item.due_date;if(!validDate(date)||(mode==='due'&&item.archived_at))continue;rows.push({key:`${mode}:${item.id}`,id:item.id,kind:mode==='purchase'?'purchase':'item_due',date,name:item.name,archived:!!item.archived_at,detail:`${item.location||'未填写位置'} · ${item.quantity} ${item.unit}`})}
 if(mode==='due')for(const reminder of reminders)if(!reminder.done&&validDate(reminder.due_date))rows.push({key:`reminder:${reminder.id}`,id:reminder.id,kind:'reminder',date:reminder.due_date,name:reminder.name,archived:false,detail:[reminder.reminder_time&&reminder.reminder_time+' 提醒',reminder.period_unit!=='none'&&'周期待办'].filter(Boolean).join(' · ')})
 return rows.sort((a,b)=>a.date.localeCompare(b.date)||a.name.localeCompare(b.name)||a.id-b.id)
}
