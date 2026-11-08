// Native AI only is simulated. Every local /ai/query reaches the temporary real PHP household.
(()=>{
 const visual=new URL(location.href).searchParams.get('visual')==='1',clone=v=>JSON.parse(JSON.stringify(v))
 history.replaceState(null,'','/assistant')
 const mock=window.__queryUi={calls:[],answers:[],intents:[],queries:[],writes:[],foreign:[],cancels:[],history:{version:2,conversations:[]}}
 const profile={id:'query_fixture',name:'合成查询连接',provider:'openai',protocol:'responses',base_url:'https://provider.invalid/v1',model:'gpt-6-luna',compatibility_mode:visual,has_key:true,reasoning:{mode:'off'},model_catalog:[{id:'gpt-6-luna',name:'Luna'}]}
 const config={version:2,active_profile_id:profile.id,profiles:[profile]},timing={total_ms:120,headers_ms:10,first_body_ms:15,first_text_ms:25,request_bytes:100,response_bytes:200}
 const originalFetch=window.fetch.bind(window)
 window.fetch=async(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href),method=init?.method??'GET'
  if(url.origin!==location.origin){mock.foreign.push(url.origin);throw Error('Provider network forbidden')}
  if(url.pathname==='/api/v1/ai/query')mock.queries.push(JSON.parse(init.body))
  else if(url.pathname.startsWith('/api/')&&method!=='GET'&&method!=='HEAD'){mock.writes.push(url.pathname);throw Error('Family writes forbidden')}
  return originalFetch(input,init)
 }
 const response=text=>({status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]})
 const success=(req,data)=>{req.replied=true;window.dispatchEvent(new CustomEvent('household-ai-response',{detail:{id:req.id,reply:JSON.stringify({ok:true,data})}}))}
 const event=(req,type,data)=>window.dispatchEvent(new CustomEvent('household-ai-response',{detail:{id:req.id,event:{request_id:req.body.request_id,seq:++req.seq,type,data}}}))
 const answerData=(req,text)=>({request_id:req.body.request_id,text,timing,response:response(text)})
 async function operation(action,body,req){
  mock.calls.push(clone({action,body}))
  if(action==='capabilities')return {version:2,actions:['config.get','config.save','config.select','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:['chat_selection','history_v2','streaming','timing'],stream_events:['start','delta','complete','error','cancelled']}
  if(action==='config.get')return clone(config)
  if(action==='history.load')return clone(mock.history)
  if(action==='history.save'){mock.history=clone(body.document);return clone(mock.history)}
  if(action==='history.clear'){mock.history={version:2,conversations:[]};return clone(mock.history)}
  if(action==='chat.cancel'){mock.cancels.push(body.request_id);return {request_id:body.request_id,cancelled:true}}
  if(action==='chat.generate'){
   if(body.purpose==='answer'){
    if(visual)return answerData({body},'找到65条食品记录，共65包。数据来自本机今天的查询，AI摘要仅参考前50条。')
    mock.answers.push(req);return undefined
   }
   const intent=mock.intents.shift()??{version:2,action:'query',reply:'',payload:{semantic_group:'food'}}
   return {request_id:body.request_id,response:response(JSON.stringify(intent)),timing}
  }
  throw Error('Unexpected native action '+action)
 }
 if(visual){window.CefSharp={BindObjectAsync:async()=>{}};window.householdAi={invoke:async raw=>{const call=JSON.parse(raw);return JSON.stringify({ok:true,data:await operation(call.action,call.body??{})})}}}
 else window.CefSharp={PostMessage:raw=>{const envelope=JSON.parse(raw),call=JSON.parse(envelope.request),req={id:envelope.id,body:call.body??{},seq:0,replied:false};Promise.resolve(operation(call.action,req.body,req)).then(data=>{if(data!==undefined)success(req,data)})}}
 mock.event=event
 mock.complete=(req,text)=>{event(req,'complete',{text,timing});success(req,answerData(req,text))}
 mock.fail=req=>{event(req,'error',{code:'network_error',timing});req.replied=true;window.dispatchEvent(new CustomEvent('household-ai-response',{detail:{id:req.id,reply:JSON.stringify({ok:false,error:{code:'network_error'}})}}))}
 mock.late=(req,text)=>{event(req,'delta',{text});success(req,answerData(req,text))}
 if(visual){const after=setInterval(()=>{const card=document.querySelector('.ai-query-results'),input=document.querySelector('[name=ai-message]'),transcript=document.querySelector('.ai-transcript');if(card&&input&&!input.disabled&&transcript){clearInterval(after);transcript.scrollTop+=card.getBoundingClientRect().top-transcript.getBoundingClientRect().top}},50);const timer=setInterval(()=>{const input=document.querySelector('[name=ai-message]'),send=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='发送');if(input&&!input.disabled&&send){clearInterval(timer);input.value='家里有什么吃的？';input.dispatchEvent(new Event('input',{bubbles:true}));setTimeout(()=>send.click(),40)}},30)}
})()
