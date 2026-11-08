// Synthetic native bridge injected only by the test router, never by the application.
(() => {
 const scenario=new URL(location.href).searchParams.get('scenario')||'ready'
 history.replaceState(null,'','/settings?section=data')
 const copy=v=>JSON.parse(JSON.stringify(v)),vault=new Map()
 let config={version:1,active_profile_id:null,profiles:[]}
 if(scenario==='seeded'){
  config={version:1,active_profile_id:'synthetic',profiles:[{id:'synthetic',name:'家庭整理连接',provider:'custom',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-5.5',compatibility_mode:false,has_key:true}]};vault.set('synthetic','synthetic-only-key')
 }
 if(scenario==='v2'){
  config={version:2,active_profile_id:'synthetic',profiles:[{id:'synthetic',name:'合成新版连接',provider:'openai',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-6-luna',compatibility_mode:false,has_key:true,capability_provider:null,reasoning:{mode:'default'},model_catalog:[{id:'gpt-6-luna',name:'GPT-6 Luna'}],models_fetched_at:'2026-11-06T00:00:00.000Z'}]};vault.set('synthetic','synthetic-only-key')
 }
 const mock=window.__aiMock={calls:[],mode:'normal',foreignFetches:0,getConfig:()=>copy(config),hasKey:id=>vault.has(id)}
 const original=window.fetch.bind(window)
 window.fetch=(input,init)=>{const url=new URL(typeof input==='string'?input:input.url,location.href);if(url.origin!==location.origin){mock.foreignFetches++;throw Error('Provider network forbidden in tests')}return original(input,init)}
 window.CefSharp={BindObjectAsync:async name=>{if(scenario==='old'&&name==='householdAi')throw Error('Old native runtime');return name}}
 window.householdSync={invoke:async()=>JSON.stringify({ok:true,data:{revision:'synthetic',enabled:false,devices:[]}})}
 if(scenario==='old')return
 window.householdAi={invoke:async raw=>{
  const request=JSON.parse(raw);mock.calls.push(copy(request));const body=request.body||{}
  const ok=data=>JSON.stringify({ok:true,data})
  switch(request.action){
   case 'capabilities':return ok({version:scenario==='v2'?2:1,features:scenario==='v2'?['reasoning','model_catalog']:[],stream_events:[],actions:['config.get','config.save','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear']})
   case 'config.get':return ok(copy(config))
   case 'config.save':{
    if(mock.mode==='save_error')return JSON.stringify({ok:false,error:{code:'storage_error',message:'synthetic-only-key'}})
    const next=body.profiles.map(p=>{
     if(p.key_action==='replace')vault.set(p.id,p.api_key)
     if(p.key_action==='clear')vault.delete(p.id)
     return {id:p.id,name:p.name,provider:p.provider,protocol:p.protocol,base_url:p.base_url,model:p.model,compatibility_mode:p.compatibility_mode,has_key:vault.has(p.id),...(body.version===2?{reasoning:p.reasoning,capability_provider:p.capability_provider,model_catalog:p.model_catalog,models_fetched_at:p.models_fetched_at}:{})}
    })
    for(const id of vault.keys())if(!next.some(p=>p.id===id))vault.delete(id)
    config={version:body.version,active_profile_id:body.active_profile_id,profiles:next}
    if(mock.mode==='changed_model'){const reply=copy(config);reply.profiles[0].model='unexpected';return ok(reply)}
    if(mock.mode==='changed_reasoning'){const reply=copy(config);reply.profiles[0].reasoning={mode:'default'};return ok(reply)}
    return ok(copy(config))
   }
   case 'models.list':
    if(mock.mode==='models_deferred')await new Promise(resolve=>{mock.releaseModels=resolve})
    if(mock.mode==='models_error')return JSON.stringify({ok:false,error:{code:'unauthorized',message:'synthetic-only-key'}})
    if(scenario==='v2'){
     const data=mock.mode==='models_empty'?[]:[{id:'gpt-6-luna'},{id:'synthetic-model'}]
     const p=config.profiles.find(x=>x.id===body.profile_id);p.model_catalog=data.map(m=>({id:m.id,name:m.id}));p.models_fetched_at='2026-11-06T01:02:03.000Z'
     return ok({response:{data},config:copy(config)})
    }
    return ok({response:{data:mock.mode==='models_empty'?[]:[{id:'gpt-5.5'},{id:'synthetic-model'},{id:'gpt-5.5'}]}})
   default:return JSON.stringify({ok:false,error:{code:'unsupported'}})
  }
 }}
})()
