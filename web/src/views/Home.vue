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
  <section class="home-shortcuts" aria-label="需要留意的物品"><RouterLink v-for="s in shortcuts" :key="s.scope" :data-scope="s.scope" :class="{'has-attention':s.count>0}" :to="{path:'/items',query:{scope:s.scope}}"><component :is="s.icon" :size="20" aria-hidden="true"/><span>{{s.label}}</span><strong>{{s.count}}<small> 条</small></strong></RouterLink></section>
  <div class="home-group-heading"><div class="home-group-tabs" role="group" aria-label="按收纳资料分组"><button v-for="(label,key) in kinds" :key="key" :aria-pressed="groupBy===key" @click="groupBy=key">{{label}}</button></div><RouterLink :to="{path:'/settings',query:{section:'storage',kind:groupBy}}">管理{{kinds[groupBy]}}<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div>
  <section class="home-groups" :aria-label="`按${kinds[groupBy]}浏览物品`">
   <article v-for="group in groups" :key="group.value" class="home-group-card"><RouterLink class="home-group-link" :to="{path:'/items',query:{[groupBy]:group.value,empty:group.value?'':groupBy}}"><MapPin v-if="groupBy==='location'" :size="19" aria-hidden="true"/><strong>{{group.value||`未填写${kinds[groupBy]}`}}</strong><small>{{group.items.length}} 条记录</small><ChevronRight :size="18" aria-hidden="true"/></RouterLink><div v-if="group.previews.length" class="home-group-previews"><div v-for="item in group.previews" :key="item.id" class="home-preview"><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/><RouterLink v-else class="home-preview-placeholder" :to="{path:'/items',query:{item:item.id}}" :aria-label="`查看${item.name}`"><Package :size="24" aria-hidden="true"/></RouterLink><span>{{item.name}}</span></div></div><p v-else class="home-group-empty">还没有物品存放在这里</p></article>
  </section>
  <div v-if="!groups.length" class="empty-state"><Package :size="32" aria-hidden="true"/><h2>从一件物品开始收纳</h2><p>记下名称、位置和数量，需要时就能找到。</p><RouterLink class="button primary" to="/items?add=1">登记物品</RouterLink></div>
 </section>
</template>

<style>
.mobile-home{max-width:1280px;margin:0 auto}
.home-welcome{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:8px 0 20px}
.home-welcome>div{min-width:0}.home-welcome h1{margin:2px 0 0;font-size:30px;line-height:1.4;overflow-wrap:anywhere;letter-spacing:.02em}
.home-welcome p{font-size:13px;color:var(--muted);margin:0;line-height:1.7}
.home-ai{display:flex;align-items:center;flex-shrink:0;gap:7px;min-height:48px;padding:8px 12px;border:1px solid var(--line);border-radius:8px;color:var(--green-dark);background:var(--surface);font-size:14px;text-decoration:none}
.home-ai:hover{background:var(--green-soft)}
.mobile-home .home-search{width:100%;height:56px;margin:0 0 16px;background:var(--surface);padding:0 4px 0 14px}
.mobile-home .home-search input{min-width:0;font-size:16px}.mobile-home .home-search .button{min-height:48px;padding:8px 12px;border:0;background:var(--green-soft);flex-shrink:0;color:var(--green-dark)}
.home-shortcuts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.home-shortcuts>a{display:grid;grid-template-columns:20px minmax(0,1fr) auto;align-items:center;gap:10px;min-height:76px;min-width:0;padding:16px;border-right:1px solid var(--line);text-decoration:none;color:var(--muted);transition:background-color var(--motion-fast) ease}
.home-shortcuts>a:last-child{border-right:0}.home-shortcuts>a:hover{background:var(--surface-muted)}
.home-shortcuts>a>span{font-size:13px;color:var(--ink)}.home-shortcuts strong{font-size:24px;line-height:1.2;color:var(--ink);font-variant-numeric:tabular-nums;white-space:nowrap}.home-shortcuts small{font-size:12px;color:var(--muted);font-weight:400}
.home-shortcuts .has-attention[data-scope=expired]>svg,.home-shortcuts .has-attention[data-scope=expired]>strong{color:var(--red)}
.home-shortcuts .has-attention[data-scope=upcoming]>svg,.home-shortcuts .has-attention[data-scope=low]>svg{color:var(--amber)}
.home-group-heading{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:24px 0 12px}
.home-group-tabs{display:flex;min-width:0;padding:3px;background:var(--surface-muted);border:1px solid var(--line);border-radius:10px}
.home-group-tabs button{min-width:56px;min-height:44px;padding:8px 12px;border:0;border-radius:7px;background:transparent;color:var(--muted);font:inherit;font-size:14px;cursor:pointer;transition:background-color var(--motion-fast) ease}
.home-group-tabs button[aria-pressed=true]{color:var(--green-dark);background:var(--surface);font-weight:600;box-shadow:var(--shadow-soft)}
.home-group-heading>a{display:flex;align-items:center;gap:2px;min-height:48px;font-size:13px;color:var(--muted);text-decoration:none;flex-shrink:0}
.home-groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.home-group-card{min-width:0;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:0 16px 16px;box-shadow:var(--shadow-soft)}
.home-group-link{display:flex;align-items:center;gap:8px;min-height:60px;padding:8px 0;text-decoration:none}.home-group-link>strong{min-width:0;flex:1;font-size:15px;overflow-wrap:anywhere}.home-group-link>svg{flex-shrink:0;color:var(--green)}.home-group-link>small{white-space:nowrap;color:var(--muted);font-size:12px}
.home-group-previews{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.home-preview{min-width:0}
.home-preview .item-photo,.home-preview-placeholder{display:grid;place-items:center;width:100%;height:92px;margin:0;border-radius:8px;background:var(--surface-muted);color:var(--green)}
.home-preview .item-photo-zoom{display:none}.home-preview>span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;margin-top:6px;color:var(--muted)}
.home-group-empty{font-size:13px;color:var(--muted);margin:4px 0 8px}
@media(max-width:1100px){.home-shortcuts>a{grid-template-columns:20px minmax(0,1fr);gap:6px 10px}.home-shortcuts strong{grid-column:2;font-size:22px}}
@media(max-width:650px){
 .home-welcome{padding:4px 0 18px}.home-welcome h1{font-size:26px}.home-ai{font-size:13px;padding:8px 10px}
 .home-shortcuts{grid-template-columns:repeat(2,minmax(0,1fr))}.home-shortcuts>a{grid-template-columns:20px minmax(0,1fr) auto;min-height:62px;padding:10px;gap:7px}.home-shortcuts strong{grid-column:auto;font-size:20px}.home-shortcuts small{display:none}.home-shortcuts>a:nth-child(2){border-right:0}.home-shortcuts>a:nth-child(-n+2){border-bottom:1px solid var(--line)}
 .home-group-heading{margin-top:18px}.home-group-tabs button{min-width:48px;min-height:48px;padding:8px}.home-groups{grid-template-columns:minmax(0,1fr);gap:12px}.home-group-card{padding:0 12px 12px}.home-preview .item-photo,.home-preview-placeholder{height:64px}.home-group-previews{gap:8px}
}
</style>
