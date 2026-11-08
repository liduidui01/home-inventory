// Synthetic v2 native adapter for DOM tests. No provider network; no family write adapter.
(() => {
 history.replaceState(null,'','/assistant')
 const copy=value=>JSON.parse(JSON.stringify(value)),state=window.parent.__assistantState||(window.parent.__assistantState={history:{version:2,conversations:[]}})
 const config={version:2,active_profile_id:'openai_fixture',profiles:[
  {id:'openai_fixture',name:'合成 OpenAI',provider:'openai',protocol:'responses',base_url:'https://provider.invalid/v1',model:'gpt-6-luna',compatibility_mode:false,has_key:true,reasoning:{mode:'off'},model_catalog:[{id:'gpt-6-luna',name:'Luna'},{id:'gpt-6-sol',name:'Sol'}]},
  {id:'deepseek_fixture',name:'合成 DeepSeek',provider:'deepseek',protocol:'chat_completions',base_url:'https://provider.invalid/v1',model:'deepseek-flash',compatibility_mode:false,has_key:true,reasoning:{mode:'off'},model_catalog:[{id:'deepseek-flash',name:'Flash'},{id:'deepseek-v4-pro',name:'V4 Pro'}]},
 ]}
 const mock=window.__assistantMock={calls:[],failSelect:false,hold:false,release:null,drafts:[],foreignFetches:0,writes:[]}
 const original=window.fetch.bind(window)
 window.fetch=async(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href)
  if(url.origin!==location.origin){mock.foreignFetches++;throw Error('No external provider network in UI fixture')}
  const method=init?.method??'GET'
  if(url.pathname.startsWith('/api/')&&method!=='GET'&&url.pathname!=='/api/v1/ai/actions/preview'){mock.writes.push(url.pathname);throw Error('No family writes in unified UI fixture')}
  return original(input,init)
 }
 const ok=data=>({ok:true,data})
 window.CefSharp={BindObjectAsync:async()=>{}}
 window.householdAi={invoke:async raw=>{
  const call=JSON.parse(raw),body=call.body??{};mock.calls.push(copy(call))
  switch(call.action){
   case 'capabilities':return JSON.stringify(ok({version:2,actions:['config.get','config.save','config.select','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:['chat_selection','history_v2','reasoning']}))
   case 'config.get':return JSON.stringify(ok(copy(config)))
   case 'config.select':{
    if(mock.failSelect)return JSON.stringify({ok:false,error:{code:'storage_error'}})
    if(Object.keys(body).sort().join(',')!=='model,profile_id,reasoning')throw Error('Only public selection fields are allowed')
    const selected=config.profiles.find(value=>value.id===body.profile_id)
    if(!selected)throw Error('Unknown fixture profile')
    selected.model=body.model;selected.reasoning=copy(body.reasoning);config.active_profile_id=selected.id
    return JSON.stringify(ok(copy(config)))
   }
   case 'history.load':return JSON.stringify(ok(copy(state.history)))
   case 'history.save':state.history=copy(body.document);return JSON.stringify(ok(copy(state.history)))
   case 'history.clear':state.history={version:2,conversations:[]};return JSON.stringify(ok(copy(state.history)))
   case 'chat.cancel':return JSON.stringify(ok({request_id:body.request_id,cancelled:true}))
   case 'chat.generate':{
    const draft=mock.drafts.shift()??{version:1,action:'ask',reply:'这是合成追问，请继续补充。',document:null}
    if(mock.hold)await new Promise(resolve=>{mock.release=resolve})
    mock.release=null
    const response=body.request.path==='/responses'?{status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text:JSON.stringify(draft)}]}]}:{choices:[{finish_reason:'stop',message:{role:'assistant',content:JSON.stringify(draft)}}]}
    return JSON.stringify(ok({request_id:body.request_id,response}))
   }
   default:throw Error('Unexpected fixture command '+call.action)
  }
 }}
})()
