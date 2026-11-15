import {computed,onBeforeUnmount,ref} from 'vue'
import {aiCommand} from './native'
import {buildAiGenerationRequest,parseAiResponse} from './protocol'
import {AiError,aiMessage} from './errors'
import {foregroundAiBusy,pauseInsights} from './insights'
import {newAiId} from './history'
import type {AiProfile,AiRawResponse} from './types'

interface ConnectionTest {state:'pending'|'pass'|'fail'|'cancelled';id:string;signature:string;startedAt:number;elapsedMs:number;detail:string}
export function useAiConnectionTest(){
 const result=ref<ConnectionTest|null>(null),controller=ref<AbortController>()
 const elapsed=computed(()=>((result.value?.elapsedMs??0)/1000).toFixed(1)+' 秒')
 const label=computed(()=>result.value?{pending:'正在测试',pass:'测试通过',fail:'测试失败',cancelled:'测试已停止'}[result.value.state]:'')
 let closed=false,timer:ReturnType<typeof setInterval>|undefined
 function clear(){if(controller.value)return;result.value=null}
 async function run(profile:AiProfile,signature=JSON.stringify(profile)){
  if(controller.value||closed||!profile.has_key||!profile.model)return false
  const abort=new AbortController();controller.value=abort;foregroundAiBusy.value=true
  const current:ConnectionTest={state:'pending',id:profile.id,signature,startedAt:performance.now(),elapsedMs:0,detail:'只发送固定内容，未发送库存。'}
  result.value=current
  timer=setInterval(()=>{if(result.value)result.value.elapsedMs=performance.now()-current.startedAt},100)
  try{
   await pauseInsights();if(abort.signal.aborted)throw new AiError('cancelled')
   const request=buildAiGenerationRequest(profile,[{role:'user',content:'这是连接测试。只输出 {"version":1,"action":"ask","reply":"连接正常","document":null}，不做任何登记。'}],{mode:'daily',local_date:'2026-01-01',locations:[],units:[],categories:[]})
   const response=await aiCommand<AiRawResponse>('chat.generate',{profile_id:profile.id,request_id:newAiId('test'),purpose:'intent',request},{signal:abort.signal})
   if(abort.signal.aborted)throw new AiError('cancelled')
   const reply=parseAiResponse(profile.protocol,response.response,'daily')
   if(reply.action!=='ask'||reply.reply!=='连接正常')throw new AiError('invalid_response','服务已回复，但未通过连接测试的格式检查。')
   if(!closed&&result.value){result.value.state='pass';result.value.detail='此连接完成了一次固定内容请求。未发送库存，未写入物品或聊天。'}
   return true
  }catch(error){if(!closed&&result.value){const cancelled=abort.signal.aborted||(error instanceof AiError&&error.code==='cancelled');result.value.state=cancelled?'cancelled':'fail';result.value.detail=cancelled?'已停止本次测试，可以继续编辑或重新测试。':aiMessage(error)}return false}
  finally{if(result.value)result.value.elapsedMs=performance.now()-current.startedAt;clearInterval(timer);timer=undefined;controller.value=undefined;foregroundAiBusy.value=false}
 }
 onBeforeUnmount(()=>{closed=true;controller.value?.abort();clearInterval(timer)})
 return {result,controller,elapsed,label,clear,run}
}
