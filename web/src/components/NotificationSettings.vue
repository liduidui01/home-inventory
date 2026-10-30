<script setup lang="ts">
import {onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {BellRing} from 'lucide-vue-next'
import {notificationCommand} from '../platform'
import type {NotificationStatus} from '../platform'
import {messageOf} from '../store'
import {useSuccessMessage} from '../lib/feedback'
const status=ref<NotificationStatus>(),busy=ref(false),error=ref(''),message=useSuccessMessage()
const emit=defineEmits<{busy:[value:boolean]}>()
watch(busy,value=>emit('busy',value),{immediate:true,flush:'sync'})
async function refresh(){try{status.value=await notificationCommand('status')}catch(e){error.value=messageOf(e)}}
async function change(action:'enable'|'disable'|'requestExact'|'requestSettings'){
 if(busy.value)return;busy.value=true;error.value=''
 try{status.value=await notificationCommand(action);message.value=action==='disable'?'本机到期通知已关闭':action==='requestSettings'?'请在系统设置中允许通知，返回后将更新状态':action==='requestExact'?'请在系统设置中允许“闹钟和提醒”，返回后将更新状态':status.value.permission==='granted'?'到期通知已启用':'通知权限尚未开启，可再次点击启用或前往系统设置'}catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
onMounted(()=>{void refresh();window.addEventListener('focus',refresh)})
onBeforeUnmount(()=>window.removeEventListener('focus',refresh))
</script>
<template><section id="notification-settings" class="panel"><div class="section-heading"><div><h2><BellRing :size="20" aria-hidden="true"/> 这台手机的到期通知</h2><p class="muted small">离线提醒，不需要一直打开界面。在物品或家庭事项中设置具体时刻，未设置时默认 09:00。</p></div></div>
 <p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
 <template v-if="status"><p class="notification-state" role="status">{{!status.enabled?'本机通知未开启':status.permission!=='granted'?'通知权限未开启':status.exact?'通知已开启 · 按设置时刻提醒':'通知已开启 · 系统可能延迟提醒'}}</p><div class="notification-actions"><button v-if="!status.enabled||status.permission!=='granted'" class="button primary" :disabled="busy" @click="change('enable')">开启手机到期通知</button><button v-if="status.enabled" class="button secondary" :disabled="busy" @click="change('disable')">关闭本机通知</button><button v-if="status.enabled&&!status.exact" class="button secondary" :disabled="busy" @click="change('requestExact')">允许准时提醒</button><button v-if="status.permission!=='granted'" class="button secondary" :disabled="busy" @click="change('requestSettings')">打开系统通知设置</button><button class="button secondary" :disabled="busy" @click="refresh">重新检查权限</button></div></template>
 <p class="muted small">进入提前提醒窗口后每天提醒一次，同一时刻的记录合并展示。归档、删除或完成后停止提醒。开启状态和系统权限只属于这台手机，不随家庭数据同步。</p><p class="muted small">系统强行停止应用或限制后台运行时，通知可能延迟；可重新打开应用检查通知状态。</p>
</section></template>
<style scoped>.notification-actions{display:flex;gap:10px;flex-wrap:wrap}.notification-state{color:var(--green);font-weight:600}.notification-actions .button{min-height:44px}</style>
