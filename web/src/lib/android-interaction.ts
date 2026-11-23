import type { Router } from 'vue-router'
import { isAndroid } from '../platform'

interface NativeBackDetail {
  action: 'fallback' | 'handled' | 'exit'
}

/** One native back press dismisses a dialog, navigates, or backgrounds the app. */
export function installAndroidInteraction(router: Router, home = '/assistant'): () => void {
  if (!isAndroid) return () => {}
  const root=document.documentElement
  root.classList.add('android-app')
  let baselineHeight=window.innerHeight,baselineWidth=window.innerWidth
  const updateViewport=()=>{
    const viewport=window.visualViewport,height=Math.round(Math.min(viewport?.height||window.innerHeight,window.innerHeight))
    if(Math.abs(window.innerWidth-baselineWidth)>80){baselineWidth=window.innerWidth;baselineHeight=window.innerHeight}
    baselineHeight=Math.max(baselineHeight,window.innerHeight)
    const editing=document.activeElement?.matches('input:not([type=checkbox]):not([type=radio]),textarea,[contenteditable=true]')
    root.style.setProperty('--android-viewport-height',height+'px')
    root.classList.toggle('android-keyboard',!!editing&&baselineHeight-height>140)
  }
  updateViewport()
  window.addEventListener('resize',updateViewport)
  window.visualViewport?.addEventListener('resize',updateViewport)
  document.addEventListener('focusin',updateViewport)
  document.addEventListener('focusout',updateViewport)

  const handleBack = (event: Event) => {
    const nativeEvent = event as CustomEvent<NativeBackDetail>
    // Mark the native request synchronously; router navigation itself is async.
    event.preventDefault()
    if (nativeEvent.detail) nativeEvent.detail.action = 'handled'

    const dialogs = document.querySelectorAll<HTMLDialogElement>('dialog[open]')
    const focusedDialog = document.activeElement?.closest<HTMLDialogElement>('dialog[open]')
    const dialog = focusedDialog || dialogs[dialogs.length - 1]
    if (dialog) {
      // Modal's cancel handler preserves busy/confirmation behavior and focus return.
      dialog.dispatchEvent(new Event('cancel', { cancelable: true }))
      return
    }
    const overlay=new Event('household-dismiss-overlay',{cancelable:true})
    if(!window.dispatchEvent(overlay))return

    if (router.currentRoute.value.path === home) {
      // Returning an explicit action prevents native WebView history reopening tabs.
      if (nativeEvent.detail) nativeEvent.detail.action = 'exit'
      return
    }
    const back = router.options.history.state.back
    if (typeof back === 'string' && back.startsWith('/')) router.back()
    else void router.replace(home)
  }

  window.addEventListener('household-back', handleBack)
  return () => {
    window.removeEventListener('household-back',handleBack)
    window.removeEventListener('resize',updateViewport)
    window.visualViewport?.removeEventListener('resize',updateViewport)
    document.removeEventListener('focusin',updateViewport)
    document.removeEventListener('focusout',updateViewport)
    root.classList.remove('android-app','android-keyboard')
    root.style.removeProperty('--android-viewport-height')
  }
}
