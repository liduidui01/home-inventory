import {AiError} from './errors'
import {buildOrganizerMessages} from './organizer'
import {aiReasoningParameters,aiUsesJsonMode} from './models'
import type {AiDraft,AiHttpRequest,AiImportDocument,AiMessage,AiMode,AiOrganizerContext,AiProfile,AiProtocol} from './types'

const MAX_DOCUMENT_BYTES=5*1024*1024
const MAX_RECORDS=20000
const itemFields=new Set('key name quantity location category state brand unit min_quantity reminder_days reminder_time due_date purchased_date shelf_life_days price season tags custom_values note'.split(' '))
const metadataFields=new Set(['kind','value','fields','custom_fields'])
const customFieldFields=new Set(['key','label','type'])
const documentFields=new Set(['format','version','metadata','items','reminders','lists'])
const draftFields=new Set(['version','action','reply','document'])
const reminderFields=new Set('name due_date reminder_days reminder_time period_unit period_interval note'.split(' '))
const listFields=new Set('name kind scene note entries'.split(' '))
const entryFields=new Set('title quantity checked slot item_key'.split(' '))
function invalid():never{throw new AiError('invalid_response')}
function object(value:unknown):value is Record<string,unknown>{return value!==null&&typeof value==='object'&&!Array.isArray(value)}
function keys(value:Record<string,unknown>,allowed:Set<string>):void{if(Object.keys(value).some(key=>!allowed.has(key)))invalid()}
function text(value:unknown):value is string{return typeof value==='string'&&value.trim().length>0}
function refused(value:unknown):boolean{return value!=null&&(typeof value!=='string'||value.trim()!=='')}
function primitive(value:unknown):boolean{return value==null||typeof value==='string'||typeof value==='number'&&Number.isFinite(value)}
const sensitive=(key:string)=>/api.?key|secret|password|token|credential|auth|permission|admin|owner|photo|image/iu.test(key)
function organizerRow(row:Record<string,unknown>,nested:string[]=[]){for(const [key,value] of Object.entries(row))if(!nested.includes(key)&&!primitive(value))invalid()}

/** Build transport-neutral JSON. Credentials and headers belong to the native bridge. */
export function buildAiGenerationRequest(profile:AiProfile,messages:AiMessage[],context:AiOrganizerContext):AiHttpRequest{
 const [instructions,...conversation]=buildOrganizerMessages(messages,context)
 return buildStructuredRequest(profile,conversation,instructions.content)
}

export function buildStructuredRequest(profile:AiProfile,messages:AiMessage[],instructions:string,images:readonly string[]=[]):AiHttpRequest{
 if(!text(profile.model))throw new AiError('invalid_configuration','请先选择或填写模型编号。')
 const conversation=messages.map((m,index)=>{
  if(!images.length||index!==messages.length-1||m.role!=='user')return {role:m.role,content:m.content}
  if(profile.protocol==='responses')return {role:m.role,content:[{type:'input_text',text:m.content},...images.map(image_url=>({type:'input_image',image_url}))]}
  if(profile.protocol==='anthropic_messages')return {role:m.role,content:[{type:'text',text:m.content},...images.map(image=>{
   const match=/^data:(image\/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+=*)$/u.exec(image)
   if(!match)throw new AiError('invalid_configuration','图片编码不正确。')
   return {type:'image',source:{type:'base64',media_type:match[1],data:match[2]}}
  })]}
  return {role:m.role,content:[{type:'text',text:m.content},...images.map(url=>({type:'image_url',image_url:{url}}))]}
 })
 if(profile.protocol==='anthropic_messages')return {path:'/messages',body:{model:profile.model,system:instructions,messages:conversation,max_tokens:4096,stream:false}}
 if(profile.protocol==='responses'){
  const body:Record<string,unknown>={model:profile.model,instructions,input:conversation,store:false,stream:false}
  Object.assign(body,aiReasoningParameters(profile))
  if(aiUsesJsonMode(profile))body.text={format:{type:'json_object'}}
  return {path:'/responses',body}
 }
 if(profile.protocol==='chat_completions'){
  const body:Record<string,unknown>={model:profile.model,messages:[{role:'system',content:instructions},...conversation],stream:false}
  Object.assign(body,aiReasoningParameters(profile))
  if(aiUsesJsonMode(profile))body.response_format={type:'json_object'}
  return {path:'/chat/completions',body}
 }
 throw new AiError('invalid_configuration')
}

/** A read-only answer has no action JSON format; only the completed text is authoritative. */
export function buildAiAnswerRequest(profile:AiProfile,messages:AiMessage[],instructions:string):AiHttpRequest{
 if(!text(profile.model)||typeof instructions!=='string'||!instructions.trim()||!Array.isArray(messages)||messages.some(m=>!m||!['user','assistant'].includes(m.role)||typeof m.content!=='string'))throw new AiError('invalid_configuration')
 const params=aiReasoningParameters(profile),stream=!profile.compatibility_mode
 const conversation=messages.map(m=>({role:m.role,content:m.content}))
 if(profile.protocol==='anthropic_messages')return {path:'/messages',body:{model:profile.model,system:instructions,messages:conversation,max_tokens:4096,stream}}
 if(profile.protocol==='responses')return {path:'/responses',body:{model:profile.model,instructions,input:conversation,store:false,stream,...params}}
 if(profile.protocol==='chat_completions')return {path:'/chat/completions',body:{model:profile.model,messages:[{role:'system',content:instructions},...conversation],stream,...params}}
 throw new AiError('invalid_configuration')
}

export function parseAiAnswer(protocol:AiProtocol,response:unknown):string{
 try{
  const content=protocol==='responses'?responsesText(response):protocol==='chat_completions'?completionsText(response):protocol==='anthropic_messages'?anthropicText(response):invalid()
  if(!content.trim()||new TextEncoder().encode(content).byteLength>8*1024*1024)invalid()
  return content
 }catch{throw new AiError('invalid_response')}
}

export function returnedAiModel(response:unknown):string|undefined{
 if(!object(response)||typeof response.model!=='string')return
 const model=response.model
 if(model&&model.length<=200&&model===model.trim()&&!/[\u0000-\u001f\u007f-\u009f]/u.test(model))return model
}

function parseDocument(raw:unknown,mode:AiMode):AiImportDocument{
 if(!object(raw))invalid()
 keys(raw,documentFields)
 if(raw.format!=='household-import'||raw.version!==1)invalid()
 for(const section of ['reminders','lists'])if(section in raw&&(!Array.isArray(raw[section])||(mode!=='organize'&&raw[section].length!==0)))invalid()
 const metadata=raw.metadata===undefined?[]:raw.metadata
 const items=raw.items===undefined?[]:raw.items
 const reminders=raw.reminders??[],lists=raw.lists??[]
 if(!Array.isArray(metadata)||!Array.isArray(items)||!Array.isArray(reminders)||!Array.isArray(lists))invalid()
 let count=metadata.length+items.length+reminders.length+lists.length
 if(count===0||count>MAX_RECORDS)invalid()
 // Check UTF-8 bytes, matching the existing import limit rather than JS string length.
 if(new TextEncoder().encode(JSON.stringify(raw)).byteLength>MAX_DOCUMENT_BYTES)invalid()
 for(const entry of metadata){
  if(!object(entry))invalid()
  keys(entry,metadataFields)
  if(!['location','category','state','tag','brand'].includes(entry.kind as string)||!text(entry.value))invalid()
  // Optional value errors remain for the existing preview, but never accept extra write fields.
  if(Array.isArray(entry.custom_fields))for(const field of entry.custom_fields)if(object(field))keys(field,customFieldFields)
  if(mode==='organize'){
   organizerRow(entry,['fields','custom_fields'])
   if(entry.fields!=null&&(!Array.isArray(entry.fields)||entry.fields.some(value=>typeof value!=='string')))invalid()
   if(entry.custom_fields!=null){
    if(!Array.isArray(entry.custom_fields))invalid()
    for(const field of entry.custom_fields){if(!object(field))invalid();keys(field,customFieldFields);organizerRow(field);if(field.key!=null&&sensitive(String(field.key)))invalid()}
   }
  }
 }
 for(const item of items){
  if(!object(item))invalid()
  keys(item,itemFields)
  if(!text(item.name)||typeof item.quantity!=='number'||!Number.isFinite(item.quantity)||item.quantity<0)invalid()
  if(mode==='organize'){
   organizerRow(item,['tags','custom_values'])
   if(item.tags!=null&&(!Array.isArray(item.tags)||item.tags.some(value=>typeof value!=='string')))invalid()
   if(item.custom_values!=null){if(!object(item.custom_values))invalid();for(const [key,value] of Object.entries(item.custom_values))if(sensitive(key)||!primitive(value))invalid()}
  }
 }
 for(const reminder of reminders){
  if(!object(reminder))invalid();keys(reminder,reminderFields)
  if(!text(reminder.name)||reminder.due_date!=null&&typeof reminder.due_date!=='string')invalid()
  organizerRow(reminder)
 }
 for(const list of lists){
  if(!object(list))invalid();keys(list,listFields)
  if(!text(list.name))invalid()
  organizerRow(list,['entries'])
  if('entries' in list&&!Array.isArray(list.entries))invalid()
  for(const entry of (list.entries??[]) as unknown[]){
   if(!object(entry))invalid();keys(entry,entryFields);if(!text(entry.title))invalid()
   organizerRow(entry,['checked'])
   if('checked' in entry&&typeof entry.checked!=='boolean'&&!primitive(entry.checked))invalid()
   count++;if(count>MAX_RECORDS)invalid()
  }
 }
 const document={format:'household-import',version:1,metadata,items,...(mode==='organize'?{reminders,lists:lists.map(row=>({...row,entries:row.entries??[]}))}:{})} as AiImportDocument
 if(new TextEncoder().encode(JSON.stringify(document)).byteLength>MAX_DOCUMENT_BYTES)invalid()
 return document
}

/** Validate model data, without performing a preview, database write, or success claim. */
export function parseAiDraft(raw:unknown,mode:AiMode):AiDraft{
 try{
  if(!['daily','setup','organize'].includes(mode))invalid()
  if(!object(raw))invalid()
  keys(raw,mode==='organize'&&raw.action==='organize_draft'?new Set([...draftFields,'excluded']):draftFields)
  if(raw.version!==1||typeof raw.reply!=='string')invalid()
  if(mode==='organize'&&new TextEncoder().encode(JSON.stringify(raw)).byteLength>MAX_DOCUMENT_BYTES)invalid()
  if(raw.action==='ask'){
   if(!text(raw.reply)||raw.document!==null)invalid()
   return {version:1,action:'ask',reply:raw.reply.trim(),document:null}
  }
  const action=mode==='daily'?'add_items':mode==='setup'?'setup_draft':'organize_draft'
  if(raw.action!==action)invalid()
  const document=parseDocument(raw.document,mode)
  const excluded=raw.excluded??[]
  if(mode==='organize'&&(!Array.isArray(excluded)||excluded.length>MAX_RECORDS||excluded.some(row=>!object(row)||Object.keys(row).some(key=>!['name','reason'].includes(key))||!text(row.name)||!text(row.reason))))invalid()
  if(mode==='daily'&&document.items.length===0)invalid()
  // Detach input objects so callers cannot mutate the validated draft through an alias.
  return {version:1,action,reply:'',document:JSON.parse(JSON.stringify(document)) as AiImportDocument,...(mode==='organize'?{excluded:JSON.parse(JSON.stringify(excluded))}:{})}
 }catch{throw new AiError('invalid_response')}
}

function responsesText(raw:unknown):string{
 if(!object(raw)||raw.status!=='completed'||raw.error!=null||raw.incomplete_details!=null||!Array.isArray(raw.output))invalid()
 const chunks:string[]=[]
 for(const output of raw.output){
  if(!object(output))invalid()
  if(output.type==='reasoning')continue
  if(output.type!=='message'||output.role!=='assistant'||(output.status!==undefined&&output.status!=='completed')||!Array.isArray(output.content))invalid()
  for(const part of output.content){
   if(!object(part)||part.type!=='output_text'||typeof part.text!=='string'||refused(part.refusal))invalid()
   chunks.push(part.text)
  }
 }
 return chunks.join('')
}
function completionsText(raw:unknown):string{
 if(!object(raw)||raw.error!=null||!Array.isArray(raw.choices)||raw.choices.length!==1)invalid()
 const choice=raw.choices[0]
 if(!object(choice)||choice.finish_reason!=='stop'||!object(choice.message))invalid()
 const message=choice.message
 if(message.role!=='assistant'||typeof message.content!=='string'||refused(message.refusal)||(message.tool_calls!=null&&(!Array.isArray(message.tool_calls)||message.tool_calls.length!==0))||message.function_call!=null)invalid()
 return message.content
}
function anthropicText(raw:unknown):string{
 if(!object(raw)||raw.type!=='message'||raw.role!=='assistant'||raw.stop_reason!=='end_turn'||raw.error!=null||!Array.isArray(raw.content))invalid()
 const chunks:string[]=[]
 for(const part of raw.content){
  if(!object(part))invalid()
  if(part.type==='thinking'||part.type==='redacted_thinking')continue
  if(part.type!=='text'||typeof part.text!=='string')invalid()
  chunks.push(part.text)
 }
 return chunks.join('')
}

export function parseAiResponse(protocol:AiProtocol,response:unknown,mode:AiMode):AiDraft{
 try{
  const content=protocol==='responses'?responsesText(response):protocol==='chat_completions'?completionsText(response):protocol==='anthropic_messages'?anthropicText(response):invalid()
  if(!content.trim())invalid()
  return parseAiDraft(JSON.parse(content),mode)
 }catch{throw new AiError('invalid_response')}
}
