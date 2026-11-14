// Synthetic native provider/config/history only. All /api calls use the real local PHP server.
(() => {
 const copy=value=>JSON.parse(JSON.stringify(value)),scenario=new URL(location.href).searchParams.get('scenario')||'configured'
 const state=window.parent.__organizerState||(window.parent.__organizerState={})
 const catalog=[{id:'gpt-6-luna',name:'Luna'},{id:'gpt-6-sol',name:'Sol'}]
 if(!state.config)state.config={version:3,active_profile_id:'openai_fixture',profiles:[
  {id:'openai_fixture',name:'合成 OpenAI 整理连接',provider:'openai',protocol:'responses',base_url:'https://provider.invalid/v1',model:'gpt-6-luna',compatibility_mode:false,has_key:scenario!=='unconfigured',auth_type:'bearer',model_catalog_mode:'standard',reasoning:{mode:'off'},capability_provider:null,model_catalog:catalog,models_fetched_at:null},
  {id:'deepseek_fixture',name:'合成 DeepSeek 整理连接',provider:'deepseek',protocol:'chat_completions',base_url:'https://provider.invalid/v1',model:'deepseek-flash',compatibility_mode:false,has_key:true,auth_type:'bearer',model_catalog_mode:'standard',reasoning:{mode:'off'},capability_provider:null,model_catalog:[{id:'deepseek-flash',name:'Flash'},{id:'deepseek-v4-pro',name:'V4 Pro'}],models_fetched_at:null}
 ]}
 state.history??={version:2,conversations:[]};state.calls??=[];state.fetches??=[];state.drafts??=[];state.foreignFetches??=0;state.lostCommits??=0
 if(scenario==='legacy')state.legacy=true
 history.replaceState(null,'',scenario==='shortcut'?'/settings?section=data':scenario==='unconfigured'?'/assistant?task=organize&start=1':'/assistant')
 const mock=window.__organizerMock=state,originalFetch=window.fetch.bind(window)
 window.fetch=async(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href),method=(init?.method||input?.method||'GET').toUpperCase()
  if(url.origin!==location.origin){state.foreignFetches++;throw Error('External requests are forbidden in this synthetic fixture')}
  let body;try{body=init?.body?JSON.parse(init.body):undefined}catch{body='invalid fixture JSON'}
  const log={path:url.pathname+url.search,method,body};if(url.pathname.startsWith('/api/'))state.fetches.push(log)
  const response=await originalFetch(input,init);log.status=response.status
  if(state.loseCommitOnce&&url.pathname==='/api/v1/ai/actions/commit'&&response.ok){state.loseCommitOnce=false;state.lostCommits++;await response.clone().json();throw new TypeError('Synthetic committed response lost')}
  return response
 }
 const ok=data=>JSON.stringify({ok:true,data}),fail=code=>JSON.stringify({ok:false,error:{code}})
 window.CefSharp={BindObjectAsync:async()=>{}}
 window.householdSync={invoke:async()=>ok({enabled:false,devices:[],revision:'synthetic'})}
 window.householdAi={invoke:async raw=>{
  const request=JSON.parse(raw),body=request.body??{};state.calls.push(copy(request))
  switch(request.action){
   case 'capabilities':return ok({version:2,actions:['capabilities','config.get','config.save','config.select','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:['reasoning','model_catalog','history_v2','chat_selection','relay_v3',...(state.legacy?[]:['history_v3','organizer_full'])]})
   case 'config.get':return ok(copy(state.config))
   case 'config.save':{
    const profiles=body.profiles.map(profile=>{const {api_key,key_action,...publicProfile}=copy(profile),previous=state.config.profiles.find(value=>value.id===profile.id);return {...publicProfile,has_key:key_action==='replace'?api_key==='synthetic-organizer-key':key_action==='clear'?false:!!previous?.has_key}})
    state.config={version:body.version,active_profile_id:body.active_profile_id,profiles};return ok(copy(state.config))
   }
   case 'config.select':{
    const profile=state.config.profiles.find(value=>value.id===body.profile_id);if(!profile)return fail('invalid_configuration')
    if(Object.keys(body).sort().join(',')!=='model,profile_id,reasoning')return fail('invalid_configuration')
    profile.model=body.model;profile.reasoning=copy(body.reasoning);state.config.active_profile_id=profile.id;return ok(copy(state.config))
   }
   case 'models.list':return ok({response:{data:copy(catalog)}})
   case 'history.load':return ok(copy(state.history))
   case 'history.save':
    if(state.history.version===3&&body.document.version<3)return fail('invalid_configuration')
    state.history=copy(body.document);return ok(copy(state.history))
   case 'history.clear':state.history={version:2,conversations:[]};return ok(copy(state.history))
   case 'chat.cancel':return ok({request_id:body.request_id,cancelled:true})
   case 'chat.generate':{
    const draft=state.drafts.shift()||{version:1,action:'ask',reply:'合成问题：这次准备整理哪个房间？',document:null}
    if(state.hold)await new Promise(resolve=>{state.release=resolve});state.release=null
    const text=JSON.stringify(draft),response=body.request.path==='/responses'?{status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]}:{choices:[{finish_reason:'stop',message:{role:'assistant',content:text}}]}
    return ok({request_id:body.request_id,response})
   }
   default:throw Error('Unexpected synthetic native command '+request.action)
  }
 }}
})()
