import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig(({mode})=>({plugins:[vue(),{name:'android-entry',transformIndexHtml:{order:'pre',handler(html){return mode==='android'?html.replace('/src/main.ts','/src/main.android.ts'):html}}}],base:mode==='android'?'./':'/app/',build:{outDir:mode==='android'?'../.release/android-web':'../public/app',emptyOutDir:true,target:mode==='android'?'chrome69':'chrome87'},server:{port:5173,proxy:{'/api':'http://127.0.0.1:8080'}}}))
