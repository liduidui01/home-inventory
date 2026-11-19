<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {Home,Boxes,CalendarCheck2,ListChecks,MessageSquareText,Settings,Plus,ArrowLeft,RefreshCw,AlertCircle} from 'lucide-vue-next'
import {startInsights,insightError,insightErrorTitle,insightBusy,foregroundAiBusy,refreshInsights,dismissInsightError} from './ai/insights'
import {state,currentMember,loading,ready,refreshing,loadError,load,refreshState} from './store'
import {isAndroid} from './platform'
import {installAndroidInteraction} from './lib/android-interaction'
import ConfirmationHost from './components/ConfirmationHost.vue'
import ActionFeedback from './components/ActionFeedback.vue'
import appIcon from './assets/home-inventory-icon.png'
const route=useRoute(),router=useRouter()
const assistantPage=computed(()=>route.path==='/assistant')
const nav=[{to:'/assistant',label:'AI 助手',icon:MessageSquareText},{to:'/home',label:'概览',icon:Home},{to:'/items',label:'物品',icon:Boxes},{to:'/reminders',label:'待办',icon:CalendarCheck2},{to:'/lists',label:'清单',icon:ListChecks}]
const mobileNav=isAndroid?[nav[1]!,nav[2]!,{...nav[0]!,label:'助手'},nav[3]!,nav[4]!]:nav
const isPrimary=computed(()=>nav.some(n=>n.to===route.path))
const addLabel=computed(()=>route.path==='/reminders'?'添加事项':route.path==='/lists'?'新建清单':'新增物品')
function skipToMain(){document.getElementById('main-content')?.focus()}

function add(){const path=route.path.startsWith('/reminders')?'/reminders':route.path.startsWith('/lists')?'/lists':'/items';void router.push({path,query:{...(route.path===path?route.query:{}),add:'1'}})}
function back(){
 if(window.history.state?.back)router.back()
 else if(route.path.startsWith('/items/')){
  const {edit:_edit,...query}=route.query
  void router.replace({path:'/items',query})
 }else void router.replace('/assistant')
}
async function keyboard(event:KeyboardEvent){
 if(event.isComposing||event.key.toLowerCase()!=='k'||(!event.ctrlKey&&!event.metaKey))return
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
    <nav class="main-nav" aria-label="主导航">
     <RouterLink v-for="n in nav" :key="n.to" :to="n.to" :class="{'router-link-active':route.path.startsWith(n.to)}">
      <component :is="n.icon" :size="21" aria-hidden="true"/><span>{{n.label}}</span>
      <kbd v-if="n.to==='/assistant'" class="assistant-shortcut" aria-hidden="true">Ctrl&nbsp;K</kbd>
     </RouterLink>
    </nav>
    <div class="sidebar-bottom">
     <RouterLink class="sidebar-profile" to="/settings" aria-label="家庭与应用设置">
      <span class="profile-initial" aria-hidden="true">{{currentMember.slice(0,1)}}</span>
      <span><strong>{{currentMember}}</strong><small>设置</small></span><Settings :size="19" aria-hidden="true"/>
     </RouterLink>
    </div>
   </div>
  </header>
  <main id="main-content" class="main-content" :class="{'assistant-main':assistantPage,'settings-main':route.path==='/settings'}" tabindex="-1">
   <header class="page-header">
    <button v-if="!isPrimary" class="icon-button mobile-back" aria-label="返回" @click="back"><ArrowLeft :size="22" aria-hidden="true"/></button>
    <div class="page-heading"><h1>{{route.meta.title}}</h1></div>
    <div class="page-tools">
     <button v-if="isPrimary&&!assistantPage" class="button primary page-add" :aria-label="addLabel" :disabled="!ready" @click="add"><Plus :size="20" aria-hidden="true"/><span>{{addLabel}}</span></button>
     <RouterLink class="icon-button mobile-settings" to="/settings" aria-label="家庭与应用设置"><Settings :size="21" aria-hidden="true"/></RouterLink>
    </div>
   </header>
   <p v-if="state.demo" class="demo-note">独立试用空间 · 这里的修改不会影响你的家庭数据。</p>
   <div v-if="!ready&&loading" class="page-state" role="status"><RefreshCw :size="24" class="spin" aria-hidden="true"/><p>正在打开你的家…</p></div>
   <div v-else-if="!ready&&loadError" class="page-state error-panel" role="alert">
    <AlertCircle :size="24" aria-hidden="true"/><div><h2>暂时无法读取数据</h2><p>{{loadError}}</p></div>
    <button class="button secondary" @click="load">重试</button>
   </div>
   <template v-else>
    <div v-if="loadError" class="action-message action-error refresh-error" role="alert">
     <span>刷新失败，仍显示上次读取的数据。{{loadError}}</span><button class="button secondary" :disabled="refreshing" @click="load">重试</button>
    </div>
    <div v-if="insightError" class="insight-global-error" role="alert">
     <AlertCircle :size="20" aria-hidden="true"/>
     <div><strong>{{insightErrorTitle}}</strong><p>{{insightError}}</p></div>
     <div class="insight-error-actions">
      <button class="button secondary" :disabled="insightBusy||foregroundAiBusy" @click="refreshInsights()">重试分析</button>
      <RouterLink class="button secondary" to="/settings?section=ai">连接设置</RouterLink>
      <button class="icon-button" aria-label="关闭 AI 分析提示" @click="dismissInsightError">×</button>
     </div>
    </div>
    <RouterView/>
   </template>
  </main>
  <nav class="mobile-bottom-nav" aria-label="主导航">
   <RouterLink v-for="n in mobileNav" :key="n.to" :to="n.to" :class="{'router-link-active':route.path.startsWith(n.to),'mobile-assistant-tab':isAndroid&&n.to==='/assistant'}">
    <component :is="n.icon" :size="23" aria-hidden="true"/><span>{{n.label}}</span>
   </RouterLink>
  </nav>
  <ConfirmationHost/><ActionFeedback/>
 </div>
</template>
<style scoped>.insight-global-error{display:flex;align-items:flex-start;gap:12px;margin-bottom:16px;padding:14px 16px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}.insight-global-error>svg{color:var(--amber);flex-shrink:0;margin-top:3px}.insight-global-error>div:first-of-type{flex:1;min-width:0}.insight-global-error strong{font-size:14px}.insight-global-error p{font-size:13px;color:var(--muted);line-height:1.65;margin:4px 0 0;overflow-wrap:anywhere}.insight-error-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.insight-error-actions .button{font-size:13px}@media(max-width:767px){.insight-global-error{flex-wrap:wrap}.insight-error-actions{margin-left:32px}}</style>
