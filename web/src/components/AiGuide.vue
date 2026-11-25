<script setup lang="ts">
import {ref} from 'vue'
import {BookOpen,Download} from 'lucide-vue-next'
import Modal from './Modal.vue'
import {isAndroid,saveNativeFile} from '../platform'
import {download} from '../store'
import {APP_VERSION} from '../version'
const open=ref(false),busy=ref(false),message=ref(''),error=ref('')
const url=(name:string)=>new URL('ai-connection-guide.'+name,new URL(import.meta.env.BASE_URL,window.location.href)).href
async function save(format:'html'|'md'){
 if(busy.value)return
 busy.value=true;message.value='';error.value=''
 try{
  const response=await fetch(url(format));if(!response.ok)throw new Error('指南读取失败')
  const content=await response.text(),name='家中物品-AI连接配置指南-v'+APP_VERSION+'.'+format,type=format==='html'?'text/html;charset=utf-8':'text/markdown;charset=utf-8'
  if(isAndroid){const result=await saveNativeFile(content,name,type);if(!result.saved)return}
  else await download(content,name,type)
  message.value='指南已交给文件保存窗口。HTML 保存后双击即可离线阅读。'
 }catch{error.value='指南未能保存，请检查保存位置后重试。'}finally{busy.value=false}
}
</script>
<template>
 <div class="ai-guide-entry">
  <button type="button" class="button secondary" @click="open=true"><BookOpen :size="16" aria-hidden="true"/>配置指南</button>
  <Transition name="panel"><Modal v-if="open" title="AI 连接配置指南" :busy="busy" @close="open=false">
   <div class="ai-guide-actions"><button type="button" class="button primary" :disabled="busy" @click="save('html')"><Download :size="16" aria-hidden="true"/>下载离线 HTML</button><button type="button" class="button secondary" :disabled="busy" @click="save('md')">下载 Markdown</button><span class="muted small">保存后无需联网，HTML 可打印为 PDF。</span></div>
   <p v-if="message" role="status" class="action-message action-success">{{message}}</p><p v-if="error" role="alert" class="action-message action-error">{{error}}</p>
   <iframe :src="url('html')" title="AI 连接完整配置步骤" class="ai-guide-frame" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox allow-modals"/>
  </Modal></Transition>
 </div>
</template>
<style scoped>
.ai-guide-entry{display:inline-flex;flex-shrink:0}.ai-guide-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:12px}.ai-guide-frame{display:block;width:100%;height:65vh;border:1px solid var(--line);border-radius:10px;background:var(--surface)}.ai-guide-entry :deep(.dialog){width:min(1000px,calc(100vw - 32px));max-width:1000px}.ai-guide-entry>.button{min-height:44px;white-space:nowrap}.ai-guide-actions .button{min-height:44px}@media(max-width:550px){.ai-guide-actions>.button{flex:1}.ai-guide-frame{height:60vh}}
</style>
