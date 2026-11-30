import {ref} from 'vue'
import {api,ApiError,load,messageOf} from '../store'
import {isAndroid} from '../platform'
export type UiAction='consume'|'restock'|'move'|'categorize'|'archive'|'restore'|'complete'|'reorder_reminder'|'save_item'|'save_reminder'|'save_list'
export interface UiContext {generation:string;revision:string}
export interface UiRequest extends UiContext {request_id:string;action:UiAction;ids:number[];values:Record<string,unknown>}
export interface UiReceipt {request_id:string;generation:string;status:'committed'|'undone';can_undo:boolean;results:Record<string,unknown>[]}
const storageKey='household-ui-pending-v1'
export const uiPending=ref<UiRequest|null>(null),uiBusy=ref(false),uiMessage=ref(''),uiError=ref(''),uiReceipt=ref<UiReceipt|null>(null)
try{const raw=localStorage.getItem(storageKey);if(raw){const r=JSON.parse(raw);if(typeof r.request_id==='string'&&typeof r.generation==='string'&&Array.isArray(r.ids))uiPending.value=r}}catch{uiError.value='未能读取上次操作；请先查看实际数据。'}
export const getUiContext=()=>api<UiContext>('/ui/context')
function remember(request:UiRequest|null){if(request)localStorage.setItem(storageKey,JSON.stringify(request));else try{localStorage.removeItem(storageKey)}catch{/* Committed results must survive local cleanup failure. */}uiPending.value=request}
function accept(receipt:UiReceipt,message:string){
 const silentSort=isAndroid&&uiPending.value?.action==='reorder_reminder'
 uiReceipt.value=silentSort?null:receipt
 remember(null)
 uiMessage.value=silentSort?'':message
 uiError.value=''
}
function readReceipt(request:UiRequest){return api<UiReceipt>('/ui/actions/'+request.request_id+'?generation='+request.generation)}
export async function runUiAction(action:UiAction,ids:number[],values:Record<string,unknown>={},context?:UiContext,feedback?:false|((receipt:UiReceipt)=>void)):Promise<UiReceipt>{
 if(uiBusy.value||uiPending.value)throw new Error('请先核对上一次操作的结果')
 uiBusy.value=true;uiError.value='';uiReceipt.value=null;uiMessage.value=''
 let request:UiRequest|undefined,tracked=false
 try{
  const c=context||await getUiContext()
  request={...c,request_id:'ui_'+Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''),action,ids,values}
  remember(request);tracked=true
  const r=await api<UiReceipt>('/ui/actions','POST',request);accept(r,feedback===undefined?'操作已完成':'');tracked=false;if(feedback)feedback(r);await load();return r
 }catch(e){
  if(e instanceof ApiError&&e.status>=400&&e.status<500&&e.status!==408){remember(null);await load()}
  else if(request&&tracked){
   try{const receipt=await readReceipt(request);accept(receipt,feedback===undefined?'已核对原操作完成':'');if(feedback)feedback(receipt);await load();return receipt}
   catch{/* Keep the exact pending request available for recovery. */}
  }
  uiError.value=messageOf(e)+(uiPending.value?'，请核对原操作结果。':'');throw e
 }finally{uiBusy.value=false}
}
export async function resolveUiAction(retry=false){
 const request=uiPending.value;if(!request||uiBusy.value)return
 uiBusy.value=true;uiError.value=''
 try{
  let receipt:UiReceipt
  try{receipt=await readReceipt(request)}
  catch(e){if(!(e instanceof ApiError)||e.status!==404||!retry)throw e;receipt=await api<UiReceipt>('/ui/actions','POST',request)}
  accept(receipt,receipt.status==='undone'?'原操作已撤销':'已核对原操作完成');await load()
 }catch(e){if(e instanceof ApiError&&['AI_STALE_GENERATION','UI_STALE_GENERATION','UI_TARGET_CHANGED','AI_REQUEST_CANCELLED'].includes(e.code||''))remember(null);uiError.value=messageOf(e)}finally{uiBusy.value=false}
}
export async function cancelUiAction(){
 const request=uiPending.value;if(!request||uiBusy.value)return;uiBusy.value=true
 try{const r=await api<{cancelled:boolean;receipt?:UiReceipt}>('/ui/actions/'+request.request_id+'/cancel','POST',{generation:request.generation});if(r.receipt)accept(r.receipt,'原操作已完成');else{remember(null);uiReceipt.value=null;uiError.value='';uiMessage.value='本次操作已放弃'}await load()}catch(e){if(e instanceof ApiError&&e.code==='AI_STALE_GENERATION')remember(null);uiError.value=messageOf(e)}finally{uiBusy.value=false}
}
export async function undoUiAction(){
 const r=uiReceipt.value;if(!r?.can_undo||uiBusy.value)return;uiBusy.value=true
 try{const undone=await api<UiReceipt>('/ui/actions/'+r.request_id+'/undo','POST',{generation:r.generation});await load();uiReceipt.value=undone;uiMessage.value='已撤销，数据已恢复';uiError.value=''}
 catch(e){
  if(e instanceof ApiError&&e.status>=400&&e.status<500&&e.status!==408)r.can_undo=false
  uiError.value=messageOf(e)
 }finally{uiBusy.value=false}
}

/** A recovered receipt must not close a different or subsequently edited form. */
export function matchesUiForm(request:UiRequest,kind:'item'|'reminder'|'list',id:number|undefined,values:Record<string,unknown>){
 const canonical=(v:unknown):string=>JSON.stringify(v,(_key,value)=>value&&typeof value==='object'&&!Array.isArray(value)?Object.fromEntries(Object.entries(value).sort(([a],[b])=>a.localeCompare(b))):value)
 return request.action==='save_'+kind&&JSON.stringify(request.ids)===JSON.stringify(id?[id]:[])&&canonical(request.values)===canonical(values)
}
