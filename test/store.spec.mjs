export default async function checkStore(store) {

const result={dataset:{},textContent:''},checks=[]
const check=(value,label)=>{if(!value)throw Error(label);checks.push('PASS '+label)}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
const snapshot=quantity=>({items:[{id:1,name:'合成旅行杯',quantity,tags:[],custom_values:{}}],metadata:[],reminders:[],lists:[],members:[{id:1,name:'我',joined_at:'2026-01-01'}],current_member_id:1,family_name:'合成家庭',reminder_days:7,demo:false})
const json=(value,tag='"one"')=>new Response(JSON.stringify(value),{status:200,headers:{'Content-Type':'application/json',ETag:tag}})
const originalFetch=window.fetch,originalTimeout=window.setTimeout
let handler, calls=[]
window.fetch=(url,options={})=>{calls.push({url,options});return handler(url,options)}
try {
 handler=async()=>json(snapshot(1))
 await store.load()
 const first=store.state.value
 check(store.ready.value&&!store.loading.value&&first.items[0].quantity===1,'initial read becomes usable and ends its loading state')
 handler=async(_url,options)=>{check(new Headers(options.headers).get('If-None-Match')==='"one"','subsequent reads send the saved ETag');return new Response(null,{status:304})}
 await store.load()
 check(store.state.value===first,'unchanged 304 response preserves snapshot identity')

 let finish
 const before=calls.length
 handler=()=>new Promise(resolve=>{finish=resolve})
 const a=store.load(),b=store.load()
 await tick();check(calls.length===before+1,'overlapping refresh requests share one network read')
 finish(new Response(null,{status:304}));await Promise.all([a,b])
 check(!store.refreshing.value,'shared refresh finishes for both callers')

 let reads=[]
 handler=(url,options)=>options.method==='PUT'?Promise.resolve(json({saved:true})):new Promise(resolve=>reads.push(resolve))
 const old=store.load();await tick()
 await store.api('/items/1','PUT',{quantity:2})
 const newer=store.load();await tick()
 let oldFinished=false;old.then(()=>{oldFinished=true})
 reads[0](json(snapshot(1),'"one"'));await tick()
 check(!oldFinished,'a superseded refresh waits for the newer post-save read')
 reads[1](json(snapshot(2),'"two"'));await Promise.all([old,newer])
 check(store.state.value.items[0].quantity===2&&reads.length===2,'a stale response cannot overwrite a successful change or trigger a redundant third read')

 // A transport can complete out of order even after cancellation was requested.
 reads=[]
 const stale=store.load();await tick()
 await store.api('/items/1','PUT',{quantity:3})
 const fresh=store.load();await tick()
 reads[1](json(snapshot(3),'"three"'));await fresh
 reads[0](json(snapshot(2),'"two"'));await stale
 check(store.state.value.items[0].quantity===3&&reads.length===2,'newer data remains when the old response arrives last')

 const saved=store.state.value
 handler=async()=>new Response(JSON.stringify({error:'测试中的临时断开'}),{status:503})
 await store.refreshState()
 check(store.ready.value&&store.state.value===saved&&store.loadError.value.includes('临时断开'),'background failure keeps usable cached data and reports the problem')
 handler=async()=>new Response(null,{status:304})
 await store.load()
 check(store.loadError.value===''&&store.state.value===saved,'successful retry clears the error without replacing unchanged data')

 handler=()=>{throw new TypeError('simulated synchronous connection failure')}
 await store.load()
 check(!store.refreshing.value&&!store.loading.value&&store.loadError.value.includes('本机服务'),'synchronous network failure does not leave refresh permanently busy')

 handler=async()=>new Response('<html>not a JSON result</html>',{status:200})
 let rejected=false
 try{await store.api('/items/1','PUT',{quantity:4})}catch(error){rejected=String(error).includes('无法识别')}
 check(rejected&&store.pendingWrites.value===0,'malformed success response cannot be reported as a saved mutation')
 await store.load()
 check(store.state.value===saved&&store.loadError.value,'invalid state payload cannot replace the last usable snapshot')

 let finishWrite
 handler=(_url,options)=>options.method==='PUT'?new Promise(resolve=>{finishWrite=resolve}):Promise.resolve(new Response(null,{status:304}))
 const writing=store.api('/items/1','PUT',{quantity:4});const count=calls.length
 await store.refreshState()
 check(store.pendingWrites.value===1&&calls.length===count,'periodic refresh does not queue a read while a save is pending')
 finishWrite(json({saved:true}));await writing
 handler=async()=>json(snapshot(4),'"four"');await store.load()
 check(store.state.value.items[0].quantity===4&&!store.refreshing.value,'post-save refresh applies the final quantity')

 // Read-only POST tools may overlap a real state read without marking it stale.
 for(const [index,path] of ['/ai/query','/ai/actions/preview'].entries()){
  let finishTool,finishRead,readCount=0
  handler=(_url,options)=>options.method==='POST'?new Promise(resolve=>{finishTool=resolve}):new Promise(resolve=>{readCount++;finishRead=resolve})
  const tool=store.api(path,'POST',{}),duringTool=store.refreshState()
  await tick()
  check(store.pendingWrites.value===0&&readCount===1,'read-only '+path+' allows background state reads')
  finishTool(json({ok:true}));await tool
  finishRead(json(snapshot(5+index),'"readonly-'+index+'"'));await duringTool
  check(store.state.value.items[0].quantity===5+index&&readCount===1,'read-only '+path+' completion preserves the in-flight state response')
 }

 // Native snapshot replacement is not an api() mutation.
 reads=[]
 handler=()=>new Promise(resolve=>reads.push(resolve))
 const beforeNative=store.load();await tick()
 const afterNative=store.reloadAfterExternalChange();await tick()
 reads[1](json(snapshot(9),'"native-nine"'));await afterNative
 reads[0](json(snapshot(4),'"four"'));await beforeNative
 check(store.state.value.items[0].quantity===9&&reads.length===2,'native snapshot replacement supersedes a previously running refresh')

 const originalTimeout=window.setTimeout
 window.setTimeout=(callback,delay,...args)=>originalTimeout(callback,delay===15000?10:delay,...args)
 handler=(_url,options)=>new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new DOMException('aborted','AbortError'))))
 await store.load();window.setTimeout=originalTimeout
 check(store.loadError.value.includes('时间较长')&&!store.refreshing.value&&store.ready.value,'a stalled read times out visibly while keeping cached data')
 result.dataset.status='passed';result.textContent=checks.join('\n')+'\n'+checks.length+' state-refresh checks passed.'
}catch(error){result.dataset.status='failed';result.textContent=checks.join('\n')+'\nFAIL '+(error.stack||error)}

window.fetch=originalFetch;window.setTimeout=originalTimeout
if(result.dataset.status!=='passed')throw Error(result.textContent)
return checks

}
