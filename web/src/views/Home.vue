<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { Archive, CalendarClock, CircleAlert, PackageMinus, MessageSquareText, MapPin, ChevronRight, Package, Pencil } from 'lucide-vue-next'
import { state, currentMember } from '../store'
import ItemPhoto from '../components/ItemPhoto.vue'
import PageControls from '../components/PageControls.vue'
import {familyDrafts} from '../lib/drafts'
import {getUiContext} from '../lib/ui-actions'
import homeOrganizer from '../assets/home-shelf-line-art.webp'
const groupBy=ref<'location'|'category'|'state'>('location')
const groupPage=ref(1),drafts=ref<Awaited<ReturnType<typeof familyDrafts>>>([])
const recent=computed(()=>active.value.slice(0,5))
const tasks=computed(()=>state.value.reminders.filter(r=>!r.done&&r.attention).sort((a,b)=>a.due_date.localeCompare(b.due_date)||a.id-b.id).slice(0,3))
onMounted(async()=>{try{const c=await getUiContext();drafts.value=(await familyDrafts(c.generation)).slice(0,3)}catch{/* Reading drafts must not block the overview. */}})
function draftPath(kind:string,id:number|null){return kind==='item'?(id?'/items/'+id+'?edit=1':'/items?add=1'):kind==='reminder'?'/reminders?'+(id?'edit='+id:'add=1'):'/lists?'+(id?'edit='+id:'add=1')}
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
</script>
<template>
 <section class="mobile-home">
  <header class="home-welcome">
   <div class="home-welcome-copy">
    <p>{{new Date().toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'})}} · {{currentMember}}</p>
    <strong>在库 {{active.length}} 条物品</strong>
    <RouterLink class="overview-link" to="/items">查看物品<ChevronRight :size="16" aria-hidden="true"/></RouterLink>
   </div>
   <img :src="homeOrganizer" alt="" width="960" height="640" decoding="async"/>
  </header>
  <section class="home-shortcuts" aria-label="需要留意的物品"><RouterLink v-for="s in shortcuts" :key="s.scope" :data-scope="s.scope" :class="{'has-attention':s.count>0}" :to="{path:'/items',query:{scope:s.scope}}"><component :is="s.icon" :size="20" aria-hidden="true"/><span>{{s.label}}</span><strong>{{s.count}}<small> 条</small></strong></RouterLink></section>
  <section class="overview-panel overview-tasks">
   <div class="overview-heading"><h2>近期家庭待办</h2><RouterLink to="/reminders">全部待办<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div>
   <RouterLink v-for="task in tasks" :key="task.id" class="overview-task" :to="{path:'/reminders',query:{focus:task.id}}">
    <CalendarClock :size="20" aria-hidden="true"/><span><strong>{{task.name}}</strong><small>{{(task.days_left??0)<0?'已逾期':task.days_left===0?'今天':'接下来'}} · {{task.due_date}}</small></span><ChevronRight :size="17" aria-hidden="true"/>
   </RouterLink>
   <p v-if="!tasks.length" class="overview-empty">近期没有待处理的家庭待办。</p>
   <RouterLink class="overview-assistant" :to="{path:'/assistant',query:{prompt:'帮我看看最近有哪些到期物品、库存不足和家庭待办需要处理。'}}">
    <MessageSquareText :size="18" aria-hidden="true"/>用助手梳理近期待办<ChevronRight :size="16" aria-hidden="true"/>
   </RouterLink>
  </section>
  <section v-if="drafts.length" class="overview-panel overview-drafts"><div class="overview-heading"><h2>从上次继续</h2><span class="muted small">草稿仅保存在这台设备</span></div><RouterLink v-for="entry in drafts" :key="entry.key" class="overview-task" :to="draftPath(entry.kind,entry.target)"><Pencil :size="18" aria-hidden="true"/><span><strong>{{entry.title}}</strong><small>尚未保存到家庭数据</small></span><ChevronRight :size="17" aria-hidden="true"/></RouterLink></section>
  <section v-if="recent.length" class="overview-recent"><div class="overview-heading"><h2>最近的物品</h2><RouterLink to="/items">查看全部<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div><div class="recent-grid"><RouterLink v-for="item in recent" :key="item.id" class="recent-item" :to="'/items/'+item.id"><span class="recent-image"><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name" thumbnail/><Package v-else :size="30" aria-hidden="true"/></span><strong>{{item.name}}</strong><small>{{item.location||'未填写位置'}}</small><span class="recent-quantity">{{item.quantity}} {{item.unit}}</span></RouterLink></div></section>
  <div class="home-group-heading"><div class="section-tabs" role="group" aria-label="按收纳资料分组"><button v-for="(label,key) in kinds" :key="key" :aria-pressed="groupBy===key" @click="groupBy=key;groupPage=1">{{label}}</button></div><RouterLink :to="{path:'/settings',query:{section:'storage',kind:groupBy}}">管理{{kinds[groupBy]}}<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div>
  <section v-if="groups.length" class="home-groups" :aria-label="`按${kinds[groupBy]}浏览物品`">
   <RouterLink v-for="group in groups.slice((groupPage-1)*12,groupPage*12)" :key="group.value" class="home-group-link"
    :to="{path:'/items',query:{[groupBy]:group.value,empty:group.value?'':groupBy}}">
    <MapPin v-if="groupBy==='location'" :size="18" aria-hidden="true"/>
    <span><strong>{{group.value||`未填写${kinds[groupBy]}`}}</strong><small v-if="group.previews.length">{{group.previews.slice(0,3).map(item=>item.name).join('、')}}</small></span>
    <small>{{group.items.length}} 件</small><ChevronRight :size="16" aria-hidden="true"/>
   </RouterLink>
  </section>
  <PageControls v-model:page="groupPage" :total="groups.length" :page-size="12" label="收纳分组"/>
  <div v-if="!groups.length" class="empty-state"><Package :size="32" aria-hidden="true"/><h2>从一件物品开始收纳</h2><p>记下名称、位置和数量，需要时就能找到。</p><RouterLink class="button primary" to="/items?add=1">登记物品</RouterLink></div>
 </section>
</template>

<style scoped>
.mobile-home{max-width:1200px;margin:0 auto}
.home-welcome,.overview-heading,.home-group-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}
.home-welcome{align-items:stretch;overflow:hidden;min-height:124px;margin:0 0 16px;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface)}
.home-welcome-copy{flex:1;min-width:0;padding:16px 22px}
.home-welcome p{margin:0 0 2px;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
.home-welcome-copy>strong{display:block;font-size:clamp(1.125rem,2.6vw,1.65rem);line-height:1.35;font-weight:660;font-variant-numeric:tabular-nums}
.home-welcome img{display:block;align-self:stretch;width:38%;max-width:360px;height:auto;min-width:0;object-fit:contain;aspect-ratio:2.4;padding:6px;background:var(--illustration-surface)}
.home-welcome .overview-link{width:fit-content;margin-bottom:-6px}
.home-welcome a,.overview-heading>a,.home-group-heading>a{display:inline-flex;align-items:center;gap:4px;min-height:44px;color:var(--green-dark);text-decoration:none;font-size:13px;flex-shrink:0}
.home-shortcuts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}
.home-shortcuts>a{display:grid;grid-template-columns:20px minmax(0,1fr) auto;align-items:center;gap:10px;min-height:64px;padding:10px 14px;text-decoration:none;color:var(--muted)}
.home-shortcuts>a:not(:last-child){border-right:1px solid var(--line)}
.home-shortcuts>a:hover,.overview-task:hover,.recent-item:hover,.home-group-link:hover{background:var(--surface-muted)}
.home-shortcuts>a>span{color:var(--ink);font-size:13px;overflow-wrap:anywhere}
.home-shortcuts strong,.recent-quantity{color:var(--ink);font-variant-numeric:tabular-nums;white-space:nowrap}
.home-shortcuts strong{font-size:21px}
.home-shortcuts>a svg{color:var(--green-dark);stroke-width:1.75}
.home-shortcuts small{display:none}
.home-shortcuts .has-attention[data-scope=expired] :is(svg,strong){color:var(--red)}
.home-shortcuts .has-attention[data-scope=upcoming] :is(svg,strong),.home-shortcuts .has-attention[data-scope=low] :is(svg,strong){color:var(--amber)}
.overview-panel,.overview-recent,.home-groups{min-width:0;margin:20px 0;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}
.overview-panel,.overview-recent{padding:8px 16px}
.overview-heading h2{font-size:16px;margin:0;line-height:1.45}
.overview-task,.recent-item,.home-group-link{display:flex;align-items:center;gap:10px;min-height:60px;padding:10px 4px;border-top:1px solid var(--line);min-width:0;text-decoration:none;color:var(--ink)}
.overview-task>span,.home-group-link>span{flex:1;min-width:0}
.overview-task svg,.home-group-link svg,.overview-assistant svg{flex-shrink:0;color:var(--muted)}
.overview-task strong,.home-group-link strong{font-weight:600;display:block;overflow-wrap:anywhere}
.overview-task small,.home-group-link small,.recent-item small,.overview-empty{color:var(--muted);font-size:13px}
.overview-empty{margin:0;padding:12px 4px}
.overview-assistant{display:flex;align-items:center;gap:8px;min-height:44px;border-top:1px solid var(--line);font-size:13px;text-decoration:none;color:var(--green-dark)}
.overview-assistant svg:first-child{color:inherit}
.overview-assistant svg:last-child{margin-left:auto}
.recent-item{display:grid;grid-template-columns:40px minmax(0,1fr) minmax(0,1fr) auto;font-size:14px}
.recent-image{display:grid;place-items:center;aspect-ratio:1;width:40px;overflow:hidden;background:var(--surface-muted);border-radius:9px;color:var(--muted)}
.recent-image :deep(.item-photo){width:100%;height:100%;margin:0;border-radius:0}
.recent-image>svg{width:19px;height:19px}
.recent-item strong,.recent-item small{overflow-wrap:anywhere;min-width:0}
.recent-quantity{justify-self:end}
.home-group-heading{margin:20px 0 0}
.home-groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:8px 0}
.home-group-link{padding:10px 14px}
.home-group-link:nth-child(-n+2){border-top:0}
.home-group-link:nth-child(odd){border-right:1px solid var(--line)}
.home-group-link>small{flex-shrink:0}
.home-group-link>span small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:1050px){
 .home-shortcuts>a{grid-template-columns:minmax(0,1fr) auto;gap:8px}
 .home-shortcuts>a>svg{display:none}
}
@media(max-width:767px){
 .home-welcome{margin-top:-6px}
 .home-shortcuts{grid-template-columns:repeat(2,minmax(0,1fr))}
 .home-shortcuts>a{min-height:48px}
 .home-shortcuts>a:nth-child(2){border-right:0}
 .home-shortcuts>a:nth-child(-n+2){border-bottom:1px solid var(--line)}
 .overview-panel,.overview-recent{margin:14px 0;padding:4px 12px}
 .recent-item{grid-template-columns:40px minmax(0,1fr) auto;gap:2px 10px}
 .recent-image{grid-row:1/3}
 .recent-item small{grid-column:2;grid-row:2}
 .recent-quantity{grid-column:3;grid-row:1/3}
 .home-groups{grid-template-columns:minmax(0,1fr)}
 .home-group-link:nth-child(odd){border-right:0}
 .home-group-link:nth-child(2){border-top:1px solid var(--line)}
}
</style>
