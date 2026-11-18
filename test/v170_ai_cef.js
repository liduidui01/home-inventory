// Runs in the real product DesktopWindow, not a mocked browser bridge.
(async()=>{
 const result=window.__desktopResult={done:false,checks:[],error:''}
 const check=(ok,label)=>{if(!ok)throw Error(label);result.checks.push(label)}
 const sleep=ms=>new Promise(r=>setTimeout(r,ms))
 const wait=async fn=>{for(let i=0;i<200;i++){if(fn())return;await sleep(50)}throw Error('UI wait timed out')}
 const button=text=>[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===text)
 const field=(name,value)=>{const el=document.querySelector(`[name="${name}"]`);if(!el)throw Error('Missing '+name);el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))}
 let serial=0
 const command=(action,body,onEvent)=>new Promise((resolve,reject)=>{
  const id='probe_'+(++serial),timer=setTimeout(()=>{window.removeEventListener('household-ai-response',receive);reject(Error('Native timeout '+action))},5000)
  const receive=e=>{if(e.detail?.id!==id)return;if(e.detail.event){onEvent?.(e.detail.event);return}if(typeof e.detail.reply!=='string')return;clearTimeout(timer);window.removeEventListener('household-ai-response',receive);resolve(JSON.parse(e.detail.reply))}
  window.addEventListener('household-ai-response',receive)
  CefSharp.PostMessage(JSON.stringify({channel:'household-ai-v1',id,request:JSON.stringify({action,body})}))
 })
 try{
  await wait(()=>document.querySelector('[data-section="ai"]'))
  document.querySelector('[data-section="ai"]').click()
  await wait(()=>button('添加连接')&&!button('添加连接').disabled)
  const backup=async()=>{const r=await fetch('/api/v1/backup');if(!r.ok)throw Error('backup failed');return (await r.json()).data}
  const before=JSON.stringify(await backup())
  check(typeof CefSharp.PostMessage==='function','real CEF PostMessage is available')
  const cap=await command('capabilities');check(cap.ok&&cap.data.version===2&&cap.data.actions.includes('config.select')&&['streaming','timing','chat_selection','history_v2','relay_v3','anthropic_messages','auth_modes','codex_models'].every(feature=>cap.data.features.includes(feature))&&cap.data.stream_events.length===5,'native capabilities and v3 relay/model-selection/history-v2 support reach the main frame')
  const phase=new URL(location.href).searchParams.get('phase')
  if(phase==='first'){
   check((await command('config.get')).data.profiles.length===0,'first run begins with empty native configuration')
   button('添加连接').click();await wait(()=>document.querySelector('[name="ai-name"]'))
   check(['gptch-gpt','gptch-deepseek','gptch-claude','hx-chat','hx-gpt','hx-claude','hx-antigravity'].every(id=>[...document.querySelector('[name="ai-provider"]').options].some(option=>option.value===id)),'actual Vue form offers Cherry DeepSeek, both HX interfaces and the other relay presets')
   field('ai-name','Windows 合成连接');field('ai-provider','custom');field('ai-protocol','responses');field('ai-base-url','https://example.invalid/v1');field('ai-model','gpt-5.5');field('ai-key-action','replace')
   await wait(()=>document.querySelector('[name="ai-api-key"]'));field('ai-api-key','synthetic-cef-key-only')
   document.querySelector('.ai-config-form').requestSubmit()
   await wait(()=>document.querySelector('.ai-connection-settings').innerText.includes('AI 连接配置已保存'))
   check(!document.querySelector('[name="ai-api-key"]')&&document.querySelector('[name="ai-key-action"]').value==='keep'&&
    !document.querySelector('.ai-connection-settings').textContent.includes('synthetic-cef-key-only'),'actual Vue form saves native key without displaying it')
   const generationResponse=await fetch('/api/v1/ai/context');if(!generationResponse.ok)throw Error('AI context failed')
   const generation=(await generationResponse.json()).generation
   const setupDraft={version:1,action:'setup_draft',reply:'',document:{format:'household-import',version:1,metadata:['CEF单间','CEF单间 / 置物架','CEF单间 / 置物架 / 第1层','CEF单间 / 置物架 / 第2层'].map(value=>({kind:'location',value})),items:[]}}
   const documentValue={version:1,conversations:[{id:'cef_chat',mode:'daily',messages:[{id:'user_1',role:'user',content:'合成聊天\n仅保存在本机。'}]},{id:'cef_setup',mode:'setup',messages:[{id:'setupdraft_cef',role:'assistant',content:JSON.stringify(setupDraft),generation}]}]}
   check((await command('history.save',{document:documentValue})).ok,'chat history saves through real CEF bridge')
  }else{
   await wait(()=>document.querySelector('[name="ai-model"]'))
   check(document.querySelector('[name="ai-model"]').value==='gpt-5.5','native configuration is restored after closing and reopening CEF')
   check((await command('history.load')).data.conversations[0].messages[0].content==='合成聊天\n仅保存在本机。','encrypted chat history survives process restart')
  }
  const config=await command('config.get')
  check(config.ok&&config.data.version===3&&config.data.profiles[0].auth_type==='bearer'&&config.data.profiles[0].model_catalog_mode==='standard','actual CEF saves and restores explicit relay v3 modes')
  check(config.ok&&config.data.profiles[0].has_key&&!JSON.stringify(config).includes('synthetic-cef-key-only')&&!JSON.stringify(config).includes('secret_ref'),'configuration replies expose neither key nor storage reference')
  const progress=[]
  const rejected=await command('chat.generate',{profile_id:config.data.profiles[0].id,request_id:'cef_stream_validation',purpose:'answer',request:{path:'/responses',body:{model:'wrong-model-never-sent',instructions:'synthetic',input:[],store:false,stream:true}}},event=>progress.push(event))
  check(!rejected.ok&&rejected.error.code==='invalid_configuration','real CEF rejects mismatched streaming model before any provider request')
  check(progress.length===2&&progress[0].type==='start'&&progress[1].type==='error'&&progress.every((e,i)=>e.seq===i+1&&e.request_id==='cef_stream_validation'),'real CEF carries ordered progress and a separate final RPC reply')
  check(!JSON.stringify(progress).includes('synthetic-cef-key-only')&&!progress.some(e=>e.type==='delta'),'invalid answer request emits no text or credential payload')
  check((await command('models.list',{profile_id:'missing'})).error.code==='invalid_configuration','native errors reach renderer as safe fixed codes')
  check((await command('chat.cancel',{request_id:'not_running'})).data.cancelled===false,'native cancellation handles an absent request')
  const childResults=[];const messages=e=>{if(e.data?.aiFrameProbe)childResults.push(e.data)};window.addEventListener('message',messages)
  for(const host of [location.hostname,location.hostname==='127.0.0.1'?'localhost':'127.0.0.1']){
   const url=new URL('/__ai_frame.html',location.href);url.hostname=host
   const iframe=document.createElement('iframe');iframe.src=url.href;document.body.append(iframe)
  }
  await wait(()=>childResults.length===2)
  for(const child of childResults){check(child.postMessageAvailable,'subframe has a native transport to exercise authorization');check(!child.received,'native AI rejects '+(child.origin===location.origin?'same-origin':'cross-origin')+' subframe requests')}
  window.removeEventListener('message',messages)
  check(JSON.stringify((await command('config.get')).data)===JSON.stringify(config.data),'rejected subframes cannot overwrite native configuration')
  document.querySelector('.main-nav a[href="/assistant"]').click()
  await wait(()=>document.querySelector('.ai-daily-page [name="ai-message"]')&&!document.querySelector('.ai-daily-page [name="ai-message"]').disabled)
  const dailyHistory=[...document.querySelectorAll('.ai-history-list button')].find(node=>node.querySelector('small')?.textContent==='登记物品')
  check(!!dailyHistory,'unified assistant includes the saved daily conversation')
  dailyHistory.click();await wait(()=>!document.querySelector('.ai-setup-page')&&document.querySelector('.ai-message[data-role="user"]')?.textContent.includes('合成聊天'))
  check(document.querySelector('.ai-model-toggle>span>span')?.textContent==='gpt-5.5','assistant reads the exact selected model through the real native bridge')
  check(document.querySelector('.ai-message[data-role="user"]')?.textContent.includes('合成聊天'),'daily page reads encrypted native history without replaying any purchase')
  check(!document.querySelector('.ai-receipt')&&!document.querySelector('.ai-daily-page').textContent.includes('synthetic-cef-key-only'),'opening daily chat invents no registration receipt and exposes no key')
  const setupHistory=[...document.querySelectorAll('.ai-history-list button')].find(node=>node.querySelector('small')?.textContent==='整理房间')
  check(!!setupHistory,'unified assistant includes the saved initialization conversation')
  if(setupHistory){
   setupHistory.click()
   await wait(()=>document.querySelectorAll('[data-setup-path]').length===4&&button('确认新增')&&!button('确认新增').disabled)
   check(document.querySelector('.ai-setup-page')&&document.querySelector('[data-setup-path="CEF单间 / 置物架 / 第2层"]'),'real CEF renders a saved encrypted initialization draft with full location paths')
   check(!document.querySelector('.ai-receipt')&&!document.querySelector('.ai-message-text')?.textContent.includes('household-import'),'initialization draft stays hidden raw data and creates no false receipt')
   check((await backup()).metadata.every(row=>!row.value.startsWith('CEF单间')),'opening or reopening the initialization draft never writes without confirmation')
  }
  check(JSON.stringify(await backup())===before,'AI configuration and history leave all household backup tables unchanged')
 }catch(error){result.error=String(error.stack||error)}finally{result.done=true}
})()
