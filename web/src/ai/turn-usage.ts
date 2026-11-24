export interface AiUsage {input_tokens:number;output_tokens:number}
export interface AiTurnUsage extends AiUsage {complete:boolean}

export function readAiUsage(raw:unknown):AiUsage|undefined{
 if(!raw||typeof raw!=='object')return
 const data=raw as Partial<AiUsage>
 const {input_tokens,output_tokens}=data
 if(typeof input_tokens!=='number'||typeof output_tokens!=='number')return
 if(![input_tokens,output_tokens].every(value=>Number.isSafeInteger(value)&&value>=0))return
 return {input_tokens,output_tokens}
}

export function sumTurnUsage(...calls:Array<AiUsage|undefined>):AiTurnUsage|undefined{
 const received=calls.filter((call):call is AiUsage=>call!==undefined)
 if(!received.length)return
 return {
  input_tokens:received.reduce((sum,call)=>sum+call.input_tokens,0),
  output_tokens:received.reduce((sum,call)=>sum+call.output_tokens,0),
  complete:received.length===calls.length,
 }
}

interface UsageRow {conversation:string;message:string;usage:AiTurnUsage}
let database:Promise<IDBDatabase>|undefined
function open(){
 return database??=new Promise<IDBDatabase>((resolve,reject)=>{
  const request=indexedDB.open('household-answer-usage',1)
  request.onupgradeneeded=()=>request.result.createObjectStore('answers',{keyPath:['conversation','message']})
  request.onsuccess=()=>resolve(request.result)
  request.onerror=()=>{database=undefined;reject(request.error)}
 })
}
async function access<T>(mode:IDBTransactionMode,action:(store:IDBObjectStore)=>IDBRequest<T>):Promise<T>{
 const db=await open()
 return new Promise((resolve,reject)=>{
  const tx=db.transaction('answers',mode),request=action(tx.objectStore('answers'))
  tx.oncomplete=()=>resolve(request.result)
  tx.onabort=tx.onerror=()=>reject(tx.error||request.error)
 })
}

export async function readTurnUsage(conversation:string,message:string):Promise<AiTurnUsage|undefined>{
 const row=await access<UsageRow|undefined>('readonly',store=>store.get([conversation,message]))
 const usage=readAiUsage(row?.usage)
 if(usage&&typeof row?.usage.complete==='boolean')return {...usage,complete:row.usage.complete}
}
export function saveTurnUsage(conversation:string,message:string,usage:AiTurnUsage|undefined){
 return usage
  ?access('readwrite',store=>store.put({conversation,message,usage}))
  :access('readwrite',store=>store.delete([conversation,message]))
}
export function removeTurnUsage(conversation?:string){
 return conversation
  ?access('readwrite',store=>store.delete(IDBKeyRange.bound([conversation],[conversation,[]],false,true)))
  :access('readwrite',store=>store.clear())
}
