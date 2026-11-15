import {AiError} from './errors'
import {parseAiDraft} from './protocol'
import {operationPendingDraft,operationMessageDraft} from './operations'
import type {AiDraft,AiMode,AiReasoning} from './types'

export interface DailyExecution {profile_id:string;model:string;reasoning:AiReasoning}
export interface DailyMessage {id:string;role:'user'|'assistant';content?:string;created_at?:string;action_id?:string;generation?:string;execution?:DailyExecution}
export interface DailyConversation {id:string;mode:AiMode;messages:DailyMessage[];title?:string;updated_at?:string;draft?:AiDraft|null}
export interface DailyHistory {version:1|2|3|4;conversations:DailyConversation[]}
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function invalid():never{throw new AiError('storage_error')}
function keys(value:Record<string,unknown>,allowed:string[]){if(Object.keys(value).some(key=>!allowed.includes(key)))invalid()}
function string(value:unknown,required=false):string{if(typeof value!=='string'||(required&&!value.trim()))invalid();return value}

export function readDailyExecution(value:unknown):DailyExecution{
 if(!object(value))invalid()
 keys(value,['profile_id','model','reasoning'])
 const profile_id=string(value.profile_id,true),model=string(value.model,true)
 if(!/^[a-zA-Z0-9_-]{1,80}$/u.test(profile_id)||model!==model.trim()||model.length>200||/[\u0000-\u001f\u007f-\u009f]/u.test(model)||!object(value.reasoning))invalid()
 const raw=value.reasoning;keys(raw,['mode','effort'])
 let reasoning:AiReasoning
 if(raw.mode==='effort'){
  if(typeof raw.effort!=='string'||!['low','medium','high','xhigh','max'].includes(raw.effort))invalid()
  reasoning={mode:'effort',effort:raw.effort}
 }else{
  if(!['default','off','on'].includes(String(raw.mode))||'effort' in raw)invalid()
  reasoning={mode:raw.mode as 'default'|'off'|'on'}
 }
 return {profile_id,model,reasoning}
}

/** Pending intent is plain encrypted message text, not a receipt or an executable command. */
export function pendingDraft(message:DailyMessage,mode:AiMode='daily'):AiDraft|null{
 if(!message.action_id||!message.content)return null
 try{const draft=parseAiDraft(JSON.parse(message.content),mode);if(draft.action!==(mode==='daily'?'add_items':mode==='setup'?'setup_draft':'organize_draft'))invalid();return draft}catch{invalid()}
}

/** Setup drafts are hidden text so optional values keep the exact preview input. */
export function isSetupDraftMessage(message:DailyMessage):boolean{return message.id.startsWith('setupdraft_')||message.id.startsWith('organizedraft_')}
export function setupMessageDraft(message:DailyMessage):AiDraft|null{
 if(!isSetupDraftMessage(message)||!message.content)return null
 try{const full=message.id.startsWith('organizedraft_'),draft=parseAiDraft(JSON.parse(message.content),full?'organize':'setup');if(draft.action!==(full?'organize_draft':'setup_draft'))invalid();return draft}catch{invalid()}
}

/** Encrypted history is data, never proof that a write happened or permission to run it. */
export function readDailyHistory(value:unknown):DailyHistory{
 if(!object(value)||![1,2,3,4].includes(value.version as number)||!Array.isArray(value.conversations)||value.conversations.length>100)invalid()
 keys(value,['version','conversations'])
 if(new TextEncoder().encode(JSON.stringify(value)).byteLength>5*1024*1024)invalid()
 const ids=new Set<string>()
 const conversations=value.conversations.map((raw):DailyConversation=>{
  if(!object(raw)||!['daily','setup',...(Number(value.version)>=3?['organize']:[])].includes(String(raw.mode))||!Array.isArray(raw.messages))invalid()
  keys(raw,['id','mode','messages','title','updated_at','draft'])
  const mode=raw.mode as AiMode
  const id=string(raw.id,true);if(ids.has(id))invalid();ids.add(id)
  const seen=new Set<string>()
  const messages=raw.messages.map((message):DailyMessage=>{
   if(!object(message)||(message.role!=='user'&&message.role!=='assistant'))invalid()
   keys(message,['id','role','content','created_at','action_id','generation',...(Number(value.version)>=2?['execution']:[])])
   const mid=string(message.id,true);if(seen.has(mid))invalid();seen.add(mid)
   const result:DailyMessage={id:mid,role:message.role}
   for(const key of ['content','created_at','action_id','generation'] as const)if(key in message)result[key]=string(message[key])
   if(result.action_id&&!/^[a-zA-Z0-9_-]{1,80}$/u.test(result.action_id))invalid()
   if(result.generation&&!/^[a-f0-9]{32}$/u.test(result.generation))invalid()
   if('execution' in message)result.execution=readDailyExecution(message.execution)
   if(result.action_id&&result.content&&!operationPendingDraft(result))pendingDraft(result,mode)
   if(mid.startsWith('operationdraft_')){
    if(result.role!=='assistant'||'action_id' in result||!result.generation||result.content&&!operationMessageDraft(result))invalid()
   }
   if(isSetupDraftMessage(result)){if(mode!==(mid.startsWith('organizedraft_')?'organize':'setup')||result.role!=='assistant'||result.action_id||!result.generation)invalid();setupMessageDraft(result)}
   return result
  })
  const result:DailyConversation={id,mode,messages}
  if('title' in raw)result.title=string(raw.title)
  if('updated_at' in raw)result.updated_at=string(raw.updated_at)
  if('draft' in raw){try{result.draft=raw.draft===null?null:parseAiDraft(raw.draft,mode)}catch{invalid()}}
  return result
 })
 return {version:Number(value.version)>=3?value.version as 3|4:2,conversations}
}

/** Older hosts may save v1 only when doing so cannot discard v2-only metadata. */
export function dailyHistoryForHost(value:unknown,version:1|2|3|4):DailyHistory{
 const history=readDailyHistory(value)
 if(version<4&&history.version===4)throw new AiError('unsupported','此聊天包含新版家庭操作，请更新本机 AI 组件。')
 if(version<3&&history.version===3)throw new AiError('unsupported','此聊天包含家庭整理记录，请更新本机 AI 组件后保存。')
 if(version===1&&history.conversations.some(c=>c.messages.some(m=>m.execution)))throw new AiError('unsupported','此聊天包含新版模型记录，请更新本机 AI 组件后保存。')
 return {...history,version:version>=3?history.version:version}
}

export function newAiId(prefix:string):string{
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 return prefix+'_'+Array.from(bytes,value=>value.toString(16).padStart(2,'0')).join('')
}
