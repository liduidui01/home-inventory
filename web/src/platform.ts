import { Capacitor, registerPlugin } from '@capacitor/core'
import {desktopDictation,hasDesktopDictation} from './lib/desktop-dictation'

interface HouseholdNative {
 request(options:{path:string;method:string;body?:unknown}):Promise<{status:number;content:string;etag?:string}>
 saveFile(options:{content:string;name:string;type:string;encoding?:'base64'}):Promise<{saved:boolean}>
 sync(options:{action:string;body?:unknown}):Promise<{content:string}>
 notifications(options:{action:'status'|'enable'|'disable'|'requestExact'|'requestSettings'}):Promise<NotificationStatus>
 getLaunchRoute():Promise<{route?:string}>
 pdfAttachment(options:{content:string}):Promise<{text:string;images:string[]}>
 speech():Promise<{text:string}>
 stopSpeech():Promise<void>
 cancelSpeech():Promise<void>
}
export interface NotificationStatus {enabled:boolean;permission:'granted'|'denied'|'prompt';exact:boolean}
const native=registerPlugin<HouseholdNative>('Household')
export const isAndroid=Capacitor.getPlatform()==='android'
export const hasAssistantHost=isAndroid||!!(window as Window & {CefSharp?:unknown}).CefSharp
export async function platformFetch(input:string,init:RequestInit={}):Promise<Response>{
 if(!isAndroid)return fetch(input,init)
 if(init.signal?.aborted)throw new DOMException('已取消','AbortError')
 const result=await native.request({path:input.replace(/^\/api\/v1/,''),method:init.method||'GET',body:typeof init.body==='string'?JSON.parse(init.body):undefined})
 if(init.signal?.aborted)throw new DOMException('已取消','AbortError')
 const tag=init.headers&&new Headers(init.headers).get('If-None-Match')
 if(result.status===200&&result.etag&&tag===result.etag)return new Response(null,{status:304,headers:{ETag:result.etag}})
 return new Response(result.content,{status:result.status,headers:result.etag?{ETag:result.etag}:{}})
}
export const saveNativeFile=(content:string,name:string,type:string)=>native.saveFile({content,name,type})
export function saveNativeBinary(bytes:Uint8Array,name:string,type:string){
 let binary='';for(let start=0;start<bytes.length;start+=8192)binary+=String.fromCharCode(...bytes.subarray(start,start+8192))
 return native.saveFile({content:btoa(binary),name,type,encoding:'base64'})
}
export const notificationCommand=(action:'status'|'enable'|'disable'|'requestExact'|'requestSettings')=>native.notifications({action})
export const getNotificationRoute=()=>native.getLaunchRoute()
export const readNativePdf=(content:string)=>native.pdfAttachment({content})
export const hasNativeDictation=isAndroid||hasDesktopDictation
export const transcribeSpeech=()=>isAndroid?native.speech():desktopDictation('start')
export const stopSpeech=()=>isAndroid?native.stopSpeech():desktopDictation('stop')
export const cancelSpeech=()=>isAndroid?native.cancelSpeech():desktopDictation('cancel')
export async function syncCommand<T=Record<string,unknown>>(action:string,body?:unknown):Promise<T>{
 if(isAndroid){const r=await native.sync({action,body});return JSON.parse(r.content) as T}
 const w=window as unknown as {CefSharp?:{BindObjectAsync:(name:string)=>Promise<void>};householdSync?:{invoke:(json:string)=>Promise<string>}}
 if(!w.CefSharp)throw new Error('设备联动请在电脑安装版中打开')
 await w.CefSharp.BindObjectAsync('householdSync')
 if(!w.householdSync)throw new Error('同步组件尚未就绪，请重新打开应用')
 const r=JSON.parse(await w.householdSync.invoke(JSON.stringify({action,body})))
 if(!r.ok)throw new Error(r.error||'联动操作失败')
 return r.data as T
}
