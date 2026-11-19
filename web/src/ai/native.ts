import {registerPlugin} from '@capacitor/core'
import {isAndroid} from '../platform'
import {AiError,aiNativeError} from './errors'
import {AiEventReader} from './events'
import type {AiAction,AiCapabilities,AiSupport,AiStreamEvent} from './types'
const actions:AiAction[]=['capabilities','config.get','config.save','config.select','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear','state.load','state.save']
interface AiNative {invoke(options:{action:AiAction;body?:unknown}):Promise<{content:string}>}
const native=registerPlugin<AiNative>('HouseholdAi')
type AndroidAiChannel={postMessage:(message:string)=>void;addEventListener:(type:'message',listener:(event:MessageEvent)=>void)=>void}
type AiWindow=Window&{householdAiNative?:AndroidAiChannel;CefSharp?:{BindObjectAsync?:(name:string)=>Promise<unknown>;PostMessage?:(message:string)=>void};householdAi?:{invoke:(json:string)=>Promise<string>}}
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v)
export interface AiCommandOptions {onEvent?:(event:AiStreamEvent)=>void;signal?:AbortSignal;drainOnAbort?:boolean}
interface Pending {resolve:(reply:string)=>void;reject:(error:AiError)=>void;timer:ReturnType<typeof setTimeout>;reader?:AiEventReader;cleanup:()=>void}
const pending=new Map<string,Pending>()
function removePending(id:string,request:Pending){pending.delete(id);clearTimeout(request.timer);request.cleanup()}
function cancelNative(reader?:AiEventReader){if(reader)void aiCommand('chat.cancel',{request_id:reader.requestId}).catch(()=>{})}
// Legacy invoke bridges have no message waiter to abort. Ignore their late reply,
// and cancel the same native request rather than waiting for its network timeout.
function invokeReply(invoke:()=>Promise<string>,reader?:AiEventReader,signal?:AbortSignal,drainOnAbort=false):Promise<string>{
 if(!signal)return invoke()
 if(signal.aborted)return Promise.reject(new AiError('cancelled'))
 return new Promise((resolve,reject)=>{
  let settled=false
  const finish=(value:string|unknown,failed=false)=>{if(settled)return;settled=true;signal.removeEventListener('abort',abort);if(failed)reject(value);else resolve(value as string)}
  const abort=()=>{cancelNative(reader);if(!drainOnAbort)finish(new AiError('cancelled'),true)}
  signal.addEventListener('abort',abort,{once:true})
  if(signal.aborted){finish(new AiError('cancelled'),true);return}
  try{invoke().then(value=>finish(value),error=>finish(error,true))}catch(error){finish(error,true)}
 })
}
function acceptNative(detail:unknown){
 if(!object(detail)||typeof detail.id!=='string')return
 const request=pending.get(detail.id);if(!request)return
 if('event' in detail){
  try{request.reader?.accept(detail.event)}catch{
   removePending(detail.id,request);request.reject(new AiError('invalid_native_response'));cancelNative(request.reader)
  }
  return
 }
 if(typeof detail.reply!=='string')return
 removePending(detail.id,request);request.resolve(detail.reply)
}
function cancelPending(){const waiting=[...pending.values()];pending.clear();for(const request of waiting){clearTimeout(request.timer);request.cleanup();request.reject(new AiError('cancelled'))}}
function messageReply(prefix:string,action:AiAction,reader:AiEventReader|undefined,signal:AbortSignal|undefined,post:(id:string)=>void,drainOnAbort=false):Promise<string>{
 if(signal?.aborted)return Promise.reject(new AiError('cancelled'))
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 const id=prefix+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
 return new Promise((resolve,reject)=>{
  const timeout=action==='capabilities'?2500:action==='chat.generate'?135000:action==='models.list'?35000:10000
  const timer=setTimeout(()=>{
   const request=pending.get(id);if(!request)return
   removePending(id,request);reject(new AiError(action==='capabilities'?'unavailable':'network_error'));cancelNative(reader)
  },timeout)
  const abort=()=>{
   const request=pending.get(id);if(!request)return
   if(!drainOnAbort){removePending(id,request);reject(new AiError('cancelled'))}
   cancelNative(reader)
  }
  pending.set(id,{resolve,reject,timer,reader,cleanup:()=>signal?.removeEventListener('abort',abort)})
  signal?.addEventListener('abort',abort,{once:true})
  if(signal?.aborted){removePending(id,pending.get(id)!);reject(new AiError('cancelled'));return}
  try{post(id)}catch{const request=pending.get(id);if(request)removePending(id,request);reject(new AiError('unavailable'))}
 })
}
let listening=false
let androidListening=false
function androidMessage(channel:AndroidAiChannel,action:AiAction,body:unknown,reader?:AiEventReader,signal?:AbortSignal,drainOnAbort=false):Promise<string>{
 if(window.self!==window.top)throw new AiError('unauthorized')
 if(!androidListening){
  channel.addEventListener('message',event=>{
   let detail:unknown;try{detail=JSON.parse(event.data)}catch{return}
   acceptNative(detail)
  })
  window.addEventListener('pagehide',cancelPending)
  androidListening=true
 }
 return messageReply('android_',action,reader,signal,id=>channel.postMessage(JSON.stringify({id,request:{action,body}})),drainOnAbort)
}
function cefMessage(host:AiWindow,action:AiAction,body:unknown,reader?:AiEventReader,signal?:AbortSignal,drainOnAbort=false):Promise<string>{
 if(window.self!==window.top)throw new AiError('unauthorized')
 if(!listening){
  window.addEventListener('household-ai-response',event=>{
   const detail=(event as CustomEvent).detail
   acceptNative(detail)
  })
  window.addEventListener('pagehide',cancelPending)
  listening=true
 }
 return messageReply('cef_',action,reader,signal,id=>host.CefSharp!.PostMessage!(JSON.stringify({channel:'household-ai-v1',id,request:JSON.stringify({action,body})})),drainOnAbort)
}
/** Only the native bridge may contact a provider or persist credentials. */
export async function aiCommand<T=unknown>(action:AiAction,body?:unknown,options?:AiCommandOptions):Promise<T>{
 if(!actions.includes(action))throw new AiError('unsupported')
 if(options?.signal?.aborted)throw new AiError('cancelled')
 const reader=action==='chat.generate'&&object(body)&&typeof body.request_id==='string'?new AiEventReader(body.request_id,body.purpose==='answer'?'answer':'intent',options?.onEvent):undefined
 try{
  let content:string
  if(isAndroid){
   const channel=(window as AiWindow).householdAiNative
   content=channel?await androidMessage(channel,action,body,reader,options?.signal,options?.drainOnAbort):await invokeReply(async()=>(await native.invoke({action,body})).content,reader,options?.signal,options?.drainOnAbort)
  }
  else{
   const host=window as AiWindow
   if(!host.CefSharp)throw new AiError('unavailable')
   if(typeof host.CefSharp.PostMessage==='function')content=await cefMessage(host,action,body,reader,options?.signal,options?.drainOnAbort)
   else{
    if(!host.CefSharp.BindObjectAsync)throw new AiError('unavailable')
    try{await host.CefSharp.BindObjectAsync('householdAi')}catch{throw new AiError('unavailable')}
    if(!host.householdAi)throw new AiError('unavailable')
    content=await invokeReply(()=>host.householdAi!.invoke(JSON.stringify({action,body})),reader,options?.signal,options?.drainOnAbort)
   }
  }
  if(options?.signal?.aborted)throw new AiError('cancelled')
  if(typeof content!=='string'||content.length>8*1024*1024)throw new AiError('invalid_native_response')
  let result:unknown;try{result=JSON.parse(content)}catch{throw new AiError('invalid_native_response')}
  if(!object(result)||typeof result.ok!=='boolean')throw new AiError('invalid_native_response')
  if(!result.ok)throw aiNativeError(object(result.error)?result.error.code:undefined)
  if(!Object.prototype.hasOwnProperty.call(result,'data'))throw new AiError('invalid_native_response')
  reader?.verifyResult(result.data,object(body)&&object(body.request)&&object(body.request.body)&&body.request.body.stream===true)
  return result.data as T
 }catch(error){
  if(error instanceof AiError)throw error
  const code=object(error)?error.code:undefined
  if(code==='UNIMPLEMENTED'||code==='UNAVAILABLE')throw new AiError('unavailable')
  throw aiNativeError(code)
 }
}
export async function getAiSupport():Promise<AiSupport>{
 const platform=isAndroid?'android':(window as AiWindow).CefSharp?'windows':'browser'
 const unavailable:AiSupport={available:false,platform,capabilities:null,message:platform==='browser'?'内置 AI 连接需要支持此功能的电脑或安卓安装版。你仍可使用下方的技能包和文件导入。':'这台设备的内置 AI 组件暂不可用，物品管理和文件导入可继续使用。'}
 if(platform==='browser')return unavailable
 let timer:ReturnType<typeof setTimeout>|undefined
 try{
  const value=await Promise.race([aiCommand<unknown>('capabilities'),new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(new AiError('unavailable')),3000)})])
  if(!object(value)||![1,2].includes(value.version as number)||!Array.isArray(value.actions)||value.actions.some(v=>typeof v!=='string'))return unavailable
  if(value.version===2&&((value.features!==undefined&&(!Array.isArray(value.features)||value.features.some(v=>typeof v!=='string')))||(value.stream_events!==undefined&&(!Array.isArray(value.stream_events)||value.stream_events.some(v=>typeof v!=='string')))))return unavailable
  const supported=value.actions.filter((action):action is AiAction=>actions.includes(action as AiAction))
  if(!supported.includes('config.get')||!supported.includes('config.save'))return unavailable
  const capabilities:AiCapabilities={version:value.version as 1|2,actions:[...new Set(supported)],features:value.version===2?value.features as string[]|undefined:undefined,stream_events:value.version===2?value.stream_events as string[]|undefined:undefined}
  return {available:true,platform,message:'',capabilities}
 }catch{return unavailable}finally{if(timer!==undefined)clearTimeout(timer)}
}
