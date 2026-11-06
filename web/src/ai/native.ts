import {registerPlugin} from '@capacitor/core'
import {isAndroid} from '../platform'
import {AiError,aiNativeError} from './errors'
import type {AiAction,AiCapabilities,AiSupport} from './types'
const actions:AiAction[]=['capabilities','config.get','config.save','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear']
interface AiNative {invoke(options:{action:AiAction;body?:unknown}):Promise<{content:string}>}
const native=registerPlugin<AiNative>('HouseholdAi')
type AndroidAiChannel={postMessage:(message:string)=>void;addEventListener:(type:'message',listener:(event:MessageEvent)=>void)=>void}
type AiWindow=Window&{householdAiNative?:AndroidAiChannel;CefSharp?:{BindObjectAsync?:(name:string)=>Promise<unknown>;PostMessage?:(message:string)=>void};householdAi?:{invoke:(json:string)=>Promise<string>}}
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v)
const pending=new Map<string,{resolve:(reply:string)=>void;reject:(error:AiError)=>void;timer:ReturnType<typeof setTimeout>}>()
function cancelPending(){for(const request of pending.values()){clearTimeout(request.timer);request.reject(new AiError('cancelled'))}pending.clear()}
let listening=false
let androidListening=false
function androidMessage(channel:AndroidAiChannel,action:AiAction,body:unknown):Promise<string>{
 if(window.self!==window.top)throw new AiError('unauthorized')
 if(!androidListening){
  channel.addEventListener('message',event=>{
   let detail:unknown;try{detail=JSON.parse(event.data)}catch{return}
   if(!object(detail)||typeof detail.id!=='string'||typeof detail.reply!=='string')return
   const request=pending.get(detail.id);if(!request)return
   pending.delete(detail.id);clearTimeout(request.timer);request.resolve(detail.reply)
  })
  window.addEventListener('pagehide',cancelPending)
  window.addEventListener('household-ai-paused',cancelPending)
  if(typeof document!=='undefined')document.addEventListener('visibilitychange',()=>{if(document.hidden)cancelPending()})
  androidListening=true
 }
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 const id='android_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
 return new Promise((resolve,reject)=>{
  const timeout=action==='capabilities'?2500:action==='chat.generate'?135000:action==='models.list'?35000:10000
  const timer=setTimeout(()=>{pending.delete(id);reject(new AiError(action==='capabilities'?'unavailable':'network_error'))},timeout)
  pending.set(id,{resolve,reject,timer})
  try{channel.postMessage(JSON.stringify({id,request:{action,body}}))}catch{clearTimeout(timer);pending.delete(id);reject(new AiError('unavailable'))}
 })
}
function cefMessage(host:AiWindow,action:AiAction,body:unknown):Promise<string>{
 if(window.self!==window.top)throw new AiError('unauthorized')
 if(!listening){
  window.addEventListener('household-ai-response',event=>{
   const detail=(event as CustomEvent).detail
   if(!object(detail)||typeof detail.id!=='string'||typeof detail.reply!=='string')return
   const request=pending.get(detail.id);if(!request)return
   pending.delete(detail.id);clearTimeout(request.timer);request.resolve(detail.reply)
  })
  window.addEventListener('pagehide',()=>{for(const request of pending.values()){clearTimeout(request.timer);request.reject(new AiError('cancelled'))}pending.clear()})
  listening=true
 }
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 const id='cef_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
 return new Promise((resolve,reject)=>{
  const timeout=action==='capabilities'?2500:action==='chat.generate'?135000:action==='models.list'?35000:10000
  const timer=setTimeout(()=>{pending.delete(id);reject(new AiError(action==='capabilities'?'unavailable':'network_error'))},timeout)
  pending.set(id,{resolve,reject,timer})
  try{host.CefSharp!.PostMessage!(JSON.stringify({channel:'household-ai-v1',id,request:JSON.stringify({action,body})}))}
  catch{clearTimeout(timer);pending.delete(id);reject(new AiError('unavailable'))}
 })
}
/** Only the native bridge may contact a provider or persist credentials. */
export async function aiCommand<T=unknown>(action:AiAction,body?:unknown):Promise<T>{
 if(!actions.includes(action))throw new AiError('unsupported')
 try{
  let content:string
  if(isAndroid){
   const channel=(window as AiWindow).householdAiNative
   content=channel?await androidMessage(channel,action,body):(await native.invoke({action,body})).content
  }
  else{
   const host=window as AiWindow
   if(!host.CefSharp)throw new AiError('unavailable')
   if(typeof host.CefSharp.PostMessage==='function')content=await cefMessage(host,action,body)
   else{
    if(!host.CefSharp.BindObjectAsync)throw new AiError('unavailable')
    try{await host.CefSharp.BindObjectAsync('householdAi')}catch{throw new AiError('unavailable')}
    if(!host.householdAi)throw new AiError('unavailable')
    content=await host.householdAi.invoke(JSON.stringify({action,body}))
   }
  }
  if(typeof content!=='string'||content.length>8*1024*1024)throw new AiError('invalid_native_response')
  let result:unknown;try{result=JSON.parse(content)}catch{throw new AiError('invalid_native_response')}
  if(!object(result)||typeof result.ok!=='boolean')throw new AiError('invalid_native_response')
  if(!result.ok)throw aiNativeError(object(result.error)?result.error.code:undefined)
  if(!Object.prototype.hasOwnProperty.call(result,'data'))throw new AiError('invalid_native_response')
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
  if(!object(value)||value.version!==1||!Array.isArray(value.actions)||value.actions.some(v=>typeof v!=='string'))return unavailable
  const supported=value.actions.filter((action):action is AiAction=>actions.includes(action as AiAction))
  if(!supported.includes('config.get')||!supported.includes('config.save'))return unavailable
  const capabilities:AiCapabilities={version:1,actions:[...new Set(supported)]}
  return {available:true,platform,message:'',capabilities}
 }catch{return unavailable}finally{if(timer!==undefined)clearTimeout(timer)}
}
