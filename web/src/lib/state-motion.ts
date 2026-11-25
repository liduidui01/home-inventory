import type {Directive} from 'vue'

const root=document.documentElement
const preference=window.matchMedia('(prefers-reduced-motion: reduce)')
const active=new Map<HTMLElement,Animation>()
let timings:{local:number;page:number;easing:string}|undefined

function motionTimings(){
 if(timings)return timings
 const style=getComputedStyle(root)
 timings={
  local:parseFloat(style.getPropertyValue('--motion-fast')),
  page:parseFloat(style.getPropertyValue('--motion-local')),
  easing:style.getPropertyValue('--motion-ease').trim()
 }
 return timings
}

function forget(element:HTMLElement){
 if(!active.delete(element))return
 element.removeEventListener('pointerdown',interrupt,true)
 element.removeEventListener('keydown',interrupt,true)
}
function stop(element:HTMLElement){
 const animation=active.get(element)
 forget(element)
 animation?.cancel()
}
function interrupt(event:Event){
 if(event.currentTarget instanceof HTMLElement)stop(event.currentTarget)
}
function reduced(){return preference.matches||!!(window as Window&{householdReduceMotion?:boolean}).householdReduceMotion}
function syncPreference(){
 if(reduced())for(const element of active.keys())stop(element)
}
preference.addListener(syncPreference)
window.addEventListener('household-theme',syncPreference)

type MotionValue=string|number|boolean|null|undefined
/** Signal a committed state without deferring the UI, replacing focus, or animating layout. */
export const vStateMotion:Directive<HTMLElement,MotionValue>={
 updated(element,{value,oldValue,modifiers}){
  if(value===oldValue||value==null||oldValue==null||reduced()||!element.animate)return
  const running=active.has(element)
  const opacity=running ? Number(getComputedStyle(element).opacity) : (modifiers.subtle ? .82 : .62)
  stop(element)
  const {local,page,easing}=motionTimings()
  const animation=element.animate([{opacity},{opacity:1}],{duration:modifiers.local?local:page,easing})
  active.set(element,animation)
  element.addEventListener('pointerdown',interrupt,true)
  element.addEventListener('keydown',interrupt,true)
  animation.onfinish=()=>{if(active.get(element)===animation)forget(element)}
 },
 beforeUnmount:stop
}
