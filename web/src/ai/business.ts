import {api} from '../store'
import type {AiImportDocument,AiMode} from './types'

export interface AiReceiptItem {
 id:number;name:string;quantity:number;unit:string;location:string;category:string
 purchased_date:string|null;due_date:string|null;note:string;custom_values:Record<string,string|number>
 [key:string]:unknown
}
export interface AiIssue {section:string;row:number;field:string;message:string}
export interface AiReceipt {
 version?:1|2|3;operation?:'update_items'|'archive_items'
 id:string;request_id:string;generation:string;mode:AiMode;document_hash:string
 status:'committed'|'undone';created_at:string;undone_at:string|null;item_ids:number[];metadata_ids:number[]
 items:AiReceiptItem[];metadata:Array<Record<string,unknown>>
 reminder_ids?:number[];list_ids?:number[];reminders?:Array<Record<string,unknown>&{id:number;name:string;due_date:string}>;lists?:Array<Record<string,unknown>&{id:number;name:string;entries:Record<string,unknown>[]}>
 summary:{items:number;metadata:number;total_quantity:number;[key:string]:number}
 warnings:AiIssue[];can_undo:boolean;undo_reason:string|null
}
export interface AiReceiptState {state:'loading'|'ready'|'missing'|'unknown'|'stale'|'cancelled';receipt?:AiReceipt;message?:string}
export interface AiPreview {generation:string;mode:AiMode;hash:string;can_commit:boolean;errors:AiIssue[];warnings:AiIssue[];records?:{metadata:Array<Record<string,unknown>>;items:Array<Record<string,unknown>>;reminders?:Array<Record<string,unknown>>;lists?:Array<Record<string,unknown>>};summary?:Record<string,number>}
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function invalid():never{throw new Error('本机登记结果格式不正确，请重新核对登记结果。')}
/** Timing out does not mean a write failed; callers must query the same ID. */
async function bounded<T>(promise:Promise<T>,timeout=15000):Promise<T>{
 let timer:ReturnType<typeof setTimeout>|undefined
 try{return await Promise.race([promise,new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(new Error('本机处理时间较长，请重新核对登记结果。')),timeout)})])}
 finally{if(timer)clearTimeout(timer)}
}
export function errorCode(error:unknown):string{return object(error)&&typeof error.code==='string'?error.code:''}
export function errorStatus(error:unknown):number{return object(error)&&typeof error.status==='number'?error.status:0}
export function businessMessage(error:unknown):string{
 const code=errorCode(error)
 if(code==='AI_STALE_GENERATION')return '家庭数据已被替换，请重新整理后再登记。'
 if(code==='AI_ACCESS_DENIED'||errorStatus(error)===401||errorStatus(error)===403)return '当前成员身份已失效，请检查家庭成员和设备绑定。'
 if(code==='AI_TARGET_CHANGED')return '物品或相关资料已变化，请重新预览并确认。'
 if(code==='AI_TARGET_AMBIGUOUS')return '存在同名物品，请先明确位置或选择具体物品。'
 if(code==='AI_UNSUPPORTED_OPERATION')return '当前设备暂不支持此操作，请使用电脑管理端。'
 if(code==='AI_REQUEST_CANCELLED')return '这次请求已停止，迟到提交不会再次执行。'
 return error instanceof Error?error.message:'暂时无法核对本机登记结果，请重试。'
}
export function readReceipt(value:unknown,id:string,generation:string):AiReceipt{
 if(!object(value)||value.id!==id||value.request_id!==id||value.generation!==generation||!['daily','setup','organize'].includes(String(value.mode))||!['committed','undone'].includes(String(value.status)))invalid()
 if(!Array.isArray(value.items)||!Array.isArray(value.item_ids)||!Array.isArray(value.metadata)||!Array.isArray(value.metadata_ids)||typeof value.can_undo!=='boolean'||!object(value.summary)||!Array.isArray(value.warnings))invalid()
 if(typeof value.summary.items!=='number'||value.summary.items!==value.items.length||typeof value.summary.metadata!=='number'||typeof value.summary.total_quantity!=='number')invalid()
 const itemIds=value.item_ids
 if('version' in value&&![1,2,3].includes(value.version as number)||'operation' in value&&!['update_items','archive_items'].includes(String(value.operation))||value.version===2&&!['update_items','archive_items'].includes(String(value.operation))||'operation' in value&&value.version!==2)invalid()
 if(value.mode==='organize'&&value.version!==3||value.version===3&&value.mode!=='organize')invalid()
 if(value.version===3){
  for(const [idsKey,rowsKey] of [['metadata_ids','metadata'],['item_ids','items'],['reminder_ids','reminders'],['list_ids','lists']] as const){
   const ids=value[idsKey],rows=value[rowsKey]
   if(!Array.isArray(ids)||!Array.isArray(rows)||ids.length!==rows.length||new Set(ids).size!==ids.length||ids.some(id=>!Number.isSafeInteger(id)||id<1)||rows.some((row,index)=>!object(row)||row.id!==ids[index]))invalid()
   if(value.summary[rowsKey]!==rows.length)invalid()
  }
  if((value.reminders as unknown[]).some(row=>!object(row)||typeof row.name!=='string'||typeof row.due_date!=='string'))invalid()
  const lists=value.lists as unknown[]
  if(lists.some(row=>!object(row)||typeof row.name!=='string'||!Array.isArray(row.entries)||row.entries.some(entry=>!object(entry)||!Number.isSafeInteger(entry.id)||typeof entry.title!=='string')))invalid()
  const entryIds=new Set<number>()
  for(const row of lists as Array<{id:number;entries:Record<string,unknown>[]}>)for(const entry of row.entries){
   if(Number(entry.id)<1||entryIds.has(Number(entry.id))||entry.list_id!==row.id||entry.item_id!=null&&(!Number.isSafeInteger(entry.item_id)||!(value.item_ids as number[]).includes(entry.item_id as number)))invalid()
   entryIds.add(Number(entry.id))
  }
  if(value.summary.list_entries!==lists.reduce<number>((sum,row)=>sum+(row as {entries:unknown[]}).entries.length,0))invalid()
  if(!Number.isFinite(value.summary.total_quantity)||value.summary.total_quantity!==(value.items as Array<{quantity:number}>).reduce((sum,row)=>sum+row.quantity,0))invalid()
 }
 if(value.version===2){
  const ids=value.metadata_ids
  if(value.mode!=='daily'||new Set(itemIds).size!==itemIds.length||itemIds.some(id=>!Number.isSafeInteger(id)||Number(id)<1)||ids.length!==value.metadata.length||value.summary.metadata!==ids.length||new Set(ids).size!==ids.length||value.metadata.some((row,index)=>!object(row)||!Number.isSafeInteger(row.id)||Number(row.id)<1||row.id!==ids[index]))invalid()
 }
 if(itemIds.length!==value.items.length||value.items.some((item,index)=>!object(item)||!Number.isInteger(item.id)||item.id!==itemIds[index]||typeof item.name!=='string'||typeof item.quantity!=='number'||!Number.isFinite(item.quantity)||typeof item.unit!=='string'||typeof item.location!=='string'||typeof item.category!=='string'))invalid()
 return value as unknown as AiReceipt
}
export interface AiBusinessContext {generation:string;intent_version:1|2;supported_operations:string[];features:string[]}
export async function readAiContext():Promise<AiBusinessContext>{
 const value=await bounded(api<unknown>('/ai/context'))
 if(!object(value)||typeof value.generation!=='string'||!/^[a-f0-9]{32}$/u.test(value.generation))invalid()
 const version=value.intent_version??1,operations=value.supported_operations??['add_items','setup_draft']
 if(![1,2].includes(version as number)||!Array.isArray(operations)||operations.length>6||new Set(operations).size!==operations.length||operations.some(op=>typeof op!=='string'||!['ask','query','add_items','setup_draft','update_items','archive_items'].includes(op)))invalid()
 const features=value.features??[]
 if(!Array.isArray(features)||features.some(feature=>typeof feature!=='string')||features.length>30)invalid()
 return {generation:value.generation,intent_version:version as 1|2,supported_operations:[...operations] as string[],features:[...features]}
}
export async function readGeneration():Promise<string>{return (await readAiContext()).generation}
export async function previewDaily(generation:string,document:AiImportDocument,mode:AiMode='daily'):Promise<AiPreview>{
 const value=await bounded(api<unknown>('/ai/actions/preview','POST',{...(mode==='organize'?{version:3}:{}),generation,mode,document}))
 if(!object(value)||value.generation!==generation||value.mode!==mode||typeof value.hash!=='string'||!/^[a-f0-9]{64}$/u.test(value.hash)||typeof value.can_commit!=='boolean'||!Array.isArray(value.errors)||!Array.isArray(value.warnings))invalid()
 if(mode!=='daily'&&(!object(value.records)||!Array.isArray(value.records.metadata)||!Array.isArray(value.records.items)||!object(value.summary)||typeof value.summary.metadata!=='number'||typeof value.summary.items!=='number'))invalid()
 if(mode==='organize'&&(!object(value.records)||!Array.isArray(value.records.reminders)||!Array.isArray(value.records.lists)))invalid()
 return value as unknown as AiPreview
}
export async function commitDaily(id:string,generation:string,document:AiImportDocument,hash:string,mode:AiMode='daily'):Promise<AiReceipt>{
 return readReceipt(await bounded(api('/ai/actions/commit','POST',{...(mode==='organize'?{version:3}:{}),generation,mode,document,request_id:id,preview_hash:hash}),30000),id,generation)
}
export async function queryDaily(id:string,generation:string):Promise<AiReceipt>{
 return readReceipt(await bounded(api('/ai/actions/'+encodeURIComponent(id)+'?generation='+encodeURIComponent(generation))),id,generation)
}
export async function undoDaily(id:string,generation:string):Promise<AiReceipt>{
 return readReceipt(await bounded(api('/ai/actions/'+encodeURIComponent(id)+'/undo','POST',{generation}),30000),id,generation)
}
export async function cancelOrganizer(id:string,generation:string,document:AiImportDocument):Promise<{cancelled:true}|{cancelled:false;receipt:AiReceipt}>{
 const value=await bounded(api<unknown>('/ai/actions/'+encodeURIComponent(id)+'/cancel','POST',{version:3,generation,mode:'organize',document}),30000)
 if(!object(value)||value.version!==3||value.request_id!==id||value.generation!==generation||value.mode!=='organize'||typeof value.cancelled!=='boolean')invalid()
 return value.cancelled?{cancelled:true}:{cancelled:false,receipt:readReceipt(value.receipt,id,generation)}
}
