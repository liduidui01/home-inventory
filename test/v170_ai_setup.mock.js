// Test-only native adapter. Provider replies are scripted; household writes use PHP.
// The UI test lives in an iframe: production PostMessage intentionally forbids
// iframe callers, so this harness uses the existing legacy mock-only adapter.
(() => {
 const scenario=new URL(location.href).searchParams.get('scenario')||'ready'
 history.replaceState(null,'',new URL(location.href).searchParams.get('page')==='daily'?'/ai':'/ai/setup')
 const copy=value=>JSON.parse(JSON.stringify(value))
 const parentState=window.parent.__aiSetupState||(window.parent.__aiSetupState={history:{version:1,conversations:[]}})
 let historyBroken=scenario==='corrupt'
 const profile={id:'synthetic',name:'合成家庭初始化连接',provider:'custom',protocol:'responses',base_url:'https://example.invalid/v1',model:'synthetic-exact-model',compatibility_mode:false,has_key:true}
 let config={version:1,active_profile_id:scenario==='empty'?null:'synthetic',profiles:scenario==='empty'?[]:[profile]}
 const mock=window.__aiSetupMock={calls:[],business:[],networkErrors:[],drafts:[],release:null,hold:false,foreignFetches:0,dropCommit:false,dropReceiptId:null,failQueries:0,previewHook:null,failHistory:false,failHistoryIntent:false,getHistory:()=>copy(parentState.history),getConfig:()=>copy(config)}
 const original=window.fetch.bind(window)
 window.fetch=async(input,init)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href)
  if(url.origin!==location.origin){mock.foreignFetches++;parentState.foreignFetches=(parentState.foreignFetches||0)+1;throw Error('External provider calls forbidden in synthetic tests')}
  const path=url.pathname+url.search
  if(path.includes('/ai/'))mock.business.push({path,method:init?.method||'GET',body:init?.body?JSON.parse(init.body):null})
  if(mock.dropReceiptId&&path.startsWith('/api/v1/ai/actions/'+mock.dropReceiptId+'?')&&mock.failQueries>0){mock.failQueries--;throw new TypeError('Synthetic receipt connection failure')}
  if(path==='/api/v1/ai/actions/preview'&&mock.previewHook){
   const mutation=mock.previewHook;mock.previewHook=null
   const response=await original('/api/v1/metadata',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(mutation)})
   if(!response.ok)throw Error('Synthetic preview mutation failed')
  }
  let result
  try{result=await original(input,init)}catch(error){mock.networkErrors.push({path,error:String(error)});throw error}
  if(path==='/api/v1/ai/actions/commit'&&mock.dropCommit){mock.dropCommit=false;mock.dropReceiptId=JSON.parse(init.body).request_id;await result.text();throw new TypeError('Synthetic lost response after real database commit')}
  return result
 }
 const ok=data=>({ok:true,data})
 async function invoke(request){
  mock.calls.push(copy(request));const body=request.body||{}
  switch(request.action){
   case 'capabilities':return ok({version:1,actions:['capabilities','config.get','config.save','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear']})
   case 'config.get':return ok(copy(config))
   case 'config.save':config={version:1,active_profile_id:body.active_profile_id,profiles:body.profiles.map(p=>({id:p.id,name:p.name,provider:p.provider,protocol:p.protocol,base_url:p.base_url,model:p.model,compatibility_mode:p.compatibility_mode,has_key:p.key_action!=='clear'}))};return ok(copy(config))
   case 'models.list':return ok({response:{data:[{id:profile.model}]}})
   case 'history.load':return ok(historyBroken?{version:1,conversations:'corrupt-test-only'}:copy(parentState.history))
   case 'history.save':
    if(mock.failHistory||(mock.failHistoryIntent&&body.document.conversations.some(c=>c.messages.some(m=>m.action_id))))return {ok:false,error:{code:'storage_error'}}
    parentState.history=copy(body.document);return ok(copy(parentState.history))
   case 'history.clear':historyBroken=false;parentState.history={version:1,conversations:[]};return ok(copy(parentState.history))
   case 'chat.cancel':return ok({request_id:body.request_id,cancelled:true})
   case 'chat.generate':{
    let draft=mock.drafts.shift()
    if(!draft)throw Error('No synthetic provider response was queued')
    if(mock.hold)await new Promise(resolve=>{mock.release=resolve})
    mock.release=null
    return ok({request_id:body.request_id,response:{status:'completed',output:[{type:'message',role:'assistant',status:'completed',content:[{type:'output_text',text:JSON.stringify(draft)}]}]}})
   }
   default:return {ok:false,error:{code:'unsupported'}}
  }
 }
 window.CefSharp={BindObjectAsync:async name=>name}
 window.householdAi={invoke:async raw=>{
  try{return JSON.stringify(await invoke(JSON.parse(raw)))}
  catch{return JSON.stringify({ok:false,error:{code:'request_failed'}})}
 }}
})()
