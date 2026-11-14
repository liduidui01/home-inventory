// TEST ONLY: Capacitor plugin boundaries emulated in Chrome; household data stays on disposable PHP.
// Load after v182_organizer_ui.mock.js so its synthetic AI/history adapter and network guard remain active.
(() => {
 const forward=window.fetch.bind(window)
 history.replaceState(null,'','/__v182_android_shell_mock#/assistant')
 window.androidBridge={}
 const fixture=window.__androidShellMock={kind:'synthetic Android-shell layout; not emulator or native validation',requests:[]}
 window.Capacitor={PluginHeaders:[
  {name:'Household',methods:['request','getLaunchRoute','notifications','sync','saveFile'].map(name=>({name,rtype:'promise'}))},
  {name:'HouseholdAi',methods:[{name:'invoke',rtype:'promise'}]}
 ],nativePromise:async(plugin,method,options)=>{
  if(plugin==='HouseholdAi')return {content:await window.householdAi.invoke(JSON.stringify(options))}
  if(plugin!=='Household')throw Error('Unexpected synthetic Android plugin')
  if(method==='getLaunchRoute')return {}
  if(method==='notifications')return {enabled:false,permission:'prompt',exact:false}
  if(method==='sync')return {content:JSON.stringify({paired:false,devices:[]})}
  if(method==='saveFile')return {saved:false}
  if(method!=='request')throw Error('Unexpected synthetic Android method')
  fixture.requests.push({path:options.path,method:options.method})
  const response=await forward('/api/v1'+options.path,{method:options.method,headers:{'Content-Type':'application/json'},body:options.body===undefined?undefined:JSON.stringify(options.body)})
  return {status:response.status,content:await response.text(),etag:response.headers.get('ETag')||undefined}
 }}
})()
