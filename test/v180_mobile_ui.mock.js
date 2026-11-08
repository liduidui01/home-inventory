// Synthetic native adapter; household requests use the disposable PHP fixture only.
(() => {
 const originalFetch=window.fetch.bind(window)
 window.androidBridge={}
 const mock=window.__mobileMock={holdWrite:false,releaseWrite:null}
 window.Capacitor={PluginHeaders:[
  {name:'Household',methods:['request','getLaunchRoute','notifications','sync','saveFile'].map(name=>({name,rtype:'promise'}))},
  {name:'HouseholdAi',methods:[{name:'invoke',rtype:'promise'}]}
 ],nativePromise:async(plugin,method,options)=>{
  if(plugin==='HouseholdAi')return {content:await window.householdAi.invoke(JSON.stringify(options))}
  if(plugin!=='Household')throw Error('Unknown fixture plugin')
  if(method==='getLaunchRoute')return {}
  if(method==='notifications')return {enabled:false,permission:'prompt',exact:false}
  if(method==='sync')return {content:JSON.stringify({paired:false,devices:[]})}
  if(method==='saveFile')return {saved:false}
  if(method!=='request')throw Error('Unknown fixture method')
  if(mock.holdWrite&&options.method!=='GET'){await new Promise(resolve=>{mock.releaseWrite=resolve});return {status:503,content:JSON.stringify({error:'合成测试：未提交数据库'})}}
  const r=await originalFetch('/api/v1'+options.path,{method:options.method,headers:{'Content-Type':'application/json'},body:options.body===undefined?undefined:JSON.stringify(options.body)})
  return {status:r.status,content:await r.text(),etag:r.headers.get('ETag')||undefined}
 }}
})()
