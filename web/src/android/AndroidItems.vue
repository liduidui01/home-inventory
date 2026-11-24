<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {Archive,ArrowDown,ArrowDownUp,ArrowUp,CalendarClock,Check,ChevronRight,GitCommitVertical,LayoutList,MapPin,Search,Settings2,SlidersHorizontal,X} from 'lucide-vue-next'
import {api,load,messageOf,state} from '../store'
import {validDate} from '../lib/calendar'
import {matchesItem,matchesText} from '../lib/search'
import {confirmAction} from '../lib/confirm'
import {runUiAction,uiBusy,uiPending,uiMessage} from '../lib/ui-actions'
import ItemPhoto from '../components/ItemPhoto.vue'
import Modal from '../components/Modal.vue'
import QuantitySheet from '../components/QuantitySheet.vue'
import type {Item} from '../types'
import {monthTitle,newPurchasePrompt,shortDate,weekday} from './timeline'

type Mode='purchase'|'updated'
type Sort='newest'|'oldest'|'modified'
type Filter='category'|'location'|'scope'
type Scope='all'|'archive'|'low'|'due'|'upcoming'|'expired'
const scopeLabels:Record<Scope,string>={all:'在库',archive:'已移除',low:'低库存',due:'到期提醒',upcoming:'即将到期',expired:'已过期'}
const filters:Record<Filter,string>={category:'分类',location:'位置',scope:'库存状态'}
const route=useRoute(),router=useRouter()
const active=computed(()=>/^\/items(?:\/\d+)?$/.test(route.path))
const details=computed(()=>active.value?Number(route.params.id||0):0)
const item=computed(()=>state.value.items.find(row=>row.id===details.value))
const query=ref(''),category=ref(''),location=ref(''),scope=ref<Scope>('all')
const legacy=ref({state:'',empty:''})
const mode=ref<Mode>('purchase')
const sorting=ref<Record<Mode,Sort>>({purchase:'newest',updated:'modified'})
const viewDraft=ref<{mode:Mode;sorting:Record<Mode,Sort>}>()
const viewOptions=[{value:'purchase' as const,label:'时间线',icon:GitCommitVertical},{value:'updated' as const,label:'信息流',icon:LayoutList}]
const sortOptions=[
 {value:'newest' as const,label:'最近购买',icon:ArrowDown},
 {value:'oldest' as const,label:'最早购买',icon:ArrowUp},
 {value:'modified' as const,label:'最近修改',icon:CalendarClock}
]
const choices=computed(()=>viewDraft.value?.mode==='purchase'?sortOptions.slice(0,2):sortOptions)
const showSearch=ref(false),searchBox=ref<HTMLInputElement>(),chooser=ref<'view'|'filters'>()
const filterKind=ref<Filter>('category'),filterQuery=ref('')
const quantity=ref<'restock'|'consume'>(),error=ref(''),busy=ref(false),limit=ref(30)
try{
 if(localStorage.getItem('household-android-item-mode')==='updated')mode.value='updated'
 const stored=JSON.parse(localStorage.getItem('household-android-item-sorting')||'null')
 if(stored?.purchase==='oldest')sorting.value.purchase='oldest'
 if(stored?.updated==='oldest'||stored?.updated==='newest')sorting.value.updated=stored.updated
}catch{/* Default purchase timeline. */}
function editView(){
 viewDraft.value={mode:mode.value,sorting:{...sorting.value}}
 chooser.value='view'
}
function applyView(){
 if(!viewDraft.value)return
 mode.value=viewDraft.value.mode
 sorting.value=viewDraft.value.sorting
 chooser.value=undefined
 try{
  localStorage.setItem('household-android-item-mode',mode.value)
  localStorage.setItem('household-android-item-sorting',JSON.stringify(sorting.value))
 }catch{/* Apply to current session. */}
}
function stringValue(value:unknown){return typeof value==='string'?value:''}
watch(()=>route.fullPath,(_path,previous)=>{
 if(!active.value)return
 const from=previous?router.resolve(previous):undefined
 const sameInventory=!!from&&/^\/items(?:\/\d+(?:\/edit)?)?$/.test(from.path)
 const incoming=(key:string)=>!sameInventory||from?.query[key]!==route.query[key]
 if(incoming('q')&&typeof route.query.q==='string'){query.value=route.query.q;showSearch.value=true}
 if(incoming('category')&&typeof route.query.category==='string')category.value=route.query.category
 if(incoming('location')&&typeof route.query.location==='string')location.value=route.query.location
 const key=stringValue(route.query.scope) as Scope
 if(incoming('scope')&&Object.prototype.hasOwnProperty.call(scopeLabels,key))scope.value=key
 if((incoming('state')||incoming('empty'))&&(route.query.state||route.query.empty))legacy.value={state:stringValue(route.query.state),empty:stringValue(route.query.empty)}
 error.value=''
},{immediate:true})
watch([query,category,location,scope,mode,sorting],()=>{limit.value=30})
async function toggleSearch(){
 if(showSearch.value&&query.value){query.value='';searchBox.value?.focus();return}
 showSearch.value=!showSearch.value
 if(showSearch.value){await nextTick();searchBox.value?.focus()}
}
function cleanRoute(keys:string[]){
 if(!active.value||!keys.some(key=>route.query[key]!==undefined))return
 const next={...route.query}
 keys.forEach(key=>delete next[key])
 void router.replace({path:route.path,query:next})
}
function clearFilters(){
 category.value='';location.value='';scope.value='all';legacy.value={state:'',empty:''}
 cleanRoute(['category','location','scope','state','empty'])
}
function choose(value:string){
 if(filterKind.value==='category')category.value=value
 else if(filterKind.value==='location')location.value=value
 else scope.value=value as Scope
 cleanRoute([filterKind.value])
 chooser.value=undefined
}
function openFilter(value:Filter='category'){filterKind.value=value;filterQuery.value='';chooser.value='filters'}
const options=computed(()=>{
 if(filterKind.value==='scope')return Object.entries(scopeLabels).map(([value,label])=>({value,label}))
 const field=filterKind.value
 const values=new Set([...state.value.metadata.filter(data=>data.kind===field).map(data=>data.value),...state.value.items.map(row=>row[field])].filter(Boolean))
 return [{value:'',label:'全部'+filters[field]},...[...values].sort((a,b)=>a.localeCompare(b,'zh-CN')).map(value=>({value,label:value}))]
  .filter(option=>matchesText(option.label,filterQuery.value))
})
const selectedOption=computed(()=>filterKind.value==='category'?category.value:filterKind.value==='location'?location.value:scope.value)
function hitsScope(row:Item){
 if(scope.value==='archive')return !!row.archived_at
 if(row.archived_at)return false
 if(scope.value==='low')return row.low_stock
 if(scope.value==='due')return row.attention
 if(scope.value==='upcoming')return row.attention&&row.days_left!==null&&row.days_left>=0
 if(scope.value==='expired')return row.days_left!==null&&row.days_left<0
 return true
}
function updatedTime(value:string){
 const date=value.includes('T')?value:value.replace(' ','T')+'Z'
 return new Date(date).getTime()||0
}
const matched=computed(()=>state.value.items.filter(row=>hitsScope(row)&&(!category.value||row.category===category.value)&&
 (!location.value||row.location===location.value)&&(!legacy.value.state||row.state===legacy.value.state)&&
 (!(legacy.value.empty==='location'||legacy.value.empty==='category'||legacy.value.empty==='state')||!row[legacy.value.empty])&&matchesItem(row,query.value))
 .sort((a,b)=>{
  const sortingMode=sorting.value[mode.value]
  if(sortingMode==='modified')return updatedTime(b.updated_at)-updatedTime(a.updated_at)||b.id-a.id
  const left=validDate(a.purchased_date)?a.purchased_date:''
  const right=validDate(b.purchased_date)?b.purchased_date:''
  if(!left||!right)return Number(!!right)-Number(!!left)||b.id-a.id
  return (sortingMode==='oldest'?left.localeCompare(right):right.localeCompare(left))||b.id-a.id
 }))
const monthGroups=computed(()=>{
 const months=new Map<string,Map<string,Item[]>>()
 for(const row of matched.value.slice(0,limit.value)){
  const day=validDate(row.purchased_date)?row.purchased_date:''
  const month=day.slice(0,7)
  if(!months.has(month))months.set(month,new Map())
  const days=months.get(month)!
  if(!days.has(day))days.set(day,[])
  days.get(day)!.push(row)
 }
 return [...months].map(([month,days])=>({month,days:[...days].map(([day,rows])=>({day,rows}))}))
})
const link=(row:Item)=>({path:'/items/'+row.id,query:route.path==='/items'?route.query:{}})
function closeItem(){
 quantity.value=undefined
 if(route.query.source==='reminders'){
  const {date,range}=route.query
  const back=router.options.history.state.back
  if(typeof back==='string'&&back.startsWith('/reminders')&&!back.startsWith('/reminders/edit'))router.back()
  else void router.replace({path:'/reminders',query:{date,range}})
 }else if(typeof router.options.history.state.back==='string'&&String(router.options.history.state.back).split('?')[0]==='/items')router.back()
 else void router.replace({path:'/items',query:route.query})
}
function openNewBatch(amount:number){
 if(!item.value)return
 const prompt=newPurchasePrompt(item.value,amount)
 quantity.value=undefined
 void router.push({path:'/assistant',query:{prompt}})
}
async function archiveOrRestore(row:Item,action:'archive'|'restore'){
 error.value=''
 try{await runUiAction(action,[row.id]);uiMessage.value=action==='archive'?'已移除，可撤销':'物品已恢复'}
 catch(e){error.value=messageOf(e)}
}
async function remove(row:Item){
 if(busy.value||!await confirmAction({title:'永久删除物品',message:'将删除「'+row.name+'」和它的操作记录，无法恢复。',confirmText:'永久删除',danger:true}))return
 busy.value=true;error.value=''
 try{await api('/items/'+row.id,'DELETE');await load();closeItem()}
 catch(e){error.value=messageOf(e)}
 finally{busy.value=false}
}
function due(row:Item){
 if(row.days_left===null||!row.due_date)return ''
 if(row.days_left<0)return '已过期'
 if(row.days_left===0)return '今天到期'
 if(row.attention)return shortDate(row.due_date)+'到期'
 return ''
}
function modified(row:Item){
 const stamp=updatedTime(row.updated_at)
 if(!stamp)return ''
 const value=new Date(stamp+8*3600000).toISOString()
 return shortDate(value)+' '+value.slice(11,16)
}
</script>
<template>
 <div class="android-inventory">
  <header class="android-topbar">
   <h1>物品</h1>
   <div class="android-tools">
    <button class="android-icon" type="button" aria-label="搜索物品" :aria-expanded="showSearch" @click="toggleSearch"><Search :size="21"/></button>
    <button class="android-icon" type="button" aria-label="切换物品视图" @click="editView"><ArrowDownUp :size="20"/></button>
    <button class="android-icon" type="button" aria-label="筛选物品" @click="openFilter()"><SlidersHorizontal :size="20"/></button>
    <RouterLink class="android-icon" to="/settings" aria-label="设置"><Settings2 :size="21"/></RouterLink>
   </div>
  </header>
  <div v-if="showSearch" class="android-search">
   <Search :size="18" aria-hidden="true"/><input ref="searchBox" v-model="query" type="search" placeholder="搜索名称、位置或分类" aria-label="搜索物品" @input="cleanRoute(['q'])"/>
   <button class="android-icon" type="button" aria-label="关闭搜索" @click="query='';showSearch=false;cleanRoute(['q'])"><X :size="18"/></button>
  </div>
  <div class="android-inventory-meta">
   <span>{{mode==='purchase'?'购买时间线':'信息流'}} · {{sortOptions.find(option=>option.value===sorting[mode])?.label}} · {{matched.length}} 件</span>
   <button v-if="category" class="android-pill" type="button" @click="category='';cleanRoute(['category'])">{{category}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="location" class="android-pill" type="button" @click="location='';cleanRoute(['location'])">{{location}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="scope!=='all'" class="android-pill" type="button" @click="scope='all';cleanRoute(['scope'])">{{scopeLabels[scope]}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="legacy.state||legacy.empty" class="android-pill" type="button" @click="clearFilters">清除筛选 <X :size="13" aria-hidden="true"/></button>
  </div>
  <template v-if="mode==='purchase'">
   <section v-for="group in monthGroups" :key="group.month" class="android-item-month">
    <h2>{{group.month?monthTitle(group.month):'未记购买日期'}}</h2>
    <article v-for="day in group.days" :key="day.day" class="android-day week-group">
     <aside class="android-date-stub" v-if="day.day"><strong>{{Number(day.day.slice(8))}}</strong><small>{{weekday(day.day)}}</small></aside>
     <aside class="android-date-stub" v-else aria-hidden="true">—</aside>
     <div class="android-day-content">
      <RouterLink v-for="row in day.rows" :key="row.id" :to="link(row)" class="android-row android-stock-row">
       <ItemPhoto v-if="row.photo_hash" class="android-thumb" :id="row.id" :hash="row.photo_hash" :name="row.name" thumbnail/>
       <div class="android-row-copy"><strong>{{row.name}}</strong><small>{{[row.location,row.category,due(row)].filter(Boolean).join(' · ')}}</small></div>
       <span class="android-stock-amount">{{row.quantity}} {{row.unit}} <ChevronRight :size="15" aria-hidden="true"/></span>
      </RouterLink>
     </div>
    </article>
   </section>
  </template>
  <div v-else class="android-feed">
   <RouterLink v-for="row in matched.slice(0,limit)" :key="row.id" :to="link(row)" class="android-row android-stock-row">
    <ItemPhoto v-if="row.photo_hash" class="android-thumb" :id="row.id" :hash="row.photo_hash" :name="row.name" thumbnail/>
    <div class="android-row-copy"><strong>{{row.name}}</strong><small>{{[row.location,modified(row),due(row)].filter(Boolean).join(' · ')}}</small></div>
    <span class="android-stock-amount">{{row.quantity}} {{row.unit}} <ChevronRight :size="15" aria-hidden="true"/></span>
   </RouterLink>
  </div>
  <button v-if="limit<matched.length" class="android-pill android-more" type="button" @click="limit+=30">加载更多物品</button>
  <div v-if="!matched.length" class="android-empty">
   <Archive :size="26" aria-hidden="true"/><p>{{query||category||location||scope!=='all'?'没有符合条件的物品':'这里还没有物品'}}</p>
   <button v-if="category||location||scope!=='all'" class="android-pill" type="button" @click="clearFilters">清除筛选</button>
   <RouterLink v-else-if="!query" to="/assistant" class="android-text-button">打开助手登记</RouterLink>
  </div>

  <Modal v-if="active&&chooser==='view'&&viewDraft" title="视图模式" @close="chooser=undefined">
   <div class="android-view-segments" role="group" aria-label="视图模式">
    <button v-for="option in viewOptions" :key="option.value" type="button" :aria-pressed="viewDraft.mode===option.value" @click="viewDraft.mode=option.value"><component :is="option.icon" :size="17" aria-hidden="true"/>{{option.label}}</button>
   </div>
   <p class="android-view-sorting-title">排序</p>
   <div class="android-choice-list" role="group" aria-label="排序">
    <button v-for="option in choices" :key="option.value" type="button" :aria-pressed="viewDraft.sorting[viewDraft.mode]===option.value" @click="viewDraft.sorting[viewDraft.mode]=option.value">
     <span class="android-sort-option"><component :is="option.icon" :size="17" aria-hidden="true"/>{{option.label}}</span>
     <Check v-if="viewDraft.sorting[viewDraft.mode]===option.value" :size="16" aria-hidden="true"/>
    </button>
   </div>
   <footer><button type="button" class="button secondary" @click="chooser=undefined">取消</button><button type="button" class="button primary" @click="applyView">确定</button></footer>
  </Modal>
  <Modal v-if="active&&chooser==='filters'" title="筛选物品" @close="chooser=undefined">
   <div class="android-filter-tabs" aria-label="筛选类型"><button v-for="(label,key) in filters" :key="key" type="button" class="android-pill" :aria-pressed="filterKind===key" @click="filterKind=key;filterQuery=''">{{label}}</button></div>
   <label v-if="filterKind!=='scope'" class="android-search"><Search :size="17" aria-hidden="true"/><input v-model="filterQuery" type="search" :aria-label="'查找'+filters[filterKind]" :placeholder="'查找'+filters[filterKind]"/></label>
   <div class="android-choice-list"><button v-for="option in options" :key="option.value" type="button" :aria-pressed="selectedOption===option.value" @click="choose(option.value)">{{option.label}}<span v-if="selectedOption===option.value">✓</span></button></div>
   <p v-if="!options.length" class="android-note">没有匹配的选项。</p>
   <button class="android-text-button" type="button" @click="clearFilters();chooser=undefined">清除筛选</button>
  </Modal>
  <Modal v-if="active&&details" :title="item?.name||'这件物品已不存在'" :busy="busy||uiBusy" @close="closeItem">
   <template v-if="item">
    <div class="android-item-summary">
     <ItemPhoto v-if="item.photo_hash" class="android-summary-photo" :id="item.id" :hash="item.photo_hash" :name="item.name"/>
     <div><p class="android-summary-amount">{{item.quantity}} <small>{{item.unit}}</small></p>
      <p v-if="item.location" class="android-summary-location"><MapPin :size="15" aria-hidden="true"/>{{item.location}}</p>
      <p v-if="item.archived_at" class="android-note">已移除</p>
     </div>
    </div>
    <dl class="android-item-facts">
     <div v-if="item.category"><dt>分类</dt><dd>{{item.category}}</dd></div>
     <div v-if="item.purchased_date"><dt>购买日期</dt><dd>{{item.purchased_date}}</dd></div>
     <div v-if="item.due_date"><dt>到期日期</dt><dd>{{item.due_date}} <small v-if="due(item)">{{due(item)}}</small></dd></div>
     <div v-if="item.note"><dt>备注</dt><dd>{{item.note}}</dd></div>
    </dl>
    <p v-if="error" class="field-error" role="alert">{{error}}</p>
    <footer class="android-summary-actions">
     <RouterLink class="android-pill" :to="{path:'/items/'+item.id+'/edit',query:route.query}">编辑</RouterLink>
     <button v-if="!item.archived_at" class="android-pill" type="button" :disabled="item.quantity<=0||uiBusy||!!uiPending" @click="quantity='consume'">用掉</button>
     <button v-if="!item.archived_at" class="android-pill primary-action" type="button" :disabled="uiBusy||!!uiPending" @click="quantity='restock'">补货</button>
     <button v-else class="android-pill primary-action" type="button" :disabled="uiBusy||!!uiPending" @click="archiveOrRestore(item,'restore')">恢复</button>
    </footer>
    <button class="android-text-button" type="button" :disabled="busy||uiBusy||!!uiPending" @click="item.archived_at?remove(item):archiveOrRestore(item,'archive')">{{item.archived_at?'永久删除':'移除物品'}}</button>
   </template>
  </Modal>
  <QuantitySheet v-if="active&&item&&quantity" :item="item" :mode="quantity" @close="quantity=undefined" @purchase="openNewBatch"/>
 </div>
</template>
