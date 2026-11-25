import type {Directive} from 'vue'

const active = new WeakMap<HTMLElement,Animation>()
const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')

function stop(element:HTMLElement){
 active.get(element)?.cancel()
 active.delete(element)
 element.removeEventListener('pointerdown',interrupt,true)
 element.removeEventListener('keydown',interrupt,true)
 const listener=preferenceChanged.get(element)
 if(listener)reduce.removeListener(listener)
 preferenceChanged.delete(element)
 const hostListener=hostChanged.get(element)
 if(hostListener)window.removeEventListener('household-theme',hostListener)
 hostChanged.delete(element)
}
const preferenceChanged = new WeakMap<HTMLElement,(event:MediaQueryListEvent)=>void>()
const hostChanged = new WeakMap<HTMLElement,()=>void>()
const reduced=()=>reduce.matches||document.documentElement.dataset.reducedMotion==='true'
function interrupt(event:Event){
 if(event.currentTarget instanceof HTMLElement)stop(event.currentTarget)
}

/** Animate the committed view. Input and route state never wait for it. */
export const vStateMotion:Directive<HTMLElement,string> = {
 updated(element,{value,oldValue,modifiers}){
  if(!value||value===oldValue)return
  const opacity=active.has(element)?Number(getComputedStyle(element).opacity):0.9
  if(active.has(element))stop(element)
  if(reduced()||typeof element.animate!=='function')return
  const animation=element.animate([{opacity},{opacity:1}],{
   duration:modifiers.local?160:220,easing:'cubic-bezier(.2,.75,.25,1)'
  })
  active.set(element,animation)
  const onPreference=()=>{if(reduced())stop(element)}
  preferenceChanged.set(element,onPreference)
  hostChanged.set(element,onPreference)
  reduce.addListener(onPreference)
  window.addEventListener('household-theme',onPreference)
  element.addEventListener('pointerdown',interrupt,true)
  element.addEventListener('keydown',interrupt,true)
  animation.onfinish=()=>{if(active.get(element)===animation)stop(element)}
 },
 beforeUnmount(element){if(active.has(element))stop(element)}
}
