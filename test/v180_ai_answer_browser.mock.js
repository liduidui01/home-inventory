/* Synthetic CEF host. It validates the publishing frame/origin before sending envelopes. */
(() => {
 const requests=[],cancels=[],networkAttempts=[],unexpected=[]
 const origin=location.origin
 const block=kind=>(...args)=>{networkAttempts.push(kind);throw Error('Probe forbids network '+kind)}
 window.fetch=block('fetch')
 XMLHttpRequest.prototype.open=block('XHR')
 navigator.sendBeacon=block('beacon')
 const fail=message=>{const node=document.getElementById('result');if(node){node.dataset.status='failed';node.textContent='FAIL browser runtime '+message}}
 window.addEventListener('error',error=>fail(error.message))
 window.addEventListener('unhandledrejection',error=>fail(String(error.reason)))
 const timing={total_ms:120,headers_ms:10,first_body_ms:15,first_text_ms:25,request_bytes:80,response_bytes:150}
 function publish(request,detail,source=window){
  if(source!==window||source!==source.top||source.location.origin!==origin||request.origin!==origin)return false
  window.dispatchEvent(new CustomEvent('household-ai-response',{detail}));return true
 }
 function reply(request,data){request.replied=true;return publish(request,{id:request.id,reply:JSON.stringify({ok:true,data})})}
 function event(request,type,data){return publish(request,{id:request.id,event:{request_id:request.body.request_id,seq:++request.seq,type,data}})}
 window.CefSharp={PostMessage(json){
  if(window!==window.top||location.origin!==origin)throw Error('Unauthorized fixture frame')
  const envelope=JSON.parse(json)
  if(envelope.channel!=='household-ai-v1'||typeof envelope.id!=='string')throw Error('Wrong native channel')
  const call=JSON.parse(envelope.request),request={id:envelope.id,origin,body:call.body,seq:0,replied:false}
  if(call.action==='capabilities')return reply(request,{version:2,actions:['config.get','config.save','chat.generate','chat.cancel'],features:['streaming','timing'],stream_events:['start','delta','complete','error','cancelled']})
  if(call.action==='chat.generate'){
   if(call.body.purpose!=='answer'||call.body.request.body.stream!==true)throw Error('Only streamed read-only answers belong in this probe')
   requests.push(request);return
  }
  if(call.action==='chat.cancel'){cancels.push(call.body.request_id);return reply(request,{request_id:call.body.request_id,cancelled:true})}
  unexpected.push(call.action);throw Error('Probe forbids non-answer command '+call.action)
 }}
 window.__answerMock={requests,cancels,networkAttempts,unexpected,timing,event,publish,
  result(request,text){return reply(request,{request_id:request.body.request_id,text,timing,response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:text}}]}})},
  late(request,text){publish(request,{id:request.id,event:{request_id:request.body.request_id,seq:++request.seq,type:'delta',data:{text}}});this.result(request,text)}
 }
})()
