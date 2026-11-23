<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {Archive,ArrowLeft,CalendarDays,MessageCircle,Settings2} from 'lucide-vue-next'
import {startInsights} from '../ai/insights'
import {installAndroidInteraction} from '../lib/android-interaction'
import {load,loadError,ready,refreshState,refreshing,state} from '../store'
import ConfirmationHost from '../components/ConfirmationHost.vue'
import ActionFeedback from '../components/ActionFeedback.vue'
const route=useRoute(),router=useRouter()
const assistant=computed(()=>route.path==='/assistant')
const subpage=computed(()=>route.path==='/settings'||route.path.endsWith('/edit'))
const tabs=[
 {path:'/reminders',title:'待办',icon:CalendarDays},
 {path:'/assistant',title:'助手',icon:MessageCircle},
 {path:'/items',title:'物品',icon:Archive},
]
const active=(path:string)=>route.path===path||route.path.startsWith(path+'/')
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
 window.removeEventListener('focus',refresh)
 document.removeEventListener('visibilitychange',refresh)
})
watch(()=>route.meta.title,title=>{document.title=(title||'待办')+' · 家中物品'},{immediate:true})
function back(){
 if(router.options.history.state.back)router.back()
 else void router.replace('/reminders')
}
</script>
<template>
 <div class="android-workspace android-shell" :class="{'assistant-shell':assistant}">
  <main id="main-content" class="main-content android-main" :class="{'assistant-main':assistant,'settings-main':route.path==='/settings'}">
   <header v-if="subpage||assistant" class="android-topbar" :class="{'android-assistant-header':assistant,'android-subpage-header':subpage}">
    <button v-if="subpage" type="button" class="android-icon" aria-label="返回" @click="back"><ArrowLeft :size="21"/></button>
    <h1>{{route.meta.title}}</h1>
    <RouterLink v-if="assistant" class="android-icon" to="/settings?section=ai" aria-label="助手设置"><Settings2 :size="21"/></RouterLink>
   </header>
   <p v-if="state.demo" class="android-note">独立试用空间</p>
   <div v-if="!ready" class="android-empty" :role="loadError?'alert':'status'">
    <p>{{loadError||'正在打开你的家…'}}</p>
    <button v-if="loadError" type="button" class="android-pill" @click="load">重试</button>
   </div>
   <template v-else>
    <button v-if="loadError" type="button" class="android-note android-retry" :disabled="refreshing" @click="load">读取失败，点击重试</button>
    <RouterView v-slot="{ Component }">
     <KeepAlive include="AndroidToday,AndroidItems,AiDaily">
      <component :is="Component"/>
     </KeepAlive>
    </RouterView>
   </template>
  </main>
  <nav v-if="!subpage" class="android-tabs" aria-label="主导航">
   <RouterLink v-for="tab in tabs" :key="tab.path" :to="tab.path" :aria-current="active(tab.path)?'page':undefined" :class="{selected:active(tab.path)}">
    <component :is="tab.icon" :size="21" aria-hidden="true"/><span>{{tab.title}}</span>
   </RouterLink>
  </nav>
  <ConfirmationHost/><ActionFeedback/>
 </div>
</template>
