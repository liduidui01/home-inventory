<script setup lang="ts">
import {startInsights,insightError,insightErrorTitle,insightBusy,foregroundAiBusy,refreshInsights,dismissInsightError} from './ai/insights'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Boxes, BellRing, ListChecks, Settings, RefreshCw, AlertCircle,Search,MessageSquareText,Home,Plus,LayoutGrid,UserRound,ArrowLeft,Pencil } from 'lucide-vue-next'
import { isAndroid } from './platform'
import { installAndroidInteraction } from './lib/android-interaction'
import Modal from './components/Modal.vue'
import GlobalSearch from './components/GlobalSearch.vue'
import ConfirmationHost from './components/ConfirmationHost.vue'
import appIcon from './assets/home-inventory.svg'
import { state, loading, ready, refreshing, loadError, load, refreshState } from './store'
const route = useRoute()
const router=useRouter(),assistantPage=computed(()=>route.path==='/assistant')
const searching=ref(false),adding=ref(false)
const mobileNav=[{to:'/home',label:'首页',icon:Home},{to:'/items',label:'找物',icon:Search},{to:'/apps',label:'应用',icon:LayoutGrid},{to:'/mine',label:'我的',icon:UserRound}]
function addManually(){adding.value=false;void router.push({path:'/items',query:{add:'1'}})}
function back(){if(window.history.state?.back)router.back();else void router.replace('/home')}
function searchShortcut(event:KeyboardEvent){if(event.isComposing||event.key.toLowerCase()!=='k'||(!event.ctrlKey&&!event.metaKey))return;event.preventDefault();if(!ready.value||document.querySelector('dialog[open]'))return;if(event.shiftKey)searching.value=true;else if(!assistantPage.value)void router.push('/assistant');else document.querySelector<HTMLTextAreaElement>('#ai-message')?.focus({preventScroll:true})}
const nav = [{to:'/items',label:'物品',icon:Boxes},{to:'/reminders',label:'提醒',icon:BellRing},{to:'/lists',label:'清单',icon:ListChecks},{to:'/settings',label:'设置',icon:Settings}]
watch(() => route.path, () => { adding.value=false;document.title = `${String(route.meta.title || '家中物品')} · 家中物品` }, { immediate:true })
let stopInsights:(()=>void)|undefined
let refreshTimer:number | undefined
let disposeAndroidInteraction:(()=>void)|undefined
const refresh = () => { if (!document.hidden && !document.querySelector('dialog[open]')) void refreshState() }
onMounted(() => { disposeAndroidInteraction=installAndroidInteraction(router);stopInsights=startInsights();void load(); window.addEventListener('focus', refresh);document.addEventListener('visibilitychange',refresh);window.addEventListener('keydown',searchShortcut); refreshTimer = window.setInterval(refresh, 30000) })
onBeforeUnmount(() => { disposeAndroidInteraction?.();stopInsights?.();window.removeEventListener('focus', refresh);document.removeEventListener('visibilitychange',refresh);window.removeEventListener('keydown',searchShortcut); window.clearInterval(refreshTimer) })
</script>
<template>
  <div class="app-shell" :class="{'assistant-shell':assistantPage,'android-shell':isAndroid,'android-home-shell':isAndroid&&route.path==='/home'}">
    <a class="skip-link" href="#main-content">跳到主要内容</a>
    <header v-if="!isAndroid" class="app-header">
      <div class="app-header-inner">
        <RouterLink class="brand" to="/items" aria-label="家中物品首页">
          <span class="brand-mark"><img :src="appIcon" alt="" width="44" height="44"/></span>
          <span class="brand-copy"><strong>家中物品</strong><span :title="state.family_name">{{state.family_name}}</span></span>
        </RouterLink>
        <nav class="main-nav" aria-label="主导航">
          <RouterLink v-for="n in nav" :key="n.to" :to="n.to"><component :is="n.icon" :size="19" aria-hidden="true"/><span>{{n.label}}</span></RouterLink>
        </nav>
        <div class="sidebar-note"><span class="activity-dot" aria-hidden="true"/>数据保存在本机</div>
      </div>
    </header>
    <main id="main-content" class="main-content" :class="{'assistant-main':assistantPage,'settings-main':route.path==='/settings'}" tabindex="-1">
      <header v-if="route.path!=='/home'" class="page-header" :class="{'ai-page-header':assistantPage}">
        <button v-if="isAndroid&&!mobileNav.some(n=>n.to===route.path)" class="icon-button mobile-back" aria-label="返回" @click="back"><ArrowLeft :size="22" aria-hidden="true"/></button><div class="page-heading"><h1>{{route.meta.title}}</h1><p>{{route.meta.description}}</p></div>
        <RouterLink v-if="!assistantPage" class="global-search-trigger assistant-trigger" to="/assistant"><MessageSquareText :size="19" aria-hidden="true"/><span>AI 助手</span><kbd v-if="!isAndroid">Ctrl K</kbd></RouterLink>
        <div class="page-tools"><button class="icon-button manual-search-trigger" aria-label="手动搜索家中物品" title="手动搜索家中物品（Ctrl / ⌘ + Shift + K）" :disabled="!ready" @click="searching=true"><Search :size="19" aria-hidden="true"/></button></div>
      </header>
      <p v-if="state.demo" class="demo-note">当前使用独立试用数据库，修改仅保存在这里。</p>
      <div v-if="!ready && loading" class="page-state" role="status"><RefreshCw :size="24" class="spin" aria-hidden="true"/><p>正在读取家中物品…</p></div>
      <div v-else-if="!ready && loadError" class="page-state error-panel" role="alert"><AlertCircle :size="28" aria-hidden="true"/><div><h2>暂时无法读取数据</h2><p>{{loadError}}</p></div><button class="button secondary" @click="load">重试</button></div>
      <template v-else>
        <div v-if="loadError" class="action-message action-error refresh-error" role="alert"><AlertCircle :size="18" aria-hidden="true"/><span>刷新未完成，当前内容仍保留。{{loadError}}</span><button class="button secondary compact" :disabled="refreshing" @click="load">重试</button></div>
        <div v-if="insightError" class="insight-global-error" role="alert"><AlertCircle :size="20" aria-hidden="true"/><div><strong>{{insightErrorTitle}}</strong><p>{{insightError}}</p></div><div class="insight-error-actions"><button class="button secondary" :disabled="insightBusy||foregroundAiBusy" @click="refreshInsights()">重试分析</button><RouterLink class="button secondary" to="/settings?section=ai">连接设置</RouterLink><button class="icon-button" aria-label="关闭 AI 分析提示" @click="dismissInsightError">×</button></div></div>
        <RouterView/>
      </template>
    </main>
    <nav v-if="isAndroid" class="mobile-bottom-nav" aria-label="主导航">
      <template v-for="(n,index) in mobileNav" :key="n.to"><button v-if="index===2" class="mobile-add" aria-label="新增物品" @click="adding=true"><Plus :size="27" aria-hidden="true"/></button><RouterLink :to="n.to"><component :is="n.icon" :size="22" aria-hidden="true"/><span>{{n.label}}</span></RouterLink></template>
    </nav>
    <Modal v-if="adding" title="登记物品" @close="adding=false"><div class="mobile-add-options"><button class="button secondary" @click="addManually"><Pencil :size="21" aria-hidden="true"/><span>手动新增</span></button><RouterLink class="button primary" to="/assistant" @click="adding=false"><MessageSquareText :size="21" aria-hidden="true"/>AI 登记</RouterLink></div></Modal>
    <GlobalSearch v-if="searching" @close="searching=false"/>
    <ConfirmationHost/>
  </div>
</template>

<style scoped>
.settings-main>.page-header{flex-wrap:nowrap;min-height:60px;margin-bottom:18px;gap:14px}.settings-main>.page-header .assistant-trigger{flex:0 0 auto;order:0;min-width:100px;max-width:180px}.settings-main>.page-header .page-heading{min-width:0}.settings-main>.page-header .page-tools{margin:0}@media(max-width:650px){.settings-main>.page-header{min-height:44px;margin-bottom:14px}.settings-main>.page-header .page-heading h1{font-size:23px;margin-bottom:0}.settings-main>.page-header .page-heading p{display:none}.settings-main>.page-header .assistant-trigger{min-width:44px;padding:8px}.settings-main>.page-header .assistant-trigger kbd{display:none}}

.insight-global-error{display:flex;align-items:flex-start;gap:12px;padding:12px 16px;margin-bottom:12px;border:1px solid var(--line-strong);border-radius:10px;background:var(--surface-muted);flex-shrink:0}.insight-global-error>svg{flex-shrink:0;color:var(--amber);margin-top:3px}.insight-global-error>div:first-of-type{flex:1;min-width:0}.insight-global-error strong{font-size:14px}.insight-global-error p{font-size:12px;color:var(--muted);line-height:1.7;margin:4px 0 0;overflow-wrap:anywhere}.insight-error-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.insight-error-actions .button{font-size:12px;min-height:44px}@media(max-width:700px){.insight-global-error{flex-wrap:wrap;padding:10px 12px}.insight-error-actions{margin-left:32px}}
</style>
