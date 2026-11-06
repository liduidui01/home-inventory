import assert from 'node:assert/strict'
export default async function check(ai,mode){
 let count=0
 const test=(label,fn)=>{fn();count++},reject=fn=>assert.throws(fn,ai.AiError)
 const profile={id:'synthetic',name:'合成连接',provider:'custom',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-5.5',compatibility_mode:false,has_key:true}
 test('complete prefix retained',()=>assert.equal(ai.normalizeAiBaseUrl(' https://example.invalid/prefix/v1/// '),'https://example.invalid/prefix/v1'))
 test('root preset no invented v1',()=>assert.equal(ai.normalizeAiBaseUrl(ai.AI_PRESETS.deepseek.base_url),'https://api.deepseek.com'))
 test('unsafe or full endpoint URLs rejected',()=>{for(const url of ['http://example.invalid','https://user:pass@example.invalid/v1','https://example.invalid/v1?key=test','https://example.invalid/v1#test','https://example.invalid/v1/responses','https://example.invalid/chat/completions','https://example.invalid/models','https://example.invalid/a b'])reject(()=>ai.normalizeAiBaseUrl(url))})
 test('explicit model stays exact',()=>assert.equal(ai.normalizeAiProfile(profile).model,'gpt-5.5'))
 test('model whitespace not silently trimmed',()=>reject(()=>ai.normalizeAiProfile({...profile,model:' gpt-5.5 '})))
 test('secret-returning native config rejected',()=>reject(()=>ai.normalizeAiConfig({version:1,active_profile_id:profile.id,profiles:[{...profile,api_key:'synthetic-only-key'}]})))
 test('empty configuration allowed',()=>assert.deepEqual(ai.normalizeAiConfig({version:1,active_profile_id:null,profiles:[]}).profiles,[]))
 test('duplicate/invalid active rejected',()=>{reject(()=>ai.normalizeAiConfig({version:1,active_profile_id:'missing',profiles:[profile]}));reject(()=>ai.normalizeAiConfig({version:1,active_profile_id:profile.id,profiles:[profile,profile]}))})
 const draft=ai.draftAiProfile(profile)
 test('read draft never contains stored secret',()=>assert.equal(draft.api_key,''))
 test('keep omits even a stale typed secret',()=>assert.ok(!('api_key' in ai.prepareAiConfig([{...draft,api_key:'synthetic-only-key'}],profile.id).profiles[0])))
 test('clear carries no secret or has_key field',()=>{const result=ai.prepareAiConfig([{...draft,key_action:'clear',api_key:'synthetic-only-key'}],profile.id).profiles[0];assert.equal(result.key_action,'clear');assert.ok(!('api_key' in result));assert.ok(!('has_key' in result))})
 test('replace requires explicit valid key',()=>{for(const key of ['', 'Bearer synthetic-only-key','a\nb'])reject(()=>ai.prepareAiConfig([{...draft,key_action:'replace',api_key:key}],profile.id));assert.equal(ai.prepareAiConfig([{...draft,key_action:'replace',api_key:'synthetic-only-key'}],profile.id).profiles[0].api_key,'synthetic-only-key')})
 test('new identifiers unique and no key generated',()=>{const a=ai.createAiProfile(),b=ai.createAiProfile();assert.notEqual(a.id,b.id);assert.equal(a.api_key,'');assert.equal(a.has_key,false);assert.equal(a.key_action,'replace')})
 test('models normalized without auto selection',()=>assert.deepEqual(ai.parseAiModels({data:[{id:'gpt-5.5'},{id:'other',name:'其他'},{id:'gpt-5.5'}]}).map(m=>m.id),['gpt-5.5','other']))
 test('empty models accepted',()=>assert.deepEqual(ai.parseAiModels({data:[]}),[]))
 test('malformed/whitespace model IDs rejected',()=>{for(const response of [{},{data:[null]},{data:[{id:' gpt-5.5'}]},{data:[{id:'x\ny'}]}])reject(()=>ai.parseAiModels(response))})
 test('unknown native/server error never leaks text',()=>{assert.ok(!ai.aiMessage(new Error('synthetic-only-key')).includes('synthetic-only-key'));assert.ok(!ai.aiNativeError('synthetic-only-key').message.includes('synthetic-only-key'))})
 if(mode==='windows'){
  assert.equal((await ai.getAiSupport()).available,false);count++
  globalThis.CefSharp={BindObjectAsync:async name=>{assert.equal(name,'householdAi')}}
  assert.equal((await ai.getAiSupport()).available,false);count++
  globalThis.householdAi={invoke:async json=>{const request=JSON.parse(json);globalThis.__aiCalls.push(request);return JSON.stringify(await globalThis.__aiHandler(request))}}
 }
 let support=await ai.getAiSupport();assert.ok(support.available);assert.equal(support.platform,mode);count++
 await ai.aiCommand('models.list',{profile_id:'synthetic'});assert.equal(globalThis.__aiCalls.at(-1).body.profile_id,'synthetic');count++
 globalThis.__aiHandler=async()=>({ok:true,data:{version:2,actions:['config.get','config.save']}})
 assert.equal((await ai.getAiSupport()).available,false);count++
 globalThis.__aiHandler=async()=>({ok:true,data:{version:1,actions:['config.get']}})
 assert.equal((await ai.getAiSupport()).available,false);count++
 globalThis.__aiHandler=async()=>({ok:false,error:{code:'unauthorized',message:'synthetic-only-key'}})
 await assert.rejects(ai.aiCommand('models.list'),e=>e.code==='unauthorized'&&!e.message.includes('synthetic-only-key'));count++
 globalThis.__aiHandler=async()=>({unexpected:true})
 await assert.rejects(ai.aiCommand('config.get'),e=>e.code==='invalid_native_response');count++
 await assert.rejects(ai.aiCommand('not-an-action'),e=>e.code==='unsupported');count++
 if(mode==='windows'){
  globalThis.CefSharp.BindObjectAsync=async()=>{throw Error('synthetic-only-key')}
  assert.equal((await ai.getAiSupport()).available,false);count++
  const events=new EventTarget();globalThis.self=globalThis;globalThis.top=globalThis
  globalThis.addEventListener=events.addEventListener.bind(events)
  const reply=(id,value)=>{const e=new Event('household-ai-response');e.detail={id,reply:JSON.stringify(value)};events.dispatchEvent(e)}
  globalThis.CefSharp.PostMessage=json=>{const message=JSON.parse(json);assert.equal(message.channel,'household-ai-v1');assert.match(message.id,/^cef_[0-9a-f]{32}$/);const request=JSON.parse(message.request);globalThis.__aiCalls.push(request);queueMicrotask(()=>reply(message.id,{ok:true,data:{version:1,actions:['config.get','config.save']}}))}
  assert.equal((await ai.getAiSupport()).available,true);count++
  await ai.aiCommand('config.get');assert.equal(globalThis.__aiCalls.at(-1).action,'config.get');count++
  globalThis.top={};await assert.rejects(ai.aiCommand('config.get'),e=>e.code==='unauthorized');globalThis.top=globalThis;count++
  globalThis.CefSharp.PostMessage=json=>{const m=JSON.parse(json);reply('unrelated_id',{ok:true,data:'wrong'});queueMicrotask(()=>reply(m.id,{ok:false,error:{code:'busy',message:'synthetic-only-key'}}))}
  await assert.rejects(ai.aiCommand('models.list'),e=>e.code==='busy'&&!e.message.includes('synthetic-only-key'));count++
  globalThis.CefSharp.PostMessage=()=>{}
  const hidden=ai.aiCommand('chat.generate');events.dispatchEvent(new Event('pagehide'))
  await assert.rejects(hidden,e=>e.code==='cancelled');count++
  globalThis.CefSharp.PostMessage=()=>{throw Error('synthetic-only-key')}
  await assert.rejects(ai.aiCommand('config.get'),e=>e.code==='unavailable');count++
 }
 if(mode==='android'){
  const events=new EventTarget();globalThis.self=globalThis;globalThis.top=globalThis
  globalThis.addEventListener=events.addEventListener.bind(events)
  const visibility=new EventTarget();globalThis.document={hidden:false,addEventListener:visibility.addEventListener.bind(visibility)}
  let receive
  globalThis.householdAiNative={addEventListener:(type,fn)=>{assert.equal(type,'message');receive=fn},postMessage:json=>{
   const envelope=JSON.parse(json);assert.match(envelope.id,/^android_[0-9a-f]{32}$/)
   globalThis.__aiCalls.push(envelope.request)
   receive({data:'invalid-json'});receive({data:JSON.stringify({id:'unrelated',reply:'wrong'})})
   queueMicrotask(()=>receive({data:JSON.stringify({id:envelope.id,reply:JSON.stringify({ok:true,data:{version:1,actions:['config.get','config.save']}})})}))
  }}
  assert.equal((await ai.getAiSupport()).available,true);count++
  await ai.aiCommand('config.get');assert.equal(globalThis.__aiCalls.at(-1).action,'config.get');count++
  globalThis.top={};await assert.rejects(ai.aiCommand('config.get'),e=>e.code==='unauthorized');globalThis.top=globalThis;count++
  globalThis.householdAiNative.postMessage=()=>{}
  const hidden=ai.aiCommand('chat.generate');document.hidden=true;visibility.dispatchEvent(new Event('visibilitychange'))
  await assert.rejects(hidden,e=>e.code==='cancelled');document.hidden=false;count++
  const leaving=ai.aiCommand('models.list');events.dispatchEvent(new Event('pagehide'))
  await assert.rejects(leaving,e=>e.code==='cancelled');count++
  const paused=ai.aiCommand('chat.generate');events.dispatchEvent(new Event('household-ai-paused'))
  await assert.rejects(paused,e=>e.code==='cancelled');count++
  globalThis.householdAiNative.postMessage=()=>{throw Error('synthetic-only-key')}
  await assert.rejects(ai.aiCommand('config.get'),e=>e.code==='unavailable'&&!e.message.includes('synthetic-only-key'));count++
 }
 return count
}
