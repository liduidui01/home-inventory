import {api} from '../store'
import {AiError} from './errors'
import {readReceipt} from './business'
import type {AiReceipt,AiIssue,AiReceiptItem} from './business'
import type {DailyMessage} from './history'

export type AiOperation='update_items'|'archive_items'
export type AiEditableChanges=Record<string,string|number|null|string[]|Record<string,string|number|null>>
export type AiOperationTarget={name:string;location?:string}|{ids:number[]}
export type AiMutationIntent=
 {version:2;action:'update_items';reply:'';payload:{target:AiOperationTarget;changes:AiEditableChanges}}|
 {version:2;action:'archive_items';reply:'';payload:{target:AiOperationTarget}}
export type AiOperationIntent=AiMutationIntent
export type AiOperationPlan=
 {version:2;generation:string;operation:'update_items';updates:Array<{id:number;changes:AiEditableChanges}>}|
 {version:2;generation:string;operation:'archive_items';ids:number[]}
export interface AiOperationDraft {version:1;intent:AiOperationIntent;plan:AiOperationPlan|null}
export interface AiOperationPreviewRow {id:number;before:AiReceiptItem;after:AiReceiptItem|null;changes:AiEditableChanges}
export interface AiOperationPreview {
 version:2;generation:string;operation:AiOperation;revision:string;hash:string;can_commit:boolean
 errors:AiIssue[];warnings:AiIssue[];summary:{items:number;metadata:number;total_quantity:number}
 records:{items:AiOperationPreviewRow[];metadata:Array<Record<string,unknown>>}
}
export type AiOperationCancellation={request_id:string;generation:string;operation:AiOperation}&(
 {cancelled:true}|{cancelled:false;receipt:AiReceipt})
const fields='name location category state brand unit quantity min_quantity reminder_days reminder_time due_date purchased_date shelf_life_days price season tags custom_values note'.split(' ')
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function invalid():never{throw new AiError('invalid_response','物品操作计划或本机预览格式不正确，请重新预览。')}
function keys(value:Record<string,unknown>,allowed:string[],required=allowed){if(Object.keys(value).some(k=>!allowed.includes(k))||required.some(k=>!(k in value)))invalid()}
const id=(value:unknown):value is number=>typeof value==='number'&&Number.isSafeInteger(value)&&value>0
const number=(value:unknown):value is number=>typeof value==='number'&&Number.isFinite(value)&&value>=0
const hash=(value:unknown,size:number):value is string=>typeof value==='string'&&new RegExp('^[a-f0-9]{'+size+'}$','u').test(value)
function text(value:unknown):string{if(typeof value!=='string')invalid();return value}
function date(value:unknown):string|null{
 if(value===null||value==='')return null
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/u.test(value)||value<'0001-01-01')invalid()
 const [y,m,d]=value.split('-').map(Number),end=new Date(0);end.setUTCFullYear(y!,m!,0)
 if(m!<1||m!>12||d!<1||d!>end.getUTCDate())invalid()
 return value
}
function ids(value:unknown):number[]{
 if(!Array.isArray(value)||value.length<1||value.length>200||value.some(v=>!id(v))||new Set(value).size!==value.length)invalid()
 return [...value] as number[]
}
/** Explicit patch only. Missing fields never become ordinary edit defaults. */
export function readOperationChanges(value:unknown):AiEditableChanges{
 if(!object(value)||!Object.keys(value).length)invalid();keys(value,fields,[])
 const result:AiEditableChanges={}
 for(const [key,raw] of Object.entries(value)){
  if(['quantity','min_quantity','price','reminder_days','shelf_life_days'].includes(key)){
   if(['min_quantity','price','shelf_life_days'].includes(key)&&(raw===null||raw==='')){result[key]=null;continue}
   if(!number(raw)||['reminder_days','shelf_life_days'].includes(key)&&!Number.isSafeInteger(raw))invalid()
   result[key]=raw
  }else if(key==='due_date'||key==='purchased_date')result[key]=date(raw)
  else if(key==='reminder_time'){
   if(typeof raw!=='string'||!/^([01]\d|2[0-3]):[0-5]\d$/u.test(raw))invalid();result[key]=raw
  }else if(key==='tags'){
   if(!Array.isArray(raw)||raw.length>30||raw.some(v=>typeof v!=='string'))invalid()
   result[key]=[...new Set((raw as string[]).map(v=>v.trim()).filter(Boolean))]
  }else if(key==='custom_values'){
   if(!object(raw))invalid()
   const custom:Record<string,string|number|null>={}
   for(const [name,v] of Object.entries(raw)){
    if(!name||/api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image/iu.test(name)||!(v===null||typeof v==='string'||typeof v==='number'&&Number.isFinite(v)))invalid()
    Object.defineProperty(custom,name,{value:v,enumerable:true,configurable:true,writable:true})
   }
   result[key]=custom
  }else{
   const v=text(raw);if(key==='name'&&!v.trim())invalid();result[key]=key==='note'?v:key==='unit'?v.trim()||'件':v.trim()
  }
 }
 return result
}
export function readOperationTarget(value:unknown):AiOperationTarget{
 if(!object(value))invalid()
 if('ids' in value){keys(value,['ids']);return {ids:ids(value.ids)}}
 keys(value,['name','location'],['name'])
 const name=text(value.name).normalize('NFKC').replace(/\p{White_Space}+/gu,' ').trim()
 if(!name||Array.from(name).length>500||/[\u0000-\u001f\u007f-\u009f]/u.test(name))invalid()
 const target:{name:string;location?:string}={name}
 if('location' in value){const path=text(value.location).normalize('NFKC').replace(/\p{White_Space}+/gu,' ').split('/').map(v=>v.trim());if(path.some(v=>!v)||Array.from(path.join('/')).length>1000||path.some(v=>/[\u0000-\u001f\u007f-\u009f]/u.test(v)))invalid();target.location=path.join(' / ')}
 return target
}
export function parseOperationIntent(raw:unknown):AiMutationIntent{
 if(!object(raw))invalid();keys(raw,['version','action','reply','payload'])
 if(raw.version!==2||raw.reply!==''||!['update_items','archive_items'].includes(String(raw.action))||!object(raw.payload))invalid()
 if(raw.action==='archive_items'){keys(raw.payload,['target']);return {version:2,action:'archive_items',reply:'',payload:{target:readOperationTarget(raw.payload.target)}}}
 keys(raw.payload,['target','changes'])
 return {version:2,action:'update_items',reply:'',payload:{target:readOperationTarget(raw.payload.target),changes:readOperationChanges(raw.payload.changes)}}
}
export const readOperationIntent=parseOperationIntent
export function readOperationPlan(value:unknown):AiOperationPlan{
 if(!object(value)||value.version!==2||!hash(value.generation,32))invalid()
 if(value.operation==='archive_items'){keys(value,['version','generation','operation','ids']);return {version:2,generation:value.generation,operation:'archive_items',ids:ids(value.ids)}}
 if(value.operation!=='update_items')invalid();keys(value,['version','generation','operation','updates'])
 if(!Array.isArray(value.updates)||value.updates.length<1||value.updates.length>200)invalid()
 const updates=value.updates.map(v=>{if(!object(v))invalid();keys(v,['id','changes']);if(!id(v.id))invalid();return {id:v.id,changes:readOperationChanges(v.changes)}})
 if(new Set(updates.map(v=>v.id)).size!==updates.length)invalid()
 return {version:2,generation:value.generation,operation:'update_items',updates}
}
export function operationPendingDraft(message:Pick<DailyMessage,'action_id'|'content'|'generation'>):AiOperationPlan|null{
 if(!message.action_id||!message.content)return null
 try{const plan=readOperationPlan(JSON.parse(message.content));return plan.generation===message.generation?plan:null}catch{return null}
}
export function operationMessageDraft(message:Pick<DailyMessage,'id'|'role'|'action_id'|'content'|'generation'>):AiOperationDraft|null{
 if(!message.id.startsWith('operationdraft_')||message.role!=='assistant'||'action_id' in message||!message.content||!hash(message.generation,32))return null
 try{
  const raw:unknown=JSON.parse(message.content);if(!object(raw)||raw.version!==1)invalid();keys(raw,['version','intent','plan'])
  const intent=readOperationIntent(raw.intent),plan=raw.plan===null?null:readOperationPlan(raw.plan)
  if(plan&&(plan.generation!==message.generation||plan.operation!==intent.action))invalid()
  return {version:1,intent,plan}
 }catch{return null}
}
const planIds=(plan:AiOperationPlan)=>plan.operation==='archive_items'?plan.ids:plan.updates.map(v=>v.id)
function targetsMatch(plan:AiOperationPlan,actual:number[]):boolean{
 const expected=planIds(plan)
 return actual.every(value=>expected.includes(value))&&(plan.operation==='update_items'||actual.length===expected.length)
}
function publicItem(raw:unknown):AiReceiptItem{
 if(!object(raw)||!id(raw.id)||typeof raw.name!=='string'||!raw.name.trim()||!number(raw.quantity)||typeof raw.location!=='string'||typeof raw.category!=='string'||typeof raw.unit!=='string'||!Array.isArray(raw.tags)||raw.tags.some(v=>typeof v!=='string')||!object(raw.custom_values))invalid()
 for(const key of ['due_date','purchased_date'])if(raw[key]!==null&&typeof raw[key]!=='string')invalid()
 return JSON.parse(JSON.stringify(raw)) as AiReceiptItem
}
function issues(value:unknown):AiIssue[]{if(!Array.isArray(value)||value.some(v=>!object(v)||typeof v.section!=='string'||typeof v.row!=='number'||typeof v.field!=='string'||typeof v.message!=='string'))invalid();return JSON.parse(JSON.stringify(value)) as AiIssue[]}
export function readOperationPreview(value:unknown,plan?:AiOperationPlan):AiOperationPreview{
 if(!object(value))invalid();keys(value,['version','generation','operation','revision','hash','can_commit','errors','warnings','summary','records'])
 if(value.version!==2||!hash(value.generation,32)||!hash(value.revision,64)||!hash(value.hash,64)||!['update_items','archive_items'].includes(String(value.operation))||typeof value.can_commit!=='boolean'||!object(value.records)||!object(value.summary))invalid()
 keys(value.records,['items','metadata']);keys(value.summary,['items','metadata','total_quantity'])
 if(!Array.isArray(value.records.items)||!Array.isArray(value.records.metadata)||value.records.items.length>200||!number(value.summary.total_quantity)||!Number.isSafeInteger(value.summary.items)||!Number.isSafeInteger(value.summary.metadata)||value.summary.items!==value.records.items.length||value.summary.metadata!==value.records.metadata.length)invalid()
 const rows=value.records.items.map(v=>{if(!object(v))invalid();keys(v,['id','before','after','changes']);if(!id(v.id)||!object(v.changes))invalid();const before=publicItem(v.before),after=v.after===null?null:publicItem(v.after);if(before.id!==v.id||after&&after.id!==v.id||value.operation==='archive_items'&&after!==null||value.operation==='update_items'&&after===null)invalid();return {id:v.id,before,after,changes:Object.keys(v.changes).length?readOperationChanges(v.changes):{}}})
 if(new Set(rows.map(v=>v.id)).size!==rows.length)invalid()
 const metadata=value.records.metadata.map(v=>{if(!object(v)||!['location','category','state','brand','tag'].includes(String(v.kind))||typeof v.value!=='string')invalid();return JSON.parse(JSON.stringify(v)) as Record<string,unknown>})
 if(value.can_commit&&(rows.length===0||Array.isArray(value.errors)&&value.errors.length>0))invalid()
 if(plan){
  const expected=readOperationPlan(plan)
  if(expected.generation!==value.generation||expected.operation!==value.operation||!targetsMatch(expected,rows.map(v=>v.id)))invalid()
  if(expected.operation==='update_items')for(const row of rows){const update=expected.updates.find(v=>v.id===row.id)!;if(Object.keys(row.changes).some(field=>!(field in update.changes)))invalid()}
 }
 return {version:2,generation:value.generation,operation:value.operation as AiOperation,revision:value.revision,hash:value.hash,can_commit:value.can_commit,errors:issues(value.errors),warnings:issues(value.warnings),summary:{items:value.summary.items as number,metadata:value.summary.metadata as number,total_quantity:value.summary.total_quantity},records:{items:rows,metadata}}
}
async function bounded<T>(promise:Promise<T>,timeout:number):Promise<T>{let timer:ReturnType<typeof setTimeout>|undefined;try{return await Promise.race([promise,new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(new Error('本机操作结果尚未确认，请保留原请求并重新核对。')),timeout)})])}finally{if(timer)clearTimeout(timer)}}
export async function previewOperation(plan:AiOperationPlan):Promise<AiOperationPreview>{const input=readOperationPlan(plan);return readOperationPreview(await bounded(api('/ai/actions/preview','POST',input),15000),input)}
export async function commitOperation(requestId:string,plan:AiOperationPlan,previewHash:string):Promise<AiReceipt>{
 const input=readOperationPlan(plan)
 if(!/^[a-zA-Z0-9_-]{1,80}$/u.test(requestId)||!hash(previewHash,64))invalid()
 const receipt=readReceipt(await bounded(api('/ai/actions/commit','POST',{...input,request_id:requestId,preview_hash:previewHash}),30000),requestId,input.generation)
 if(receipt.version!==2||receipt.operation!==input.operation||receipt.item_ids.length===0||!targetsMatch(input,receipt.item_ids))invalid()
 return receipt
}
/** Explicit local nonce cancellation only. Timeouts never cause a second request or imply cancellation. */
export async function cancelPendingOperation(requestId:string,plan:AiOperationPlan):Promise<AiOperationCancellation>{
 const input=readOperationPlan(plan)
 if(!/^[a-zA-Z0-9_-]{1,80}$/u.test(requestId))invalid()
 const raw=await bounded(api<unknown>('/ai/actions/'+encodeURIComponent(requestId)+'/cancel','POST',input),15000)
 if(!object(raw))invalid();keys(raw,['cancelled','request_id','generation','operation','receipt'],['cancelled','request_id','generation','operation'])
 if(typeof raw.cancelled!=='boolean'||raw.request_id!==requestId||raw.generation!==input.generation||raw.operation!==input.operation)invalid()
 const common={request_id:requestId,generation:input.generation,operation:input.operation}
 if(raw.cancelled){if('receipt' in raw)invalid();return {...common,cancelled:true}}
 if(!('receipt' in raw))invalid()
 const receipt=readReceipt(raw.receipt,requestId,input.generation)
 if(receipt.version!==2||receipt.operation!==input.operation||receipt.item_ids.length===0||!targetsMatch(input,receipt.item_ids))invalid()
 return {...common,cancelled:false,receipt}
}
