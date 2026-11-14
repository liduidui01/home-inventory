import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'

const clone=value=>JSON.parse(JSON.stringify(value))
const canonical=value=>JSON.stringify(function normalize(raw){if(Array.isArray(raw))return raw.map(normalize);if(raw&&typeof raw==='object')return Object.fromEntries(Object.keys(raw).sort().map(key=>[key,normalize(raw[key])]));return raw}(value))
const draft=document=>({version:1,action:'organize_draft',reply:'模型声称已保存的文本不能成为成功回执',document,excluded:[{name:'未知数量的合成物品',reason:'用户跳过数量问题'}]})
const ask=reply=>({version:1,action:'ask',reply,document:null})
const full=suffix=>({format:'household-import',version:1,metadata:[{kind:'location',value:'整理位置'+suffix}],items:[{key:'cup',name:'合成杯子'+suffix,quantity:2,unit:'个',category:'日用品',location:'整理位置'+suffix,note:'合成物品备注'}],reminders:[{name:'合成提醒'+suffix,due_date:'2027-02-15',period_unit:'month',period_interval:2}],lists:[{name:'合成出门清单'+suffix,kind:'outing',scene:'travel',entries:[{title:'带杯子',item_key:'cup',quantity:1},{title:'关窗',checked:true}]}]})
const profile={id:'organizer_fixture',name:'合成整理连接',provider:'custom',protocol:'chat_completions',base_url:'https://example.invalid/v1',model:'synthetic-organizer-exact-model',compatibility_mode:false,has_key:true}
function response(protocol,value){const text=JSON.stringify(value);if(protocol==='responses')return {status:'completed',output:[{type:'message',role:'assistant',content:[{type:'output_text',text}]}]};if(protocol==='anthropic_messages')return {type:'message',role:'assistant',stop_reason:'end_turn',content:[{type:'text',text}]};return {choices:[{finish_reason:'stop',message:{role:'assistant',content:text}}]}}

export default async function check(ai,golden){
 let count=0
 const test=(label,value)=>{assert.ok(value,label);count++;console.log('PASS '+label)}
 const rejects=(label,operation)=>{assert.throws(operation,undefined,label);count++;console.log('PASS '+label)}
 const {parseAiDraft,parseAiResponse,buildAiGenerationRequest,readDailyHistory,dailyHistoryForHost,readReceipt,useDailyAi}=ai
 const context={mode:'organize',local_date:'2026-11-14',locations:['现有房间'],units:['件','个'],categories:[{value:'日用品',fields:['note'],custom_fields:[]}],items:[{name:'PRIVATE_EXTRA_DO_NOT_SEND'}]}
 for(const protocol of ['responses','chat_completions','anthropic_messages']){
  const raw=draft(full('_协议')),parsed=parseAiResponse(protocol,response(protocol,raw),'organize')
  test(protocol+' parses a full household draft without accepting model success text',parsed.action==='organize_draft'&&parsed.reply===''&&parsed.document.reminders.length===1&&parsed.document.lists[0].entries.length===2&&parsed.excluded[0].reason==='用户跳过数量问题')
  const request=buildAiGenerationRequest({...profile,protocol},[{role:'user',content:'本次整理一个房间'}],context)
  test(protocol+' receives organizer skill instructions and the exact selected model',request.body.model===profile.model&&JSON.stringify(request).includes('逐个整理房间')&&JSON.stringify(request).includes('organize_draft')&&!JSON.stringify(request).includes('PRIVATE_EXTRA_DO_NOT_SEND'))
  test(protocol+' preserves a concrete ask without creating a draft',parseAiResponse(protocol,response(protocol,ask('  还有哪些事项？  ')),'organize').reply==='还有哪些事项？')
 }
 for(const [name,document] of [['reminder-only',{format:'household-import',version:1,reminders:[{name:'独立事项',due_date:'2027-02-15'}]}],['list-only',{format:'household-import',version:1,lists:[{name:'独立清单'}]}]]){
  for(const protocol of ['responses','chat_completions','anthropic_messages']){
   const parsed=parseAiResponse(protocol,response(protocol,draft(document)),'organize')
   test(protocol+' '+name+' normalizes missing section arrays and list entries',Array.isArray(parsed.document.metadata)&&Array.isArray(parsed.document.items)&&Array.isArray(parsed.document.reminders)&&Array.isArray(parsed.document.lists)&&parsed.document.lists.every(row=>Array.isArray(row.entries)))
  }
 }
 const missing=parseAiDraft(draft({format:'household-import',version:1,lists:[{name:'只有清单'}]}),'organize')
 test('validated drafts detach caller references',(()=>{const original=full('_隔离');const parsed=parseAiDraft(draft(original),'organize');original.items[0].name='改动';return parsed.document.items[0].name==='合成杯子_隔离'})())
 const bad=[]
 for(const [section,field] of [['metadata','id'],['items','photo'],['reminders','done'],['reminders','series_id'],['lists','id']]){const value=draft(full('_拒绝'));value.document[section][0][field]=1;bad.push([section+'.'+field,value])}
 for(const [section,field] of [['items','note'],['reminders','note'],['lists','scene']]){const value=draft(full('_嵌套'));value.document[section][0][field]={secret:'hidden'};bad.push([section+'.'+field+' nested',value])}
 let value=draft(full('_关联'));value.document.lists[0].entries[0].item_id=123;bad.push(['entry item_id',value])
 value=draft(full('_关联'));value.document.lists[0].entries[0].checked={owner:true};bad.push(['entry nested checked',value])
 value=draft(full('_凭据'));value.document.items[0].custom_values={api_token:'secret'};bad.push(['custom sensitive key',value])
 value=draft(full('_凭据'));value.document.metadata[0].custom_fields=[{key:'admin',label:'权限',type:'text'}];bad.push(['custom field sensitive key',value])
 value=draft(full('_字段'));value.document.items[0].custom_values={nested:{x:1}};bad.push(['custom nested values',value])
 value=draft(full('_排除'));value.excluded=[{name:'x',reason:'未知',permissions:true}];bad.push(['excluded unknown fields',value])
 value=draft(full('_排除'));value.excluded=[{name:'x',reason:{nested:'x'}}];bad.push(['excluded nested reason',value])
 value=draft(full('_信封'));value.operation='delete';bad.push(['unknown envelope field',value])
 for(const section of ['metadata','items','reminders','lists']){value=draft(full('_数组'));value.document[section]=null;bad.push([section+' null',value])}
 value=draft(full('_数组'));value.document.lists[0].entries=null;bad.push(['entries null',value])
 value=draft(full('_数量'));value.document.items[0].quantity=true;bad.push(['boolean quantity',value])
 for(const [label,value] of bad)rejects('organizer rejects '+label,()=>parseAiDraft(value,'organize'))
 rejects('shared parser enforces the nested 20,000 record limit',()=>parseAiDraft(draft({format:'household-import',version:1,lists:[{name:'超限项目',entries:Array.from({length:20000},()=>({title:'项目'}))}]}),'organize'))
 rejects('shared parser enforces the UTF-8 document size limit',()=>parseAiDraft(draft({format:'household-import',version:1,reminders:[{name:'超大事项',due_date:'2027-01-01',note:'中'.repeat(5*1024*1024/3)}]}),'organize'))
 for(const mode of ['daily','setup']){
  rejects(mode+' refuses organizer action',()=>parseAiDraft(draft(full('_旧协议')),mode))
  rejects(mode+' refuses full sections under its old action',()=>parseAiDraft({version:1,reply:'',document:full('_旧协议'),action:mode==='daily'?'add_items':'setup_draft'},mode))
 }
 const normalized=parseAiDraft(draft(golden.document),'organize').document
 const goldenPreview=globalThis.__organizeProbe('preview',{body:{version:3,generation:golden.generation,mode:'organize',document:normalized}},true)
 test('shared parser and PHP agree on normalized source and preview golden hashes',createHash('sha256').update(canonical(normalized)).digest('hex')===golden.source_hash&&goldenPreview.hash===golden.preview_hash)
 const generation=globalThis.__organizeProbe('context').generation
 const journal={version:3,conversations:[{id:'organize_roundtrip',mode:'organize',messages:[{id:'user_1',role:'user',content:'合成整理回答',generation},{id:'organizedraft_1',role:'assistant',content:JSON.stringify(missing),generation},{id:'result_1',role:'assistant',content:JSON.stringify(missing),generation,action_id:'original_request'}]}]}
 test('history v3 roundtrips organizer drafts, excluded records and original pending IDs',canonical(readDailyHistory(journal))===canonical(journal))
 test('new host persists history v3 without dropping organizer content',dailyHistoryForHost(journal,3).conversations[0].messages[2].action_id==='original_request')
 for(const version of [1,2]){
  rejects('history v'+version+' downgrade fails closed',()=>dailyHistoryForHost(journal,version))
  rejects('history v'+version+' cannot smuggle organize mode',()=>readDailyHistory({...journal,version}))
 }
 const wrong=clone(journal);wrong.conversations[0].mode='setup';rejects('organizer draft marker cannot appear in a setup conversation',()=>readDailyHistory(wrong))
 test('legacy empty history still reads without inventing organizer records',readDailyHistory({version:1,conversations:[]}).version===2)

 let history={version:2,conversations:[]},features=['history_v2','history_v3','organizer_full'],businessFeature=true
 let next=ask('先整理哪个房间？'),generateHold=null,commitHold=null,queryFailure=false,commitFailure='',intentFailure=false,nativeCancels=0
 const calls=[],business=[],saves=[],instances=[]
 const tick=async()=>{for(let n=0;n<120;n++)await Promise.resolve()}
 const create=(mode='organize')=>{const instance=useDailyAi(mode,{unified:true});instances.push(instance);return instance}
 globalThis.__organizeSupport=()=>({available:true,platform:'windows',message:'',capabilities:{version:2,features:[...features],actions:['capabilities','config.get','config.save','config.select','models.list','chat.generate','chat.cancel','history.load','history.save','history.clear']}})
 globalThis.__organizeNative=async(action,body)=>{
  if(action==='config.get')return {version:1,active_profile_id:profile.id,profiles:[profile]}
  if(action==='history.load')return clone(history)
  if(action==='history.save'){
   const document=readDailyHistory(body.document),pending=document.conversations.flatMap(row=>row.messages.filter(message=>message.action_id&&message.content))
   if(intentFailure&&pending.length)throw Error('synthetic intent save failure')
   history=clone(document);saves.push(clone(document));return clone(document)
  }
  if(action==='history.clear'){history={version:2,conversations:[]};return clone(history)}
  if(action==='chat.cancel'){nativeCancels++;return {request_id:body.request_id,cancelled:true}}
  if(action==='chat.generate'){
   calls.push(clone(body));const answer={request_id:body.request_id,response:response('chat_completions',clone(next))}
   if(generateHold)await new Promise(resolve=>{generateHold.resolve=resolve})
   return answer
  }
  throw Error('Unexpected synthetic native action '+action)
 }
 globalThis.__organizeBusiness=async(path,method,body)=>{
  business.push({path,method,body:clone(body??null)})
  if(path==='/ai/context'){const value=globalThis.__organizeProbe('context');if(!businessFeature)delete value.features;return value}
  if(path==='/ai/actions/preview')return globalThis.__organizeProbe('preview',{body})
  if(path==='/ai/actions/commit'){
   assert.ok(saves.some(document=>document.conversations.some(row=>row.messages.some(message=>message.action_id===body.request_id&&message.content))),'durable intent must precede every business commit')
   if(commitHold)await new Promise(resolve=>{commitHold.resolve=resolve})
   if(commitFailure==='before')throw Error('synthetic request interrupted before business write')
   const receipt=globalThis.__organizeProbe('commit',{body})
   if(commitFailure==='after')throw Error('synthetic response lost after actual commit')
   return receipt
  }
  const match=path.match(/^\/ai\/actions\/([^/?]+)(\/undo|\/cancel|\?generation=([a-f0-9]{32}))?$/)
  if(match){
   if(!match[2]?.startsWith('/')){if(queryFailure)throw Error('synthetic receipt query unavailable');return globalThis.__organizeProbe('action',{id:match[1],generation:match[3]})}
   return globalThis.__organizeProbe(match[2].slice(1),{id:match[1],body})
  }
  throw Error('Unexpected synthetic business route '+path)
 }
 const commits=()=>business.filter(row=>row.path==='/ai/actions/commit')
 const data=()=>globalThis.__organizeProbe('backup').data
 try{
  for(const missing of ['organizer_full','history_v3','business_feature']){
   features=['history_v2','history_v3','organizer_full'].filter(value=>value!==missing);businessFeature=missing!=='business_feature'
   const instance=create();await instance.init();const before=calls.length
   test('missing '+missing+' blocks organizer send and confirmation',!instance.organizerAvailable.value&&!instance.canSend.value&&!await instance.send('不能发送')&&!await instance.confirmSetup()&&calls.length===before)
   instance.dispose()
  }
  features=['history_v2','history_v3','organizer_full'];businessFeature=true
  let page=create();await page.init();const original=data()
  test('actual unified organizer coordinator enables only with matching host and business features',page.organizerAvailable.value&&page.canSend.value&&page.taskMode.value==='organize')
  for(let round=0;round<8;round++){next=ask('合成追问'+round);await page.send(round===0?'EARLIEST_ORGANIZER_ANSWER 房间是合成书房':'合成回答'+round)}
  test('multi-round organizer asks never write household rows',commits().length===0&&JSON.stringify(data())===JSON.stringify(original))
  next=draft(full('_首次'));await page.send('信息已完整，生成本次草稿')
  const latestCall=JSON.stringify(calls.at(-1))
  test('organizer retains earliest answers beyond twelve messages',calls.at(-1).request.body.messages.length>12&&latestCall.includes('EARLIEST_ORGANIZER_ANSWER'))
  test('model context omits existing inventory, personal memo and member identity',calls.every(call=>!JSON.stringify(call).includes('PRIVATE_ITEM_DO_NOT_SEND')&&!JSON.stringify(call).includes('PRIVATE_MEMBER_DO_NOT_SEND')&&!JSON.stringify(call).includes('个人备忘必须保留')))
  test('full draft previews through real PHP without a business commit',page.setupDraft.value.document.items.length===1&&page.setupPreview.value.records.reminders.length===1&&page.setupPreview.value.records.lists.length===1&&page.canConfirmSetup.value&&commits().length===0)
  test('excluded records remain explicit and model success claims are suppressed',page.setupDraft.value.excluded.length===1&&!page.messages.value.some(message=>message.content?.includes('模型声称已保存')))
  const firstRevision=page.setupDraft.value.id
  next=ask('请明确更正后的事项日期');await page.send('事项日期需要更正')
  test('unanswered correction disables the prior visible draft revision',page.setupDraft.value.id===firstRevision&&page.setupDraft.value.needs_revision&&!page.canConfirmSetup.value)
  await page.inspectDraft();test('refreshing a prior draft cannot authorize an unanswered correction',!page.canConfirmSetup.value&&commits().length===0)
  next=draft(full('_更正'));next.document.reminders[0].due_date='2027-03-15';await page.send('改成2027年3月15日')
  const corrected=page.setupDraft.value.id
  test('a complete correction replaces the draft and re-previews all sections',corrected!==firstRevision&&page.setupPreview.value.records.reminders[0].due_date==='2027-03-15'&&page.canConfirmSetup.value)
  next=draft(full('_拒绝'));next.document.reminders[0].note={secret:'must reject'};await page.send('测试无效的更正资料')
  test('a rejected correction preserves previous content while disabling its confirmation',page.setupDraft.value.id===corrected&&!page.canConfirmSetup.value&&!JSON.stringify(history).includes('must reject'))
  next=draft(full('_业务拒绝'));next.document.reminders[0].due_date='2027-02-30';await page.send('测试业务预览拒绝的更正日期')
  test('a real PHP preview rejection never journals an invalid replacement draft',page.setupDraft.value.id===corrected&&!page.canConfirmSetup.value&&!JSON.stringify(history).includes('合成提醒_业务拒绝')&&commits().length===0)
  next=draft(full('_更正'));await page.send('仍按已核对资料整理')
  test('confirming an outdated revision ID performs no commit',!await page.confirmSetup(firstRevision)&&commits().length===0)
  commitHold={};const confirming=page.confirmSetup();await tick()
  test('confirmation stores a version3 original intent before business write',page.pending.value&&history.version===3&&saves.some(document=>document.conversations.some(row=>row.messages.some(message=>message.action_id&&message.content&&JSON.parse(message.content).action==='organize_draft'))))
  test('a busy duplicate confirmation cannot post the batch twice',!await page.confirmSetup()&&commits().length===1&&page.busy.value)
  commitHold.resolve();commitHold=null;await confirming
  const savedId=commits().at(-1).body.request_id,saved=page.receipts.value[savedId].receipt
  test('confirmed save uses version3 organize requests and actual complete receipt',commits().at(-1).body.version===3&&saved.version===3&&saved.mode==='organize'&&saved.summary.items===1&&saved.summary.reminders===1&&saved.summary.lists===1&&saved.summary.list_entries===2&&saved.can_undo)
  test('actual receipt clears pending and the confirmed draft',!page.pending.value&&!page.setupDraft.value&&!page.canConfirmSetup.value)
  test('receipt normalization preserves actual inline list references',readReceipt(saved,savedId,generation).lists[0].entries[0].item_id===saved.item_ids[0])
  const corrupted=[]
  for(const key of ['metadata_ids','item_ids','reminder_ids','list_ids']){const bad=clone(saved);bad[key]=[];corrupted.push([key,bad])}
  let bad=clone(saved);bad.summary.list_entries++;corrupted.push(['entry count',bad])
  bad=clone(saved);bad.lists[0].entries[0].id=0;corrupted.push(['zero entry ID',bad])
  bad=clone(saved);bad.lists[0].entries[1].id=bad.lists[0].entries[0].id;corrupted.push(['duplicate entry ID',bad])
  bad=clone(saved);bad.lists[0].entries[0].list_id=99999;corrupted.push(['wrong list ID',bad])
  bad=clone(saved);bad.lists[0].entries[0].item_id=99999;corrupted.push(['external item ID',bad])
  bad=clone(saved);bad.lists[0].entries[0].item_id=String(saved.item_ids[0]);corrupted.push(['string item ID',bad])
  bad=clone(saved);bad.summary.total_quantity=Infinity;corrupted.push(['infinite total quantity',bad])
  for(const [label,bad] of corrupted)rejects('full receipt rejects '+label,()=>readReceipt(bad,savedId,generation))
  await page.undo(savedId)
  test('full undo deletes own reminders/lists/items while preserving original personal data',page.receipts.value[savedId].receipt.status==='undone'&&JSON.stringify(data())===JSON.stringify(original))
  for(const section of ['reminders','lists']){
   next=draft({format:'household-import',version:1,[section]:section==='reminders'?[{name:'独立事项协调器',due_date:'2027-03-15'}]:[{name:'独立空清单协调器'}]});await page.send('本次只整理'+section)
   test(section+' only coordinator draft permits confirmation without invented items',page.canConfirmSetup.value&&page.setupPreview.value.summary.items===0&&page.setupPreview.value.summary[section]===1)
   await page.confirmSetup();const id=commits().at(-1).body.request_id
   test(section+' only actual receipt preserves zero item counts',page.receipts.value[id].receipt.summary.items===0&&page.receipts.value[id].receipt.summary[section]===1)
   await page.undo(id);test(section+' only undo preserves all original data',JSON.stringify(data())===JSON.stringify(original))
  }
  next=draft(full('_预览变化'));await page.send('补充一批会变化的位置')
  globalThis.__organizeProbe('saveMetadata',{body:{kind:'location',value:'整理位置_预览变化'}})
  const beforeChanged=commits().length
  test('a changed real PHP preview requires a second human confirmation',!await page.confirmSetup()&&commits().length===beforeChanged&&page.canConfirmSetup.value&&page.setupPreview.value.summary.metadata===0)
  test('fresh confirmation saves only after updated preview is reviewed',await page.confirmSetup()&&commits().length===beforeChanged+1)
  next=draft(full('_丢失响应'));await page.send('下一批用于回执恢复');commitFailure='after';queryFailure=true;await page.confirmSetup();const originalId=page.pending.value.id
  test('lost successful response leaves original request pending',!!page.pending.value&&!page.canSend.value&&data().items.some(row=>row.name==='合成杯子_丢失响应'))
  await page.flushHistory();page.dispose();page=create();await page.init()
  test('reopened pending organizer keeps the original ID and blocks new sends',page.pending.value.id===originalId&&!page.canSend.value)
  const postCount=commits().length;commitFailure='';queryFailure=false;await page.retryPending()
  test('recovery queries the original full receipt without a second commit',!page.pending.value&&commits().length===postCount&&page.receipts.value[originalId].receipt.id===originalId)
  next=draft(full('_未写入'));await page.send('下一批请求在写入前中断');commitFailure='before';await page.confirmSetup();const missingId=page.pending.value.id
  await page.flushHistory();page.dispose();page=create();await page.init();commitFailure='';const beforeRetry=commits().length;await page.retryPending()
  test('missing original receipt re-previews and waits for explicit confirmation',page.pending.value.id===missingId&&commits().length===beforeRetry&&page.canConfirmSetup.value)
  globalThis.__organizeProbe('saveMetadata',{body:{kind:'location',value:'整理位置_未写入'}})
  test('changed recovered preview preserves the original pending ID and requires another confirmation',!await page.confirmSetup()&&page.pending.value.id===missingId&&commits().length===beforeRetry&&page.canConfirmSetup.value)
  await page.confirmSetup()
  test('reconfirmed missing action reuses the original request ID exactly once',!page.pending.value&&commits().length===beforeRetry+1&&commits().at(-1).body.request_id===missingId)
  next=draft(full('_取消待定'));await page.send('下一批用于取消尚未写入的请求');commitFailure='before';await page.confirmSetup();const cancelId=page.pending.value.id;commitFailure='';await page.retryPending()
  const beforeCancel=data(),beforeCancelPosts=commits().length
  test('pending organizer cancellation is available after receipt recovery',await page.cancelDraft())
  test('pending cancellation uses cancel3 and preserves all household rows',!page.pending.value&&commits().length===beforeCancelPosts&&JSON.stringify(data())===JSON.stringify(beforeCancel)&&business.some(call=>call.path==='/ai/actions/'+cancelId+'/cancel'&&call.body.version===3&&call.body.mode==='organize'))
  const cancelledBody=commits().find(call=>call.body.request_id===cancelId).body
  rejects('cancelled pending ID rejects a late real business commit',()=>globalThis.__organizeProbe('commit',{body:cancelledBody}))
  next=draft(full('_取消竞争'));await page.send('下一批用于取消前提交已完成的竞争');commitFailure='before';await page.confirmSetup();const raceId=page.pending.value.id;commitFailure='';await page.retryPending()
  const raceBody=commits().find(call=>call.body.request_id===raceId).body
  globalThis.__organizeProbe('commit',{body:{...raceBody,preview_hash:page.setupPreview.value.hash}})
  const raceData=data(),racePosts=commits().length
  test('cancellation race reports the actual committed receipt instead of false cancellation',!await page.cancelDraft()&&!page.pending.value&&page.receipts.value[raceId].receipt.status==='committed'&&JSON.stringify(data())===JSON.stringify(raceData)&&commits().length===racePosts)
  next=draft(full('_持久化失败'));await page.send('下一批用于持久化失败');intentFailure=true;const beforeIntent=commits().length;await page.confirmSetup()
  test('failed durable organizer intent prevents business commit',!!page.pending.value&&commits().length===beforeIntent)
  intentFailure=false;const intentId=page.pending.value.id;await page.retryPending()
  test('intent recovery stages the same original request for confirmation',page.pending.value.id===intentId&&page.canConfirmSetup.value&&commits().length===beforeIntent)
  await page.confirmSetup();test('reconfirmed recovered intent writes using its original ID',!page.pending.value&&commits().at(-1).body.request_id===intentId)
  next=draft(full('_代次'));await page.send('下一批用于数据代次校验');const beforeRestore=commits().length
  globalThis.__organizeProbe('restore',{body:globalThis.__organizeProbe('backup')});await page.refreshContext()
  test('data replacement invalidates an unconfirmed organizer draft',page.setupDraft.value.stale&&!page.canConfirmSetup.value&&!await page.confirmSetup()&&commits().length===beforeRestore)
  await page.newConversation();await page.flushHistory();const beforeStop=data();generateHold={};next=draft(full('_迟到'))
  const sending=page.send('停止这次仍在生成的整理');await tick();page.stop();generateHold.resolve();generateHold=null;await sending
  test('a stopped late provider response creates no draft or business write',nativeCancels>0&&!page.setupDraft.value&&commits().length===beforeRestore&&JSON.stringify(data())===JSON.stringify(beforeStop))
  return count
 }finally{for(const instance of instances)instance.dispose()}
}
