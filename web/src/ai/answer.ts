import {computed,getCurrentScope,onScopeDispose,readonly,ref} from 'vue'
import {normalizeAiProfile} from './config'
import {AiError,aiNativeError} from './errors'
import {readAiTiming} from './events'
import {markAiMetricVisible,recordAiMetric} from './metrics'
import {aiCommand,getAiSupport} from './native'
import {buildAiAnswerRequest,parseAiAnswer,returnedAiModel} from './protocol'
import type {AiGenerateResponse,AiMessage,AiProfile,AiRequestTiming,AiStreamEvent,AiSupport} from './types'

export type AiAnswerStatus='idle'|'preparing'|'waiting'|'receiving'|'complete'|'error'|'cancelled'
export interface AiAnswerDependencies {command?:typeof aiCommand;support?:()=>Promise<AiSupport>;now?:()=>number}
interface Turn {id:string;profile:AiProfile;controller:AbortController;started:number;bridgeStarted:number|null;ended:boolean;completeText:string|null}
const requestId=()=>{const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);return 'answer_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')}

/** Read-only answer state. No history, inventory, fetch, persistence or provider retry. */
export function useAiAnswer(dependencies:AiAnswerDependencies={}){
 const command=dependencies.command??aiCommand,support=dependencies.support??getAiSupport,now=dependencies.now??(()=>performance.now())
 const text=ref(''),error=ref(''),status=ref<AiAnswerStatus>('idle'),timing=ref<AiRequestTiming|null>(null),firstVisibleMs=ref<number|null>(null)
 const model=ref<string>()
 const busy=computed(()=>['preparing','waiting','receiving'].includes(status.value))
 let disposed=false,active:Turn|null=null,visibleTurn:Turn|null=null,epoch=0
 const elapsed=(turn:Turn)=>Math.max(0,now()-turn.started)
 function finish(turn:Turn,terminal:'complete'|'error'|'cancelled'){
  if(turn.ended)return
  turn.ended=true
  recordAiMetric({request_id:turn.id,profile_id:turn.profile.id,model:turn.profile.model,purpose:'answer',terminal,timing:timing.value,bridge_ms:turn.bridgeStarted===null?0:Math.max(0,now()-turn.bridgeStarted),firstVisibleMs:firstVisibleMs.value})
  if(active===turn)active=null
 }
 function stop(){
  if(!active)return
  const turn=active;epoch++;status.value='cancelled';error.value=aiNativeError('cancelled').message
  finish(turn,'cancelled')
  // The signal contract removes the pending RPC and sends chat.cancel exactly once.
  turn.controller.abort()
 }
 function markVisible(){
  const turn=visibleTurn
  if(disposed||!turn||!text.value||firstVisibleMs.value!==null)return
  const value=elapsed(turn);if(!Number.isFinite(value))return
  firstVisibleMs.value=value;markAiMetricVisible(turn.id,value)
 }
 async function send(profile:AiProfile,messages:AiMessage[],instructions:string):Promise<boolean>{
  if(disposed)return false
  const roundStarted=now()
  stop()
  const token=++epoch
  text.value='';model.value=undefined;error.value='';timing.value=null;firstVisibleMs.value=null;visibleTurn=null;status.value='preparing'
  let turn:Turn|null=null
  const alive=()=>!disposed&&token===epoch
  try{
   // Both the public profile and prompt are detached before the first asynchronous boundary.
   const selected=normalizeAiProfile(profile)
   if(!selected.has_key||!selected.model)throw new AiError('invalid_configuration')
   const request=buildAiAnswerRequest(selected,messages,instructions)
   turn={id:requestId(),profile:selected,controller:new AbortController(),started:roundStarted,bridgeStarted:null,ended:false,completeText:null}
   active=turn;visibleTurn=turn
   const available=await support()
   if(!alive())return false
   const caps=available.capabilities
   if(!available.available)throw new AiError('unavailable')
   if(caps?.version!==2||!['streaming','timing'].every(feature=>caps.features?.includes(feature))||!['chat.generate','chat.cancel'].every(action=>caps.actions.includes(action as 'chat.generate'|'chat.cancel')))throw new AiError('unsupported')
   const current=turn
   const onEvent=(event:AiStreamEvent)=>{
    if(!alive()||current.ended||event.request_id!==current.id)return
    if(event.type==='start')status.value='waiting'
    else if(event.type==='delta'){text.value+=event.data.text;status.value='receiving'}
    else if(event.type==='complete'){
     current.completeText=event.data.text;text.value=event.data.text;timing.value={...event.data.timing};status.value='receiving'
    }else{
     timing.value=event.data.timing?{...event.data.timing}:null
     error.value=aiNativeError(event.data.code).message;status.value=event.type==='cancelled'?'cancelled':'error'
     finish(current,status.value)
    }
   }
   status.value='waiting';current.bridgeStarted=now()
   const result=await command<AiGenerateResponse>('chat.generate',{profile_id:selected.id,request_id:current.id,purpose:'answer',request},{onEvent,signal:current.controller.signal})
   if(!alive()||current.ended)return false
   if(!result||result.request_id!==current.id||typeof result.text!=='string')throw new AiError('invalid_native_response')
   const answer=parseAiAnswer(selected.protocol,result.response)
   if(result.text!==answer||(text.value!==''&&text.value!==answer)||(current.completeText!==null&&current.completeText!==answer))throw new AiError('invalid_native_response')
   timing.value=readAiTiming(result.timing);model.value=returnedAiModel(result.response)??selected.model;text.value=answer;status.value='complete';finish(current,'complete')
   return true
  }catch(failure){
   if(!alive()||turn?.ended)return false
   const safe=aiNativeError(failure instanceof AiError?failure.code:undefined)
   error.value=safe.message;status.value=safe.code==='cancelled'?'cancelled':'error'
   if(turn){finish(turn,status.value);if(turn.bridgeStarted!==null)turn.controller.abort()}
   return false
  }
 }
 const hidden=()=>{if(document.hidden)stop()}
 if(typeof window!=='undefined'){window.addEventListener('pagehide',stop);window.addEventListener('household-ai-paused',stop)}
 if(typeof document!=='undefined')document.addEventListener('visibilitychange',hidden)
 function dispose(){
  if(disposed)return
  stop();disposed=true;epoch++
  if(typeof window!=='undefined'){window.removeEventListener('pagehide',stop);window.removeEventListener('household-ai-paused',stop)}
  if(typeof document!=='undefined')document.removeEventListener('visibilitychange',hidden)
 }
 if(getCurrentScope())onScopeDispose(dispose)
 return {text:readonly(text),model:readonly(model),error:readonly(error),status:readonly(status),busy,timing:readonly(timing),firstVisibleMs:readonly(firstVisibleMs),send,stop,markVisible,dispose}
}
