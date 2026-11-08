import assert from 'node:assert/strict'
export default async function check(ai,mode){
 let count=0
 const test=async(label,fn)=>{try{await fn();count++}catch(e){throw new Error(label,{cause:e})}}
 const timing={total_ms:20,headers_ms:3,first_body_ms:4,first_text_ms:5,request_bytes:16,response_bytes:90}
 const event=(request_id,seq,type,data)=>({request_id,seq,type,data})
 const start=(id='request',purpose='answer')=>event(id,1,'start',{purpose})
 const delta=(text='橘子🍊',seq=2,id='request')=>event(id,seq,'delta',{text})
 const complete=(text='橘子🍊',seq=3,id='request',clock=timing)=>event(id,seq,'complete',{text,timing:clock})
 const chat=text=>({choices:[{index:0,finish_reason:'stop',message:{role:'assistant',content:text}}]})
 const result=(id,text='橘子🍊')=>({request_id:id,response:chat(text),text,timing})
 await test('Unicode chunks, duplicates and one terminal',()=>{
  const seen=[],r=new ai.AiEventReader('request','answer',e=>seen.push(e))
  r.accept(start());r.accept(delta('橘子'));r.accept(delta('wrong',2));r.accept(delta('🍊',3));r.accept(complete('橘子🍊',4));r.accept(delta('late',5))
  assert.equal(r.text,'橘子🍊');assert.equal(seen.length,4);r.verifyResult(result('request'),true)
 })
 await test('wrong request IDs are ignored',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start('other'));assert.equal(r.received,false)})
 await test('out of order frames cannot skip validation',()=>{const r=new ai.AiEventReader('request','answer');assert.throws(()=>r.accept(delta()),ai.AiError)})
 await test('intent never emits JSON chunks',()=>{const r=new ai.AiEventReader('request','intent');r.accept(start('request','intent'));assert.throws(()=>r.accept(delta('{"action":"add_items"}')),ai.AiError)})
 await test('intent complete contains no exposed JSON or first-text metric',()=>{const r=new ai.AiEventReader('request','intent');r.accept(start('request','intent'));assert.throws(()=>r.accept(complete('',2)),ai.AiError)})
 await test('intent timing and legacy return remain compatible',()=>{const r=new ai.AiEventReader('request','intent');r.accept(start('request','intent'));const clock={...timing,first_text_ms:null};r.accept(complete('',2,'request',clock));r.verifyResult({request_id:'request',response:{},timing:clock},false);new ai.AiEventReader('request','intent').verifyResult({request_id:'request',response:{}},false)})
 await test('partial/complete/RPC text must agree',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start());r.accept(delta());assert.throws(()=>r.accept(complete('other')),ai.AiError)})
 await test('RPC text cannot change a validated stream',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start());r.accept(delta());r.accept(complete());assert.throws(()=>r.verifyResult(result('request','other'),true),ai.AiError)})
 await test('complete without fragments supports explicit buffered answers',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start());r.accept(complete('橘子🍊',2));r.verifyResult(result('request'),false)})
 await test('callback exceptions never break native cancellation',()=>{const r=new ai.AiEventReader('request','answer',()=>{throw Error('synthetic-secret')});r.accept(start());r.accept(delta());r.accept(complete());r.verifyResult(result('request'),true)})
 await test('missing terminal/error then success rejected',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start());assert.throws(()=>r.verifyResult(result('request'),true),ai.AiError);r.accept(event('request',2,'error',{code:'network_error'}));assert.throws(()=>r.verifyResult(result('request'),true),ai.AiError)})
 await test('unknown errors are sanitized',()=>{const events=[],r=new ai.AiEventReader('request','answer',e=>events.push(e));r.accept(start());r.accept(event('request',2,'error',{code:'synthetic-secret'}));assert.equal(events.at(-1).data.code,'request_failed');assert.ok(!JSON.stringify(events).includes('synthetic-secret'))})
 await test('invalid timing rejected before exposure',()=>{for(const bad of [{...timing,total_ms:-1},{...timing,headers_ms:21},{...timing,first_body_ms:Infinity},{...timing,response_bytes:1.5},{...timing,secret:'synthetic'},{total_ms:0}])assert.throws(()=>ai.readAiTiming(bad),ai.AiError)})
 await test('oversized incremental answer rejected',()=>{const r=new ai.AiEventReader('request','answer');r.accept(start());assert.throws(()=>r.accept(delta('x'.repeat(8*1024*1024+1))),ai.AiError)})
 await test('nonstream text still validates end reason/refusal/tool calls',()=>{assert.equal(ai.parseAiAnswer('chat_completions',chat('橘子🍊')),'橘子🍊');for(const response of [{choices:[{finish_reason:'length',message:{role:'assistant',content:'partial'}}]},chat(' '),{choices:[{finish_reason:'stop',message:{role:'assistant',content:'text',tool_calls:[{}]}}]}])assert.throws(()=>ai.parseAiAnswer('chat_completions',response),ai.AiError)})
 await test('answer requests whitelist messages and choose compatibility before network',()=>{
  const p={provider:'custom',model:'synthetic',protocol:'responses',compatibility_mode:false}
  const b=ai.buildAiAnswerRequest(p,[{role:'user',content:'合成问题',private_inventory:'DO_NOT_SEND'}],'只回答合成问题').body
  assert.equal(b.store,false);assert.equal(b.stream,true);assert.deepEqual(b.input,[{role:'user',content:'合成问题'}]);assert.ok(!('text' in b))
  const c=ai.buildAiAnswerRequest({...p,protocol:'chat_completions',compatibility_mode:true},[{role:'user',content:'合成问题'}],'只回答合成问题').body
  assert.equal(c.stream,false);assert.ok(!('response_format' in c))
 })

 const win=new EventTarget(),visibility=new EventTarget()
 globalThis.addEventListener=win.addEventListener.bind(win);globalThis.removeEventListener=win.removeEventListener.bind(win)
 globalThis.document={hidden:false,addEventListener:visibility.addEventListener.bind(visibility),removeEventListener:visibility.removeEventListener.bind(visibility)}
 let receive,onSend=()=>{},sent=[]
 const send=outer=>{sent.push(outer.request);onSend(outer)}
 const deliver=(id,value)=>{
  const detail={id,...value}
  if(mode==='android')receive({data:JSON.stringify(detail)})
  else{const e=new Event('household-ai-response');e.detail=detail;win.dispatchEvent(e)}
 }
 const reply=(outer,data)=>deliver(outer.id,{reply:JSON.stringify({ok:true,data})})
 const progress=(outer,e)=>deliver(outer.id,{event:e})
 if(mode==='android')globalThis.householdAiNative={addEventListener:(_kind,listener)=>{receive=listener},postMessage:raw=>send(JSON.parse(raw))}
 else globalThis.CefSharp={PostMessage:raw=>{const outer=JSON.parse(raw);send({id:outer.id,request:JSON.parse(outer.request)})}}
 const body=(id='request',stream=true,purpose='answer')=>({profile_id:'synthetic',request_id:id,purpose,request:{path:'/chat/completions',body:{model:'synthetic',stream}}})
 const successful=outer=>{const id=outer.request.body.request_id;progress(outer,start(id));progress(outer,delta('橘子🍊',2,id));progress(outer,complete('橘子🍊',3,id));reply(outer,result(id))}
 await test('real bridge routes validated ordered events and final RPC',async()=>{
  const seen=[];onSend=outer=>queueMicrotask(()=>successful(outer))
  const value=await ai.aiCommand('chat.generate',body(),{onEvent:e=>seen.push(e.type)})
  assert.deepEqual(seen,['start','delta','complete']);assert.equal(value.text,'橘子🍊')
 })
 await test('outer and inner request IDs both isolate responses',async()=>{
  const seen=[];onSend=outer=>queueMicrotask(()=>{deliver('foreign',{event:start()});progress(outer,start('foreign'));successful(outer)})
  await ai.aiCommand('chat.generate',body(),{onEvent:e=>seen.push(e.type)});assert.deepEqual(seen,['start','delta','complete'])
 })
 await test('aborting removes waiters and sends one native cancel, ignores late replies',async()=>{
  sent=[];const seen=[],controller=new AbortController();let saved
  onSend=outer=>{if(outer.request.action==='chat.cancel')reply(outer,{cancelled:true});else{saved=outer;queueMicrotask(()=>progress(outer,start()))}}
  const task=ai.aiCommand('chat.generate',body(),{signal:controller.signal,onEvent:e=>seen.push(e.type)})
  controller.abort();controller.abort();await assert.rejects(task,e=>e.code==='cancelled');successful(saved)
  assert.equal(sent.filter(c=>c.action==='chat.cancel').length,1);assert.ok(!seen.includes('delta'))
 })
 await test('aborted before send never invokes native network',async()=>{sent=[];const controller=new AbortController();controller.abort();await assert.rejects(ai.aiCommand('chat.generate',body(),{signal:controller.signal}),e=>e.code==='cancelled');assert.equal(sent.length,0)})
 await test('malformed stream cancels only that request',async()=>{
  sent=[];onSend=outer=>{if(outer.request.action==='chat.cancel')reply(outer,{cancelled:true});else queueMicrotask(()=>progress(outer,delta('out of order')))}
  await assert.rejects(ai.aiCommand('chat.generate',body()),e=>e.code==='invalid_native_response');assert.equal(sent.filter(c=>c.action==='chat.cancel').length,1)
 })
 await test('success without stream terminal is rejected, never silently buffered',async()=>{onSend=outer=>queueMicrotask(()=>reply(outer,result('request')));await assert.rejects(ai.aiCommand('chat.generate',body()),e=>e.code==='invalid_native_response')})
 await test('legacy intent and explicit buffered answer still work',async()=>{onSend=outer=>queueMicrotask(()=>reply(outer,{request_id:'request',response:{}}));await ai.aiCommand('chat.generate',body('request',false,'intent'));onSend=outer=>queueMicrotask(()=>reply(outer,result('request')));await ai.aiCommand('chat.generate',body('request',false))})
 await test('native failure after partial answer preserves safe error identity',async()=>{
  const seen=[];onSend=outer=>queueMicrotask(()=>{progress(outer,start());progress(outer,delta());progress(outer,event('request',3,'error',{code:'network_error'}));deliver(outer.id,{reply:JSON.stringify({ok:false,error:{code:'network_error',message:'synthetic-secret'}})})})
  await assert.rejects(ai.aiCommand('chat.generate',body(),{onEvent:e=>seen.push(e.type)}),e=>e.code==='network_error'&&!e.message.includes('synthetic-secret'));assert.deepEqual(seen,['start','delta','error'])
 })
 await test('page lifecycle drops waiters and ignores late model events',async()=>{let saved;const seen=[];onSend=outer=>{saved=outer};const task=ai.aiCommand('chat.generate',body(),{onEvent:e=>seen.push(e.type)});win.dispatchEvent(new Event(mode==='android'?'household-ai-paused':'pagehide'));await assert.rejects(task,e=>e.code==='cancelled');successful(saved);assert.equal(seen.length,0)})
 await test('a new request cannot be overwritten by old request callbacks',async()=>{const seen=[];onSend=outer=>queueMicrotask(()=>{progress(outer,start('old'));successful(outer)});await ai.aiCommand('chat.generate',body('new'),{onEvent:e=>seen.push(e.request_id)});assert.deepEqual(seen,['new','new','new'])})
 await test('all transport actions stay within AI channel',()=>assert.ok(sent.every(c=>['chat.generate','chat.cancel'].includes(c.action))))
 return count
}
