type SpeechAction='start'|'stop'|'cancel'
type Reply={id:string;text?:string;code?:string}
type SpeechWindow=Window&{CefSharp?:{PostMessage?:(message:string)=>void}}

export const hasDesktopDictation=typeof (window as SpeechWindow).CefSharp?.PostMessage==='function'

export function desktopDictation(action:SpeechAction):Promise<{text:string}>{
 return new Promise((resolve,reject)=>{
  const host=(window as SpeechWindow).CefSharp
  if(!host?.PostMessage||window!==window.top){reject({code:'unavailable'});return}
  const bytes=crypto.getRandomValues(new Uint8Array(16))
  const id='speech_'+Array.from(bytes,value=>value.toString(16).padStart(2,'0')).join('')
  const cleanup=()=>{clearTimeout(timer);window.removeEventListener('household-speech-response',reply)}
  const reply=(event:Event)=>{
   const value=(event as CustomEvent<Reply>).detail
   if(value?.id!==id)return
   cleanup()
   if(value.code)reject({code:value.code});else resolve({text:value.text??''})
  }
  const timer=setTimeout(()=>{cleanup();reject({code:'unavailable'})},action==='start'?80_000:5000)
  window.addEventListener('household-speech-response',reply)
  try{host.PostMessage(JSON.stringify({channel:'household-speech-v1',id,action}))}
  catch{cleanup();reject({code:'unavailable'})}
 })
}
