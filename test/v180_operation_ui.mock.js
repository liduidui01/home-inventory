// Only native AI is simulated. Local previews, commits, result queries and undo use real PHP.
(()=>{
 const clone=value=>JSON.parse(JSON.stringify(value)),visual=new URL(location.href).searchParams.get('visual')==='1'
 history.replaceState(null,'','/assistant')
 const mock=window.__operationUi={calls:[],intents:[],requests:[],foreign:[],history:{version:2,conversations:[]},dropNextCommit:false,blockNextCommit:false,failActionReads:0,readonlyContext:false}
 const profile={id:'operation_fixture',name:'合成操作连接',provider:'openai',protocol:'responses',base_url:'https://provider.invalid/v1',model:'gpt-6-luna',compatibility_mode:true,has_key:true,reasoning:{mode:'off'},model_catalog:[{id:'gpt-6-luna',name:'Luna'}]}
 const config={version:2,active_profile_id:profile.id,profiles:[profile]},timing={total_ms:50,headers_ms:10,first_body_ms:20,first_text_ms:30,request_bytes:100,response_bytes:200}
 const originalFetch=window.fetch.bind(window)
 window.fetch=async(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href),method=init?.method??'GET',body=init?.body?JSON.parse(init.body):null
  if(url.origin!==location.origin){mock.foreign.push(url.origin);throw Error('Provider network forbidden')}
  if(url.pathname.startsWith('/api/'))mock.requests.push({path:url.pathname,method,body:clone(body)})
  if(url.pathname==='/api/v1/ai/actions/commit'&&mock.blockNextCommit){mock.blockNextCommit=false;throw new TypeError('Synthetic disconnect before commit reached PHP')}
  if(/^\/api\/v1\/ai\/actions\/[a-zA-Z0-9_-]+$/.test(url.pathname)&&method==='GET'&&mock.failActionReads>0){mock.failActionReads--;return new Response(JSON.stringify({error:'合成回执暂不可读',code:'TEMPORARY_FAILURE'}),{status:503,headers:{'Content-Type':'application/json'}})}
  const response=await originalFetch(input,init)
  if(url.pathname==='/api/v1/ai/context'&&mock.readonlyContext){const data=await response.json();return new Response(JSON.stringify({...data,supported_operations:['ask','query','add_items','setup_draft']}),{status:response.status,headers:{'Content-Type':'application/json'}})}
  if(url.pathname==='/api/v1/ai/actions/commit'&&mock.dropNextCommit&&response.ok){mock.dropNextCommit=false;throw new TypeError('Synthetic lost commit response')}
  return response
 }
 mock.local=async(path,method='GET',body)=>{const response=await originalFetch('/api/v1'+path,{method,headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(data.error||'Local test request failed');return data}
 const response=text=>({status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]})
 const success=(req,data)=>window.dispatchEvent(new CustomEvent('household-ai-response',{detail:{id:req.id,reply:JSON.stringify({ok:true,data})}}))
 async function command(action,body){
  mock.calls.push(clone({action,body}))
  if(action==='capabilities')return {version:2,actions:['config.get','config.save','config.select','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:['chat_selection','history_v2','streaming','timing'],stream_events:['start','delta','complete','error','cancelled']}
  if(action==='config.get')return clone(config)
  if(action==='history.load')return clone(mock.history)
  if(action==='history.save'){mock.history=clone(body.document);return clone(mock.history)}
  if(action==='history.clear'){mock.history={version:2,conversations:[]};return clone(mock.history)}
  if(action==='chat.cancel')return {request_id:body.request_id,cancelled:true}
  if(action==='chat.generate'){
   if(body.purpose==='answer'){const text='本机库存已列出，请查看实际结果卡。';return {request_id:body.request_id,text,timing,response:response(text)}}
   const intent=mock.intents.shift()??{version:2,action:'ask',reply:'请明确要操作哪件物品。',payload:null}
   return {request_id:body.request_id,response:response(JSON.stringify(intent)),timing}
  }
  throw Error('Unexpected native command '+action)
 }
 if(visual){window.CefSharp={BindObjectAsync:async()=>{}};window.householdAi={invoke:async raw=>{const call=JSON.parse(raw);return JSON.stringify({ok:true,data:await command(call.action,call.body??{})})}}}
 else window.CefSharp={PostMessage:raw=>{const envelope=JSON.parse(raw),call=JSON.parse(envelope.request),req={id:envelope.id};Promise.resolve(command(call.action,call.body??{})).then(data=>success(req,data))}}
 if(visual){const interval=setInterval(()=>{const input=document.querySelector('[name=ai-message]'),send=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='发送');if(!input||input.disabled||!send)return;clearInterval(interval);mock.intents.push({version:2,action:'update_items',reply:'',payload:{target:{name:'合成长名称物品用于窄屏修改预览验证完整名称和数量位置不能遮挡确认按钮'},changes:{quantity:8,note:'合成核对说明'.repeat(60)}}});input.value='把合成长名称物品用于窄屏修改预览验证完整名称和数量位置不能遮挡确认按钮的数量改成8件，备注改为'+('合成核对说明'.repeat(60));input.dispatchEvent(new Event('input',{bubbles:true}));setTimeout(()=>send.click(),40)},50)}
})()
