<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {Archive,ArrowLeft,CalendarDays,MessageCircle,Plus} from 'lucide-vue-next'
import {startInsights} from '../ai/insights'
import {backAndroidPage,installAndroidInteraction} from '../lib/android-interaction'
import {load,loadError,ready,refreshState,refreshing,state,today} from '../store'
import {validDate} from '../lib/calendar'
import {discardCommittedQuickDraft} from '../lib/drafts'
import {uiBusy,uiMessage,uiPending,uiReceipt} from '../lib/ui-actions'
import type {UiReceipt} from '../lib/ui-actions'
import ConfirmationHost from '../components/ConfirmationHost.vue'
import {vStateMotion} from '../lib/state-motion'
import ActionFeedback from '../components/ActionFeedback.vue'
import AndroidQuickCreate from './AndroidQuickCreate.vue'
const route=useRoute(),router=useRouter()
const chat=computed(()=>route.path==='/assistant/chat')
const subpage=computed(()=>route.path==='/settings'||route.path==='/reminders/edit')
const pageMotion=computed(()=>chat.value||subpage.value?route.path:ready.value?'tabs':loadError.value?'error':'loading')
watch(chat,value=>document.documentElement.classList.toggle('android-chat-active',value),{immediate:true})
const tabs=[
 {path:'/reminders',title:'待办',icon:CalendarDays,create:'新增待办'},
 {path:'/assistant',title:'助手',icon:MessageCircle,create:'新对话'},
 {path:'/items',title:'物品',icon:Archive,create:'新增物品'},
] as const
const active=(path:string)=>route.path===path||route.path.startsWith(path+'/')
const currentTab=computed(()=>tabs.find(tab=>active(tab.path)))
const tabIndex=computed(()=>tabs.findIndex(tab=>active(tab.path)))
const assistantCreateReady=ref(false)
const quickCreate=ref<{kind:'item'|'reminder';date:string}>()
watch(uiPending,(request,previous)=>{
 const receipt=uiReceipt.value
 if(!request&&previous&&!quickCreate.value&&receipt?.request_id===previous.request_id&&receipt.status==='committed')
  void discardCommittedQuickDraft(previous).catch(()=>{})
},{flush:'sync'})
const calendar=ref<{date:string;range:'day'|'week'}>()
const selectedDate=computed(()=>calendar.value?.date||(validDate(route.query.date)?route.query.date:state.value.today||today()))
const savedTask=ref<{date:string;requestId:string}>()
const showSavedTask=computed(()=>route.path==='/reminders'&&savedTask.value?.date&&savedTask.value.date!==selectedDate.value&&
 uiReceipt.value?.status==='committed'&&uiReceipt.value.request_id===savedTask.value.requestId)
const savedItem=ref<{id:number;requestId:string}>()
const showSavedItem=computed(()=>route.path==='/items'&&savedItem.value&&uiReceipt.value?.request_id===savedItem.value.requestId)
const createDisabled=computed(()=>!ready.value||(route.path!=='/items'&&currentTab.value?.path==='/items')||
 (currentTab.value?.path==='/assistant'?!assistantCreateReady.value:uiBusy.value||!!uiPending.value))
watch(()=>route.path,()=>{quickCreate.value=undefined})
function create(){
 if(createDisabled.value||quickCreate.value)return
 const path=currentTab.value?.path
 if(path==='/assistant'){void router.push({path:'/assistant/chat',query:{fresh:'1'}});return}
 if(path==='/reminders')quickCreate.value={kind:'reminder',date:selectedDate.value}
 if(path==='/items')quickCreate.value={kind:'item',date:''}
}
function created({id,date,receipt}:{id:number;date:string;receipt:UiReceipt}){
 const kind=quickCreate.value?.kind
 if(!kind)return
 quickCreate.value=undefined
 if(kind==='item'){
  if(id>0)savedItem.value={id,requestId:receipt.request_id}
  uiMessage.value='物品已新增'
 }else{
  savedTask.value={date,requestId:receipt.request_id}
  uiMessage.value='待办已新增'
 }
}
const refresh=()=>{if(!document.hidden&&!document.querySelector('dialog[open]'))void refreshState()}
let stop:()=>void,dispose:()=>void,timer:number
onMounted(()=>{
 dispose=installAndroidInteraction(router,'/reminders')
 stop=startInsights()
 void load()
 window.addEventListener('focus',refresh)
 document.addEventListener('visibilitychange',refresh)
 timer=window.setInterval(refresh,30000)
})
onBeforeUnmount(()=>{
 dispose?.();stop?.();window.clearInterval(timer)
 document.documentElement.classList.remove('android-chat-active')
 window.removeEventListener('focus',refresh)
 document.removeEventListener('visibilitychange',refresh)
})
watch(()=>route.meta.title,title=>{document.title=(title||'待办')+' · 家中物品'},{immediate:true})
function back(){backAndroidPage(router,'/reminders')}
</script>
<template>
 <div class="android-workspace android-shell" :class="{'android-chat-shell':chat}">
  <main id="main-content" v-state-motion.subtle="pageMotion" class="main-content android-main" :class="{'settings-main':route.path==='/settings'}">
   <header v-if="subpage" class="android-topbar android-subpage-header">
    <button v-if="subpage" type="button" class="android-icon" aria-label="返回" @click="back"><ArrowLeft :size="21"/></button>
    <h1>{{route.meta.title}}</h1>
   </header>
   <p v-if="state.demo&&!chat" class="android-note">独立试用空间</p>
   <div v-if="!ready" class="android-empty" :role="loadError?'alert':'status'">
    <p>{{loadError||'正在打开你的家…'}}</p>
    <button v-if="loadError" type="button" class="android-pill" @click="load">重试</button>
   </div>
   <template v-else>
    <button v-if="loadError" type="button" class="android-note android-retry" :disabled="refreshing" @click="load">读取失败，点击重试</button>
    <RouterView v-slot="{ Component }">
     <KeepAlive include="AndroidToday,AndroidItems,AiDaily">
      <component :is="Component" @android-create-ready="assistantCreateReady=$event" @android-create-item="create" @task-saved="savedTask=$event" @android-calendar-context="calendar=$event"/>
     </KeepAlive>
    </RouterView>
   </template>
  </main>
  <div v-if="currentTab&&!subpage&&!chat" class="android-bottom-bar">
   <nav class="android-tabs" :style="{'--tab-position':tabIndex}" aria-label="主导航">
    <RouterLink v-for="tab in tabs" :key="tab.path" :to="tab.path" :aria-current="active(tab.path)?'page':undefined" :class="{selected:active(tab.path)}">
     <component :is="tab.icon" :size="21" aria-hidden="true"/><span>{{tab.title}}</span>
    </RouterLink>
   </nav>
   <button class="android-create-button" type="button" :aria-label="currentTab.create" :title="currentTab.create" :disabled="createDisabled" @click="create"><Plus :size="26" aria-hidden="true"/></button>
  </div>
  <Transition name="panel"><AndroidQuickCreate v-if="quickCreate" :kind="quickCreate.kind" :date="quickCreate.date" @close="quickCreate=undefined" @saved="created"/></Transition>
  <ConfirmationHost/>
  <ActionFeedback>
   <template #success-action>
    <RouterLink v-if="showSavedTask&&savedTask" class="button secondary" :to="{path:'/reminders',query:{date:savedTask.date}}">查看待办</RouterLink>
    <RouterLink v-if="showSavedItem&&savedItem" class="button secondary" :to="{path:'/items/'+savedItem.id,query:route.query}" @click="uiMessage=''">查看物品</RouterLink>
   </template>
  </ActionFeedback>
 </div>
</template>
