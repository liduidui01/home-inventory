import type {Router} from 'vue-router'
import {isAndroid} from '../platform'

interface NativeBackDetail {
 action:'fallback'|'handled'|'exit'
}
interface AndroidWindow extends Window {
 householdImeVisible?:boolean
}

const androidSheets:HTMLDialogElement[]=[]
const displayTextEvents=['selectstart','contextmenu','dragstart']
let backgroundTop=0

function suppressDisplayTextGesture(event:Event){
 const target=event.target instanceof Element?event.target:event.target instanceof Node?event.target.parentElement:null
 if(!target||target.closest('input,textarea,[data-android-selectable]'))return
 if(target instanceof HTMLElement&&target.isContentEditable)return
 event.preventDefault()
}

export function openAndroidSheet(sheet:HTMLDialogElement){
 if(!androidSheets.length){
  backgroundTop=window.scrollY
  document.documentElement.classList.add('android-sheet-open')
 }
 // A successor takes over immediately even when a previous sheet is visually leaving.
 document.querySelectorAll('.android-sheet:not([open])[inert]').forEach(element=>element.setAttribute('data-panel-covered',''))
 androidSheets.push(sheet)
 sheet.showModal()
}

export function closeAndroidSheet(sheet:HTMLDialogElement){
 if(androidSheets.length>1)sheet.setAttribute('data-panel-covered','')
 sheet.close()
 const index=androidSheets.indexOf(sheet)
 if(index===-1)return
 androidSheets.splice(index,1)
 if(!androidSheets.length){
  document.documentElement.classList.remove('android-sheet-open')
  window.scrollTo(0,backgroundTop)
 }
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
 let lastHeight=-1,lastInset=-1
 let validationField:HTMLInputElement|HTMLTextAreaElement|undefined,validationHint:HTMLElement|undefined,submitted=false

 function removeValidation(){
  if(validationField){
   const remaining=validationField.getAttribute('aria-describedby')?.split(' ').filter(value=>value!=='android-validation-hint').join(' ')
   if(remaining)validationField.setAttribute('aria-describedby',remaining)
   else validationField.removeAttribute('aria-describedby')
   validationField.removeAttribute('aria-invalid')
  }
  validationHint?.remove();validationHint=undefined;validationField=undefined
 }
 function showValidation(event:Event){
  const field=event.target
  if(!(field instanceof HTMLInputElement||field instanceof HTMLTextAreaElement))return
  event.preventDefault()
  if(submitted)return
  submitted=true;void Promise.resolve().then(()=>{submitted=false})
  removeValidation();validationField=field
  validationHint=document.createElement('span')
  validationHint.className='android-validation-hint';validationHint.id='android-validation-hint';validationHint.setAttribute('role','alert')
  validationHint.textContent=field.validity.valueMissing?'请填写此项。':field.type==='url'?'请输入完整的网址。':field.type==='number'?'请填写有效范围内的数字。':'请检查填写的内容。'
  field.setAttribute('aria-invalid','true')
  field.setAttribute('aria-describedby',[field.getAttribute('aria-describedby'),validationHint.id].filter(Boolean).join(' '))
  field.insertAdjacentElement('afterend',validationHint)
  window.requestAnimationFrame(()=>{if(validationField===field&&field.isConnected)field.focus()})
 }
 function clearValidation(event:Event){if(event.target===validationField)removeValidation()}
 const stopValidation=router.afterEach(removeValidation)

 function measure(){
  frame=0
  const width=window.innerWidth
  const viewport=window.visualViewport
  const top=Math.max(0,Math.round(viewport?.offsetTop||0))
  const height=Math.round(Math.min(viewport?.height||window.innerHeight,window.innerHeight))
  if(width!==baselineWidth){baselineWidth=width;baselineHeight=window.innerHeight}
  const editing=document.activeElement?.matches('input:not([type=checkbox]):not([type=radio]),textarea,[contenteditable=true]')
  const inferred=!!editing&&baselineHeight-height>80
  const keyboard=typeof host.householdImeVisible==='boolean'?host.householdImeVisible:inferred
  if(!keyboard)baselineHeight=window.innerHeight
  const inset=Math.max(0,window.innerHeight-top-height)
  if(height!==lastHeight){lastHeight=height;root.style.setProperty('--android-viewport-height',height+'px')}
  if(inset!==lastInset){lastInset=inset;root.style.setProperty('--android-viewport-bottom-inset',inset+'px')}
  root.classList.toggle('android-keyboard',keyboard)
  root.classList.toggle('android-compact-height',height<440)
 }
 function measureSoon(){if(!frame)frame=window.requestAnimationFrame(measure)}
 measure()
 window.addEventListener('resize',measureSoon)
 window.addEventListener('household-ime',measureSoon)
 window.visualViewport?.addEventListener('resize',measureSoon)
 window.visualViewport?.addEventListener('scroll',measureSoon)
 document.addEventListener('focusin',measureSoon)
 document.addEventListener('focusout',measureSoon)
 document.addEventListener('invalid',showValidation,true)
 document.addEventListener('input',clearValidation)
 document.addEventListener('change',clearValidation)
 displayTextEvents.forEach(name=>document.addEventListener(name,suppressDisplayTextGesture,true))

 function handleBack(event:Event){
  const native=event as CustomEvent<NativeBackDetail>
  event.preventDefault()
  if(native.detail)native.detail.action='handled'
  const dialogs=document.querySelectorAll<HTMLDialogElement>('dialog[open]')
  const focused=document.activeElement?.closest<HTMLDialogElement>('dialog[open]')
  const dialog=androidSheets[androidSheets.length-1]||focused||dialogs[dialogs.length-1]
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
  window.visualViewport?.removeEventListener('scroll',measureSoon)
  document.removeEventListener('focusin',measureSoon)
  document.removeEventListener('focusout',measureSoon)
  document.removeEventListener('invalid',showValidation,true)
  document.removeEventListener('input',clearValidation)
  document.removeEventListener('change',clearValidation)
  displayTextEvents.forEach(name=>document.removeEventListener(name,suppressDisplayTextGesture,true))
  stopValidation();removeValidation()
  root.classList.remove('android-app','android-keyboard','android-compact-height','android-sheet-open')
  root.style.removeProperty('--android-viewport-height')
  root.style.removeProperty('--android-viewport-bottom-inset')
 }
}
