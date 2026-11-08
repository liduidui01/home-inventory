import assert from 'node:assert/strict'

export default async function check({useAiAnswer,readAiMetrics,AiError}){
 let checks=0,clock=10,cancels=0
 const test=(name,value)=>{assert.ok(value,name);checks++}
 const tick=async()=>{for(let i=0;i<8;i++)await Promise.resolve()}
 const clone=value=>JSON.parse(JSON.stringify(value))
 const profile={id:'fixture',name:'本机合成连接',provider:'custom',protocol:'chat_completions',base_url:'https://provider.invalid/v1',model:'model-id',compatibility_mode:false,has_key:true}
 const support=async()=>({available:true,platform:'windows',message:'',capabilities:{version:2,actions:['chat.generate','chat.cancel'],features:['streaming','timing'],stream_events:['start','delta','complete','error','cancelled']}})
 const timing={total_ms:100,headers_ms:10,first_body_ms:12,first_text_ms:20,request_bytes:50,response_bytes:80}
 const instructions='PRIVATE_INSTRUCTIONS',messages=[{role:'user',content:'PRIVATE_HOUSEHOLD_PROMPT'}],requests=[],instances=[]
 const command=(action,body,options)=>{
  assert.equal(action,'chat.generate','answer must never call history, inventory, write or retry actions')
  return new Promise((resolve,reject)=>{
   let settled=false
   const settle=callback=>value=>{if(settled)return;settled=true;options.signal.removeEventListener('abort',abort);callback(value)}
   const request={body,options,resolve:settle(resolve),reject:settle(reject),seq:0}
   const abort=()=>{cancels++;request.reject(new AiError('cancelled'))}
   requests.push(request)
   // The real command owns exactly one native chat.cancel when its signal aborts.
   options.signal.addEventListener('abort',abort,{once:true})
  })
 }
 const create=(extra={})=>{instances.at(-1)?.dispose();const ai=useAiAnswer({command,support,now:()=>clock,...extra});instances.push(ai);return ai}
 const emit=(request,type,data)=>request.options.onEvent({request_id:request.body.request_id,seq:++request.seq,type,data})
 const response=(request,text,extra={})=>({request_id:request.body.request_id,text,timing:clone(timing),response:{choices:[{finish_reason:'stop',message:{role:'assistant',content:text}}]},...extra})
 const begin=async(ai,selected=profile)=>{const promise=ai.send(selected,messages,instructions);await tick();return {promise,request:requests.at(-1)}}
 const finish=(request,text)=>{emit(request,'complete',{text,timing});request.resolve(response(request,text))}
 try{
  let ai=create()
  test('starts idle with no visible-time claim',ai.status.value==='idle'&&!ai.busy.value&&ai.firstVisibleMs.value===null)
  ai.markVisible();test('empty content cannot be declared visible',ai.firstVisibleMs.value===null)
  const original=clone(profile),input=clone(messages)
  const promise=ai.send(original,input,instructions)
  original.model='MUTATED';original.protocol='responses';input[0].content='MUTATED'
  test('preparing remains busy',ai.status.value==='preparing'&&ai.busy.value)
  await tick();const first=requests.at(-1)
  test('snapshots model and prompt before async support',first.body.request.body.model==='model-id'&&first.body.request.body.messages[1].content==='PRIVATE_HOUSEHOLD_PROMPT')
  test('default request is one streamed answer without JSON mode',first.body.purpose==='answer'&&first.body.request.body.stream===true&&!('response_format' in first.body.request.body))
  test('native receives an AbortSignal',first.options.signal instanceof AbortSignal)
  emit(first,'start',{purpose:'answer'})
  for(const part of ['中文','🙂','，逐段正文'])emit(first,'delta',{text:part})
  test('Chinese and emoji accumulate in order',ai.text.value==='中文🙂，逐段正文'&&ai.status.value==='receiving')
  clock=45;test('event arrival alone never claims visibility',ai.firstVisibleMs.value===null)
  ai.markVisible();test('view callback measures actual first display',ai.firstVisibleMs.value===35)
  clock=60;ai.markVisible();test('visible timing records only the first display',ai.firstVisibleMs.value===35)
  emit(first,'complete',{text:'中文🙂，逐段正文',timing})
  test('complete event still awaits final RPC',ai.status.value==='receiving'&&ai.busy.value)
  first.resolve(response(first,'中文🙂，逐段正文'));test('matching final response completes',await promise)
  test('complete result is no longer busy',ai.status.value==='complete'&&!ai.busy.value&&ai.timing.value.total_ms===100)
  test('metric separates bridge and native timing',readAiMetrics().at(-1).bridge_ms===50&&readAiMetrics().at(-1).timing.total_ms===100)
  const noCancel=cancels;ai.stop();test('stopping completed result has no cancellation',cancels===noCancel)

  for(const kind of ['id','text','delta','refusal','length','tool','empty','timing']){
   ai=create();const {promise,request}=await begin(ai)
   emit(request,'start',{purpose:'answer'});emit(request,'delta',{text:'保留部分'})
   const value=response(request,'保留部分')
   if(kind==='id')value.request_id='wrong'
   if(kind==='text')value.text='mismatched'
   if(kind==='delta'){value.text='OTHER';value.response.choices[0].message.content='OTHER'}
   if(kind==='refusal')value.response.choices[0].message.refusal='PRIVATE_REFUSAL'
   if(kind==='length')value.response.choices[0].finish_reason='length'
   if(kind==='tool')value.response.choices[0].message.tool_calls=[{type:'function'}]
   if(kind==='empty'){value.text='';value.response.choices[0].message.content=''}
   if(kind==='timing')value.timing={...timing,total_ms:-1}
   request.resolve(value);await promise
   test(kind+' cannot become complete and preserves received text',ai.status.value==='error'&&!ai.busy.value&&ai.text.value==='保留部分')
  }

  ai=create();let run=await begin(ai);emit(run.request,'start',{purpose:'answer'});emit(run.request,'delta',{text:'已见正文'})
  emit(run.request,'error',{code:'network_error',timing})
  test('safe stream error preserves incomplete text',ai.status.value==='error'&&ai.text.value==='已见正文'&&!ai.busy.value)
  run.request.resolve(response(run.request,'已见正文'));test('RPC cannot turn terminal stream error into success',!(await run.promise)&&ai.status.value==='error')
  ai=create();run=await begin(ai);emit(run.request,'start',{purpose:'answer'});emit(run.request,'delta',{text:'网络前部分'})
  run.request.reject(new Error('PRIVATE_KEY https://provider.invalid/raw-error'));await run.promise
  test('RPC failure preserves partial text and only displays a safe error',ai.status.value==='error'&&ai.text.value==='网络前部分'&&!ai.error.value.includes('PRIVATE_'))
  ai=create();run=await begin(ai);emit(run.request,'start',{purpose:'answer'});emit(run.request,'delta',{text:'终止前部分'})
  emit(run.request,'cancelled',{code:'cancelled',timing});run.request.resolve(response(run.request,'终止前部分'));await run.promise
  test('cancelled event cannot become successful on the final reply',ai.status.value==='cancelled'&&ai.text.value==='终止前部分')
  ai=create();run=await begin(ai);emit(run.request,'start',{purpose:'answer'});emit(run.request,'delta',{text:'先前部分'})
  const beforeCancel=cancels;ai.stop();await run.promise
  test('stop aborts once and immediately releases busy',run.request.options.signal.aborted&&cancels===beforeCancel+1&&ai.status.value==='cancelled'&&!ai.busy.value)
  ai.stop();test('repeated stop is idempotent',cancels===beforeCancel+1)
  emit(run.request,'delta',{text:'迟到文字'});run.request.resolve(response(run.request,'迟到完成'))
  test('cancel discards late callbacks',ai.text.value==='先前部分'&&ai.status.value==='cancelled')
  const old=await begin(ai);emit(old.request,'start',{purpose:'answer'});emit(old.request,'delta',{text:'旧轮'})
  const next=await begin(ai)
  emit(old.request,'complete',{text:'旧轮',timing});old.request.resolve(response(old.request,'旧轮'));await old.promise
  test('older RPC cannot overwrite a busy new round',ai.status.value==='waiting'&&ai.busy.value&&ai.text.value==='')
  test('new round resets any visibility claim',ai.firstVisibleMs.value===null)
  emit(next.request,'start',{purpose:'answer'});emit(next.request,'delta',{text:'新轮'});finish(next.request,'新轮');await next.promise
  test('new round completes independently with a fresh id',ai.text.value==='新轮'&&ai.status.value==='complete'&&next.request.body.request_id!==old.request.body.request_id)

  for(const event of ['pagehide','household-ai-paused','visibilitychange']){
   ai=create();run=await begin(ai);const count=cancels
   if(event==='visibilitychange'){document.hidden=true;document.dispatchEvent(new Event(event));document.hidden=false}else window.dispatchEvent(new Event(event))
   await run.promise;test(event+' immediately cancels active answer',ai.status.value==='cancelled'&&run.request.options.signal.aborted&&cancels===count+1)
  }
  ai=create();run=await begin(ai);ai.dispose();await run.promise
  emit(run.request,'delta',{text:'离页迟到'});test('dispose cancels and ignores all later callbacks',ai.status.value==='cancelled'&&ai.text.value==='')
  const afterDispose=requests.length;test('disposed receiver cannot send',!(await ai.send(profile,messages,instructions))&&requests.length===afterDispose)
  let release
  ai=create({support:()=>new Promise(resolve=>{release=resolve})})
  const preparing=ai.send(profile,messages,instructions),beforePrepare=requests.length;ai.stop();release(await support());await preparing
  test('stopping preparation prevents the HTTP generation entirely',requests.length===beforePrepare&&ai.status.value==='cancelled')

  ai=create();run=await begin(ai,{...profile,compatibility_mode:true})
  test('compatibility chooses non-streaming before sending',run.request.body.request.body.stream===false)
  run.request.resolve(response(run.request,'兼容完整回复'));await run.promise
  test('nonstream complete text also waits for final RPC and has no fake visibility',ai.status.value==='complete'&&ai.firstVisibleMs.value===null)
  clock+=3;ai.markVisible();test('completed text can be marked visible after DOM flush',ai.firstVisibleMs.value===3)
  test('late DOM flush also updates only volatile metric',readAiMetrics().at(-1).firstVisibleMs===3)
  ai=create();run=await begin(ai);const beforeUnsupported=requests.length;run.request.reject(new AiError('stream_unsupported'));await run.promise
  test('unsupported stream does not cause a second paid request',requests.length===beforeUnsupported&&ai.status.value==='error')
  test('stream unsupported gives a safe manual compatibility hint',ai.error.value.includes('兼容模式'))
  ai=create({support:async()=>({...await support(),capabilities:{version:1,actions:['chat.generate','chat.cancel']}})})
  const beforeOld=requests.length;await ai.send(profile,messages,instructions)
  test('old native components are explicitly unsupported before HTTP',requests.length===beforeOld&&ai.status.value==='error'&&ai.error.value.includes('不支持'))
  ai=create({support:async()=>({...await support(),capabilities:{version:2,actions:['chat.generate','chat.cancel'],features:['timing']}})})
  const beforeMissing=requests.length;await ai.send(profile,messages,instructions)
  test('v2 without answer streaming capability is unsupported before HTTP',requests.length===beforeMissing&&ai.status.value==='error')
  for(const invalid of [{...profile,api_key:'PRIVATE_KEY'},{...profile,has_key:false},{...profile,model:' model'},{...profile,base_url:'https://user:PRIVATE_KEY@provider.invalid'}]){
   ai=create();const before=requests.length;await ai.send(invalid,messages,instructions)
   test('invalid public profile never reaches generation',requests.length===before&&ai.status.value==='error'&&!ai.busy.value)
  }
  ai=create();run=await begin(ai,{...profile,protocol:'responses'});
  test('Responses answer uses store false and no JSON format',run.request.body.request.body.store===false&&!('text' in run.request.body.request.body))
  run.request.resolve(response(run.request,'回复',{response:{status:'completed',output:[{type:'reasoning',summary:[]},{type:'message',role:'assistant',content:[{type:'output_text',text:'回复'}]}]}}));await run.promise
  test('actual Responses parser validates the final answer',ai.status.value==='complete'&&ai.text.value==='回复')
  ai=create();run=await begin(ai);emit(run.request,'start',{purpose:'answer'});finish(run.request,'短回答');await run.promise
  test('short complete event without prior delta preserves all text',ai.status.value==='complete'&&ai.text.value==='短回答'&&ai.firstVisibleMs.value===null)
  ai=create();run=await begin(ai);const fakeWrite='{"action":"add_items","document":{"items":[{"name":"不可写入","quantity":1}]}}'
  emit(run.request,'start',{purpose:'answer'});emit(run.request,'delta',{text:fakeWrite});finish(run.request,fakeWrite);await run.promise
  test('model action-shaped JSON remains inert answer text',ai.status.value==='complete'&&ai.text.value===fakeWrite)
  for(let i=0;i<40;i++){ai=create();run=await begin(ai);run.request.resolve(response(run.request,'诊断'));await run.promise}
  const metrics=readAiMetrics(),raw=JSON.stringify(metrics)
  test('diagnostics are bounded to 32 in-memory records',metrics.length===32)
  test('diagnostics contain no prompt, instructions, endpoint, key or raw response',!['PRIVATE_','provider.invalid','https:','output_text','choices','messages'].some(value=>raw.includes(value)))
  test('diagnostic shape only includes approved fields',metrics.every(value=>Object.keys(value).sort().join(',')===['request_id','profile_id','model','purpose','terminal','timing','bridge_ms','firstVisibleMs'].sort().join(',')))
  metrics[0].timing.total_ms=999;test('diagnostic readers cannot mutate stored native timing',readAiMetrics()[0].timing.total_ms===100)
  return checks
 }finally{for(const instance of instances)instance.dispose()}
}
