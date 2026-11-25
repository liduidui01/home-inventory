<script setup lang="ts">
import {watch,onMounted,onBeforeUnmount} from 'vue'
import {Check,Undo2,X,AlertCircle} from 'lucide-vue-next'
import {uiPending,uiBusy,uiMessage,uiError,uiReceipt,resolveUiAction,cancelUiAction,undoUiAction} from '../lib/ui-actions'
let timer:ReturnType<typeof setTimeout>|undefined
function pause(){clearTimeout(timer)}
function resume(){pause();if(uiMessage.value&&!uiPending.value)timer=setTimeout(()=>uiMessage.value='',10000)}
watch(uiMessage,resume);onMounted(()=>{if(uiPending.value)void resolveUiAction()});onBeforeUnmount(pause)
function hideLeavingFeedback(element:Element){
 element.setAttribute('inert','')
 element.setAttribute('aria-hidden','true')
}
</script>
<template><div class="feedback-stack" @mouseenter="pause" @mouseleave="resume" @focusin="pause" @focusout="resume"><Transition name="feedback" @before-leave="hideLeavingFeedback"><div v-if="(uiPending&&!uiBusy)||uiError" key="alert" class="operation-alert" role="alert"><AlertCircle :size="20" aria-hidden="true"/><div><strong>{{uiPending?'有一项操作需要核对':'操作未完成'}}</strong><p>{{uiError||'先核对原请求，避免重复登记或扣减。'}}</p><div v-if="uiPending" class="operation-buttons"><button class="button secondary" :disabled="uiBusy" @click="resolveUiAction()">核对结果</button><button class="button secondary" :disabled="uiBusy" @click="resolveUiAction(true)">重试原操作</button><button class="button secondary" :disabled="uiBusy" @click="cancelUiAction">放弃本次</button></div></div><button v-if="!uiPending&&uiReceipt?.can_undo" class="button secondary" :disabled="uiBusy" @click="undoUiAction">重试撤销</button><button v-if="!uiPending" class="icon-button" aria-label="关闭操作提示" @click="uiError='' "><X :size="18"/></button></div><div v-else-if="uiMessage" key="success" class="operation-toast" role="status"><Check :size="20" aria-hidden="true"/><span>{{uiMessage}}</span><slot name="success-action"/><button v-if="uiReceipt?.can_undo" class="button secondary" :disabled="uiBusy" @click="undoUiAction"><Undo2 :size="17" aria-hidden="true"/>撤销</button><button class="icon-button" aria-label="关闭成功提示" @click="uiMessage='' "><X :size="18"/></button></div></Transition></div></template>
<style scoped>
.feedback-stack{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);width:min(580px,calc(100% - 32px));z-index:80}.operation-alert,.operation-toast{display:flex;align-items:center;gap:12px;padding:12px 16px;border:1px solid var(--line);border-radius:16px;background:var(--surface);box-shadow:0 8px 32px var(--panel-shadow);color:var(--ink)}.operation-toast>span{flex:1;min-width:0;overflow-wrap:anywhere}.operation-toast>svg{color:var(--green);flex-shrink:0}.operation-alert{align-items:flex-start}.operation-alert>svg{color:var(--amber);flex-shrink:0;margin-top:8px}.operation-alert>div{flex:1;min-width:0}.operation-alert strong{font-size:14px}.operation-alert p{font-size:13px;color:var(--muted);line-height:1.7;margin:4px 0}.operation-buttons{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.operation-buttons .button{font-size:13px}.operation-toast .button{white-space:nowrap}.operation-alert .icon-button{flex-shrink:0}@media(max-width:767px){.feedback-stack{bottom:calc(84px + var(--safe-area-inset-bottom,env(safe-area-inset-bottom,0px)))}.operation-toast{gap:8px;padding:8px 12px;font-size:14px}.operation-toast>.icon-button{display:none}}.android-keyboard .feedback-stack{bottom:8px}
</style>
