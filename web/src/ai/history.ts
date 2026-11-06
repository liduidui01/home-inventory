import {AiError} from './errors'
import {parseAiDraft} from './protocol'
import type {AiDraft,AiMode} from './types'

export interface DailyMessage {id:string;role:'user'|'assistant';content?:string;created_at?:string;action_id?:string;generation?:string}
export interface DailyConversation {id:string;mode:AiMode;messages:DailyMessage[];title?:string;updated_at?:string;draft?:AiDraft|null}
export interface DailyHistory {version:1;conversations:DailyConversation[]}
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function invalid():never{throw new AiError('storage_error')}
function keys(value:Record<string,unknown>,allowed:string[]){if(Object.keys(value).some(key=>!allowed.includes(key)))invalid()}
function string(value:unknown,required=false):string{if(typeof value!=='string'||(required&&!value.trim()))invalid();return value}

/** Pending intent is plain encrypted message text, not a receipt or an executable command. */
export function pendingDraft(message:DailyMessage,mode:AiMode='daily'):AiDraft|null{
 if(!message.action_id||!message.content)return null
 try{const draft=parseAiDraft(JSON.parse(message.content),mode);if(draft.action!==(mode==='daily'?'add_items':'setup_draft'))invalid();return draft}catch{invalid()}
}

/** Setup drafts are hidden text so optional values keep the exact preview input. */
export function isSetupDraftMessage(message:DailyMessage):boolean{return message.id.startsWith('setupdraft_')}
export function setupMessageDraft(message:DailyMessage):AiDraft|null{
 if(!isSetupDraftMessage(message)||!message.content)return null
 try{const draft=parseAiDraft(JSON.parse(message.content),'setup');if(draft.action!=='setup_draft')invalid();return draft}catch{invalid()}
}

/** Encrypted history is data, never proof that a write happened or permission to run it. */
export function readDailyHistory(value:unknown):DailyHistory{
 if(!object(value)||value.version!==1||!Array.isArray(value.conversations)||value.conversations.length>100)invalid()
 keys(value,['version','conversations'])
 if(new TextEncoder().encode(JSON.stringify(value)).byteLength>5*1024*1024)invalid()
 const ids=new Set<string>()
 const conversations=value.conversations.map((raw):DailyConversation=>{
  if(!object(raw)||(raw.mode!=='daily'&&raw.mode!=='setup')||!Array.isArray(raw.messages))invalid()
  keys(raw,['id','mode','messages','title','updated_at','draft'])
  const mode=raw.mode as AiMode
  const id=string(raw.id,true);if(ids.has(id))invalid();ids.add(id)
  const seen=new Set<string>()
  const messages=raw.messages.map((message):DailyMessage=>{
   if(!object(message)||(message.role!=='user'&&message.role!=='assistant'))invalid()
   keys(message,['id','role','content','created_at','action_id','generation'])
   const mid=string(message.id,true);if(seen.has(mid))invalid();seen.add(mid)
   const result:DailyMessage={id:mid,role:message.role}
   for(const key of ['content','created_at','action_id','generation'] as const)if(key in message)result[key]=string(message[key])
   if(result.action_id&&!/^[a-zA-Z0-9_-]{1,80}$/u.test(result.action_id))invalid()
   if(result.generation&&!/^[a-f0-9]{32}$/u.test(result.generation))invalid()
   if(result.action_id&&result.content)pendingDraft(result,mode)
   if(isSetupDraftMessage(result)){if(mode!=='setup'||result.role!=='assistant'||result.action_id||!result.generation)invalid();setupMessageDraft(result)}
   return result
  })
  const result:DailyConversation={id,mode:raw.mode,messages}
  if('title' in raw)result.title=string(raw.title)
  if('updated_at' in raw)result.updated_at=string(raw.updated_at)
  if('draft' in raw){try{result.draft=raw.draft===null?null:parseAiDraft(raw.draft,raw.mode)}catch{invalid()}}
  return result
 })
 return {version:1,conversations}
}

export function newAiId(prefix:string):string{
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 return prefix+'_'+Array.from(bytes,value=>value.toString(16).padStart(2,'0')).join('')
}
