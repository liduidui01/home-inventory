import {computed,onBeforeUnmount,ref} from 'vue'
import {aiCommand} from './native'
import {buildStructuredRequest,parseAiResponse} from './protocol'
import {AiError,aiMessage} from './errors'
import type {AiErrorCode} from './errors'
import {acquireForegroundAi,pauseInsights} from './insights'
import {newAiId} from './history'
import type {AiProfile,AiRawResponse} from './types'

interface ConnectionTest {state:'pending'|'pass'|'fail'|'cancelled';id:string;signature:string;startedAt:number;elapsedMs:number;detail:string;code?:AiErrorCode}
export function useAiConnectionTest(){
 const result=ref<ConnectionTest|null>(null),controller=ref<AbortController>()
 const elapsed=computed(()=>((result.value?.elapsedMs??0)/1000).toFixed(1)+' 秒')
 const label=computed(()=>result.value?{pending:'正在测试',pass:'测试通过',fail:'测试失败',cancelled:'测试已停止'}[result.value.state]:'')
 let closed=false,timer:ReturnType<typeof setInterval>|undefined
 function clear(){if(controller.value)return;result.value=null}
 async function run(profile:AiProfile,signature=JSON.stringify(profile)){
  if(controller.value||closed||!profile.has_key||!profile.model)return false
  const abort=new AbortController();controller.value=abort;const release=acquireForegroundAi()
  const current:ConnectionTest={state:'pending',id:profile.id,signature,startedAt:performance.now(),elapsedMs:0,detail:'只发送固定内容，未发送库存。'}
  result.value=current
  timer=setInterval(()=>{if(result.value)result.value.elapsedMs=performance.now()-current.startedAt},100)
  try{
   await pauseInsights();if(abort.signal.aborted)throw new AiError('cancelled')
   const request=buildStructuredRequest(profile,[{role:'user',content:'这是连接测试。'}],
    '只输出这个完整 JSON 对象，不加 Markdown 或其他文字：{"version":1,"action":"ask","reply":"连接正常","document":null}')
   const response=await aiCommand<AiRawResponse>('chat.generate',{profile_id:profile.id,request_id:newAiId('test'),purpose:'intent',request},{drainOnAbort:true,signal:abort.signal})
   if(abort.signal.aborted)throw new AiError('cancelled')
   const reply=parseAiResponse(profile.protocol,response.response,'daily')
   if(reply.action!=='ask'||reply.reply!=='连接正常')throw new AiError('invalid_response')
   if(!closed&&result.value){result.value.state='pass';result.value.detail='模型已完成一次生成请求，可以打开助手开始对话。'}
   return true
  }catch(error){
   if(!closed&&result.value){
    const code=error instanceof AiError?error.code:undefined
    const cancelled=abort.signal.aborted||code==='cancelled'
    result.value.state=cancelled?'cancelled':'fail'
    result.value.code=code
    result.value.detail=cancelled?'已停止本次测试。':code==='invalid_response'?'模型回复不完整或格式不符合要求。可换一个模型后再测试。':aiMessage(error)
   }
   return false
  }
  finally{if(result.value)result.value.elapsedMs=performance.now()-current.startedAt;clearInterval(timer);timer=undefined;controller.value=undefined;release()}
 }
 onBeforeUnmount(()=>{closed=true;controller.value?.abort();clearInterval(timer)})
 return {result,controller,elapsed,label,clear,run}
}
