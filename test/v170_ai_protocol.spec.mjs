import assert from 'node:assert/strict'

export default function check(ai,fixture){
 const checks=[]
 const test=(name,run)=>{try{run();checks.push(name)}catch(error){error.message=name+': '+error.message;throw error}}
 const {buildAiGenerationRequest:request,buildOrganizerMessages:messages,parseAiResponse:parse,parseAiDraft:draft}=ai
 const profile={id:'test',name:'合成测试',provider:'custom',protocol:'responses',base_url:'https://example.invalid/v1',model:'Vendor/gpt-5.5-EXACT:2026',compatibility_mode:false,has_key:true,api_key:'SYNTHETIC_NEVER_SEND'}
 const context={mode:'daily',local_date:'2026-11-05',locations:['冰箱 / 冷藏'],units:['个','袋'],categories:[{value:'食品',fields:['purchase'],custom_fields:[{key:'flavor',label:'口味',type:'text',extra:'STRIP_ME'}],extra:'STRIP_ME'}],state:{members:[{secret:'DO_NOT_SEND_STATE'}]}}
 const conversation=[{role:'user',content:fixture.cases.find(c=>c.id==='daily_oranges').input,extra:'STRIP_ME'}]
 const document=(items=[{name:'橘子',quantity:5}])=>({format:'household-import',version:1,metadata:[],items})
 const value=(doc=document(),action='add_items',reply='')=>({version:1,action,reply,document:doc})
 const response=(data)=>({status:'completed',output:[{type:'reasoning',summary:[{text:'not json'}]},{type:'message',role:'assistant',status:'completed',content:[{type:'output_text',text:typeof data==='string'?data:JSON.stringify(data)}]}],output_text:'SDK helper must be ignored'})
 const chat=(data)=>({choices:[{finish_reason:'stop',message:{role:'assistant',content:typeof data==='string'?data:JSON.stringify(data),refusal:null}}]})
 const rejects=(run)=>assert.throws(run,error=>error.name==='AiError'&&error.code==='invalid_response'&&error.message==='AI 返回的内容不完整或格式不正确，请重试；尚未登记物品。')
 test('Responses JSON request preserves exact model and separates instructions',()=>{
  const r=request(profile,conversation,context)
  assert.equal(r.path,'/responses');assert.equal(r.body.model,profile.model)
  assert.deepEqual(r.body.text,{format:{type:'json_object'}});assert.equal(r.body.store,false);assert.equal(r.body.stream,false)
  assert.deepEqual(r.body.input,[{role:'user',content:conversation[0].content}]);assert.equal(typeof r.body.instructions,'string')
  for(const secret of ['SYNTHETIC_NEVER_SEND','DO_NOT_SEND_STATE','STRIP_ME','https://example.invalid'])assert(!JSON.stringify(r).includes(secret))
  assert.deepEqual(Object.keys(r).sort(),['body','path'])
 })
 test('Chat JSON request and roles',()=>{
  const r=request({...profile,protocol:'chat_completions'},conversation,context)
  assert.equal(r.path,'/chat/completions');assert.equal(r.body.model,profile.model)
  assert.deepEqual(r.body.response_format,{type:'json_object'});assert.equal(r.body.stream,false)
  assert.equal(r.body.messages[0].role,'system');assert.deepEqual(r.body.messages.slice(1),[{role:'user',content:conversation[0].content}])
 })
 test('Compatibility removes only the format parameter in each protocol',()=>{
  for(const protocol of ['responses','chat_completions']){
   const normal=request({...profile,protocol},conversation,context)
   const compatible=request({...profile,protocol,compatibility_mode:true},conversation,context)
   delete normal.body[protocol==='responses'?'text':'response_format']
   assert.deepEqual(compatible,normal)
  }
 })
 test('Invalid model/protocol are never silently substituted',()=>{
  for(const p of [{...profile,model:' '},{...profile,protocol:'automatic'}])assert.throws(()=>request(p,conversation,context),e=>e.code==='invalid_configuration')
 })
 test('Organizer applies mode and explicit conservative inventory rules',()=>{
  const instruction=messages(conversation,context)[0].content
  for(const term of ['JSON','ask/add_items','购买日期','数量不知道先追问','quantity=1/unit=袋','多个位置匹配时先追问','不同购买','数据库回执','不自行编造库存'])assert(instruction.includes(term),term)
  assert(messages([],{...context,mode:'setup'})[0].content.includes('ask/setup_draft'))
 })
 test('Synthetic daily oranges fixture round-trips on both protocols with optional dates blank',()=>{
  const sample=fixture.cases.find(c=>c.id==='daily_oranges')
  const raw=value(document(sample.expected.items))
  for(const protocol of ['responses','chat_completions']){
   const parsed=parse(protocol,protocol==='responses'?response(raw):chat(raw),'daily')
   assert.equal(parsed.action,sample.expected.behavior);assert.deepEqual(parsed.document.items,sample.expected.items)
   for(const key of sample.expected.blank_optional_fields)assert.equal(parsed.document.items[0][key],undefined)
  }
 })
 test('Synthetic unknown quantity and location ambiguity are questions without documents',()=>{
  for(const id of ['quantity_unknown','ambiguous_location']){
   const sample=fixture.cases.find(c=>c.id===id)
   assert.equal(sample.expected.behavior,'ask')
   const r=parse('responses',response({version:1,action:'ask',reply:'  请补充'+sample.expected.behavior+'所需信息  ',document:null}),'daily')
   assert.equal(r.action,'ask');assert.equal(r.document,null);assert.equal(r.reply,r.reply.trim())
  }
 })
 test('Synthetic package remains one bag rather than inferred inner count',()=>{
  const sample=fixture.cases.find(c=>c.id==='package_quantity')
  assert.deepEqual(draft(value(document(sample.expected.items)),'daily').document.items,[{name:'橘子',quantity:1,unit:'袋'}])
 })
 test('Synthetic room setup remains a metadata draft without invented items',()=>{
  const sample=fixture.cases.find(c=>c.id==='single_room_setup')
  const doc=document([]);doc.metadata=sample.expected.locations.map(value=>({kind:'location',value}))
  const r=parse('chat_completions',chat(value(doc,'setup_draft','已保存（不可展示）')),'setup')
  assert.equal(r.action,'setup_draft');assert.equal(r.reply,'');assert.deepEqual(r.document.items,[])
  assert.deepEqual(r.document.metadata.map(m=>m.value),sample.expected.locations)
 })
 test('Non-ask success claims discarded; inputs detached and duplicate purchases preserved',()=>{
  const raw=value(document([{name:'橘子',quantity:5},{name:'橘子',quantity:5}]),'add_items','已保存5个橘子')
  const result=draft(raw,'daily');assert.equal(result.reply,'');assert.equal(result.document.items.length,2)
  raw.document.items[0].name='修改输入';assert.equal(result.document.items[0].name,'橘子')
 })
 test('Mode cannot be elevated or swapped by model',()=>{
  rejects(()=>draft(value(document(),'setup_draft'),'daily'))
  rejects(()=>draft(value(document(),'add_items'),'setup'))
  rejects(()=>draft(value(document(),'delete_items'),'daily'))
  rejects(()=>draft(value(document()),'unknown'))
 })
 test('Ask requires a nonempty reply and null document',()=>{
  for(const raw of [{version:1,action:'ask',reply:' ',document:null},{version:1,action:'ask',reply:'追问',document:document()},{version:1,action:'ask',reply:'追问'}])rejects(()=>draft(raw,'daily'))
 })
 test('Draft version and fixed shape required',()=>{
  for(const raw of [null,[],{},value(document(),'add_items',null),{...value(),version:2},{...value(),request_id:'invented'}, {...value(),reply:undefined}])rejects(()=>draft(raw,'daily'))
 })
 test('Backups, version mismatch and nonempty reminders/lists rejected',()=>{
  for(const extra of [{format:'household-backup'},{version:4},{reminders:[{name:'x'}]},{lists:[{name:'x'}]},{lists:null}])rejects(()=>draft(value({...document(),...extra}),'daily'))
  const result=draft(value({...document(),reminders:[],lists:[]}),'daily')
  assert(!('reminders' in result.document));assert(!('lists' in result.document))
 })
 test('Privileged/unknown document, item, metadata and custom-field keys rejected',()=>{
  for(const key of ['members','permissions','overwrite','generation','request_id','photo_hash','unknown'])rejects(()=>draft(value({...document(),[key]:true}),'daily'))
  for(const key of ['id','item_id','updated_by','archived_at','photo','photo_hash','overwrite','unknown','__proto__']){
   const item=JSON.parse(JSON.stringify({name:'x',quantity:1}).slice(0,-1)+','+JSON.stringify(key)+':true}')
   rejects(()=>draft(value(document([item])),'daily'))
  }
  for(const entry of [{kind:'location',value:'x',id:3},{kind:'category',value:'x',custom_fields:[{label:'a',type:'text',permission:'admin'}]}]){
   const doc=document();doc.metadata=[entry];rejects(()=>draft(value(doc),'daily'))
  }
 })
 test('Required item name and finite nonnegative number are strict',()=>{
  for(const item of [{quantity:1},{name:' ',quantity:1},{name:2,quantity:1},{name:'x'},{name:'x',quantity:'5'},{name:'x',quantity:-1},{name:'x',quantity:NaN},{name:'x',quantity:Infinity}])rejects(()=>draft(value(document([item])),'daily'))
  assert.equal(draft(value(document([{name:'x',quantity:0}])),'daily').document.items[0].quantity,0)
 })
 test('Optional field mistakes are preserved for existing backend preview',()=>{
  const optional={name:'x',quantity:1,due_date:'invalid',purchased_date:7,price:-3,reminder_days:'bad',tags:'bad',custom_values:{flavor:'甜'},location:null}
  assert.deepEqual(draft(value(document([optional])),'daily').document.items[0],optional)
  const doc=document();doc.metadata=[{kind:'category',value:'食品',fields:'bad',custom_fields:[{label:'',type:'bad'}]}]
  assert.deepEqual(draft(value(doc),'daily').document.metadata,doc.metadata)
 })
 test('Daily requires an item while setup allows metadata-only drafts',()=>{
  const doc=document([]);doc.metadata=[{kind:'location',value:'单间'}]
  rejects(()=>draft(value(doc),'daily'))
  assert.equal(draft(value(doc,'setup_draft'),'setup').document.metadata.length,1)
 })
 test('Metadata required fields and document arrays checked',()=>{
  for(const entry of [{kind:'member',value:'x'},{kind:'location',value:' '},[]]){
   const doc=document();doc.metadata=[entry];rejects(()=>draft(value(doc),'daily'))
  }
  for(const doc of [{...document(),items:{}},{...document(),metadata:null},document([])])rejects(()=>draft(value(doc),'daily'))
 })
 test('Record count limit allows 20000 and rejects 20001',()=>{
  const items=Array.from({length:20000},()=>({name:'x',quantity:1}))
  assert.equal(draft(value(document(items)),'daily').document.items.length,20000)
  rejects(()=>draft(value(document([...items,{name:'x',quantity:1}])),'daily'))
 })
 test('5 MiB is measured in UTF-8 and enforced at exact boundary',()=>{
  const doc=document([{name:'x',quantity:1,note:''}])
  const overhead=Buffer.byteLength(JSON.stringify(doc));doc.items[0].note='a'.repeat(5*1024*1024-overhead)
  assert.equal(Buffer.byteLength(JSON.stringify(doc)),5*1024*1024)
  assert(draft(value(doc),'daily'));doc.items[0].note+='a';rejects(()=>draft(value(doc),'daily'))
  rejects(()=>draft(value(document([{name:'x',quantity:1,note:'中'.repeat(1800000)}])),'daily'))
 })
 test('Malformed model JSON, blank, markdown and SDK helper are rejected',()=>{
  assert(fixture.cases.find(c=>c.id==='malformed_model_output'))
  for(const content of ['','   ','{','null','[]','```json\n{}\n```','{"version":1,'])for(const protocol of ['responses','chat_completions'])rejects(()=>parse(protocol,protocol==='responses'?response(content):chat(content),'daily'))
  rejects(()=>parse('responses',{status:'completed',output:[],output_text:JSON.stringify(value())},'daily'))
 })
 test('Responses requires completed status and rejects refusal/tool calls',()=>{
  for(const status of ['incomplete','in_progress','failed','cancelled',undefined])rejects(()=>parse('responses',{...response(value()),status},'daily'))
  for(const type of ['function_call','web_search_call','computer_call','unknown'])rejects(()=>parse('responses',{...response(value()),output:[...response(value()).output,{type}]},'daily'))
  for(const part of [{type:'refusal',refusal:'SECRET'},{type:'output_text',text:JSON.stringify(value()),refusal:'SECRET'},{type:'output_text',text:null}]){
   const r=response(value());r.output[1].content=[part];rejects(()=>parse('responses',r,'daily'))
  }
  for(const extra of [{error:{message:'SECRET'}},{incomplete_details:{reason:'max_output_tokens'}}])rejects(()=>parse('responses',{...response(value()),...extra},'daily'))
  const unfinished=response(value());unfinished.output[1].status='in_progress';rejects(()=>parse('responses',unfinished,'daily'))
 })
 test('Responses accepts split output_text and ignores reasoning',()=>{
  const serialized=JSON.stringify(value()),r=response(value())
  r.output[1].content=[{type:'output_text',text:serialized.slice(0,20)},{type:'output_text',text:serialized.slice(20)}]
  assert.equal(parse('responses',r,'daily').document.items[0].name,'橘子')
 })
 test('Chat requires single assistant text and stop, rejects tools/refusal',()=>{
  for(const finish_reason of ['length','content_filter','tool_calls','function_call',null,undefined]){
   const r=chat(value());r.choices[0].finish_reason=finish_reason;rejects(()=>parse('chat_completions',r,'daily'))
  }
  for(const patch of [{role:'user'},{content:[]},{refusal:'SECRET'},{tool_calls:[{type:'function',function:{name:'save'}}]},{tool_calls:{}},{function_call:{name:'save'}}]){
   const r=chat(value());Object.assign(r.choices[0].message,patch);rejects(()=>parse('chat_completions',r,'daily'))
  }
  for(const choices of [[],[...chat(value()).choices,...chat(value()).choices]])rejects(()=>parse('chat_completions',{choices},'daily'))
 })
 test('Errors never echo raw response or cyclic data',()=>{
  for(const raw of [{error:{message:'SECRET Authorization'}},null,undefined,[]])rejects(()=>parse('responses',raw,'daily'))
  const doc=document();doc.items[0].note=doc;rejects(()=>draft(value(doc),'daily'))
  rejects(()=>parse('auto',response(value()),'daily'))
 })
 test('Empty optional tool/refusal fields are absence, not executable tools',()=>{
  const c=chat(value());Object.assign(c.choices[0].message,{tool_calls:[],refusal:''})
  assert.equal(parse('chat_completions',c,'daily').action,'add_items')
  const r=response(value());r.output[1].content[0].refusal=''
  assert.equal(parse('responses',r,'daily').action,'add_items')
 })
 return checks
}
