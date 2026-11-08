<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Archive, CalendarClock, CircleAlert, PackageMinus, Search, MessageSquareText, MapPin, ChevronRight, Package } from 'lucide-vue-next'
import { state, currentMember } from '../store'
import ItemPhoto from '../components/ItemPhoto.vue'
const router=useRouter(),query=ref(''),groupBy=ref<'location'|'category'|'state'>('location')
const kinds={location:'位置',category:'分类',state:'状态'}
const active=computed(()=>state.value.items.filter(item=>!item.archived_at))
const shortcuts=computed(()=>[
 {scope:'upcoming',label:'即将过期',icon:CalendarClock,count:active.value.filter(i=>i.attention&&i.days_left!==null&&i.days_left>=0).length},
 {scope:'expired',label:'已过期',icon:CircleAlert,count:active.value.filter(i=>i.days_left!==null&&i.days_left<0).length},
 {scope:'low',label:'库存不足',icon:PackageMinus,count:active.value.filter(i=>i.low_stock).length},
 {scope:'archive',label:'物品归档',icon:Archive,count:state.value.items.filter(i=>i.archived_at).length},
])
const groups=computed(()=>{
 const kind=groupBy.value,map=new Map<string,typeof active.value>()
 for(const option of state.value.metadata)if(option.kind===kind)map.set(option.value,[])
 for(const item of active.value){const key=item[kind];if(!map.has(key))map.set(key,[]);map.get(key)!.push(item)}
 return [...map].map(([value,items])=>({value,items,previews:items.slice(0,4)}))
})
function search(){void router.push({path:'/items',query:query.value.trim()?{q:query.value.trim()}:{}})}
</script>
<template>
 <section class="mobile-home">
  <header class="home-welcome"><div><p>{{currentMember}}的收纳日常</p><h1>{{state.family_name||'家中物品'}}</h1></div><RouterLink class="home-ai" to="/assistant"><MessageSquareText :size="22" aria-hidden="true"/><span>AI 助手</span></RouterLink></header>
  <form class="home-search search-field" @submit.prevent="search"><Search :size="20" aria-hidden="true"/><label class="sr-only" for="home-search">搜索家中物品</label><input id="home-search" v-model="query" type="search" placeholder="找一找，物品放在哪里"/><button type="submit" class="button secondary">搜索</button></form>
  <section class="home-shortcuts" aria-label="需要留意的物品"><RouterLink v-for="s in shortcuts" :key="s.scope" :to="{path:'/items',query:{scope:s.scope}}"><component :is="s.icon" :size="23" aria-hidden="true"/><span>{{s.label}}</span><strong>{{s.count}}<small> 条</small></strong></RouterLink></section>
  <div class="home-group-heading"><div class="home-group-tabs" role="group" aria-label="按收纳资料分组"><button v-for="(label,key) in kinds" :key="key" :aria-pressed="groupBy===key" @click="groupBy=key">{{label}}</button></div><RouterLink :to="{path:'/settings',query:{section:'storage',kind:groupBy}}">管理{{kinds[groupBy]}}<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div>
  <section class="home-groups" :aria-label="`按${kinds[groupBy]}浏览物品`">
   <article v-for="group in groups" :key="group.value" class="home-group-card"><RouterLink class="home-group-link" :to="{path:'/items',query:{[groupBy]:group.value,empty:group.value?'':groupBy}}"><MapPin v-if="groupBy==='location'" :size="19" aria-hidden="true"/><strong>{{group.value||`未填写${kinds[groupBy]}`}}</strong><small>{{group.items.length}} 条记录</small><ChevronRight :size="18" aria-hidden="true"/></RouterLink><div v-if="group.previews.length" class="home-group-previews"><div v-for="item in group.previews" :key="item.id" class="home-preview"><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/><RouterLink v-else class="home-preview-placeholder" :to="{path:'/items',query:{item:item.id}}" :aria-label="`查看${item.name}`"><Package :size="24" aria-hidden="true"/></RouterLink><span>{{item.name}}</span></div></div><p v-else class="home-group-empty">还没有物品存放在这里</p></article>
  </section>
  <div v-if="!groups.length" class="empty-state"><Package :size="32" aria-hidden="true"/><h2>从一件物品开始收纳</h2><p>点底部的“＋”登记物品，也可以先管理{{kinds[groupBy]}}。</p><RouterLink class="button secondary" :to="{path:'/settings',query:{section:'storage',kind:groupBy}}">管理{{kinds[groupBy]}}</RouterLink></div>
 </section>
</template>
