import type {Router} from 'vue-router'
import {isAndroid} from '../platform'

interface NativeBackDetail {
 action:'fallback'|'handled'|'exit'
}
interface AndroidWindow extends Window {
 householdImeVisible?:boolean
}

export function backAndroidPage(router:Router,home:string){
 const path=router.currentRoute.value.path
 const previous=router.options.history.state.back
 if(typeof previous==='string'&&previous.startsWith('/')&&!previous.startsWith('//')&&router.resolve(previous).path!==path){
  router.back()
  return
 }
 void router.replace(path==='/assistant/chat'?'/assistant':home)
}

/** Native system bars own the insets. This tracks the part of the WebView that is visible. */
export function installAndroidInteraction(router:Router,home='/assistant'):()=>void {
 if(!isAndroid)return()=>{}
 const root=document.documentElement
 const host=window as AndroidWindow
 root.classList.add('android-app')
 let baselineHeight=window.innerHeight,baselineWidth=window.innerWidth,frame=0

 function measure(){
  frame=0
  const width=window.innerWidth
  const viewport=window.visualViewport
  const height=Math.round(Math.min(viewport?.height||window.innerHeight,window.innerHeight))
  if(width!==baselineWidth){baselineWidth=width;baselineHeight=window.innerHeight}
  const editing=document.activeElement?.matches('input:not([type=checkbox]):not([type=radio]),textarea,[contenteditable=true]')
  const inferred=!!editing&&baselineHeight-height>80
  const keyboard=typeof host.householdImeVisible==='boolean'?host.householdImeVisible:inferred
  if(!keyboard)baselineHeight=window.innerHeight
  root.style.setProperty('--android-viewport-height',height+'px')
  root.classList.toggle('android-keyboard',keyboard)
  root.classList.toggle('android-compact-height',height<440)
 }
 function measureSoon(){if(!frame)frame=window.requestAnimationFrame(measure)}
 measure()
 window.addEventListener('resize',measureSoon)
 window.addEventListener('household-ime',measureSoon)
 window.visualViewport?.addEventListener('resize',measureSoon)
 document.addEventListener('focusin',measureSoon)
 document.addEventListener('focusout',measureSoon)

 function handleBack(event:Event){
  const native=event as CustomEvent<NativeBackDetail>
  event.preventDefault()
  if(native.detail)native.detail.action='handled'
  const dialogs=document.querySelectorAll<HTMLDialogElement>('dialog[open]')
  const focused=document.activeElement?.closest<HTMLDialogElement>('dialog[open]')
  const dialog=focused||dialogs[dialogs.length-1]
  if(dialog){
   dialog.dispatchEvent(new Event('cancel',{cancelable:true}))
   return
  }
  const path=router.currentRoute.value.path
  if(path==='/settings'){backAndroidPage(router,home);return}
  const overlay=new Event('household-dismiss-overlay',{cancelable:true})
  if(!window.dispatchEvent(overlay))return
  if(path===home){if(native.detail)native.detail.action='exit';return}
  backAndroidPage(router,home)
 }
 window.addEventListener('household-back',handleBack)
 return()=>{
  window.cancelAnimationFrame(frame)
  window.removeEventListener('household-back',handleBack)
  window.removeEventListener('resize',measureSoon)
  window.removeEventListener('household-ime',measureSoon)
  window.visualViewport?.removeEventListener('resize',measureSoon)
  document.removeEventListener('focusin',measureSoon)
  document.removeEventListener('focusout',measureSoon)
  root.classList.remove('android-app','android-keyboard','android-compact-height')
  root.style.removeProperty('--android-viewport-height')
 }
}
