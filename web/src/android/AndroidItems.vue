<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {ArrowDown,ArrowUp,CalendarClock,Check,MessageCircle,GitCommitVertical,LayoutList,MapPin,Search,Settings2,SlidersHorizontal,X} from 'lucide-vue-next'
import {api,load,loadError,messageOf,reloadAfterExternalChange,state} from '../store'
import {validDate} from '../lib/calendar'
import AndroidStockRow from './AndroidStockRow.vue'
import {useItemMatcher} from '../lib/item-matcher'
import {matchesText} from '../lib/search'
import {getUiContext,runUiAction,uiBusy,uiPending,uiMessage,uiReceipt,undoUiAction,uiError} from '../lib/ui-actions'
import ItemPhoto from '../components/ItemPhoto.vue'
import Modal from '../components/Modal.vue'
import {vStateMotion} from '../lib/state-motion'
import QuantitySheet from '../components/QuantitySheet.vue'
import inventoryArt from '../assets/storage-bin-line-art.webp'
import type {Item} from '../types'
import {monthTitle,newPurchasePrompt,shortDate,weekday,due} from './timeline'

type Mode='purchase'|'updated'
type Sort='newest'|'oldest'|'modified'
type Filter='category'|'location'|'scope'
type Scope='all'|'archive'|'low'|'due'|'upcoming'|'expired'
type Management='archive'|'delete'
const scopeLabels:Record<Scope,string>={all:'在库',archive:'已移除',low:'低库存',due:'到期提醒',upcoming:'即将到期',expired:'已过期'}
const filters:Record<Filter,string>={category:'分类',location:'位置',scope:'库存状态'}
const route=useRoute(),router=useRouter()
const emit=defineEmits<{'android-create-item':[name?:string]}>()
const active=computed(()=>/^\/items(?:\/\d+)?$/.test(route.path))
const details=computed(()=>active.value?Number(route.params.id||0):0)
const item=computed(()=>state.value.items.find(row=>row.id===details.value))
const query=ref(''),category=ref(''),location=ref(''),scope=ref<Scope>('all')
const legacy=ref({state:'',empty:''})
const mode=ref<Mode>('purchase')
const sorting=ref<Record<Mode,Sort>>({purchase:'newest',updated:'modified'})
const viewDraft=ref<{mode:Mode;sorting:Record<Mode,Sort>}>()
const filterDraft=ref({category:'',location:'',scope:'all' as Scope,clearLegacy:false})
const viewOptions=[{value:'purchase' as const,label:'时间线',icon:GitCommitVertical},{value:'updated' as const,label:'信息流',icon:LayoutList}]
const sortOptions=[
 {value:'newest' as const,label:'最近购买',icon:ArrowDown},
 {value:'oldest' as const,label:'最早购买',icon:ArrowUp},
 {value:'modified' as const,label:'最近修改',icon:CalendarClock}
]
const choices=computed(()=>viewDraft.value?.mode==='purchase'?sortOptions.slice(0,2):sortOptions)
const resultsMotion=ref(0)
const searchBox=ref<HTMLInputElement>(),chooser=ref<'view'|'filters'>()
const filterKind=ref<Filter>('category'),filterQuery=ref('')
const quantity=ref<'restock'|'consume'>(),error=ref(''),busy=ref(false),limit=ref(30)
const management=ref<{action:Management;item:Item}>(),restoreTarget=ref<Item>(),cancelButton=ref<HTMLButtonElement>(),manageButton=ref<HTMLButtonElement>()
const changingItem=computed(()=>busy.value||uiBusy.value||!!uiPending.value)
const sheetContent=ref<HTMLElement>()
const directId=ref<number>(),directMode=ref<'consume'|'restock'>('consume')
const directItem=computed(()=>directId.value?state.value.items.find(row=>row.id===directId.value&&!row.archived_at):undefined)
function adjust(row:Item){
 if(changingItem.value)return
 directMode.value=row.low_stock||row.quantity<=0?'restock':'consume'
 directId.value=row.id
}
let detailScroll=0
const quantityFeedback=ref<{id:string;message:string}>()
const quantityReceipt=computed(()=>uiReceipt.value?.request_id===quantityFeedback.value?.id?uiReceipt.value:undefined)
const summaryItem=computed(()=>restoreTarget.value?.id===details.value?restoreTarget.value:item.value)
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
 if(mode.value!==viewDraft.value.mode||sorting.value[mode.value]!==viewDraft.value.sorting[mode.value])resultsMotion.value++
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
 directId.value=undefined
 management.value=undefined;restoreTarget.value=undefined;quantity.value=undefined;quantityFeedback.value=undefined
 if(!active.value)return
 const from=previous?router.resolve(previous):undefined
 const sameInventory=!!from&&/^\/items(?:\/\d+(?:\/edit)?)?$/.test(from.path)
 const incoming=(key:string)=>!sameInventory||from?.query[key]!==route.query[key]
 if(incoming('q')&&typeof route.query.q==='string'){query.value=route.query.q}
 if(incoming('category')&&typeof route.query.category==='string')category.value=route.query.category
 if(incoming('location')&&typeof route.query.location==='string')location.value=route.query.location
 const key=stringValue(route.query.scope) as Scope
 if(incoming('scope')&&Object.prototype.hasOwnProperty.call(scopeLabels,key))scope.value=key
 if((incoming('state')||incoming('empty'))&&(route.query.state||route.query.empty))legacy.value={state:stringValue(route.query.state),empty:stringValue(route.query.empty)}
 error.value=''
},{immediate:true})
let beforeSearch:{top:number;limit:number}|undefined
watch([category,location,scope,mode,sorting],()=>{limit.value=30;beforeSearch=undefined})
watch(query,(next,previous)=>{
 if(!previous.trim()&&next.trim())beforeSearch={top:window.scrollY,limit:limit.value}
 const restore=!next.trim()?beforeSearch:undefined
 limit.value=restore?.limit??30
 if(!next.trim())beforeSearch=undefined
 void nextTick(()=>{
  if(route.path==='/items'&&query.value===next)window.scrollTo(0,restore?.top??0)
 })
})
function cleanRoute(keys:string[]){
 if(!active.value||!keys.some(key=>route.query[key]!==undefined))return
 const next={...route.query}
 keys.forEach(key=>delete next[key])
 void router.replace({path:route.path,query:next})
}
function clearSearch(){
 query.value='';cleanRoute(['q']);searchBox.value?.focus({preventScroll:true})
}
const hasFilters=computed(()=>Boolean(category.value||location.value||scope.value!=='all'||legacy.value.state||legacy.value.empty))
function clearFilters(){
 resultsMotion.value++
 category.value='';location.value='';scope.value='all';legacy.value={state:'',empty:''}
 cleanRoute(['category','location','scope','state','empty'])
}
function choose(value:string){
 if(filterKind.value==='scope')filterDraft.value.scope=value as Scope
 else filterDraft.value[filterKind.value]=value
}
function openFilter(){
 filterDraft.value={category:category.value,location:location.value,scope:scope.value,clearLegacy:false}
 filterKind.value='category';filterQuery.value='';chooser.value='filters'
}
function resetFilterDraft(){filterDraft.value={category:'',location:'',scope:'all',clearLegacy:true}}
async function applyFilters(){
 const draft=filterDraft.value,changed:string[]=[]
 if(category.value!==draft.category)changed.push('category')
 if(location.value!==draft.location)changed.push('location')
 if(scope.value!==draft.scope)changed.push('scope')
 if(draft.clearLegacy&&(legacy.value.state||legacy.value.empty)){legacy.value={state:'',empty:''};changed.push('state','empty')}
 category.value=draft.category;location.value=draft.location;scope.value=draft.scope
 chooser.value=undefined
 if(!changed.length)return
 resultsMotion.value++
 cleanRoute(changed)
 await nextTick();window.scrollTo(0,0)
}
const options=computed(()=>{
 if(filterKind.value==='scope')return Object.entries(scopeLabels).map(([value,label])=>({value,label}))
 const field=filterKind.value
 const values=new Set([...state.value.metadata.filter(data=>data.kind===field).map(data=>data.value),...state.value.items.map(row=>row[field])].filter(Boolean))
 return [{value:'',label:'全部'+filters[field]},...[...values].sort((a,b)=>a.localeCompare(b,'zh-CN')).map(value=>({value,label:value}))]
  .filter(option=>matchesText(option.label,filterQuery.value))
})
const selectedOption=computed(()=>filterDraft.value[filterKind.value])
function hitsScope(row:Item,range:Scope){
 if(range==='archive')return !!row.archived_at
 if(row.archived_at)return false
 if(range==='low')return row.low_stock
 if(range==='due')return row.attention
 if(range==='upcoming')return row.attention&&row.days_left!==null&&row.days_left>=0
 if(range==='expired')return row.days_left!==null&&row.days_left<0
 return true
}
function updatedTime(value:string){
 const date=value.includes('T')?value:value.replace(' ','T')+'Z'
 return new Date(date).getTime()||0
}
const match=useItemMatcher(()=>state.value.items,query)
const sortedRows=computed(()=>{
 const order=sorting.value[mode.value]
 // Parse each timestamp once per snapshot or change of sort order.
 return state.value.items.map(row=>({
  row,
  key:order==='modified'?updatedTime(row.updated_at):validDate(row.purchased_date)?Number(row.purchased_date.replace(/-/g,'')):0,
 })).sort((a,b)=>{
  if(order!=='modified'&&(!a.key||!b.key))return Number(!!b.key)-Number(!!a.key)||b.row.id-a.row.id
  return (order==='oldest'?a.key-b.key:b.key-a.key)||b.row.id-a.row.id
 }).map(entry=>entry.row)
})
function inventoryFilter(range:Scope,group:string,place:string,clearLegacy=false){
 const test=match.value
 const {state,empty}=clearLegacy?{state:'',empty:''}:legacy.value
 return (row:Item)=>hitsScope(row,range)&&(!group||row.category===group)&&(!place||row.location===place)&&
  (!state||row.state===state)&&(!(empty==='location'||empty==='category'||empty==='state')||!row[empty])&&test(row)
}
const matched=computed(()=>sortedRows.value.filter(inventoryFilter(scope.value,category.value,location.value)))
const pendingCount=computed(()=>{
 const draft=filterDraft.value
 const test=inventoryFilter(draft.scope,draft.category,draft.location,draft.clearLegacy)
 return state.value.items.reduce((count,row)=>test(row)?count+1:count,0)
})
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
 const target=directItem.value??item.value
 if(!target)return
 const prompt=newPurchasePrompt(target,amount)
 directId.value=undefined;quantity.value=undefined
 void router.push({path:'/assistant',query:{prompt}})
}
function startManagement(row:Item,action:Management){
 error.value='';management.value={action,item:row}
 void nextTick(()=>cancelButton.value?.focus({preventScroll:true}))
}
function cancelManagement(){
 management.value=undefined;error.value=''
 void nextTick(()=>manageButton.value?.focus({preventScroll:true}))
}
function openQuantity(mode:'consume'|'restock'){
 const panel=sheetContent.value?.closest('dialog')
 detailScroll=panel?.scrollTop||0
 quantityFeedback.value=undefined;quantity.value=mode
 void nextTick(()=>{
  if(panel?.open)panel.scrollTop=0
  sheetContent.value?.focus({preventScroll:true})
 })
}
function closeQuantity(){
 const mode=quantity.value
 quantity.value=undefined
 void nextTick(()=>{
  const trigger=sheetContent.value?.querySelector<HTMLElement>('[data-quantity-action="'+mode+'"]:not(:disabled)')
  const panel=sheetContent.value?.closest('dialog')
  if(panel?.open)panel.scrollTop=detailScroll
  const target=trigger||sheetContent.value
  target?.focus({preventScroll:true})
  trigger?.scrollIntoView({block:'nearest'})
 })
}
function savedQuantity(result:{id:string;message:string}){
 quantityFeedback.value=result
 closeQuantity()
}
function dismissDetail(){if(quantity.value)closeQuantity();else if(management.value)cancelManagement();else closeItem()}
function finishMovement(action:'archive'|'restore',id:number){
 uiMessage.value=action==='archive'?'物品已移除':'物品已恢复'
 if(details.value===id)closeItem()
}
async function moveItem(row:Item,action:'archive'|'restore'){
 if(changingItem.value)return
 if(action==='restore')restoreTarget.value=row
 error.value='';busy.value=true
 try{await runUiAction(action,[row.id],{},undefined,false);finishMovement(action,row.id)}
 catch(e){error.value=messageOf(e);if(!uiPending.value)restoreTarget.value=undefined}
 finally{busy.value=false}
}
watch(uiPending,async(value,previous)=>{
 if(value||!previous||busy.value||previous.ids.length!==1)return
 const id=previous.ids[0]!
 if(previous.action!=='archive'&&previous.action!=='restore')return
 if((previous.action==='archive'&&management.value?.item.id!==id)||(previous.action==='restore'&&restoreTarget.value?.id!==id))return
 const receipt=uiReceipt.value
 if(receipt?.request_id!==previous.request_id||receipt.status!=='committed'){restoreTarget.value=undefined;return}
 await load();finishMovement(previous.action,id)
})
async function confirmManagement(){
 const decision=management.value
 if(!decision||changingItem.value)return
 if(decision.action==='archive'){await moveItem(decision.item,'archive');return}
 const {item:target}=decision
 busy.value=true;error.value=''
 try{
  const {generation}=await getUiContext()
  const current=state.value.items.find(row=>row.id===target.id)
  if(!current?.archived_at||current.name!==target.name||current.archived_at!==target.archived_at)throw new Error('物品状态已变化，请重新核对。')
  try{await api('/items/'+target.id,'DELETE');await load()}
  catch(failure){
   await reloadAfterExternalChange()
   if(loadError.value||(await getUiContext()).generation!==generation||state.value.items.some(row=>row.id===target.id))throw failure
  }
  uiReceipt.value=null;uiMessage.value='物品已永久删除'
  if(details.value===target.id)closeItem()
 }catch(e){error.value=messageOf(e)}
 finally{busy.value=false}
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
    <RouterLink class="android-icon" to="/settings" aria-label="设置"><Settings2 :size="21" aria-hidden="true"/></RouterLink>
    <button class="android-icon" type="button" aria-label="筛选物品" :data-filtered="hasFilters" aria-haspopup="dialog" :aria-expanded="chooser==='filters'" @click="openFilter()"><SlidersHorizontal :size="20" aria-hidden="true"/></button>
    <button class="android-icon" type="button" aria-label="切换物品视图" title="视图模式" aria-haspopup="dialog" :aria-expanded="chooser==='view'" @click="editView"><component :is="mode==='purchase'?GitCommitVertical:LayoutList" :size="21" aria-hidden="true"/></button>
   </div>
  </header>
  <div class="android-search stock-search">
   <Search :size="18" aria-hidden="true"/><input ref="searchBox" v-model="query" type="search" placeholder="搜物品、位置、分类或品牌" aria-label="搜索物品" enterkeyhint="search" @keydown.enter="!$event.isComposing&&searchBox?.blur()" @input="cleanRoute(['q'])"/>
   <button v-if="query" class="android-icon" type="button" aria-label="清除搜索" @click="clearSearch"><X :size="18" aria-hidden="true"/></button>
  </div>
  <div class="android-inventory-meta">
   <span v-state-motion.local.subtle="resultsMotion">{{mode==='purchase'?'购买时间线':'信息流'}} · {{sortOptions.find(option=>option.value===sorting[mode])?.label}} · {{matched.length}} 条</span>
   <button v-if="category" class="android-pill" type="button" :aria-label="'移除分类筛选：'+category" @click="category='';cleanRoute(['category'])">{{category}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="location" class="android-pill" type="button" :aria-label="'移除位置筛选：'+location" @click="location='';cleanRoute(['location'])">{{location}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="scope!=='all'" class="android-pill" type="button" :aria-label="'移除库存状态筛选：'+scopeLabels[scope]" @click="scope='all';cleanRoute(['scope'])">{{scopeLabels[scope]}} <X :size="13" aria-hidden="true"/></button>
   <button v-if="legacy.state||legacy.empty" class="android-pill" type="button" @click="clearFilters">清除筛选 <X :size="13" aria-hidden="true"/></button>
  </div>
  <template v-if="mode==='purchase'">
   <section v-for="group in monthGroups" :key="group.month" class="android-item-month">
    <h2>{{group.month?monthTitle(group.month):'未记购买日期'}}</h2>
    <article v-for="day in group.days" :key="day.day" class="android-day" :class="{'week-group':day.day}">
     <aside class="android-date-stub" v-if="day.day"><strong>{{Number(day.day.slice(8))}}</strong><small>{{weekday(day.day)}}</small></aside>
     <div class="android-day-content">
      <AndroidStockRow v-for="row in day.rows" :key="row.id" :row="row" :to="link(row)" :subtitle="row.category"
       :disabled="changingItem" @adjust="adjust(row)"/>
     </div>
    </article>
   </section>
  </template>
  <div v-else class="android-feed">
   <AndroidStockRow v-for="row in matched.slice(0,limit)" :key="row.id" :row="row" :to="link(row)" :subtitle="modified(row)"
    :disabled="changingItem" @adjust="adjust(row)"/>
  </div>
  <button v-if="limit<matched.length" class="android-pill android-more" type="button" @click="limit+=30">加载更多物品</button>
  <div v-if="!matched.length" class="android-empty">
   <img v-if="!state.items.length&&!query&&!hasFilters" class="android-empty-art illustrated-empty-art-image" :src="inventoryArt" alt="" width="96" height="72"/>
   <p>{{query||hasFilters?'没有符合条件的物品':'这里还没有物品'}}</p>
   <button v-if="query.trim()&&scope!=='archive'" class="android-pill primary-action stock-create-match" type="button" :disabled="changingItem" @click="emit('android-create-item',query.trim())">新增「{{query.trim()}}」</button>
   <button v-if="hasFilters" class="android-pill" type="button" @click="clearFilters">清除筛选</button>
   <button v-if="!query&&!hasFilters" class="android-pill" type="button" :disabled="uiBusy||!!uiPending" @click="emit('android-create-item')">新增物品</button>
  </div>

  <Transition name="panel"><Modal v-if="active&&directItem" title="调整库存" :busy="uiBusy" @close="directId=undefined">
   <div class="android-view-segments stock-modes" role="group" aria-label="库存操作">
    <button v-for="op in (['consume','restock'] as const)" :key="op" type="button" :aria-pressed="directMode===op"
     :disabled="changingItem||(op==='consume'&&directItem.quantity<=0)" @click="directMode=op">{{op==='consume'?'用掉':'补货'}}</button>
   </div>
   <QuantitySheet embedded :key="directMode" :item="directItem" :mode="directMode" @saved="directId=undefined" @purchase="openNewBatch"/>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="active&&chooser==='view'&&viewDraft" title="视图模式" @close="chooser=undefined">
   <div class="android-view-segments" role="group" aria-label="视图模式">
    <button v-for="option in viewOptions" :key="option.value" type="button" :aria-pressed="viewDraft.mode===option.value" @click="viewDraft.mode=option.value"><component :is="option.icon" :size="17" aria-hidden="true"/>{{option.label}}</button>
   </div>
   <p class="android-view-sorting-title">排序</p>
   <div v-state-motion.local="viewDraft.mode" class="android-choice-list" role="group" aria-label="排序">
    <button v-for="option in choices" :key="option.value" type="button" :aria-pressed="viewDraft.sorting[viewDraft.mode]===option.value" @click="viewDraft.sorting[viewDraft.mode]=option.value">
     <span class="android-sort-option"><component :is="option.icon" :size="17" aria-hidden="true"/>{{option.label}}</span>
     <Check class="motion-check" v-if="viewDraft.sorting[viewDraft.mode]===option.value" :size="16" aria-hidden="true"/>
    </button>
   </div>
   <footer><button type="button" class="button secondary" @click="chooser=undefined">取消</button><button type="button" class="button primary" @click="applyView">确定</button></footer>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="active&&chooser==='filters'" class="android-filter-sheet" :title="'筛选物品 · '+pendingCount+' 条'" :show-pending="false" @close="chooser=undefined">
   <div class="android-filter-tabs" aria-label="筛选类型"><button v-for="(label,key) in filters" :key="key" type="button" class="android-pill" :aria-pressed="filterKind===key" @click="filterKind=key;filterQuery=''">{{label}}</button></div>
   <label v-if="filterKind!=='scope'" class="android-search"><Search :size="17" aria-hidden="true"/><input v-model="filterQuery" type="search" :aria-label="'查找'+filters[filterKind]" :placeholder="'查找'+filters[filterKind]"/></label>
   <div v-state-motion.local="filterKind" class="android-filter-options" role="group" :aria-label="filters[filterKind]">
    <button v-for="option in options" :key="option.value" class="android-option" type="button" :aria-pressed="selectedOption===option.value" @click="choose(option.value)"><span>{{option.label}}</span><Check class="motion-check" v-if="selectedOption===option.value" :size="18" aria-hidden="true"/></button>
    <p v-if="!options.length" class="android-note">没有匹配的选项。</p>
   </div>
   <footer><button class="android-text-button android-filter-reset" type="button" @click="resetFilterDraft">清除</button><button type="button" class="button secondary" @click="chooser=undefined">取消</button><button type="button" class="button primary" @click="applyFilters">确定</button></footer>
  </Modal></Transition>
  <Transition name="panel"><Modal v-if="active&&details" :title="quantity?(quantity==='restock'?'补充库存':'记录用量'):management?(management.action==='archive'?'移除物品':'永久删除物品'):summaryItem?.name||'这件物品已不存在'" :busy="busy||uiBusy" :close-label="quantity||management?'返回物品详情':undefined" @close="dismissDetail">
   <div ref="sheetContent" class="android-detail-content" tabindex="-1" v-state-motion.local="quantity||management?.action||'details'">
   <QuantitySheet v-if="item&&quantity" embedded :item="item" :mode="quantity" @close="closeQuantity" @saved="savedQuantity" @purchase="openNewBatch"/>
   <template v-else-if="management">
    <div class="android-item-confirm"><strong>{{management.item.name}}</strong><p>{{management.action==='archive'?'这件物品会移到「已移除」，以后可以恢复。':'物品及其操作记录将被永久删除，无法恢复。'}}</p></div>
    <p v-if="error&&!uiPending" class="field-error" role="alert">{{error}}</p>
    <footer><button ref="cancelButton" class="button secondary" type="button" :disabled="busy||uiBusy" @click="cancelManagement">取消</button><button class="button" :class="management.action==='delete'?'danger':'primary'" type="button" :disabled="changingItem" @click="confirmManagement">{{busy?'处理中…':management.action==='archive'?'确认移除':'永久删除'}}</button></footer>
   </template>
   <template v-else-if="summaryItem">
    <div class="android-item-summary">
     <ItemPhoto v-if="summaryItem.photo_hash" class="android-summary-photo" :id="summaryItem.id" :hash="summaryItem.photo_hash" :name="summaryItem.name"/>
     <div><p class="android-summary-amount"><span v-state-motion.local.subtle="summaryItem.quantity">{{summaryItem.quantity}}</span> <small>{{summaryItem.unit}}</small></p>
      <p v-if="summaryItem.location" class="android-summary-location"><MapPin :size="15" aria-hidden="true"/>{{summaryItem.location}}</p>
      <p v-if="summaryItem.archived_at" class="android-note">已移除</p>
     </div>
    </div>
    <div v-if="quantityReceipt&&quantityFeedback" class="android-quantity-result motion-reveal">
     <span role="status">{{quantityReceipt.status==='undone'?'已撤销，库存已恢复':quantityFeedback.message}}</span>
     <button v-if="quantityReceipt.can_undo" type="button" class="android-text-button" :disabled="uiBusy" @click="undoUiAction">撤销</button>
     <p v-if="uiError" class="field-error" role="alert">{{uiError}}</p>
    </div>
    <dl class="android-item-facts">
     <div v-if="summaryItem.category"><dt>分类</dt><dd>{{summaryItem.category}}</dd></div>
     <div v-if="summaryItem.purchased_date"><dt>购买日期</dt><dd>{{summaryItem.purchased_date}}</dd></div>
     <div v-if="summaryItem.due_date"><dt>到期日期</dt><dd>{{summaryItem.due_date}} <small v-if="due(summaryItem)">{{due(summaryItem)}}</small></dd></div>
     <div v-if="summaryItem.note"><dt>备注</dt><dd>{{summaryItem.note}}</dd></div>
    </dl>
    <p v-if="error" class="field-error" role="alert">{{error}}</p>
    <footer class="android-summary-actions">
     <RouterLink class="android-pill" :to="{path:'/items/'+summaryItem.id+'/edit',query:route.query}">编辑</RouterLink>
     <button v-if="!summaryItem.archived_at" class="android-pill" type="button" :disabled="summaryItem.quantity<=0||uiBusy||!!uiPending" data-quantity-action="consume" @click="openQuantity('consume')">用掉</button>
     <button v-if="!summaryItem.archived_at" class="android-pill primary-action" type="button" :disabled="uiBusy||!!uiPending" data-quantity-action="restock" @click="openQuantity('restock')">补货</button>
     <button v-else class="android-pill primary-action" type="button" :disabled="changingItem" @click="moveItem(summaryItem,'restore')">恢复</button>
    </footer>
    <div class="stock-secondary">
     <RouterLink v-if="!summaryItem.archived_at" class="android-text-button" :to="{path:'/assistant/chat',query:{prompt:'帮我看看「'+summaryItem.name+'」'+(summaryItem.location?'（'+summaryItem.location+'）':'')+'，目前有 '+summaryItem.quantity+' '+summaryItem.unit+'。'}}"><MessageCircle :size="17"/>问助手</RouterLink>
     <button ref="manageButton"  class="android-text-button android-item-remove" type="button" :disabled="changingItem" @click="startManagement(summaryItem,summaryItem.archived_at?'delete':'archive')">{{summaryItem.archived_at?'永久删除':'移除物品'}}</button>
    </div>
   </template>
   </div>
  </Modal></Transition>
  <RouterView/>
 </div>
</template>
