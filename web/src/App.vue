<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {useRoute,useRouter,type LocationQueryRaw} from 'vue-router'
import {Plus,ArrowLeft,RefreshCw,AlertCircle} from 'lucide-vue-next'
import {startInsights} from './ai/insights'
import {state,currentMember,loading,ready,refreshing,loadError,load,refreshState} from './store'
import {isAndroid,hasAssistantHost} from './platform'
import {installAndroidInteraction} from './lib/android-interaction'
import ConfirmationHost from './components/ConfirmationHost.vue'
import {vStateMotion} from './lib/state-motion'
import {localDateText} from './lib/calendar'
import {uiReceipt} from './lib/ui-actions'
import ActionFeedback from './components/ActionFeedback.vue'
import HouseholdIcon from './components/HouseholdIcon.vue'
import appIcon from './assets/home-inventory-web-icon.svg'
const localPreview=import.meta.env.MODE==='local-preview'
const route=useRoute(),router=useRouter()
const assistantPage=computed(()=>route.path==='/assistant')
const nav=[
 {to:'/assistant',label:hasAssistantHost?'AI 助手':'查找',icon:hasAssistantHost?'assistant':'search',tone:'red'},
 {to:'/home',label:'概览',icon:'home',tone:'green'},
 {to:'/items',label:'物品',icon:'items',tone:'blue'},
 {to:'/reminders',label:'待办',icon:'reminders',tone:'yellow'},
 {to:'/lists',label:'清单',icon:'lists',tone:'green'},
] as const
const mobileNav=isAndroid?[nav[1]!,nav[2]!,{...nav[0]!,label:'助手'},nav[3]!,nav[4]!]:nav
function navPosition(links:typeof mobileNav){
 const index=links.findIndex(link=>route.path.startsWith(link.to))
 return {'--nav-position':Math.max(index,0),'--nav-visible':index<0?0:1}
}
const isPrimary=computed(()=>nav.some(n=>n.to===route.path))
const addLabel=computed(()=>route.path==='/reminders'?'新增待办':route.path==='/lists'?'新建清单':'新增物品')
const calendarDate=ref(''),savedTask=ref<{date:string;requestId:string}>()
const showSavedTask=computed(()=>route.path==='/reminders'&&route.query.view==='calendar'&&savedTask.value?.date&&
 (savedTask.value.date!==(route.query.date||localDateText())||route.query.mode==='purchase')&&
 uiReceipt.value?.status==='committed'&&uiReceipt.value.request_id===savedTask.value.requestId)
function skipToMain(){document.getElementById('main-content')?.focus()}

function add(){
 const path=route.path.startsWith('/reminders')?'/reminders':route.path.startsWith('/lists')?'/lists':'/items'
 const query:LocationQueryRaw={...(route.path===path?route.query:{}),add:'1'}
 if(path==='/reminders'){
  delete query.focus;delete query.edit
  if(query.view==='calendar'&&calendarDate.value)query.date=calendarDate.value
 }
 void router.push({path,query})
}
function back(){
 if(window.history.state?.back)router.back()
 else if(route.path.startsWith('/items/')){
  const {edit:_edit,...query}=route.query
  void router.replace({path:'/items',query})
 }else void router.replace('/assistant')
}
async function keyboard(event:KeyboardEvent){
 if(event.isComposing||event.defaultPrevented)return
 if(event.key==='/'&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
  if(document.querySelector('dialog[open]')||event.target instanceof HTMLElement&&
     (event.target.isContentEditable||event.target.closest('input,textarea,select')))return
  const search=document.querySelector<HTMLInputElement>('.main-content .search-field input[aria-keyshortcuts="/"]')
  if(search?.getClientRects().length){event.preventDefault();search.focus();search.select()}
  return
 }
 if(event.key.toLowerCase()!=='k'||(!event.ctrlKey&&!event.metaKey))return
 event.preventDefault()
 if(!ready.value||document.querySelector('dialog[open]'))return
 if(!assistantPage.value)await router.push('/assistant')
 await nextTick()
 if(assistantPage.value)window.dispatchEvent(new Event('household-focus-assistant'))
}
watch(()=>route.path,()=>{document.title=String(route.meta.title||'家中物品')+' · 家中物品'},{immediate:true})
const refresh=()=>{if(!document.hidden&&!document.querySelector('dialog[open]'))void refreshState()}
let stopInsights:(()=>void)|undefined,disposeAndroid:(()=>void)|undefined,timer:number|undefined
onMounted(()=>{disposeAndroid=installAndroidInteraction(router);stopInsights=startInsights();void load();window.addEventListener('focus',refresh);document.addEventListener('visibilitychange',refresh);window.addEventListener('keydown',keyboard);timer=window.setInterval(refresh,30000)})
onBeforeUnmount(()=>{disposeAndroid?.();stopInsights?.();window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh);window.removeEventListener('keydown',keyboard);window.clearInterval(timer)})
</script>
<template>
 <div class="app-shell" :class="{'assistant-shell':assistantPage,'android-shell':isAndroid}">
  <a class="skip-link" href="#main-content" @click.prevent="skipToMain">跳到主要内容</a>
  <header class="app-header">
   <div class="app-header-inner">
    <RouterLink class="brand" to="/home" aria-label="家中物品概览">
     <span class="brand-mark"><img :src="appIcon" alt="" width="40" height="40"/></span>
     <span class="brand-copy"><strong>家中物品</strong><span>{{state.family_name}}</span></span>
    </RouterLink>
    <nav class="main-nav" :style="navPosition(nav)" aria-label="主导航">
     <RouterLink v-for="n in nav" :key="n.to" :to="n.to" :data-tone="n.tone" :class="{'router-link-active':route.path.startsWith(n.to)}">
      <span class="nav-symbol"><HouseholdIcon :name="n.icon" :size="22"/></span><span>{{n.label}}</span>
      <kbd v-if="n.to==='/assistant'" class="assistant-shortcut" aria-hidden="true">Ctrl&nbsp;K</kbd>
     </RouterLink>
    </nav>
    <div class="sidebar-bottom">
     <RouterLink class="sidebar-profile" to="/settings" aria-label="家庭与应用设置">
      <span class="profile-initial" :class="{'profile-ready':ready}" aria-hidden="true">{{currentMember.slice(0,1)}}</span>
      <span><strong>{{currentMember}}</strong><small>设置</small></span><HouseholdIcon name="settings" :size="20"/>
     </RouterLink>
    </div>
   </div>
  </header>
  <main id="main-content" v-state-motion="route.path.startsWith('/items/')?'/items':route.path" class="main-content" :class="{'assistant-main':assistantPage,'settings-main':route.path==='/settings'}" tabindex="-1">
   <header class="page-header">
    <button v-if="!isPrimary" class="icon-button mobile-back" aria-label="返回" @click="back"><ArrowLeft :size="22" aria-hidden="true"/></button>
    <div class="page-heading">
     <h1>{{route.meta.title}}</h1>
     <p v-if="state.demo" class="demo-note">{{localPreview?'只读预览':'独立试用空间'}}</p>
    </div>
    <div class="page-tools">
     <button v-if="isPrimary&&!assistantPage" class="button primary page-add" :aria-label="addLabel" :disabled="!ready" @click="add"><Plus :size="20" aria-hidden="true"/><span>{{addLabel}}</span></button>
     <RouterLink v-if="route.path!=='/settings'" class="icon-button mobile-settings" to="/settings" aria-label="家庭与应用设置"><HouseholdIcon name="settings" :size="22"/></RouterLink>
    </div>
   </header>
   <div v-if="!ready&&loading" class="page-state" role="status"><RefreshCw :size="24" class="spin" aria-hidden="true"/><p>正在打开你的家…</p></div>
   <div v-else-if="!ready&&loadError" class="page-state error-panel" role="alert">
    <AlertCircle :size="24" aria-hidden="true"/><div><h2>暂时无法读取数据</h2><p>{{loadError}}</p></div>
    <button class="button secondary" @click="load">重试</button>
   </div>
   <template v-else>
    <div v-if="loadError" class="action-message action-error refresh-error" role="alert">
     <span>刷新失败，仍显示上次读取的数据。{{loadError}}</span><button class="button secondary" :disabled="refreshing" @click="load">重试</button>
    </div>
    <RouterView @task-saved="savedTask=$event" @calendar-selected="calendarDate=$event"/>
   </template>
  </main>
  <nav class="mobile-bottom-nav" :style="navPosition(mobileNav)" aria-label="主导航">
   <RouterLink v-for="n in mobileNav" :key="n.to" :to="n.to" :data-tone="n.tone" :class="{'router-link-active':route.path.startsWith(n.to),'mobile-assistant-tab':isAndroid&&n.to==='/assistant'}">
    <span class="nav-symbol"><HouseholdIcon :name="n.icon" :size="22"/></span><span>{{n.label}}</span>
   </RouterLink>
  </nav>
  <ConfirmationHost/><ActionFeedback>
   <template #success-action>
    <RouterLink v-if="showSavedTask&&savedTask" class="button secondary" :to="{path:'/reminders',query:{...route.query,date:savedTask.date,mode:'due',calendar_page:undefined}}">查看待办</RouterLink>
   </template>
  </ActionFeedback>
 </div>
</template>
