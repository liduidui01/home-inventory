import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

const require=createRequire(new URL('../web/package.json',import.meta.url))
const {buildSync}=require('esbuild')
function source(entry){
 const {outputFiles}=buildSync({entryPoints:[fileURLToPath(new URL(entry,import.meta.url))],bundle:true,write:false,format:'esm'})
 return import('data:text/javascript;base64,'+Buffer.from(outputFiles[0].text).toString('base64'))
}
const {createActivityClock,readActivity,recentInterval,fullInterval}=await source('../web/src/ai/active-usage.ts')
const {insightContext,fallbackQuestions}=await source('../web/src/ai/insight-data.ts')
const item=(id,extra={})=>({
 id,name:'合成物品'+id,location:'厨房',category:'用品',quantity:1,unit:'个',purchased_date:null,
 due_date:null,low_stock:false,days_left:null,attention:false,archived_at:null,
 updated_at:String(id).padStart(5,'0'),note:'PRIVATE_NOTE',photo_hash:'PRIVATE_PHOTO',...extra,
})
const snapshot={
 items:[
  item(1,{name:'旧衣服',category:'衣物',quantity:7,unit:'件'}),
  item(2,{name:'旧临期食品',category:'食品',quantity:2,unit:'包',days_left:3,attention:true,due_date:'2026-11-22'}),
  ...Array.from({length:62},(_,n)=>item(n+3)),item(999,{archived_at:'2026-11-19'}),
 ],
 reminders:[],lists:[],
}

test('recent projection considers only 20 ordered active records and omits sensitive columns',()=>{
 const recent=insightContext('recent',snapshot,'2026-11-19','最近在厨房补货')
 assert.equal(recent.scope,'recent')
 assert.equal(recent.inventory.length,20)
 assert.equal(recent.inventory[0].id,64)
 assert.equal(recent.inventory.at(-1).id,45)
 assert.equal(recent.recent_topic,'最近在厨房补货')
 assert.ok(!JSON.stringify(recent).includes('PRIVATE_'))
})
test('full projection includes old expired inventory and aggregates all matching units',()=>{
 const full=insightContext('full',snapshot,'2026-11-19','')
 assert.equal(full.totals.records,64)
 assert.equal(full.totals.food.records,1)
 assert.deepEqual(full.totals.clothing.by_unit,[{unit:'件',quantity:7}])
 assert.deepEqual(full.totals.food.by_unit,[{unit:'包',quantity:2}])
 assert.ok(full.inventory.some(row=>row.id===2))
 assert.ok(!full.inventory.some(row=>row.id===999))
 assert.ok(!JSON.stringify(full).includes('PRIVATE_'))
})
test('fallback questions are always three and adapt to available facts',()=>{
 const full=fallbackQuestions({items:[item(3,{category:'衣物'}),item(4,{attention:true}),item(5,{category:'食品',purchased_date:'2026-11-19'})],reminders:[]})
 assert.equal(full.length,3)
 for(const topic of ['到期','食物','衣物'])assert.ok(full.some(row=>row.includes(topic)))
 assert.equal(new Set(fallbackQuestions({items:[],reminders:[]})).size,3)
})
test('clock pauses for inactivity, hidden apps and delayed ticks',()=>{
 const clock=createActivityClock()
 clock.advance(0,true,true)
 for(let t=5000;t<=360_000;t+=5000)clock.advance(t,true)
 assert.equal(clock.progress.elapsed,300_000)
 clock.advance(600_000,false)
 clock.advance(900_000,true)
 clock.advance(905_000,true)
 assert.equal(clock.progress.elapsed,305_000)
})
test('after restart full threshold takes priority, then recent waits for a changed context and cooldown',()=>{
 const saved=readActivity({elapsed:fullInterval-5000,lastAutomatic:0,fullBucket:0,recentKey:'old'})
 const clock=createActivityClock(saved)
 clock.advance(0,true)
 clock.advance(5000,true)
 assert.equal(clock.due(false,false,false),null)
 assert.equal(clock.due(true,true,false),'recent')
 assert.equal(clock.due(false,true,false),'recent')
 assert.equal(clock.due(true,true),'full')
 clock.dispatched('full','new')
 assert.equal(clock.due(false,false),null)
 assert.equal(clock.due(false,true),null)
 for(let t=10000;t<=recentInterval+5000;t+=5000)clock.advance(t,true,true)
 assert.equal(clock.due(false,false),null)
 assert.equal(clock.due(false,true),'recent')
})
