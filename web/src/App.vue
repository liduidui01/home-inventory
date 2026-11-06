<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Boxes, BellRing, ListChecks, Settings, RefreshCw, AlertCircle,Search,MessageSquareText } from 'lucide-vue-next'
import GlobalSearch from './components/GlobalSearch.vue'
import ConfirmationHost from './components/ConfirmationHost.vue'
import appIcon from './assets/home-inventory.svg'
import { state, currentMember, loading, ready, refreshing, loadError, load, refreshState } from './store'
const route = useRoute()
const searching=ref(false)
function searchShortcut(event:KeyboardEvent){if(event.isComposing||event.key.toLowerCase()!=='k'||(!event.ctrlKey&&!event.metaKey))return;event.preventDefault();if(ready.value&&!document.querySelector('dialog[open]'))searching.value=true}
const nav = [{to:'/items',label:'物品',icon:Boxes},{to:'/reminders',label:'提醒',icon:BellRing},{to:'/lists',label:'清单',icon:ListChecks},{to:'/ai',label:'AI 登记',icon:MessageSquareText},{to:'/settings',label:'设置',icon:Settings}]
watch(() => route.path, () => { document.title = `${String(route.meta.title || '家中物品')} · 家中物品` }, { immediate:true })
let refreshTimer:number | undefined
const refresh = () => { if (!document.hidden && !document.querySelector('dialog[open]')) void refreshState() }
onMounted(() => { void load(); window.addEventListener('focus', refresh);window.addEventListener('keydown',searchShortcut); refreshTimer = window.setInterval(refresh, 30000) })
onBeforeUnmount(() => { window.removeEventListener('focus', refresh);window.removeEventListener('keydown',searchShortcut); window.clearInterval(refreshTimer) })
</script>
<template>
  <div class="app-shell">
    <a class="skip-link" href="#main-content">跳到主要内容</a>
    <header class="app-header">
      <div class="app-header-inner">
        <RouterLink class="brand" to="/items" aria-label="家中物品首页">
          <span class="brand-mark"><img :src="appIcon" alt="" width="44" height="44"/></span>
          <span class="brand-copy"><strong>家中物品</strong><span :title="state.family_name">{{state.family_name}}</span></span>
        </RouterLink>
        <nav class="main-nav" aria-label="主导航">
          <RouterLink v-for="n in nav" :key="n.to" :to="n.to" :class="{'router-link-active':n.to==='/ai'&&route.path==='/ai/setup'}"><component :is="n.icon" :size="19" aria-hidden="true"/><span>{{n.label}}</span></RouterLink>
        </nav>
        <div class="sidebar-note"><span class="activity-dot" aria-hidden="true"/>数据保存在本机</div>
      </div>
    </header>
    <main id="main-content" class="main-content" tabindex="-1">
      <header class="page-header" :class="{'ai-page-header':route.path==='/ai'||route.path==='/ai/setup'}">
        <div class="page-heading"><h1>{{route.meta.title}}</h1><p>{{route.meta.description}}</p></div>
        <button class="global-search-trigger" aria-label="搜索家中物品" :disabled="!ready" @click="searching=true"><Search :size="19" aria-hidden="true"/><span>搜索家中物品</span><kbd>Ctrl K</kbd></button>
        <div class="page-tools"><span class="member-chip"><span aria-hidden="true">{{currentMember.slice(0,1)}}</span><span class="member-name">{{currentMember}}</span></span><button class="button secondary refresh-button" :disabled="refreshing || loading" :aria-busy="refreshing" aria-label="刷新共享数据" title="重新读取本机已保存的数据，共用此实例时也会读取家人的修改。数据会自动保存，此按钮不负责设备间同步。" @click="load"><RefreshCw :size="18" :class="{spin:refreshing}" aria-hidden="true"/><span>{{refreshing?'读取中…':'刷新数据'}}</span></button></div>
      </header>
      <p v-if="state.demo" class="demo-note">当前使用独立试用数据库，修改仅保存在这里。</p>
      <div v-if="!ready && loading" class="page-state" role="status"><RefreshCw :size="24" class="spin" aria-hidden="true"/><p>正在读取家中物品…</p></div>
      <div v-else-if="!ready && loadError" class="page-state error-panel" role="alert"><AlertCircle :size="28" aria-hidden="true"/><div><h2>暂时无法读取数据</h2><p>{{loadError}}</p></div><button class="button secondary" @click="load">重试</button></div>
      <template v-else>
        <div v-if="loadError" class="action-message action-error refresh-error" role="alert"><AlertCircle :size="18" aria-hidden="true"/><span>刷新未完成，当前内容仍保留。{{loadError}}</span><button class="button secondary compact" :disabled="refreshing" @click="load">重试</button></div>
        <RouterView/>
      </template>
    </main>
    <GlobalSearch v-if="searching" @close="searching=false"/>
    <ConfirmationHost/>
  </div>
</template>
