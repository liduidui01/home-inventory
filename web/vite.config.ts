import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

/** Vue defines absent job flags as zero. A legacy WebView/TCG ToInt32 defect
 * turns undefined into 0x7fffffff instead, suppressing mount/watch callbacks.
 * Initialize only those optional flags in the Android build; do not change
 * installed dependencies, globals, explicit flags, or the desktop bundle.
 */
function androidVueFlags():Plugin {
 let patched=false
 return {
  name:'android-vue-job-flags',enforce:'pre',apply:'build',
  transform(code,id){
   if(!id.replace(/\\/g,'/').endsWith('/@vue/runtime-core/dist/runtime-core.esm-bundler.js'))return
   const changes=[
    ['function queueJob(job) {','function queueJob(job) {\n  if (job.flags == null) job.flags = 0;'],
    ['function queuePostFlushCb(cb) {','function queuePostFlushCb(cb) {\n  if (isArray(cb)) {\n    for (const callback of cb) { if (callback.flags == null) callback.flags = 0; }\n  } else if (cb.flags == null) cb.flags = 0;'],
    ['baseWatchOptions.augmentJob = (job) => {','baseWatchOptions.augmentJob = (job) => {\n    if (job.flags == null) job.flags = 0;'],
    ['function toggleRecurse({ effect, job }, allowed) {','function toggleRecurse({ effect, job }, allowed) {\n  if (job.flags == null) job.flags = 0;'],
   ]
   for(const [before,after] of changes){
    if(code.split(before).length!==2)throw new Error('Vue scheduler changed: review Android job flag compatibility before building')
    code=code.replace(before,after)
   }
   patched=true
   return {code,map:null}
  },
  buildEnd(error){if(!error&&!patched)throw new Error('Android Vue job flag compatibility was not applied')},
 }
}
const androidEntry: Plugin = {
 name: 'android-entry',
 transformIndexHtml: {
  order: 'pre',
  handler(html) {
   return html.replace('/src/main.ts', '/src/main.android.ts')
    .replace('type="image/svg+xml" href="/src/assets/home-inventory-web-icon.svg"',
      'type="image/png" href="/src/assets/home-inventory-icon.png"')
  },
 },
}

export default defineConfig(({mode})=>({plugins:[vue(),...(mode==='android'?[androidVueFlags(),androidEntry]:[])],base:mode==='android'?'./':'/app/',build:{outDir:mode==='android'?'../.release/android-web':'../public/app',emptyOutDir:true,target:mode==='android'?'chrome69':'chrome87'},server:{port:5173,proxy:{'/api':'http://127.0.0.1:8080'}}}))
