import {AiError,aiNativeError} from './errors'
import type {AiPurpose,AiRequestTiming,AiStreamEvent} from './types'
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v)
const fail=():never=>{throw new AiError('invalid_native_response')}
const keys=(v:Record<string,unknown>,allowed:string[])=>{if(Object.keys(v).some(k=>!allowed.includes(k)))fail()}
const bytes=(value:string)=>new TextEncoder().encode(value).byteLength
export function readAiTiming(value:unknown):AiRequestTiming{
 if(!object(value))return fail()
 const fields=['total_ms','headers_ms','first_body_ms','first_text_ms','request_bytes','response_bytes']
 keys(value,fields)
 for(const field of fields){
  const item=value[field]
  if(item===null&&['headers_ms','first_body_ms','first_text_ms'].includes(field))continue
  if(typeof item!=='number'||!Number.isFinite(item)||item<0)return fail()
  if(field.endsWith('_bytes')&&(!Number.isSafeInteger(item)||item>8*1024*1024))return fail()
 }
 for(const field of ['headers_ms','first_body_ms','first_text_ms'])if(value[field]!==null&&(value[field] as number)>(value.total_ms as number))return fail()
 return Object.fromEntries(fields.map(key=>[key,value[key]])) as unknown as AiRequestTiming
}

/** Only validated answer text can leave this reader; intent fragments are never shown. */
export class AiEventReader {
 private seq=0
 private started=false
 private textBytes=0
 terminal:AiStreamEvent['type']|null=null
 text=''
 timing:AiRequestTiming|null=null
 constructor(readonly requestId:string,readonly purpose:AiPurpose,private notify?:(event:AiStreamEvent)=>void){}
 get received(){return this.seq!==0}
 accept(value:unknown):void{
  if(!object(value)||value.request_id!==this.requestId)return
  if(this.terminal)return
  keys(value,['request_id','seq','type','data'])
  if(!Number.isSafeInteger(value.seq)||(value.seq as number)<1)return fail()
  if((value.seq as number)<=this.seq)return
  if(value.seq!==this.seq+1||!object(value.data))return fail()
  const data=value.data
  let event:AiStreamEvent
  switch(value.type){
   case 'start':
    keys(data,['purpose']);if(this.started||data.purpose!==this.purpose)return fail()
    this.started=true;event={request_id:this.requestId,seq:value.seq as number,type:'start',data:{purpose:this.purpose}};break
   case 'delta':
    keys(data,['text']);if(!this.started||this.purpose!=='answer'||typeof data.text!=='string'||!data.text)return fail()
    this.textBytes+=bytes(data.text);if(this.textBytes>8*1024*1024)return fail()
    this.text+=data.text
    event={request_id:this.requestId,seq:value.seq as number,type:'delta',data:{text:data.text}};break
   case 'complete':
    keys(data,['text','timing']);if(!this.started||typeof data.text!=='string'||bytes(data.text)>8*1024*1024)return fail()
    if(this.purpose==='intent'?data.text!=='':!data.text.trim()||(this.text!==''&&data.text!==this.text))return fail()
    this.timing=readAiTiming(data.timing)
    if(this.purpose==='intent'&&this.timing.first_text_ms!==null)return fail()
    this.text=data.text;this.terminal='complete'
    event={request_id:this.requestId,seq:value.seq as number,type:'complete',data:{text:data.text,timing:{...this.timing}}};break
   case 'error':case 'cancelled':{
    keys(data,['code','timing']);if(!this.started||typeof data.code!=='string')return fail()
    const code=aiNativeError(data.code).code
    if(value.type==='cancelled'&&code!=='cancelled')return fail()
    this.timing=data.timing===undefined?null:readAiTiming(data.timing);this.terminal=value.type
    event={request_id:this.requestId,seq:value.seq as number,type:value.type,data:{code,...(this.timing?{timing:{...this.timing}}:{})}};break
   }
   default:return fail()
  }
  this.seq=value.seq as number
  // A view callback is not part of provider transport and must not break cancellation.
  try{this.notify?.(event)}catch{/* Never log model text or callback exceptions. */}
 }
 verifyResult(value:unknown,requireStream:boolean):void{
  if(!object(value)||value.request_id!==this.requestId)return fail()
  if(this.received&&this.terminal!=='complete')return fail()
  if(requireStream&&this.terminal!=='complete')return fail()
  const timing=value.timing===undefined?null:readAiTiming(value.timing)
  if(this.timing&&(!timing||Object.keys(this.timing).some(k=>this.timing![k as keyof AiRequestTiming]!==timing[k as keyof AiRequestTiming])))return fail()
  if(this.purpose==='answer'&&(typeof value.text!=='string'||!value.text.trim()||(this.received&&value.text!==this.text)))return fail()
 }
}
