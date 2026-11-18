import assert from 'node:assert/strict'
export default function check(ai,fixture){
 let checks=0
 const test=(name,run)=>{run();checks++;console.log('PASS '+name)}
 const profile={id:'relay',name:'合成中转',provider:'custom',protocol:'anthropic_messages',base_url:'https://provider.invalid/custom/v1',model:'relay/exact:2026',has_key:true,compatibility_mode:false,reasoning:{mode:'default'},auth_type:'bearer',model_catalog_mode:'standard'}
 const context={mode:'daily',local_date:'2026-11-13',locations:[],units:[],categories:[]}
 const fail=run=>assert.throws(run,ai.AiError)
 for(const entry of fixture.catalogs)test('shared catalog '+entry.name,()=>assert.deepEqual(ai.parseAiModels(entry.wire),entry.expected))
 for(const wire of [{models:[{slug:' model '}]},{data:[{id:'bad\nkey'}]},{models:{}},{data:[],models:[{slug:'do-not-guess'}]}])test('catalog shape and exact identifier '+checks,()=>wire.data?.length===0?assert.deepEqual(ai.parseAiModels(wire),[]):fail(()=>ai.parseAiModels(wire)))
 test('Messages completion used by unified intent parser',()=>assert.deepEqual(ai.parseAssistantResponse('anthropic_messages',fixture.messages.complete,'daily'),{version:2,action:'ask',reply:'连接正常',payload:null}))
 for(const key of ['truncated','tool'])test('incomplete or tool response fails '+key,()=>fail(()=>ai.parseAssistantResponse('anthropic_messages',fixture.messages[key],'daily')))
 test('Messages intent uses top-level system without foreign JSON parameters',()=>{const r=ai.buildAssistantRequest(profile,[{role:'user',content:'有什么吃的'}],context);assert.equal(r.path,'/messages');assert.equal(r.body.max_tokens,4096);assert.equal(r.body.stream,false);assert.equal(typeof r.body.system,'string');assert.deepEqual(r.body.messages,[{role:'user',content:'有什么吃的'}]);assert.equal(r.body.response_format,undefined);assert.equal(r.body.reasoning,undefined)})
 test('Messages read-only answer streams and compatible mode does not',()=>{const r=ai.buildAiAnswerRequest(profile,[{role:'user',content:'请概括合成记录'}],'仅概括提供的记录');assert.equal(r.path,'/messages');assert.equal(r.body.stream,true);assert.equal(ai.buildAiAnswerRequest({...profile,compatibility_mode:true},[],'固定说明').body.stream,false)})
 test('Messages organizer and answer preserve exact model',()=>{assert.equal(ai.buildAiGenerationRequest(profile,[{role:'user',content:'固定测试'}],context).body.model,profile.model);assert.equal(ai.parseAiAnswer('anthropic_messages',fixture.messages.complete).includes('private-thinking'),false)})
 test('v3 roundtrip explicit auth and catalog preserves key handling',()=>{const raw=ai.prepareAiConfig([{...profile,key_action:'keep',api_key:''}],'relay',3);assert.equal(raw.version,3);assert.equal(raw.profiles[0].auth_type,'bearer');assert.equal(raw.profiles[0].model_catalog_mode,'standard');assert.equal('api_key' in raw.profiles[0],false);const clean=ai.normalizeAiConfig({version:3,active_profile_id:'relay',profiles:[profile]});assert.equal(clean.profiles[0].protocol,'anthropic_messages')})
 test('legacy save shapes stay unchanged',()=>{const p={...profile,protocol:'chat_completions'};const raw=ai.prepareAiConfig([{...p,key_action:'keep',api_key:''}],'relay',2);assert.equal('auth_type' in raw.profiles[0],false);assert.equal('model_catalog_mode' in raw.profiles[0],false);assert.equal(ai.normalizeAiConfig({version:1,active_profile_id:'relay',profiles:[{...p,auth_type:undefined,model_catalog_mode:undefined}]}).version,1)})
 test('v3 native reply cannot omit required transport fields',()=>fail(()=>ai.normalizeAiConfig({version:3,active_profile_id:'relay',profiles:[{...profile,auth_type:undefined}]})))
 test('legacy component cannot save new protocol',()=>fail(()=>ai.prepareAiConfig([{...profile,key_action:'keep',api_key:''}],'relay',2)))
 test('x-api-key never applied to OpenAI route',()=>fail(()=>ai.normalizeAiProfile({...profile,protocol:'responses',auth_type:'x_api_key'})))
 test('full endpoint suggestion is visible and protocol-specific',()=>assert.deepEqual(ai.suggestAiBaseUrl('https://provider.invalid/custom/v1/messages','responses'),{base_url:profile.base_url,protocol:'anthropic_messages',reason:'这是完整接口端点。应用只保存它前面的 API 前缀，并选择对应接口。'}))
 test('unknown custom prefix never gets rewritten',()=>{assert.equal(ai.suggestAiBaseUrl('https://provider.invalid/special','responses'),null);assert.equal(ai.aiRequestUrl({...profile,base_url:'https://provider.invalid/special'}),'https://provider.invalid/special/messages')})
 test('known station roots suggest v1, docs and credential URLs fail',()=>{assert.equal(ai.suggestAiBaseUrl('https://gptch.cloud','responses').base_url,'https://gptch.cloud/v1');for(const url of ['https://does.gptch.cloud/cherry.html','https://ai.maok.shop/home','https://key:secret@provider.invalid','https://provider.invalid/v1?api_key=private'])fail(()=>ai.normalizeAiBaseUrl(url))})
 test('presets route to their exact protocols',()=>{assert.equal(ai.AI_RELAY_PRESETS.length,7);const suffix={responses:'/responses',anthropic_messages:'/messages',chat_completions:'/chat/completions'};for(const p of ai.AI_RELAY_PRESETS){assert.equal(ai.normalizeAiBaseUrl(p.base_url),p.base_url);assert.ok(ai.aiRequestUrl(p).endsWith(suffix[p.protocol]))}assert.equal(ai.AI_RELAY_PRESETS.find(p=>p.id==='hx-gpt').model_catalog_mode,'codex');assert.equal(ai.AI_RELAY_PRESETS.find(p=>p.label==='HX').protocol,'chat_completions')})
 test('Cherry DeepSeek uses the exact relayed ID and preserves a prior choice',()=>{
  const target=ai.AI_RELAY_PRESETS.find(p=>p.id==='gptch-deepseek')
  const cherry={...profile,base_url:target.base_url,protocol:target.protocol,model:''}
  const model={id:'deepseek-v4.1-flash',name:'DeepSeek V4.1 Flash'}
  assert.equal(ai.inferredRelayPreset(cherry)?.id,'gptch-deepseek')
  assert.equal(ai.aiRequestUrl(cherry),'https://gptch.cloud/v1/chat/completions')
  assert.equal(ai.preferredInitialModel(cherry,[model]),model.id)
  assert.equal(ai.preferredInitialModel(cherry,[model,{id:'deepseek-v4-pro',name:'Pro'}]),undefined)
  assert.equal(ai.preferredInitialModel({...cherry,model:'configured/model'},[model]),undefined)
  assert.equal(ai.preferredInitialModel(cherry,[{id:'other-multimodal',name:'Other'}]),undefined)
 })
 test('legacy HX keeps its model and exact protocol, with a scoped key-preserving switch',()=>{
  const old=ai.normalizeAiProfile({...profile,provider:'openai',base_url:'https://ai.maok.shop/v1',protocol:'chat_completions',model:'gpt-6.1-sol'})
  assert.equal(ai.inferredRelayPreset(old).id,'hx-chat');assert.equal(ai.preferredInitialModel(old,[{id:'gpt-6.1-sol'}]),undefined)
  const codex={...old,protocol:'responses',model_catalog_mode:'codex'}
  assert.ok(ai.canKeepAiKey(old,codex));assert.ok(ai.canKeepAiKey(codex,old))
  for(const changed of [{...old,protocol:'anthropic_messages'},{...old,base_url:'https://relay.invalid/v1'},{...old,provider:'deepseek'}]){
   assert.equal(ai.canKeepAiKey(codex,changed),false)
  }
 })
 return checks
}
