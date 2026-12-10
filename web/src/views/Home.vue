<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { Archive, CalendarClock, CircleAlert, PackageMinus, MessageSquareText, MapPin, ChevronRight, Package, Pencil, Tags, Layers3 } from 'lucide-vue-next'
import { state, currentMember } from '../store'
import ItemPhoto from '../components/ItemPhoto.vue'
import PageControls from '../components/PageControls.vue'
import InventoryTile from '../components/InventoryTile.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import {familyDrafts} from '../lib/drafts'
import {getUiContext} from '../lib/ui-actions'
import homeOrganizer from '../assets/pantry-cover.svg'
const groupBy=ref<'location'|'category'|'state'>('location')
const groupPage=ref(1),drafts=ref<Awaited<ReturnType<typeof familyDrafts>>>([])
const recent=computed(()=>active.value.slice(0,5))
const tasks=computed(()=>state.value.reminders.filter(r=>!r.done&&r.attention).sort((a,b)=>a.due_date.localeCompare(b.due_date)||a.id-b.id).slice(0,3))
onMounted(async()=>{try{const c=await getUiContext();drafts.value=(await familyDrafts(c.generation)).slice(0,3)}catch{/* Reading drafts must not block the overview. */}})
function draftPath(kind:string,id:number|null){return kind==='item'?(id?'/items/'+id+'?edit=1':'/items?add=1'):kind==='reminder'?'/reminders?'+(id?'edit='+id:'add=1'):'/lists?'+(id?'edit='+id:'add=1')}
const kinds={location:'位置',category:'分类',state:'状态'}
const groupsBy=[
 {value:'location',label:kinds.location},
 {value:'category',label:kinds.category},
 {value:'state',label:kinds.state},
] as const
const groupIcons={location:MapPin,category:Tags,state:Layers3}
function selectGrouping(value:typeof groupBy.value){
 if(groupBy.value===value)return
 groupBy.value=value
 groupPage.value=1
}
const active=computed(()=>state.value.items.filter(item=>!item.archived_at))
const shortcuts=computed(()=>[
 {scope:'upcoming',label:'即将过期',icon:CalendarClock,tone:'yellow',count:active.value.filter(i=>i.attention&&i.days_left!==null&&i.days_left>=0).length},
 {scope:'expired',label:'已过期',icon:CircleAlert,tone:'red',count:active.value.filter(i=>i.days_left!==null&&i.days_left<0).length},
 {scope:'low',label:'库存不足',icon:PackageMinus,tone:'blue',count:active.value.filter(i=>i.low_stock).length},
 {scope:'archive',label:'物品归档',icon:Archive,tone:'green',count:state.value.items.filter(i=>i.archived_at).length},
] as const)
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
    <h2>在库 <b>{{active.length}}</b> 条物品</h2>
    <RouterLink class="overview-link button primary" to="/items">查看物品<ChevronRight :size="16" aria-hidden="true"/></RouterLink>
   </div>
   <img :src="homeOrganizer" alt="" width="960" height="640" decoding="async"/>
  </header>
  <section class="home-shortcuts" aria-label="需要留意的物品">
   <InventoryTile v-for="s in shortcuts" :key="s.scope" :data-scope="s.scope" :icon="s.icon"
    :label="s.label" :tone="s.tone" :count="s.count" :to="{path:'/items',query:{scope:s.scope}}"/>
  </section>
  <div class="overview-columns" :class="{'has-recent':recent.length}">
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
  <section v-if="recent.length" class="overview-recent"><div class="overview-heading"><h2>最近的物品</h2><RouterLink to="/items">查看全部<ChevronRight :size="16" aria-hidden="true"/></RouterLink></div><div class="recent-grid"><RouterLink v-for="item in recent" :key="item.id" class="recent-item" :to="'/items/'+item.id"><span class="recent-image"><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name" thumbnail/><Package v-else :size="30" aria-hidden="true"/></span><strong>{{item.name}}</strong><small>{{item.location||'未填写位置'}}</small><span class="recent-quantity">{{item.quantity}} {{item.unit}}</span></RouterLink></div></section>
  </div>
  <section v-if="drafts.length" class="overview-panel overview-drafts"><div class="overview-heading"><h2>从上次继续</h2><span class="muted small">草稿仅保存在这台设备</span></div><RouterLink v-for="entry in drafts" :key="entry.key" class="overview-task" :to="draftPath(entry.kind,entry.target)"><Pencil :size="18" aria-hidden="true"/><span><strong>{{entry.title}}</strong><small>尚未保存到家庭数据</small></span><ChevronRight :size="17" aria-hidden="true"/></RouterLink></section>
  <div class="home-group-heading">
   <h2>收纳分组</h2>
   <RouterLink :to="{path:'/settings',query:{section:'storage',kind:groupBy}}">管理{{kinds[groupBy]}}<ChevronRight :size="16" aria-hidden="true"/></RouterLink>
  </div>
  <SegmentedControl :model-value="groupBy" :options="groupsBy" label="按收纳资料分组" @update:model-value="selectGrouping"/>
  <section v-if="groups.length" class="home-groups" :aria-label="`按${kinds[groupBy]}浏览物品`">
   <RouterLink v-for="group in groups.slice((groupPage-1)*12,groupPage*12)" :key="group.value" class="home-group-link"
    :to="{path:'/items',query:{[groupBy]:group.value,empty:group.value?'':groupBy}}">
    <component :is="groupIcons[groupBy]" :size="18" aria-hidden="true"/>
    <span><strong>{{group.value||`未填写${kinds[groupBy]}`}}</strong><small v-if="group.previews.length">{{group.previews.slice(0,3).map(item=>item.name).join('、')}}</small></span>
    <small>{{group.items.length}} 件</small><ChevronRight :size="16" aria-hidden="true"/>
   </RouterLink>
  </section>
  <PageControls v-model:page="groupPage" :total="groups.length" :page-size="12" label="收纳分组"/>
  <div v-if="!groups.length" class="empty-state"><Package :size="32" aria-hidden="true"/><h2>从一件物品开始收纳</h2><p>记下名称、位置和数量，需要时就能找到。</p><RouterLink class="button primary" to="/items?add=1">登记物品</RouterLink></div>
 </section>
</template>

<style scoped>
.mobile-home { max-width: 1200px; margin-inline: auto; }
.home-welcome {
 display: grid;
 grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
 align-items: center;
 overflow: hidden;
 margin-bottom: 18px;
 border: 1px solid var(--cover-border);
 border-radius: var(--radius-feature);
 background: var(--cover-surface);
}
.home-welcome-copy { min-width: 0; padding: clamp(20px, 4vw, 44px); }
.home-welcome p { margin: 0 0 8px; color: var(--muted); font-size: 14px; overflow-wrap: anywhere; }
.home-welcome h2 {
 margin: 0 0 20px;
 font-size: clamp(24px, 3.4vw, 45px);
 line-height: 1.2;
 letter-spacing: -.035em;
 overflow-wrap: anywhere;
}
.home-welcome h2 b { color: var(--accent); font-variant-numeric: tabular-nums; }
.home-welcome img { display: block; width: 100%; height: clamp(180px, 23vw, 274px); object-fit: contain; }
.home-shortcuts { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 14px; }
.overview-columns { display: grid; gap: 18px; margin-block: 24px; }
.overview-panel, .overview-recent {
 min-width: 0;
 padding: 6px clamp(14px, 2vw, 22px) 10px;
 border: 1px solid var(--line);
 border-radius: var(--radius);
 background: var(--surface);
 box-shadow: var(--shadow-soft);
}
.overview-heading, .home-group-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.overview-heading h2, .home-group-heading h2 { font-size: 18px; line-height: 1.4; margin: 0; }
.overview-heading > a, .home-group-heading > a {
 display: inline-flex;
 align-items: center;
 gap: 4px;
 min-height: 48px;
 flex-shrink: 0;
 color: var(--accent-strong);
 font-size: 13px;
 font-weight: 700;
 text-decoration: none;
}
.overview-heading > a:hover, .home-group-heading > a:hover { text-decoration: underline; text-underline-offset: 3px; }
.overview-task, .recent-item, .home-group-link {
 display: flex;
 align-items: center;
 gap: 10px;
 min-height: 56px;
 min-width: 0;
 padding: 8px;
 border-top: 1px solid var(--line);
 color: var(--ink);
 text-decoration: none;
}
.overview-task:hover, .recent-item:hover, .home-group-link:hover { background: var(--surface-muted); border-radius: var(--radius-small); }
.overview-task > span, .home-group-link > span { flex: 1; min-width: 0; }
.overview-task > svg, .home-group-link > svg, .overview-assistant > svg { flex-shrink: 0; color: var(--muted); }
.overview-task > svg:first-child { color: var(--yellow-ink); }
.overview-task strong, .home-group-link strong { display: block; font-weight: 700; overflow-wrap: anywhere; }
.overview-task small, .home-group-link small, .recent-item small, .overview-empty { color: var(--muted); font-size: 13px; }
.overview-empty { margin: 0; padding: 14px 4px; border-top: 1px solid var(--line); }
.overview-assistant {
 display: flex;
 align-items: center;
 gap: 8px;
 min-height: 44px;
 margin: 8px 0 2px;
 padding: 8px 12px;
 border-radius: var(--radius-pill);
 background: var(--accent-soft);
 color: var(--accent-strong);
 font-size: 13px;
 font-weight: 700;
 text-decoration: none;
}
.overview-assistant:hover { outline: 1px solid var(--accent); }
.overview-assistant > svg { color: inherit; }
.overview-assistant > svg:last-child { margin-left: auto; }
.recent-item { display: grid; grid-template-columns: 40px minmax(0,1fr) minmax(0,1fr) auto; font-size: 14px; }
.recent-image {
 display: grid;
 place-items: center;
 width: 40px;
 aspect-ratio: 1;
 overflow: hidden;
 border-radius: var(--radius-small);
 background: var(--blue-soft);
 color: var(--blue-ink);
}
.recent-image :deep(.item-photo) { width: 100%; height: 100%; margin: 0; border-radius: 0; }
.recent-image > svg { width: 20px; height: 20px; }
.recent-item strong, .recent-item small { min-width: 0; overflow-wrap: anywhere; }
.recent-quantity { justify-self: end; font-variant-numeric: tabular-nums; }
.home-group-heading { margin-top: 20px; }
.home-groups { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 10px; margin-block: 12px; }
.home-group-link {
 padding: 10px 14px;
 border: 1px solid var(--line);
 border-radius: var(--radius-small);
 background: var(--surface);
}
.home-group-link > svg:first-child { color: var(--green-ink); }
.home-group-link > small { flex-shrink: 0; }
.home-group-link > span small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (min-width: 1040px) {
 .overview-columns.has-recent { grid-template-columns: minmax(0, .85fr) minmax(0, 1.15fr); align-items: start; }
}
@media (max-width: 767px) {
 .home-welcome { grid-template-columns: minmax(0, 1.12fr) minmax(0, .88fr); }
 .home-welcome-copy { padding: 16px 0 16px 16px; }
 .home-welcome h2 { margin-bottom: 12px; }
 .home-welcome p { font-size: 12px; }
 .home-welcome img { height: auto; transform: scale(1.18); }
 .home-shortcuts { grid-template-columns: repeat(2,minmax(0,1fr)); gap: 10px; }
 .overview-columns { margin-block: 16px; gap: 12px; }
 .recent-item { grid-template-columns: 40px minmax(0,1fr) auto; gap: 2px 10px; }
 .recent-image { grid-row: 1/3; }
 .recent-item small { grid-column: 2; grid-row: 2; }
 .recent-quantity { grid-column: 3; grid-row: 1/3; }
 .home-groups { grid-template-columns: minmax(0,1fr); }
}
</style>
