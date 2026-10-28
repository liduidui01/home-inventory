<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Boxes,BellRing,ListChecks,Settings,RefreshCw } from 'lucide-vue-next'
import { state,currentMember,loading,loadError,load } from './store'
const route=useRoute()
const nav=[{to:'/items',label:'物品',icon:Boxes},{to:'/reminders',label:'提醒',icon:BellRing},{to:'/lists',label:'清单',icon:ListChecks},{to:'/settings',label:'设置',icon:Settings}]
watch(()=>route.path,()=>{document.title=`${String(route.meta.title||'家中物品')} · 家中物品`})
let refreshTimer:number|undefined
const refresh=()=>{if(!document.hidden&&!document.querySelector('dialog[open]'))void load()}
onMounted(()=>{void load();window.addEventListener('focus',refresh);refreshTimer=window.setInterval(refresh,30000)})
onBeforeUnmount(()=>{window.removeEventListener('focus',refresh);window.clearInterval(refreshTimer)})
</script>
<template><div class="app-shell"><header class="app-header"><div class="app-header-inner"><RouterLink class="brand" to="/items"><Boxes :size="24" aria-hidden="true"/><strong>{{state.family_name}}</strong></RouterLink><nav class="main-nav" aria-label="主导航"><RouterLink v-for="n in nav" :key="n.to" :to="n.to"><component :is="n.icon" :size="18" aria-hidden="true"/>{{n.label}}</RouterLink></nav></div></header><main id="main-content" class="main-content" tabindex="-1"><header class="page-header"><div><h1>{{route.meta.title}}</h1><p>{{route.meta.description}}</p></div><div class="page-tools"><span class="muted">{{currentMember}}</span><button class="icon-button" aria-label="刷新共享数据" title="刷新共享数据" @click="load"><RefreshCw :size="18" aria-hidden="true"/></button></div></header><p v-if="state.demo" class="demo-note">当前使用独立试用数据库，修改仅保存在这里。</p><p v-if="loading" class="page-state" role="status">正在读取…</p><div v-else-if="loadError" class="page-state" role="alert"><p>{{loadError}}</p><button class="button secondary" @click="load">重试</button></div><RouterView v-else/></main></div></template>
