import assert from 'node:assert/strict'
export default function check(ai){
 let count=0
 const test=(label,fn)=>{try{fn();count++}catch(e){throw new Error(label,{cause:e})}}
 const reject=fn=>assert.throws(fn,ai.AiError)
 const p={id:'synthetic',name:'合成连接',provider:'openai',protocol:'responses',base_url:'https://example.invalid/v1',model:'gpt-6-luna',compatibility_mode:false,has_key:true}
 const context={mode:'daily',local_date:'2026-11-06',locations:[],units:[],categories:[]}
 const request=profile=>ai.buildAiGenerationRequest(profile,[{role:'user',content:'合成登记问题'}],context).body
 test('v1 migration preserves identity/model/key state and defaults',()=>{const c=ai.normalizeAiConfig({version:1,active_profile_id:p.id,profiles:[p]});assert.equal(c.profiles[0].model,p.model);assert.equal(c.profiles[0].has_key,true);assert.deepEqual(c.profiles[0].reasoning,{mode:'default'});assert.deepEqual(c.profiles[0].model_catalog,[])})
 test('write v2 never carries old credentials',()=>{const d=ai.draftAiProfile(ai.normalizeAiProfile(p));const c=ai.prepareAiConfig([d],d.id);assert.equal(c.version,2);assert.equal(c.profiles[0].key_action,'keep');assert.ok(!('api_key' in c.profiles[0]));assert.deepEqual(c.profiles[0].reasoning,{mode:'default'})})
 test('v1 host receives only legacy fields',()=>{const d=ai.draftAiProfile(ai.normalizeAiProfile(p));const c=ai.prepareAiConfig([d],d.id,1);assert.equal(c.version,1);assert.ok(!('reasoning' in c.profiles[0]));assert.ok(!('model_catalog' in c.profiles[0]))})
 test('qwen preset requires user workspace URL',()=>{const q=ai.createAiProfile('qwen');assert.equal(q.base_url,'');assert.equal(q.protocol,'chat_completions');assert.equal(q.model,'');reject(()=>ai.prepareAiConfig([q],q.id))})
 test('new presets preserve manually supplied API prefixes',()=>assert.equal(ai.normalizeAiProfile({...p,provider:'qwen',protocol:'chat_completions',model:'qwen-flash'}).base_url,p.base_url))
 for(const capability of ai.AI_MODEL_CAPABILITIES){
  for(const protocol of capability.protocols){
   const base={...p,provider:capability.provider,model:capability.id,protocol}
   test(`${capability.id}/${protocol} default omits every reasoning parameter`,()=>{const body=request(base);for(const key of ['reasoning','reasoning_effort','thinking','enable_thinking'])assert.ok(!(key in body))})
   const selections=[...(capability.off?[{mode:'off'}]:[]),...(capability.on?[{mode:'on'}]:[]),...capability.efforts.map(effort=>({mode:'effort',effort}))]
   for(const reasoning of selections)test(`${capability.id}/${protocol}/${JSON.stringify(reasoning)}`,()=>{
    const profile=ai.normalizeAiProfile({...base,reasoning}),body=request(profile)
    assert.equal(profile.model,capability.id);assert.equal(body.stream,false)
    const actual=Object.fromEntries(Object.entries(body).filter(([key])=>['reasoning','reasoning_effort','thinking','enable_thinking'].includes(key)))
    let expected
    if(capability.provider==='openai'){const effort=reasoning.mode==='off'?'none':reasoning.effort;expected=protocol==='responses'?{reasoning:{effort}}:{reasoning_effort:effort}}
    else if(capability.provider==='qwen')expected={enable_thinking:reasoning.mode==='on'}
    else expected={thinking:{type:reasoning.mode==='off'?'disabled':'enabled'},...(reasoning.mode==='effort'?{reasoning_effort:reasoning.effort}:{})}
    assert.deepEqual(actual,expected)
   })
  }
 }
 test('model prefix does not grant capabilities',()=>{const u={...p,model:'gpt-6-luna-unverified'};assert.equal(ai.getAiModelCapability(u),undefined);reject(()=>request({...u,reasoning:{mode:'off'}}))})
 test('required-thinking OpenAI models reject off',()=>{for(const model of ['gpt-6.1-sol','gpt-6-astra'])reject(()=>ai.normalizeAiProfile({...p,model,reasoning:{mode:'off'}}))})
 test('gpt-5.5 max unsupported',()=>reject(()=>request({...p,model:'gpt-5.5',reasoning:{mode:'effort',effort:'max'}})))
 test('binary Qwen cannot invent low/high strength',()=>reject(()=>request({...p,provider:'qwen',protocol:'chat_completions',model:'qwen-flash',reasoning:{mode:'effort',effort:'low'}})))
 test('Qwen response API not guessed',()=>reject(()=>ai.normalizeAiProfile({...p,provider:'qwen',model:'qwen-flash'})))
 test('unknown protocol capability does not guess DeepSeek Responses settings',()=>reject(()=>request({...p,provider:'deepseek',model:'deepseek-flash',reasoning:{mode:'off'}})))
 test('custom connection needs explicit capability template',()=>{const c={...p,provider:'custom'};assert.equal(ai.aiReasoningOptions(c).length,1);reject(()=>request({...c,reasoning:{mode:'off'}}));assert.deepEqual(request({...c,capability_provider:'openai',reasoning:{mode:'off'}}).reasoning,{effort:'none'})})
 test('templates never change provider/base URL or keys',()=>{const c=ai.normalizeAiProfile({...p,provider:'custom',capability_provider:'openai',reasoning:{mode:'off'}});assert.equal(c.base_url,p.base_url);assert.equal(c.provider,'custom');assert.equal(c.has_key,true)})
 test('native vendors reject conflicting templates',()=>reject(()=>ai.normalizeAiProfile({...p,capability_provider:'deepseek'})))
 test('malformed reasoning fields rejected',()=>{for(const reasoning of [null,[],{mode:'off',effort:'low'},{mode:'default',extra:true},{mode:'effort',effort:'ultra'},{mode:'off',api_key:'synthetic'}])reject(()=>request({...p,reasoning}))})
 test('Qwen thinking conservatively omits JSON API mode while prompt remains JSON',()=>{const q={...p,provider:'qwen',protocol:'chat_completions',model:'qwen-flash'};assert.ok('response_format' in request(q));const b=request({...q,reasoning:{mode:'on'}});assert.ok(!('response_format' in b));assert.ok(b.messages[0].content.includes('JSON'));assert.ok(!('response_format' in request({...q,model:'qwen3.8-flash'})));assert.ok('response_format' in request({...q,model:'qwen3.8-flash',reasoning:{mode:'off'}}))})
 test('compatibility mode still preserves explicit reasoning and local parsing',()=>{const b=request({...p,compatibility_mode:true,reasoning:{mode:'off'}});assert.ok(!('text' in b));assert.deepEqual(b.reasoning,{effort:'none'});assert.equal(b.store,false)})
 test('catalog deduplication and name normalization',()=>{const c=ai.normalizeAiProfile({...p,model_catalog:[{id:'x',name:' 模型 '},{id:'x',name:'重复'}],models_fetched_at:'2026-11-06T08:12:10.123Z'});assert.deepEqual(c.model_catalog,[{id:'x',name:'模型'}]);assert.equal(c.model,p.model)})
 test('invalid cache/date cannot disguise a native response',()=>{for(const model_catalog of [[{id:'x',name:'y',api_key:'synthetic'}],[{id:' x',name:'x'}],[{id:'x',name:'\n'}],{}])reject(()=>ai.normalizeAiProfile({...p,model_catalog}));for(const models_fetched_at of ['2026-02-30T00:00:00Z','2026-11-06','not-a-date','2026-11-06T00:00:00+08:00'])reject(()=>ai.normalizeAiProfile({...p,models_fetched_at}))})
 test('draft edits cannot mutate saved cache or reasoning',()=>{const original=ai.normalizeAiProfile({...p,reasoning:{mode:'off'},model_catalog:[{id:'x',name:'模型'}]});const d=ai.draftAiProfile(original);d.reasoning.mode='default';d.model_catalog[0].name='changed';assert.equal(original.reasoning.mode,'off');assert.equal(original.model_catalog[0].name,'模型')})
 test('UTC seconds normalize to the same native millisecond format',()=>assert.equal(ai.normalizeAiProfile({...p,models_fetched_at:'2026-11-06T08:12:10Z'}).models_fetched_at,'2026-11-06T08:12:10.000Z'))
 test('C1 control characters follow native model-ID rejection/name fallback',()=>{reject(()=>ai.parseAiModels({data:[{id:'x\u0085'}]}));assert.deepEqual(ai.parseAiModels({data:[{id:'x',name:'坏\u0085名'}]}),[{id:'x',name:'x'}]);reject(()=>ai.normalizeAiProfile({...p,model_catalog:[{id:'x',name:'坏\u0085名'}]}))})
 test('recommendations have reviewed sources and matching off support',()=>{assert.equal(ai.AI_MODEL_RECOMMENDATIONS.length,4);for(const r of ai.AI_MODEL_RECOMMENDATIONS){assert.ok(r.source.startsWith('https://'));assert.ok(ai.getAiModelCapability({...p,provider:r.provider,model:r.id,protocol:r.provider==='openai'?'responses':'chat_completions'}).off)}})
 return count
}
