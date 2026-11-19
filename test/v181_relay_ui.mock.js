// Test-router-only CEF v3 bridge. Credentials and responses are synthetic.
(() => {
 const parameters=new URL(location.href).searchParams
 const scenario=parameters.get('scenario')||'empty'
 history.replaceState(null,'',parameters.get('route')||(['assistant','private-defaults'].includes(scenario)?'/':'/settings?section=ai'))
 const copy=value=>JSON.parse(JSON.stringify(value)),vault=new Map(),catalog=[{id:'relay/gpt-exact:2026',name:'家庭 GPT 精确型号'},{id:'claude-exact:2026',name:'家庭 Claude 精确型号'},{id:'claude-antigravity:exact',name:'Antigravity 精确型号'}]
 const startup=scenario==='startup-flow'
 let assistantState={}
 let config={version:3,active_profile_id:null,profiles:[]},chat={version:4,conversations:[]}
 if(scenario==='seeded'){
  config={version:3,active_profile_id:'seeded',profiles:[{id:'seeded',name:'合成 Claude 连接',provider:'custom',protocol:'anthropic_messages',base_url:'https://ai.maok.shop/antigravity/v1',model:'claude-exact:2026',compatibility_mode:false,has_key:true,auth_type:'bearer',model_catalog_mode:'standard',reasoning:{mode:'default'},capability_provider:null,model_catalog:copy(catalog),models_fetched_at:'2026-11-13T00:00:00.000Z'}]}
  vault.set('seeded','synthetic-stored-secret-never-public')
 }
 if(scenario==='hx-legacy'){
  config={version:2,active_profile_id:'hx-legacy',profiles:[{id:'hx-legacy',name:'OpenAI 连接',provider:'openai',protocol:'chat_completions',base_url:'https://ai.maok.shop/v1',model:'gpt-6.1-sol',compatibility_mode:false,has_key:true,reasoning:{mode:'default'},model_catalog:[]}]}
  vault.set('hx-legacy','synthetic-hx-legacy')
 }
 if(scenario==='private-defaults'||scenario==='cherry-deepseek'||startup){
  const profile=(id,name,base_url,model,capability_provider,reasoning)=>({id,name,base_url,model,provider:'custom',protocol:'chat_completions',compatibility_mode:false,has_key:true,auth_type:'bearer',model_catalog_mode:'standard',capability_provider,reasoning,model_catalog:[],models_fetched_at:null})
  config={version:3,active_profile_id:'builtin_cherry',profiles:[profile('builtin_cherry','Cherry','https://gptch.cloud/v1','deepseek-v4.1-flash',null,{mode:'default'}),profile('builtin_hx','HX','https://ai.maok.shop/v1','gpt-6.1-sol','openai',{mode:'effort',effort:'low'})]}
  vault.set('builtin_hx','synthetic-hx');vault.set('builtin_cherry','synthetic-cherry')
  if(scenario==='private-defaults')chat=JSON.parse(sessionStorage.getItem('synthetic-private-chat')||'null')??{
   version:4,conversations:['早餐','午餐','晚餐'].map((title,i)=>({id:'chat_'+i,mode:'daily',title,updated_at:'2026-11-18T00:00:0'+i+'.000Z',messages:[]}))
  }
 }
 if(startup)chat={version:4,conversations:[{id:'prior_setup',mode:'setup',title:'上次整理房间',updated_at:'2026-11-18T00:00:01.000Z',messages:[]}]}
 if(['hx-present','assistant'].includes(scenario))catalog.unshift({id:'gpt-5.5',name:'GPT-5.5'},{id:'gpt-6.1-sol',name:'GPT-6.1 Sol'})
 if(scenario==='cherry-deepseek')catalog.splice(0,catalog.length,{id:'deepseek-v4.1-flash',name:'DeepSeek V4.1 Flash'})
 if(scenario==='assistant'||scenario==='hx-recovery'){
  const pair=(id,name,base_url,mode,model)=>({id,name,base_url,model,provider:'custom',protocol:'responses',compatibility_mode:false,has_key:true,auth_type:'bearer',model_catalog_mode:mode,reasoning:{mode:'default'},capability_provider:'openai',model_catalog:copy(catalog),models_fetched_at:null})
  config={version:3,active_profile_id:'hx',profiles:[pair('hx','HX','https://ai.maok.shop/v1','codex','gpt-6.1-sol'),pair('cherry','Cherry','https://gptch.cloud/v1','standard','gpt-5.5')]}
  vault.set('hx','synthetic-hx');vault.set('cherry','synthetic-cherry')
 }
 const mock=window.__relayMock={calls:[],foreignFetches:0,writes:[],downloads:[],mode:'normal',release:null,getConfig:()=>copy(config),getChat:()=>copy(chat),hasKey:id=>vault.has(id)}
 const originalFetch=window.fetch.bind(window)
 window.fetch=(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href),method=(init?.method||'GET').toUpperCase()
  if(url.origin!==location.origin){mock.foreignFetches++;throw Error('External provider fetch forbidden in relay UI fixture')}
  if(url.pathname.startsWith('/api/')&&method!=='GET'){mock.writes.push(url.pathname);throw Error('Household writes forbidden in relay UI fixture')}
  return originalFetch(input,init)
 }
 const blobs=new Map(),create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL)
 URL.createObjectURL=blob=>{const url=create(blob);blobs.set(url,blob);return url}
 URL.revokeObjectURL=url=>{blobs.delete(url);revoke(url)}
 const click=HTMLAnchorElement.prototype.click
 HTMLAnchorElement.prototype.click=function(){
  if(this.download){const blob=blobs.get(this.href);mock.downloads.push({name:this.download,type:blob?.type,content:blob?.text()});return}
  return click.call(this)
 }
 window.CefSharp={BindObjectAsync:async()=>{}}
 window.householdSync={invoke:async()=>JSON.stringify({ok:true,data:{enabled:false,devices:[],revision:'synthetic'}})}
 const ok=data=>JSON.stringify({ok:true,data})
 window.householdAi={invoke:async raw=>{
  const request=JSON.parse(raw),body=request.body||{};mock.calls.push(copy(request))
  switch(request.action){
   case 'capabilities':return ok({version:2,actions:[...(startup?['state.load','state.save']:[]),'capabilities','config.get','config.save','config.select','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear'],features:[...(startup?['assistant_state']:[]),'reasoning','model_catalog','streaming','history_v2','history_v3','history_v4','chat_selection','relay_v3','anthropic_messages','auth_modes','codex_models'],stream_events:['start','delta','complete','error','cancelled']})
   case 'state.load':return ok(copy(assistantState))
   case 'state.save':assistantState=copy(body.document);return ok(copy(assistantState))
   case 'config.get':return ok(copy(config))
   case 'config.select':{
    const p=config.profiles.find(p=>p.id===body.profile_id)
    if(!p?.has_key)throw Error('Selection requires a saved connection')
    p.model=body.model;p.reasoning=copy(body.reasoning);config.active_profile_id=p.id
    return ok(copy(config))
   }
   case 'history.load':return ok(copy(chat))
   case 'history.save':{
    if(mock.failHistorySave)return JSON.stringify({ok:false,error:{code:'storage_error'}})
    chat=copy(body.document)
    if(scenario==='private-defaults')sessionStorage.setItem('synthetic-private-chat',JSON.stringify(chat))
    return ok(copy(chat))
   }
   case 'config.save':{
    if(body.version!==3)throw Error('Relay-capable UI must write schema v3')
    const profiles=body.profiles.map(p=>{
     if(!['bearer','x_api_key'].includes(p.auth_type)||!['standard','codex'].includes(p.model_catalog_mode))throw Error('Explicit v3 modes required')
     if(p.auth_type==='x_api_key'&&p.protocol!=='anthropic_messages')throw Error('Incompatible authentication')
     if(p.key_action==='replace')vault.set(p.id,p.api_key)
     else if(p.key_action==='clear')vault.delete(p.id)
     const {key_action,api_key,...fields}=p;return {...copy(fields),has_key:vault.has(p.id)}
    })
    for(const id of vault.keys())if(!profiles.some(p=>p.id===id))vault.delete(id)
    config={version:3,active_profile_id:body.active_profile_id,profiles};return ok(copy(config))
   }
   case 'models.list':{
    const p=config.profiles.find(p=>p.id===body.profile_id);if(!p||!vault.has(p.id))throw Error('Models require a saved credential')
    const models=scenario==='private-defaults'?(body.profile_id==='builtin_cherry'?[{id:'deepseek-v4.1-flash',name:'DeepSeek'}]:[{id:'gpt-6.1-sol',name:'GPT-6.1 Sol'},{id:'gpt-5.5',name:'GPT-5.5'}]):catalog
    p.model_catalog=copy(models);p.models_fetched_at='2026-11-13T01:02:03.000Z'
    return ok({response:{data:copy(models)},config:copy(config)})
   }
   case 'chat.generate':{
    if(startup&&body.request_id.startsWith('insights_')){
     if(mock.analysisReply)return ok({request_id:body.request_id,response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:JSON.stringify(mock.analysisReply)}}]}})
     if(!mock.analysisError)await new Promise(resolve=>{mock.releaseAnalysis=resolve})
     return JSON.stringify({ok:false,error:{code:mock.analysisError?'network_error':'cancelled'}})
    }
    if(mock.mode==='hold')await new Promise(resolve=>{mock.release=resolve})
    mock.release=null
    if(mock.mode==='provider-rejected')return JSON.stringify({ok:false,error:{code:'provider_rejected_request',message:'synthetic-private-provider-body'}})
    const text=JSON.stringify(mock.reply??{version:1,action:'ask',reply:'连接正常',document:null})
    const response=body.request.path==='/messages'?{type:'message',role:'assistant',stop_reason:'end_turn',content:[{type:'text',text}]}:body.request.path==='/responses'?{model:'returned/synthetic-model',status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]}:{choices:[{finish_reason:'stop',message:{role:'assistant',content:text}}]}
    return ok({request_id:body.request_id,response})
   }
   case 'chat.cancel':return ok({request_id:body.request_id,cancelled:true})
   default:throw Error('Unexpected native action in settings fixture: '+request.action)
  }
 }}
})()
