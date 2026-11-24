const idleLimit=5*60_000
const maxTickGap=15_000
export const recentInterval=15*60_000
export const fullInterval=60*60_000

export interface ActivityProgress {elapsed:number;lastAutomatic:number|null;fullBucket:number;recentKey:string}
const initial=():ActivityProgress=>({elapsed:0,lastAutomatic:null,fullBucket:0,recentKey:''})

export function createActivityClock(saved:ActivityProgress=initial(),now=0){
 const progress={...saved}
 let last=now,lastInteraction=now,active=false
 return {
  progress,
  advance(time:number,visible:boolean,interaction=false){
   const gap=time-last
   // Discard suspended/throttled time rather than filling in the missing ticks.
   if(active&&gap>=0&&gap<=maxTickGap)progress.elapsed+=Math.max(0,Math.min(time,lastInteraction+idleLimit)-last)
   if(interaction||visible&&!active)lastInteraction=time
   last=time
   active=visible
  },
  due(startup:boolean,changed:boolean,includeFull=true){
   if(includeFull&&Math.floor(progress.elapsed/fullInterval)>progress.fullBucket)return 'full'
   if(startup||changed&&(progress.lastAutomatic===null||progress.elapsed-progress.lastAutomatic>=recentInterval))return 'recent'
   return null
  },
  dispatched(scope:'recent'|'full',recentKey:string){
   progress.lastAutomatic=progress.elapsed
   progress.recentKey=recentKey
   if(scope==='full')progress.fullBucket=Math.floor(progress.elapsed/fullInterval)
  },
 }
}

export function readActivity(raw:unknown):ActivityProgress{
 const saved=raw as ActivityProgress|undefined
 if(saved&&Number.isFinite(saved.elapsed)&&saved.elapsed>=0&&Number.isInteger(saved.fullBucket)&&saved.fullBucket>=0&&saved.fullBucket<=Math.floor(saved.elapsed/fullInterval)&&
  (saved.lastAutomatic===null||Number.isFinite(saved.lastAutomatic)&&saved.lastAutomatic>=0&&saved.lastAutomatic<=saved.elapsed)&&typeof saved.recentKey==='string')return {...saved}
 return initial()
}

export function trackActivity(saved:ActivityProgress,enabled:()=>boolean,checkpoint:(progress:ActivityProgress)=>void){
 const clock=createActivityClock(saved,performance.now())
 let lastSaved=JSON.stringify(saved),ticks=0,hostPaused=false
 const save=()=>{
  const next=JSON.stringify(clock.progress)
  if(next===lastSaved)return
  lastSaved=next
  checkpoint({...clock.progress})
 }
 const tick=(interaction=false,paused=false)=>clock.advance(performance.now(),!paused&&!hostPaused&&enabled()&&!document.hidden&&document.hasFocus(),interaction)
 const input=()=>tick(true)
 const focus=()=>tick(true)
 const pause=()=>{tick(false,true);save()}
 const hostPause=()=>{hostPaused=true;pause()}
 const hostResume=()=>{hostPaused=false;focus()}
 const visibility=()=>{if(document.hidden)pause();else focus()}
 const inputEvents=['pointerdown','keydown','wheel','touchstart'] as const
 for(const event of inputEvents)window.addEventListener(event,input,{passive:true})
 window.addEventListener('focus',focus)
 window.addEventListener('blur',pause)
 window.addEventListener('pagehide',pause)
 window.addEventListener('household-ai-paused',hostPause)
 window.addEventListener('household-ai-resumed',hostResume)
 document.addEventListener('visibilitychange',visibility)
 const timer=setInterval(()=>{tick();if(++ticks%3===0)save()},5000)
 tick(true)
 return {clock,save,stop(){
  pause()
  clearInterval(timer)
  for(const event of inputEvents)window.removeEventListener(event,input)
  window.removeEventListener('focus',focus)
  window.removeEventListener('blur',pause)
  window.removeEventListener('pagehide',pause)
  window.removeEventListener('household-ai-paused',hostPause)
  window.removeEventListener('household-ai-resumed',hostResume)
  document.removeEventListener('visibilitychange',visibility)
 }}
}
