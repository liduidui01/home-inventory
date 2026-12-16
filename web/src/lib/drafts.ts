import {ref,watch,onBeforeUnmount,type Ref} from 'vue'
import {getUiContext,matchesUiForm,runUiAction,type UiContext,type UiRequest} from './ui-actions'
import {quickItemValues} from '../android/quick-item'
import {load,state} from '../store'
interface Draft {key:string;generation:string;kind:string;target:number|null;title:string;payload:unknown;base:string;updated:number}
let database:Promise<IDBDatabase>|undefined
function db(){return database??=new Promise<IDBDatabase>((resolve,reject)=>{const request=indexedDB.open('household-drafts',1);request.onupgradeneeded=()=>request.result.createObjectStore('drafts',{keyPath:'key'});request.onsuccess=()=>resolve(request.result);request.onerror=()=>{database=undefined;reject(request.error)}})}
async function request<T>(mode:IDBTransactionMode,fn:(store:IDBObjectStore)=>IDBRequest):Promise<T>{const database=await db();return new Promise((resolve,reject)=>{const tx=database.transaction('drafts',mode),r=fn(tx.objectStore('drafts'));let result:T;r.onsuccess=()=>result=r.result;tx.oncomplete=()=>resolve(result);tx.onerror=tx.onabort=()=>reject(tx.error||r.error||new Error('草稿保存失败'))})}
export async function familyDrafts(generation:string){return (await request<Draft[]>('readonly',s=>s.getAll())).filter(d=>d.generation===generation).sort((a,b)=>b.updated-a.updated)}

/** A receipt recovered on startup can belong to a form that is no longer mounted. */
export async function discardCommittedQuickDraft(committed:UiRequest){
 const restock=committed.action==='restock'
 if(!restock&&(committed.ids.length||!['save_item','save_reminder'].includes(committed.action)))return
 const kind=committed.action==='save_reminder'?'reminder':'item'
 const key=committed.generation+':'+kind+':new:quick'
 const database=await db()
 await new Promise<void>((resolve,reject)=>{
  const transaction=database.transaction('drafts','readwrite'),store=transaction.objectStore('drafts')
  const reading=store.get(key)
  reading.onsuccess=()=>{
   const draft=reading.result as Draft|undefined
   if(!draft||!draft.payload||typeof draft.payload!=='object')return
   const payload=draft.payload as Record<string,unknown>
   const values=kind==='item'?quickItemValues(payload):payload
   if(restock?payload.restockRequest===committed.request_id:matchesUiForm(committed,kind,undefined,values))store.delete(key)
  }
  transaction.oncomplete=()=>resolve()
  transaction.onerror=transaction.onabort=()=>reject(transaction.error)
 })
}
export function entitySignature(value:unknown){if(!value||typeof value!=='object')return '';const row={...(value as Record<string,unknown>)};for(const field of ['attention','days_left','low_stock','daily_cost','updated_by_name','sort_order'])delete row[field];return JSON.stringify(row)}
export function useFormDraft<T>(kind:'item'|'reminder'|'list',opened:Ref<boolean>,get:()=>T,set:(payload:T)=>void,variant?:'quick'){
 const restored=ref(false),error=ref(''),conflict=ref(false),conflictMessage=ref(''),context=ref<UiContext|null>(null)
 let key='',target:number|null=null,base='',initial:T,pendingDraft:Draft|undefined,timer:ReturnType<typeof setTimeout>|undefined,token=0,saved=false
 const clone=(v:T)=>JSON.parse(JSON.stringify(v)) as T
 async function begin(id?:number,record?:unknown,acceptsDraft?:(payload:T)=>boolean){
  const n=++token;clearTimeout(timer);saved=false;key='';target=id??null;base=entitySignature(record);initial=clone(get());restored.value=false;conflict.value=false;error.value='';context.value=null;pendingDraft=undefined
  try{
   const c=await getUiContext()
   if(n!==token||!opened.value)return
   context.value=c;key=c.generation+':'+kind+':'+(id??'new')+(variant?':'+variant:'')
   const entry=await request<Draft|undefined>('readonly',s=>s.get(key))
   if(n!==token||!opened.value||!entry)return
   pendingDraft=entry
   const payload=clone(entry.payload as T)
   if(entry.base!==base)conflictMessage.value='原记录已有更新。'
   else if(JSON.stringify(get())!==JSON.stringify(initial))conflictMessage.value='找到本机草稿，当前输入已保留。'
   else if(acceptsDraft&&!acceptsDraft(payload))conflictMessage.value=kind==='item'?'还有一份其他物品的草稿。':'上次草稿的日期不同。'
   else{set(payload);restored.value=true;return}
   conflict.value=true
  }
  catch{error.value='本机草稿暂时不可用，关闭前会询问是否放弃修改。'}
 }
 // A new search result must not replace an unrelated half-written item.
 const keepPrevious=()=>variant==='quick'&&kind==='item'&&conflict.value
 async function flush(){clearTimeout(timer);if(!key||saved||keepPrevious())return false;const payload=clone(get());try{if(JSON.stringify(payload)===JSON.stringify(initial)&&!restored.value)return true;await request('readwrite',s=>s.put({key,generation:context.value!.generation,kind,target,title:String((payload as Record<string,unknown>).name||(payload as Record<string,unknown>).form&&(payload as {form:{name:string}}).form.name||({item:'物品',reminder:'事项',list:'清单'}[kind])),payload,base,updated:Date.now()}));error.value='';return true}catch{error.value='草稿未能保存到本机，离开前请保存或保留此页面。';return false}}
 async function discard(reset=false){clearTimeout(timer);saved=true;if(keepPrevious())return;restored.value=false;conflict.value=false;if(reset)set(clone(initial));if(key)try{await request('readwrite',s=>s.delete(key))}catch{error.value='草稿未能清理，保存结果以实际库存为准。'}if(reset)saved=false}
 function restoreConflict(){if(pendingDraft){set(clone(pendingDraft.payload as T));restored.value=true;conflict.value=false}}
 watch(()=>get(),()=>{if(opened.value&&!saved&&key){clearTimeout(timer);timer=setTimeout(()=>{void flush()},250)}},{deep:true})
 onBeforeUnmount(()=>{clearTimeout(timer);void flush();token++})
 return {begin,flush,discard,restoreConflict,restored,error,conflict,conflictMessage,context}
}
export async function saveUiForm(kind:'item'|'reminder'|'list',id:number|undefined,values:Record<string,unknown>,original:unknown,generation?:string){
 const context=await getUiContext();if(generation&&generation!==context.generation)throw new Error('家庭数据已替换，请重新打开表单核对草稿')
 await load();const collection=kind==='item'?state.value.items:kind==='reminder'?state.value.reminders:state.value.lists
 if(id&&entitySignature(collection.find(row=>row.id===id))!==entitySignature(original))throw new Error('这条记录已有更新，草稿已保留。请重新打开后核对再保存。')
 return runUiAction(('save_'+kind) as 'save_item'|'save_reminder'|'save_list',id?[id]:[],values,context)
}
