<script setup lang="ts">
import SuggestedField from "../components/SuggestedField.vue"
import DateTimeField from "../components/DateTimeField.vue"
import AppSelect from "../components/AppSelect.vue"
import { computed, nextTick, reactive, ref, watch, onMounted } from 'vue'
import type { Component, Ref } from 'vue'
import {onBeforeRouteLeave,onBeforeRouteUpdate,useRoute,useRouter} from 'vue-router'
import {rememberInventoryView,recalledInventoryView,forgetInventoryView} from '../lib/inventory-view'
import {reminderReturnPath,forgetReminderView} from '../lib/reminder-view'
import {confirmAction as askConfirm} from '../lib/confirm'
import { Archive, Boxes, CalendarClock, PackageMinus, Package, Pill, Shirt, Bath, Wrench, Refrigerator, Utensils, History, MapPin, Minus, Pencil, Plus, RotateCcw, ChevronDown, Trash2, SlidersHorizontal, X } from 'lucide-vue-next'
import { isAndroid } from '../platform'
import {androidKnownUnits} from '../ai/android-answers'
import { api,state,load,messageOf,daysText,ready } from '../store'
import type { Item, Metadata } from '../types'
import Modal from '../components/Modal.vue'
import ItemDetail from '../components/ItemDetail.vue'
import QuantitySheet from '../components/QuantitySheet.vue'
import {runUiAction,uiBusy,uiMessage,uiPending,uiReceipt,getUiContext,matchesUiForm} from '../lib/ui-actions'
import {useFormDraft,saveUiForm} from '../lib/drafts'
import PageControls from '../components/PageControls.vue'
import ItemPhoto from '../components/ItemPhoto.vue'
import AdaptiveViewChoice from '../components/AdaptiveViewChoice.vue'
import IllustratedEmpty from '../components/IllustratedEmpty.vue'
import storageArt from '../assets/storage-bin-line-art.webp'
import { useSuccessMessage } from '../lib/feedback'
import {useItemMatcher} from '../lib/item-matcher'
import ItemGlyph from '../components/ItemGlyph.vue'
import SearchBox from '../components/SearchBox.vue'
import {vStateMotion} from '../lib/state-motion'
import { photoUrl, preparePhoto, readPhoto } from '../lib/photos'
import type { PhotoData } from '../lib/photos'
import '../v150.css'
import '../views.css'
const props=defineProps<{androidEditor?:boolean}>()
const itemUnits=computed(()=>props.androidEditor?androidKnownUnits(state.value):state.value.units)
const route=useRoute(),router=useRouter()
const query=ref(''),location=ref(''),category=ref(''),tag=ref(''),brand=ref(''),itemState=ref(''),filter=ref('all')
const showFilters=ref(false)
const emptyFields=ref(new Set<string>())
const emptyOption={empty:true}
const filterLabels={location:'位置',category:'分类',state:'状态',brand:'品牌',tag:'标签'}
function groupFilter(field:string,value:Ref<string>){
 return computed<string|typeof emptyOption>({
  get:()=>emptyFields.value.has(field)?emptyOption:value.value,
  set:next=>{
   const empty=typeof next!=='string'
   value.value=empty?'':next
   if(emptyFields.value.has(field)===empty)return
   const fields=new Set(emptyFields.value)
   if(empty)fields.add(field)
   else fields.delete(field)
   emptyFields.value=fields
  },
 })
}
const mobileFilters=reactive({location:groupFilter('location',location),category:groupFilter('category',category),state:groupFilter('state',itemState),brand,tag})
const filterDescription=computed(()=>[location.value,category.value,itemState.value,brand.value,tag.value,...[...emptyFields.value].map(field=>'未填写'+filterLabels[field as keyof typeof filterLabels])].filter(Boolean).join(' · '))
const scopeNames:Record<string,string>={all:'全部物品',upcoming:'即将过期',expired:'已过期',due:'到期提醒',low:'库存不足',archive:'已移除物品'}
const extraScope=computed(()=>filter.value==='upcoming'||filter.value==='expired')
const activeFilters=computed(()=>Object.entries(mobileFilters).filter(([,value])=>value!==''))
function clearFilter(field:string){(mobileFilters as Record<string,unknown>)[field]=''}
const showForm=ref(false),editing=ref<Item>(),busy=ref(false),error=ref(''),formError=ref('')
let leavingAndroidEditor=false
const message=useSuccessMessage()
const form=reactive({name:'',location:'',category:'',quantity:1,unit:'件',min_quantity:'' as number|'',reminder_days:7,reminder_time:'09:00',due_date:'',purchased_date:'',shelf_life_days:'' as number|'',price:'' as number|'',season:'',state:'',brand:'',tagsText:'',note:'',custom_values:{} as Record<string,string|number>})
interface SavedView {name:string;query:string;location:string;category:string;brand:string;tag:string;itemState:string;filter:string;emptyFields:string[]}
const savedViews=ref<SavedView[]>([]),viewFamily=ref(''),showSaveView=ref(false),viewName=ref(''),viewError=ref(''),chosenView=ref('')
onMounted(async()=>{try{viewFamily.value=(await getUiContext()).generation;const entries=JSON.parse(localStorage.getItem('inventory-views:'+viewFamily.value)||'[]');if(Array.isArray(entries))savedViews.value=entries.filter(v=>typeof v.name==='string'&&Array.isArray(v.emptyFields)).slice(0,20)}catch{/* Saved views do not block inventory. */}})
function applySavedView(name:string){const view=savedViews.value.find(v=>v.name===name);if(!view)return;query.value=view.query;location.value=view.location;category.value=view.category;brand.value=view.brand;tag.value=view.tag;itemState.value=view.itemState;filter.value=view.filter;emptyFields.value=new Set(view.emptyFields);showFilters.value=false}
async function saveView(){
 try{
  if(!viewFamily.value)viewFamily.value=(await getUiContext()).generation
  const name=viewName.value.trim()
  if(!name)return
  const {scope,fields}=pendingFilters.value
  const value=(field:Field)=>typeof fields[field]==='string'?fields[field]:''
  const view:SavedView={name,query:query.value,location:value('location'),category:value('category'),
   brand:value('brand'),tag:value('tag'),itemState:value('state'),filter:scope,
   emptyFields:filterFields.filter(field=>typeof fields[field]!=='string')}
  const entries=[...savedViews.value.filter(v=>v.name!==name),view].slice(-20)
  localStorage.setItem('inventory-views:'+viewFamily.value,JSON.stringify(entries))
  savedViews.value=entries;chosenView.value=name;showSaveView.value=false;applyFilters()
 }catch{viewError.value='常用视图未能保存，请检查本机存储空间。'}
}
function deleteView(){const entries=savedViews.value.filter(v=>v.name!==chosenView.value);try{localStorage.setItem('inventory-views:'+viewFamily.value,JSON.stringify(entries));savedViews.value=entries;chosenView.value=''}catch{error.value='常用视图未能删除'}}
function requestSaveView(){
 const {fields,scope}=pendingFilters.value
 const labels=filterFields.map(key=>typeof fields[key]==='string'?fields[key]:'未填写'+filterLabels[key])
 viewName.value=[scope==='all'?'':scopeNames[scope],...labels].filter(Boolean).join(' · ')||query.value||'常用筛选'
 viewError.value='';showSaveView.value=true
}
const detailId=computed(()=>Number(route.params.id||route.query.item||0)),detailItem=computed(()=>state.value.items.find(i=>i.id===detailId.value))
const quantityTarget=ref<{item:Item;mode:'consume'|'restock'}>(),moveTarget=ref<{ids:number[];mode:'move'|'categorize'}>(),moveValue=ref(''),moveError=ref('')
let listScroll=0
function detailRoute(item:Item){
 const {item:_item,add:_add,edit:_edit,from:_from,quantity:_quantity,...query}=route.query
 return {path:'/items/'+item.id,query}
}
let listPath=''
function rememberListScroll(){
 if(!detailId.value){listScroll=window.scrollY;listPath=route.fullPath}
}
function closeDetail(){
 const next={...route.query}
 delete next.item;delete next.edit
 if(listPath && router.options.history.state.back===listPath)router.back()
 else void router.replace({path:'/items',query:next})
}
watch(detailId,async(value,old)=>{
 if(props.androidEditor)return
 await nextTick()
 if(value&&value!==old){
  const detail=document.querySelector<HTMLElement>('.item-detail')
  if(detail)detail.scrollTop=0
  if(!window.matchMedia('(min-width:1100px)').matches)window.scrollTo({top:0})
  detail?.querySelector('h2')?.focus({preventScroll:true})
 }else if(!value&&old&&listPath){
  listPath=''
  window.scrollTo({top:listScroll})
  const link=document.querySelector<HTMLElement>(`[data-item-id="${old}"] .item-title-button`)
  link?.focus({preventScroll:true})
 }
})
const draft=useFormDraft('item',showForm,()=>({form:{...form,custom_values:{...form.custom_values}},photo:photoDraft.value}),payload=>{Object.assign(form,payload.form);photoDraft.value=payload.photo;if(payload.photo!==undefined)photoPreview.value=payload.photo?'data:'+payload.photo.mime+';base64,'+payload.photo.data:''})
function newPurchase(item:Item,quantity=1){quantityTarget.value=undefined;openForm(undefined,{name:item.name,category:item.category,location:item.location,brand:item.brand,unit:item.unit,quantity,purchased_date:new Date().toLocaleDateString('sv-SE'),tagsText:item.tags.join('、')})}
function startMove(ids:number[],mode:'move'|'categorize'='move'){moveTarget.value={ids,mode};moveValue.value='';moveError.value=''}
async function commitMove(){if(!moveTarget.value||uiBusy.value)return;try{await runUiAction(moveTarget.value.mode,moveTarget.value.ids,{[moveTarget.value.mode==='move'?'location':'category']:moveValue.value});uiMessage.value=`已${moveTarget.value.mode==='move'?'移动':'调整分类'} ${moveTarget.value.ids.length} 件物品`;moveTarget.value=undefined;leaveSelection()}catch(e){moveError.value=messageOf(e)}}
async function quickAction(item:Item,action:'archive'|'restore'){try{await runUiAction(action,[item.id]);uiMessage.value=action==='archive'?'物品已移除，可撤销':'物品已恢复'}catch(e){error.value=messageOf(e)}}
watch(uiPending,async(value,previous)=>{
 if(value||previous?.action!=='save_item'||!showForm.value||busy.value||!matchesUiForm(previous,'item',editing.value?.id,itemFormValues())||uiReceipt.value?.request_id!==previous.request_id||uiReceipt.value.status!=='committed')return
 if(props.androidEditor){busy.value=true;await load()}
 else showForm.value=false
 await draft.discard()
 if(props.androidEditor){busy.value=false;uiMessage.value='物品已保存'}
 void clearItemRoute()
})
let initial='',formSession=0,closingForm=false
const photoDraft=ref<PhotoData|null>(),photoPreview=ref(''),photoError=ref(''),photoBusy=ref(false)
let photoRequest=0
const sortBy=ref<'purchase'|'updated'>('purchase'),sortDirection=ref<'desc'|'asc'>('desc'),archiveDirection=ref<'desc'|'asc'>('desc'),viewMode=ref<'card'|'compact'>('compact')
try{if(localStorage.getItem('household-item-sort')==='updated')sortBy.value='updated';if(localStorage.getItem('household-item-direction')==='asc')sortDirection.value='asc';if(localStorage.getItem('household-archive-direction')==='asc')archiveDirection.value='asc';const view=localStorage.getItem('household-item-view');if(view==='card'||view==='compact')viewMode.value=view}catch{}
watch([sortBy,sortDirection,archiveDirection],()=>{try{localStorage.setItem('household-item-sort',sortBy.value);localStorage.setItem('household-item-direction',sortDirection.value);localStorage.setItem('household-archive-direction',archiveDirection.value)}catch{};page.value=1})
watch(viewMode,value=>{try{localStorage.setItem('household-item-view',value)}catch{}})
// Keep the existing per-device preference keys while presenting one complete sort choice.
const sortChoice=computed({
  get:()=>filter.value==='archive'?`archive-${archiveDirection.value}`:`${sortBy.value}-${sortDirection.value}`,
  set:(value:string)=>{
    if(value==='archive-desc'||value==='archive-asc')archiveDirection.value=value==='archive-asc'?'asc':'desc'
    else if(['purchase-desc','purchase-asc','updated-desc','updated-asc'].includes(value)){
      sortBy.value=value.startsWith('updated')?'updated':'purchase'
      sortDirection.value=value.endsWith('asc')?'asc':'desc'
    }
  }
})
const selecting=ref(false),selected=ref(new Set<number>())
const batchTarget=ref<{operation:'archive'|'delete'|'clear';ids:number[];stage:number}>()
const batchError=ref('')
function toggleSelection(id:number){const next=new Set(selected.value);next.has(id)?next.delete(id):next.add(id);selected.value=next}
function selectPage(){selected.value=new Set([...selected.value,...visibleItems.value.map(item=>item.id)])}
function selectFiltered(){selected.value=new Set(filtered.value.map(item=>item.id))}
function leaveSelection(){selecting.value=false;selected.value=new Set()}
function requestBatch(operation:'archive'|'delete'|'clear'){
  const ids=operation==='clear'?inventory.value.archived.map(item=>item.id):[...selected.value]
  if(!ids.length||busy.value)return
  batchError.value='';batchTarget.value={operation,ids,stage:1}
}
async function confirmBatch(){
  const target=batchTarget.value
  if(!target||busy.value)return
  if(target.operation==='clear'&&target.stage===1){target.stage=2;return}
  busy.value=true;batchError.value='';error.value='';message.value=''
  try{
    if(target.operation==='clear')await api('/items/clear-archive','POST',{expected_ids:target.ids})
    else await api('/items/batch','POST',{operation:target.operation,ids:target.ids})
    message.value=target.operation==='archive'?`已移除 ${target.ids.length} 件物品`:`已永久删除 ${target.ids.length} 件物品`
    batchTarget.value=undefined;leaveSelection();await load();await nextTick();focusRemainingItem()
  }catch(e){batchError.value=messageOf(e)}finally{busy.value=false}
}
async function choosePhoto(event:Event){
  const input=event.target as HTMLInputElement,file=input.files?.[0];input.value=''
  if(!file||busy.value||photoBusy.value)return
  const request=++photoRequest;photoBusy.value=true;photoError.value=''
  try{const photo=await preparePhoto(file);if(request===photoRequest){photoDraft.value=photo;photoPreview.value=photoUrl(photo)}}
  catch(e){if(request===photoRequest)photoError.value=messageOf(e)}
  finally{if(request===photoRequest)photoBusy.value=false}
}
function removePhoto(){photoRequest++;photoBusy.value=false;photoDraft.value=null;photoPreview.value='';photoError.value=''}

const inventory = computed(() => {
  const active:Item[] = [], archived:Item[] = []
  let due = 0, low = 0
  for (const item of state.value.items) {
    if (item.archived_at) archived.push(item)
    else { active.push(item); if (item.attention) due++; if (item.low_stock) low++ }
  }
  return {active, archived, due, low}
})
const stats = computed(() => [
  {key:'all',label:'家中物品',count:inventory.value.active.length,icon:Boxes},
  {key:'due',label:'到期提醒',count:inventory.value.due,icon:CalendarClock},
  {key:'low',label:'库存不足',count:inventory.value.low,icon:PackageMinus},
  {key:'archive',label:'已移除',count:inventory.value.archived.length,icon:Archive},
])
const emptyOptions:Metadata[] = []
const metadataGroups = computed(() => {
  const groups:Record<string,Metadata[]> = {}
  for (const option of state.value.metadata) (groups[option.kind] ??= []).push(option)
  return groups
})
const options = (kind:string) => metadataGroups.value[kind] || emptyOptions
const categories = computed(() => new Map(options('category').map(option => [option.value, option])))
const dailyCostCategories = computed(() => new Set(options('category').filter(option => option.fields.includes('daily_cost')).map(option => option.value)))
const config = computed(() => categories.value.get(form.category))
const fields = computed(() => config.value?.fields ?? ['expiry','purchase','price','brand','tags','state','note'])
const customFields = computed(() => config.value?.custom_fields ?? [])
const searchQuery = computed(() => query.value.trim().toLowerCase())
const match=useItemMatcher(()=>state.value.items,query)
function compareTimes(a:string,b:string,archived=false){
  const sql=/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/
  if(sql.test(a)&&sql.test(b))return a.localeCompare(b)
  // SQLite CURRENT_TIMESTAMP is UTC; archive text uses the existing Shanghai wall clock.
  const normalized=(value:string)=>/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(value)?value.replace(' ','T')+(archived?'+08:00':'Z'):value
  const first=Date.parse(normalized(a)),second=Date.parse(normalized(b))
  return Number.isFinite(first)&&Number.isFinite(second)?first-second:a.localeCompare(b)
}
function archiveDate(value:string){return historyDate(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(value)?value.replace(' ','T')+'+08:00':value)}
// Filtering an ordered inventory preserves its order and avoids a fresh sort on each keystroke.
const archiveMode=computed(()=>filter.value==='archive')
const ordered=computed(()=>{
  const archive=archiveMode.value,updated=sortBy.value==='updated'
  const result=archive?[...inventory.value.archived]:[...inventory.value.active]
  const direction=(archiveMode.value?archiveDirection.value:sortDirection.value)==='asc'?1:-1
  result.sort((a,b)=>{
    if(archive)return direction*(compareTimes(a.archived_at||'',b.archived_at||'',true)||a.id-b.id)
    if(updated)return direction*(compareTimes(a.updated_at,b.updated_at)||a.id-b.id)
    if(!a.purchased_date!==!b.purchased_date)return a.purchased_date?-1:1
    return direction*((a.purchased_date||'').localeCompare(b.purchased_date||'')||a.id-b.id)
  })
  return result
})
type Field=keyof typeof filterLabels
type Choice=string|typeof emptyOption
type Criteria=Record<Field,Choice>
const filterFields=Object.keys(filterLabels) as Field[]
const pendingFilters=ref<{scope:string;fields:Criteria}>({scope:'all',fields:{...mobileFilters}})
function editFilters(){
 pendingFilters.value={scope:filter.value,fields:{...mobileFilters}}
 showFilters.value=true
}
function clearPendingFilters(){
 pendingFilters.value={scope:'all',fields:{location:'',category:'',state:'',brand:'',tag:''}}
}
function applyFilters(){
 const {scope,fields}=pendingFilters.value
 filter.value=scope
 for(const field of filterFields){
  if(field==='brand'||field==='tag')mobileFilters[field]=String(fields[field])
  else mobileFilters[field]=fields[field]
 }
 showFilters.value=false
}
function matchesCriteria(item:Item,scope:string,fields:Criteria){
 if(scope==='upcoming' && !(item.attention&&item.days_left!==null&&item.days_left>=0))return false
 if(scope==='expired' && !(item.days_left!==null&&item.days_left<0))return false
 if(scope==='due'&&!item.attention||scope==='low'&&!item.low_stock)return false
 for(const field of filterFields){
  const value=fields[field]
  if(!value)continue
  if(field==='tag'){if(!item.tags.includes(String(value)))return false}
  else if(item[field] !== (typeof value==='string'?value:''))return false
 }
 return true
}
const filtered=computed(()=>{
 const test=match.value,scope=filter.value,fields={...mobileFilters}
 if((scope==='all'||scope==='archive')&&!activeFilters.value.length){
  return query.value.trim()?ordered.value.filter(test):ordered.value
 }
 return ordered.value.filter(item=>matchesCriteria(item,scope,fields)&&test(item))
})
const pendingCount=computed(()=>{
 const {scope,fields:pending}=pendingFilters.value,test=match.value,fields={...pending}
 const source=scope==='archive'?inventory.value.archived:inventory.value.active
 return source.filter(item=>matchesCriteria(item,scope,fields)&&test(item)).length
})
const categoryIcons:Record<string,Component> = {'食品':Utensils,'日用品':Bath,'衣物':Shirt,'药品':Pill,'工具':Wrench,'家电':Refrigerator}
const page=ref(1),pageSize=60
const pageCount=computed(()=>Math.max(1,Math.ceil(filtered.value.length/pageSize)))
const visibleItems=computed(()=>filtered.value.slice((page.value-1)*pageSize,page.value*pageSize))
watch([query,location,category,tag,brand,itemState,filter,emptyFields],()=>{page.value=1;selected.value=new Set()})
watch(()=>state.value.items,items=>{const existing=new Set(items.map(item=>item.id));selected.value=new Set([...selected.value].filter(id=>existing.has(id)))})
watch(pageCount,count=>{if(page.value>count)page.value=count})
const similarItems=computed(()=>!editing.value&&form.name.trim()?state.value.items.filter(i=>!i.archived_at&&i.name.trim().toLocaleLowerCase()===form.name.trim().toLocaleLowerCase()&&(!form.location||i.location===form.location)).slice(0,3):[])
async function useExisting(item:Item){if(!await canLeaveForm())return;photoRequest++;showForm.value=false;await clearItemRoute();quantityTarget.value={item,mode:'restock'}}
function openForm(item?:Item,seed?:Partial<typeof form>){
  formSession++;editing.value=item;formError.value='';photoError.value='';photoDraft.value=undefined;photoPreview.value='';photoBusy.value=false
  const request=++photoRequest
  Object.assign(form,{name:item?.name||'',location:item?.location||'',category:item?.category||'',quantity:item?.quantity??1,unit:item?.unit||'件',min_quantity:item?.min_quantity??'',reminder_days:item?.reminder_days??state.value.reminder_days,reminder_time:item?.reminder_time||'09:00',due_date:item?.due_date||'',purchased_date:item?.purchased_date||'',shelf_life_days:item?.shelf_life_days??'',price:item?.price??'',season:item?.season||'',state:item?.state||'',brand:item?.brand||'',tagsText:item?.tags.join('、')||'',note:item?.note||'',custom_values:{...item?.custom_values}})
  if(seed)Object.assign(form,seed)
  initial=JSON.stringify(form);showForm.value=true;void draft.begin(item?.id,item)
  if(item?.photo_hash)readPhoto(item.id,item.photo_hash).then(url=>{if(request===photoRequest&&photoDraft.value===undefined)photoPreview.value=url}).catch(()=>{if(request===photoRequest)photoError.value='原图片未能读取，保存其他信息不会删除原图。'})
}
async function clearItemRoute(){
 if(props.androidEditor){
  const target={path:'/items/'+route.params.id,query:route.query}
  const previous=router.options.history.state.back
  leavingAndroidEditor=true
  if(typeof previous==='string'&&router.resolve(previous).fullPath===router.resolve(target).fullPath)router.back()
  else if(await router.replace(target))leavingAndroidEditor=false
  return
 }
 const returnPath=reminderReturnPath(route.query.item,route.query.source)
 if(returnPath){await router.replace(returnPath);return}
 if(route.query.item!==undefined||route.query.add!==undefined||route.query.edit!==undefined){const next={...route.query};delete next.item;delete next.add;delete next.edit;delete next.from;delete next.quantity;await router.replace({path:route.params.id?'/items/'+route.params.id:'/items',query:next})}
}
async function closeForm(){
 if(busy.value||photoBusy.value||closingForm||leavingAndroidEditor)return
 const session=formSession;closingForm=true
 try{const dirty=JSON.stringify(form)!==initial||photoDraft.value!==undefined;if(dirty&&!await draft.flush()&&!await askConfirm({title:'草稿未能保存',message:'本机存储暂时不可用，离开会丢失这次输入。',confirmText:'放弃修改',danger:true}))return;if(session!==formSession)return;photoRequest++;if(!props.androidEditor)showForm.value=false;await clearItemRoute()}finally{closingForm=false}
}
const outfitTags=['上身','下身','鞋子','配饰']
function toggleOutfitTag(value:string){const tags=form.tagsText.split(/[、,，|]/).map(t=>t.trim()).filter(Boolean);form.tagsText=(tags.includes(value)?tags.filter(t=>t!==value):[...tags,value]).join('、')}
let handledRoute='',listQuery=''
function openRequestedForm(){
 const source=state.value.items.find(i=>String(i.id)===route.query.from)
 if(source)newPurchase(source,Number(route.query.quantity)||1)
 else openForm()
}
async function canLeaveForm(){if(busy.value||photoBusy.value)return false;if(showForm.value&&(JSON.stringify(form)!==initial||photoDraft.value!==undefined)&&!await draft.flush())return askConfirm({title:'草稿未能保存',message:'本机存储暂时不可用，离开会丢失输入。',confirmText:'放弃修改',danger:true});return true}
onBeforeRouteUpdate(async()=>{if(!showForm.value)return true;const session=formSession;if(!await canLeaveForm())return false;if(session===formSession){photoRequest++;showForm.value=false}return true})
onBeforeRouteLeave(async(to,from)=>{
  if(props.androidEditor)return leavingAndroidEditor||await canLeaveForm()
  if(!await canLeaveForm())return false
  if(to.path!=='/reminders'&&route.query.source==='reminders')forgetReminderView()
  rememberInventoryView(from.fullPath,{query:query.value,location:location.value,category:category.value,tag:tag.value,brand:brand.value,itemState:itemState.value,filter:filter.value,page:page.value,emptyFields:[...emptyFields.value]})
})
watch([()=>route.fullPath,()=>state.value.items,ready],async()=>{
  const term=typeof route.query.q==='string'?route.query.q:''
  const id=String(route.params.id||route.query.item||'')
  const scope=['archive','due','upcoming','expired','low'].includes(String(route.query.scope))?String(route.query.scope):'all'
  const token=JSON.stringify([route.query,route.params.id])
  if(token===handledRoute||!ready.value)return
  // Only changing the add dialog must not re-apply the original URL over local filters.
  if(!props.androidEditor&&!id){
   const {add,from:_from,quantity:_quantity,...criteria}=route.query
   const key=JSON.stringify(criteria)
   if((listPath&&route.fullPath===listPath)||key===listQuery){
    handledRoute=token
    if(add==='1')openRequestedForm()
    return
   }
   listQuery=key
  }
  if(!props.androidEditor&&route.params.id&&!route.query.edit){handledRoute=token;return}
  handledRoute=token;emptyFields.value=new Set(['location','category','state'].includes(String(route.query.empty))?[String(route.query.empty)]:[]);query.value=term;location.value='';category.value='';brand.value='';tag.value='';itemState.value=''
  location.value=typeof route.query.location==='string'?route.query.location:'';category.value=typeof route.query.category==='string'?route.query.category:'';itemState.value=typeof route.query.state==='string'?route.query.state:''
  if(!id){
    filter.value=scope
    if(route.query.add==='1')openRequestedForm()
    else {
      const remembered=recalledInventoryView(route.fullPath)
      if(remembered&&typeof router.options.history.state.forward==='string'){query.value=remembered.query;location.value=remembered.location;category.value=remembered.category;tag.value=remembered.tag;brand.value=remembered.brand;itemState.value=remembered.itemState;filter.value=remembered.filter;emptyFields.value=new Set(remembered.emptyFields);await nextTick();page.value=Math.min(remembered.page,pageCount.value)}
    }
    return
  }
  const item=state.value.items.find(i=>String(i.id)===id)
  if(!item){if(props.androidEditor)void clearItemRoute();else error.value='这件物品已不存在，请重新搜索。';return}
  filter.value=item.archived_at?'archive':'all'
  // A precise result must remain reachable even when an earlier keyword differs.
  if(!match.value(item))query.value=''
  if(props.androidEditor||route.query.edit==='1')openForm(item)
  await nextTick();const index=filtered.value.findIndex(i=>i.id===item.id);page.value=Math.floor(Math.max(0,index)/pageSize)+1
},{immediate:true})
function itemFormValues(){return {...form,tags:form.tagsText.split(/[、,，|]/).map(t=>t.trim()).filter(Boolean),...(photoDraft.value!==undefined?{photo:photoDraft.value}:{})}}
async function save(){
  if(busy.value||photoBusy.value||leavingAndroidEditor||props.androidEditor&&(uiBusy.value||uiPending.value))return
  busy.value=true;formError.value='';let didSave=false
  try{
    await saveUiForm('item',editing.value?.id,itemFormValues(),editing.value,draft.context.value?.generation);await draft.discard()
    photoRequest++;didSave=true
    if(props.androidEditor)uiMessage.value='物品已保存'
    else{showForm.value=false;message.value='物品已保存';if(!reminderReturnPath(route.query.item,route.query.source))await clearItemRoute();await load()}
  }catch(e){formError.value=messageOf(e)}finally{busy.value=false}
  if(didSave)await clearItemRoute()
}
const actionTarget=ref<{item:Item;operation:'archive'|'delete'}>()
function requestAction(item:Item,operation:'archive'|'delete'){if(operation==='archive'){void quickAction(item,'archive');return}error.value='';actionTarget.value={item,operation}}
async function confirmAction(){if(!actionTarget.value)return;await action(actionTarget.value.item,actionTarget.value.operation);if(!error.value){actionTarget.value=undefined;await nextTick();focusRemainingItem()}}
function focusRemainingItem(){const target=document.querySelector<HTMLElement>(filter.value==='archive'?'.archive-list .item-actions .button':'.item-card .item-title-button,.compact-item .item-title-button')||document.querySelector<HTMLElement>('.summary-'+filter.value);target?.focus({preventScroll:true})}
async function action(item:Item,operation:string){if(busy.value)return;busy.value=true;error.value='';message.value='';try{await api('/items/'+item.id+(operation==='delete'?'':'/'+operation),operation==='delete'?'DELETE':'POST');message.value=operation==='restore'?'已恢复物品':operation==='delete'?'已永久删除':'已移除物品';await load();if(operation==='restore'){await nextTick();focusRemainingItem()}}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
function startConsume(i:Item){quantityTarget.value={item:i,mode:'consume'}}
const historyTarget=ref<Item>(),history=ref<Array<{id:number;detail:string;member_name:string;created_at:string}>>([]),historyError=ref('')
const historyLoading = ref(false), historyPage = ref(1), historyPageSize = 50
const historyRows = computed(() => history.value.slice((historyPage.value-1)*historyPageSize,historyPage.value*historyPageSize))
let historyRequest = 0
async function showHistory(item:Item) {
  const request = ++historyRequest
  historyTarget.value = item; history.value = []; historyPage.value = 1; historyError.value = ''; historyLoading.value = true
  try { const data = await api<typeof history.value>('/items/'+item.id+'/history'); if (request === historyRequest) history.value = data }
  catch (e) { if (request === historyRequest) historyError.value = messageOf(e) }
  finally { if (request === historyRequest) historyLoading.value = false }
}
function closeHistory() { historyRequest++; historyTarget.value = undefined }
function historyDate(value:string) {
  const normalized = /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(value) ? value.replace(' ','T')+'Z' : value
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN',{hour12:false})
}
async function changePage(delta:number,absolute=false) {
  const next=absolute?delta:page.value+delta
  if(busy.value||next<1||next>pageCount.value)return
  page.value = next
  await nextTick()
  const heading = document.querySelector<HTMLElement>(selecting.value?'.item-select input,.compact-select input':'.item-card .item-title-button,.compact-item .item-title-button')
  heading?.focus({preventScroll:true})
  document.querySelector('.list-count')?.scrollIntoView({block:'start',behavior:'auto'})
}
function resetFilters(){emptyFields.value=new Set();forgetInventoryView(route.fullPath);forgetInventoryView('/items');if(Object.keys(route.query).length)void router.replace('/items');query.value='';location.value='';category.value='';brand.value='';tag.value='';itemState.value='';filter.value='all'}
</script>
<template>
 <p v-if="props.androidEditor&&error" class="android-note" role="alert">{{error}}</p>
 <div v-if="!props.androidEditor" class="inventory-workspace" :class="{'detail-open':detailId>0}"><div class="inventory-list-pane">
  <div class="toolbar inventory-toolbar inventory-search-bar">
   <SearchBox v-model="query" name="item-search" label="搜索物品" placeholder="搜索名称、位置或标签…"/>
   <label v-if="!isAndroid" class="select-field"><span class="sr-only">位置</span><select v-model="mobileFilters.location" name="location-filter"><option value="">所有位置</option><option v-if="emptyFields.has('location')" :value="emptyOption">未填写位置</option><option v-for="m in options('location')" :key="m.id">{{m.value}}</option></select></label>
   <label v-if="!isAndroid" class="select-field"><span class="sr-only">分类</span><select v-model="mobileFilters.category" name="category-filter"><option value="">所有分类</option><option v-if="emptyFields.has('category')" :value="emptyOption">未填写分类</option><option v-for="m in options('category')" :key="m.id">{{m.value}}</option></select></label>
   <button class="button secondary mobile-filter-trigger" :aria-expanded="showFilters" @click="editFilters"><SlidersHorizontal :size="18" aria-hidden="true"/>筛选</button>
  </div>
  <div v-if="!isAndroid" class="summary-grid" role="group" aria-label="物品范围">
   <button v-for="s in stats" :key="s.key" class="summary-card" :class="[{selected:filter===s.key},`summary-${s.key}`]"
    :aria-pressed="filter===s.key" @click="filter=s.key"><span class="summary-label">{{s.label}}</span><strong>{{s.count}}</strong></button>
  </div>
  <div class="inventory-toolbar" aria-label="物品显示和操作">
    <label class="inventory-sort-field"><span class="sr-only">排序</span><select v-model="sortChoice" name="item-sort" aria-label="排序">
      <template v-if="filter==='archive'"><option value="archive-desc">最近移除</option><option value="archive-asc">最早移除</option></template>
      <template v-else><option value="purchase-desc">最近购买</option><option value="purchase-asc">最早购买</option><option value="updated-desc">最近更新</option><option value="updated-asc">最早更新</option></template>
    </select></label>
    <div class="inventory-display-actions">
      <AdaptiveViewChoice v-model="viewMode" :disabled="busy"/>
      <button v-if="!isAndroid" class="button secondary inventory-select-trigger" :disabled="busy||(!selecting&&!filtered.length)" @click="selecting?leaveSelection():selecting=true">{{selecting?'退出选择':'批量选择'}}</button>
    </div>
    <div v-if="!isAndroid||filter==='archive'" class="inventory-extra-actions">
      <RouterLink v-if="!isAndroid" class="button secondary inventory-calendar-link" :to="{path:'/reminders',query:{view:'calendar'}}"><CalendarClock :size="17" aria-hidden="true"/>物品日历</RouterLink>
      <button v-if="filter==='archive'&&inventory.archived.length" class="button danger-quiet" :disabled="busy" @click="requestBatch('clear')">清空已移除物品</button>
    </div>
  </div>
  <section v-if="selecting" class="bulk-toolbar" aria-label="批量操作"><strong role="status" aria-live="polite">已选择 {{selected.size}} 件物品</strong><div class="bulk-selection-buttons"><button class="button secondary" :disabled="busy||!visibleItems.length" @click="selectPage">选择当前页</button><button class="button secondary" :disabled="busy||!filtered.length" @click="selectFiltered">选择全部筛选结果（{{filtered.length}}）</button><button class="button secondary" :disabled="busy||!selected.size" @click="selected=new Set()">取消选择</button></div><button class="button secondary" :disabled="busy||uiBusy||!selected.size" @click="startMove([...selected])">移动位置</button><button class="button secondary" :disabled="busy||uiBusy||!selected.size" @click="startMove([...selected],'categorize')">调整分类</button><button v-if="filter!=='archive'" class="button primary" :disabled="busy||!selected.size" @click="requestBatch('archive')">移除所选</button><button v-else class="button danger" :disabled="busy||!selected.size" @click="requestBatch('delete')">永久删除所选</button></section>
  <div v-if="isAndroid" class="mobile-filter-status"><span>{{filter==='archive'?'已移除物品':filter==='upcoming'?'即将过期':filter==='expired'?'已过期':filter==='low'?'库存不足':filter==='due'?'到期提醒':'全部物品'}}<template v-if="filterDescription"> · {{filterDescription}}</template></span><button class="button secondary compact" :disabled="busy||(!selecting&&!filtered.length)" @click="selecting?leaveSelection():selecting=true">{{selecting?'退出选择':'批量选择'}}</button></div>
  <Transition name="panel">
   <Modal v-if="showFilters" title="筛选和保存视图" @close="showFilters=false">
    <div class="mobile-filters form-grid">
     <label><span>范围</span><select v-model="pendingFilters.scope">
      <option v-for="(name,key) in scopeNames" :key="key" :value="key">{{name}}</option>
     </select></label>
     <label v-for="field in filterFields" :key="field"><span>{{filterLabels[field]}}</span>
      <select :name="field+'-filter'" v-model="pendingFilters.fields[field]">
       <option value="">全部</option>
       <option v-if="['location','category','state'].includes(field)" :value="emptyOption">未填写{{filterLabels[field]}}</option>
       <option v-for="m in options(field)" :key="m.id">{{m.value}}</option>
      </select>
     </label>
    </div>
    <RouterLink class="button secondary filter-calendar-link" :to="{path:'/reminders',query:{view:'calendar'}}" @click="showFilters=false"><CalendarClock :size="17" aria-hidden="true"/>物品日历</RouterLink>
    <footer>
     <button class="button secondary" @click="requestSaveView">保存视图</button>
     <button class="button secondary" @click="clearPendingFilters">清除筛选</button>
     <button class="button primary" @click="applyFilters">查看 {{pendingCount}} 条记录</button>
    </footer>
   </Modal>
  </Transition>
  <div v-if="activeFilters.length||extraScope" class="active-filter-chips" aria-label="已选筛选条件">
   <button v-if="extraScope" type="button" aria-label="清除到期范围" @click="filter='all'">{{scopeNames[filter]}}<X :size="14" aria-hidden="true"/></button><button v-for="([field,value]) in activeFilters" :key="field" type="button" :aria-label="`清除${filterLabels[field as keyof typeof filterLabels]}筛选`" @click="clearFilter(field)"><span>{{filterLabels[field as keyof typeof filterLabels]}}：{{typeof value==='string'?value:'未填写'}}</span><X :size="14" aria-hidden="true"/></button><button type="button" class="clear-filters" @click="resetFilters">清除全部</button></div>
  <div v-if="savedViews.length" class="saved-views"><label class="select-field"><span class="sr-only">常用视图</span><select name="saved-view" v-model="chosenView" @change="applySavedView(chosenView)"><option value="">常用视图</option><option v-for="view in savedViews" :key="view.name" :value="view.name">{{view.name}}</option></select></label><button v-if="chosenView" class="icon-button subtle" aria-label="删除所选常用视图" @click="deleteView"><Trash2 :size="17" aria-hidden="true"/></button></div>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
  <section v-if="filter==='archive'" class="archive-heading"><span class="archive-emblem"><Archive :size="24" aria-hidden="true"/></span><div><h2>已移除的物品</h2><p>暂时收起，记录还在。需要时可恢复到家中物品。</p></div><strong>{{inventory.archived.length}} <small>条移除</small></strong></section>
  <p class="list-count" role="status" aria-live="polite">{{filtered.length}} 条记录<span v-if="filter==='archive'"> · 已移除</span><span v-if="searchQuery"> · 搜索“{{query.trim()}}”</span></p>
  <section v-if="filtered.length&&viewMode==='card'" v-state-motion.local.subtle="filter+':'+page+':'+sortChoice" class="item-grid" :class="{'archive-list':filter==='archive'}" :aria-label="filter==='archive'?'已移除物品清单':'物品清单'"><article v-for="item in visibleItems" :key="item.id" v-memo="[item,busy,uiBusy,dailyCostCategories.has(item.category),selecting,selected.has(item.id),route.fullPath]" class="item-card" :class="{'item-selected':selected.has(item.id),'item-with-photo':Boolean(item.photo_hash),'item-selectable':selecting}" :data-item-id="item.id"><label v-if="selecting" class="item-select"><input type="checkbox" :checked="selected.has(item.id)" :disabled="busy" :aria-label="`选择${item.name}`" @change="toggleSelection(item.id)"/><span>选择物品</span></label><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/><div class="item-card-top"><span class="item-kind" :class="{'category-empty':!item.category||item.category==='未分类'}"><component :is="categoryIcons[item.category] || Package" :size="15" aria-hidden="true"/>{{item.category||'未分类'}}</span><span v-if="!item.archived_at&&item.attention" class="status-badge" :class="item.days_left!==null&&item.days_left<0?'status-overdue':'status-today'">{{daysText(item.days_left)}}</span></div><span v-if="item.archived_at" class="archived-stamp">已移除 · {{item.archived_at.slice(0,16).replace('T',' ')}}</span><h2 :title="item.name"><RouterLink class="item-title-button" :aria-label="`查看${item.name}详情`" :to="detailRoute(item)" @click="rememberListScroll">{{item.name}}</RouterLink></h2><p class="item-location"><MapPin :size="16" aria-hidden="true"/>{{item.location||'未填写位置'}}</p><p class="item-quantity"><strong>{{item.quantity}}</strong> {{item.unit}} <span v-if="item.low_stock&&!item.archived_at" class="low-stock">需要补充</span></p><p v-if="item.due_date&&!item.archived_at" class="item-expiry">{{item.due_date}} 到期</p><p v-if="item.purchased_date" class="item-expiry">购买于 {{item.purchased_date}}</p><div v-if="item.tags.length||item.brand||item.state||item.season" class="tag-row"><span v-if="item.state">{{item.state}}</span><span v-if="item.brand">{{item.brand}}</span><span v-if="item.season">{{item.season}}</span><span v-for="t in item.tags" :key="t">#{{t}}</span></div><p v-if="item.daily_cost!==null&&dailyCostCategories.has(item.category)" class="muted small">购买总价 ¥{{item.price}} · 日均 ¥{{item.daily_cost}}</p><details v-if="item.note" class="item-note"><summary>备注与来源</summary><p>{{item.note}}</p></details><div class="item-actions"><template v-if="!item.archived_at"><button class="button secondary compact" :disabled="busy" :aria-label="`编辑${item.name}`" @click="openForm(item)"><Pencil :size="16" aria-hidden="true"/>编辑</button><button class="button secondary compact" :disabled="busy||item.quantity<=0" :aria-label="`用掉${item.name}`" @click="startConsume(item)"><Minus :size="16" aria-hidden="true"/>用掉</button><button class="button secondary compact" :disabled="busy||uiBusy" :aria-label="`补货${item.name}`" @click="quantityTarget={item,mode:'restock'}">补货</button><button class="icon-button subtle" :disabled="busy" :aria-label="`移除${item.name}`" title="移除" @click="requestAction(item,'archive')"><Archive :size="17" aria-hidden="true"/></button></template><template v-else><button class="button secondary" :disabled="busy" @click="quickAction(item,'restore')"><RotateCcw :size="16" aria-hidden="true"/>恢复</button><button class="icon-button" :disabled="busy" :aria-label="`永久删除${item.name}`" @click="requestAction(item,'delete')"><Trash2 :size="17" aria-hidden="true"/></button></template><button class="icon-button subtle" :aria-label="`查看${item.name}的历史`" title="变更历史" @click="showHistory(item)"><History :size="17" aria-hidden="true"/></button></div></article></section>
  <section v-else-if="filtered.length" v-state-motion.local.subtle="filter+':'+page+':'+sortChoice" class="compact-inventory" :aria-label="filter==='archive'?'已移除物品清单':'物品清单'">
   <article v-for="item in visibleItems" :key="item.id" class="compact-item"
    v-memo="[item,detailId===item.id,busy,uiBusy,selecting,selected.has(item.id),dailyCostCategories.has(item.category),route.fullPath]" :class="{'item-selected':selected.has(item.id),'is-current':detailId===item.id,'is-archived':item.archived_at}" :data-item-id="item.id">
    <div class="compact-item-head">
     <label v-if="selecting" class="compact-select"><input type="checkbox" :checked="selected.has(item.id)" :disabled="busy" :aria-label="`选择${item.name}`" @change="toggleSelection(item.id)"/></label>
     <ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/>
     <ItemGlyph v-else :category="item.category"/>
     <div class="compact-item-title">
      <h2><RouterLink class="item-title-button" :aria-label="`查看${item.name}详情`" :to="detailRoute(item)" @click="rememberListScroll">{{item.name}}</RouterLink></h2>
      <small>{{item.location||'未填写位置'}} · {{item.category||'未分类'}}</small>
      <span v-if="item.attention&&!item.archived_at" class="stock-expiry status-badge"
       :class="item.days_left!==null&&item.days_left<0?'status-overdue':'status-today'">{{daysText(item.days_left)}}</span>
      <small v-if="item.archived_at">已移除</small>
     </div>
     <span class="compact-quantity"><strong>{{item.quantity}}</strong> {{item.unit}}<small v-if="item.low_stock&&!item.archived_at">需要补充</small></span>
    </div>
    <div v-if="!item.archived_at" class="compact-quick-actions">
     <button class="button secondary compact" :disabled="busy||uiBusy||item.quantity<=0" :aria-label="`用掉${item.name}`" @click="startConsume(item)"><Minus :size="16" aria-hidden="true"/>用掉</button>
     <button class="button secondary compact" :disabled="busy||uiBusy" :aria-label="`补货${item.name}`" @click="quantityTarget={item,mode:'restock'}"><Plus :size="16" aria-hidden="true"/>补货</button>
    </div>
    <details class="compact-details">
     <summary :aria-label="'更多信息与操作：'+item.name" title="更多信息与操作"><span>更多</span><ChevronDown :size="19" aria-hidden="true"/></summary>
     <div class="compact-detail-grid">
      <p v-if="item.due_date">到期：{{item.due_date}} · {{item.reminder_time}} 提醒</p>
      <p v-if="item.purchased_date">购买：{{item.purchased_date}}</p>
      <p v-if="item.archived_at">移除日期：{{archiveDate(item.archived_at)}}</p>
      <p v-if="item.min_quantity!==null">库存下限：{{item.min_quantity}} {{item.unit}}</p>
      <p v-if="item.price!==null">购买总价：¥{{item.price}}</p>
      <p v-if="item.daily_cost!==null&&dailyCostCategories.has(item.category)">日均：¥{{item.daily_cost}}</p>
      <p v-if="item.shelf_life_days!==null">保质期：{{item.shelf_life_days}} 天</p>
      <p v-if="item.brand">品牌：{{item.brand}}</p>
      <p v-if="item.state">状态：{{item.state}}</p>
      <p v-if="item.season">季节：{{item.season}}</p>
     </div>
     <div v-if="item.tags.length" class="tag-row">
      <span v-for="t in item.tags" :key="t">#{{t}}</span>
     </div>
     <p v-if="item.note" class="compact-note">{{item.note}}</p>
     <div class="item-actions">
      <button class="button secondary compact" :disabled="busy" :aria-label="`编辑${item.name}`" @click="openForm(item)">编辑</button>
      <template v-if="!item.archived_at">
       <button class="button secondary compact" :disabled="busy" @click="requestAction(item,'archive')">移除</button>
      </template>
      <template v-else>
       <button class="button secondary compact" :disabled="busy" @click="quickAction(item,'restore')">恢复</button>
       <button class="button danger-quiet compact" :disabled="busy" @click="requestAction(item,'delete')">永久删除</button>
      </template>
      <button class="button secondary compact" @click="showHistory(item)">变更历史</button>
     </div>
    </details>
   </article>
   </section>
  <div v-else-if="filter==='archive'" class="empty-state archive-empty"><span class="empty-icon"><Archive :size="26" aria-hidden="true"/></span><h2>{{inventory.archived.length?'没有符合条件的移除':'这里还没有已移除物品'}}</h2><p>{{inventory.archived.length?'试试其他关键词或清除筛选。':'暂时不用的物品可以移除，之后仍能恢复和查看记录。'}}</p><button class="button secondary" @click="resetFilters">返回家中物品</button></div>
  <div v-else-if="state.items.length" class="empty-state"><span class="empty-icon"><Boxes :size="26" aria-hidden="true"/></span><h2>没有符合条件的物品</h2><p>试试其他名称、位置或分类，也可以清除筛选查看全部物品。</p><button class="button secondary" @click="resetFilters">清除筛选</button></div>
  <IllustratedEmpty v-else :art="storageArt" title="先登记家里的一件物品" description="从常用的物品开始，写下名称、位置和数量就够了。">
   <button class="button primary" type="button" @click="openForm()"><Plus :size="17" aria-hidden="true"/>登记第一件物品</button>
  </IllustratedEmpty>
  <nav v-if="pageCount>1" class="item-pagination" aria-label="物品清单分页"><span>第 {{(page-1)*pageSize+1}}–{{Math.min(page*pageSize,filtered.length)}} 条，共 {{filtered.length}} 条</span><div><button class="button secondary" :disabled="busy||page===1" aria-label="首页物品" @click="changePage(1,true)">首页</button><button class="button secondary" :disabled="busy||page===1" @click="changePage(-1)">上一页物品</button><span>{{page}} / {{pageCount}}</span><button class="button secondary" :disabled="busy||page===pageCount" @click="changePage(1)">下一页物品</button><button class="button secondary" :disabled="busy||page===pageCount" aria-label="尾页物品" @click="changePage(pageCount,true)">尾页</button></div></nav>
 </div><ItemDetail v-if="detailItem" :item="detailItem" :busy="busy||uiBusy" @close="closeDetail" @edit="openForm(detailItem)" @quantity="quantityTarget={item:detailItem,mode:$event}" @move="startMove([detailItem.id])" @archive="quickAction(detailItem,'archive')" @restore="quickAction(detailItem,'restore')" @history="showHistory(detailItem)" @purchase="newPurchase(detailItem)"/><div v-else-if="detailId" class="empty-state"><h2>这件物品已不存在</h2><button class="button secondary" @click="closeDetail">返回列表</button></div></div>
 <Transition name="panel"><Modal v-if="showSaveView" title="保存常用视图" @close="showSaveView=false"><form @submit.prevent="saveView"><p class="muted small">保存当前关键词、范围和筛选条件，仅在这台设备使用。</p><label class="standalone-field"><span>视图名称</span><input v-model.trim="viewName" name="view-name" maxlength="40" required/></label><p v-if="viewError" class="field-error" role="alert">{{viewError}}</p><footer><button class="button primary">{{savedViews.some(v=>v.name===viewName.trim())?'更新同名视图':'保存视图'}}</button></footer></form></Modal></Transition>
 <QuantitySheet v-if="quantityTarget" :item="quantityTarget.item" :mode="quantityTarget.mode" @close="quantityTarget=undefined" @purchase="newPurchase(quantityTarget.item,$event)"/>
 <Transition name="panel"><Modal v-if="moveTarget" :title="moveTarget.mode==='move'?'移动物品':'调整分类'" :busy="uiBusy" @close="moveTarget=undefined"><form @submit.prevent="commitMove"><p class="muted">已选择 {{moveTarget.ids.length}} 件物品，仅修改{{moveTarget.mode==='move'?'位置':'分类'}}，其余信息保留。</p><label class="standalone-field"><span>{{moveTarget.mode==='move'?'目标位置':'目标分类'}}</span><SuggestedField v-model="moveValue" name="move-destination" :label="moveTarget.mode==='move'?'位置':'分类'" list="move-options" :values="options(moveTarget.mode==='move'?'location':'category').map(option=>option.value)" required placeholder="选择或填写"/></label><datalist id="move-options"><option v-for="option in options(moveTarget.mode==='move'?'location':'category')" :key="option.id" :value="option.value"/></datalist><p v-if="moveError" class="field-error" role="alert">{{moveError}}</p><footer><button class="button primary" :disabled="uiBusy||!moveValue">{{uiBusy?'正在保存…':'确认调整'}}</button></footer></form></Modal></Transition>
  <Transition name="panel"><Modal v-if="actionTarget" :title="actionTarget.operation==='archive'?'移除物品':'永久删除物品'" :busy="busy" @close="actionTarget=undefined"><div class="archive-confirm-item"><Archive :size="26" aria-hidden="true"/><div><strong>{{actionTarget.item.name}}</strong><p>{{actionTarget.item.location||'未填写位置'}} · {{actionTarget.item.quantity}} {{actionTarget.item.unit}}</p></div></div><p class="muted">{{actionTarget.operation==='archive'?'移除后移出当前物品和提醒，保留记录，可随时恢复。':'永久删除后，物品及其历史记录无法恢复。关联清单中的文字会保留。'}}</p><p v-if="error" class="field-error" role="alert">{{error}}</p><footer><button autofocus class="button secondary" :disabled="busy" @click="actionTarget=undefined">取消</button><button class="button" :class="actionTarget.operation==='archive'?'primary':'danger'" :disabled="busy" @click="confirmAction">{{busy?'正在处理…':actionTarget.operation==='archive'?'确认移除':'永久删除'}}</button></footer></Modal></Transition>
  <Transition name="panel"><Modal v-if="batchTarget" :title="batchTarget.operation==='archive'?'批量移除物品':batchTarget.operation==='clear'?'清空已移除物品':'批量永久删除物品'" :busy="busy" @close="batchTarget=undefined"><p class="batch-confirm-count">{{batchTarget.ids.length}} <span>件物品</span></p><p v-if="batchTarget.operation==='archive'" class="muted">移除后移出当前物品和提醒，保留记录，可随时恢复。</p><p v-else class="muted">永久删除物品、图片及其历史记录，无法恢复。关联清单中的文字会保留。</p><p v-if="batchTarget.operation==='clear'" class="field-error">{{batchTarget.stage===1?'此操作会清空所有已移除物品，不受当前搜索、筛选和分页限制。':'请再次确认：将永久删除上面列出的已移除物品。'}}</p><p v-if="batchError" class="field-error" role="alert">{{batchError}}</p><footer><button autofocus class="button secondary" :disabled="busy" @click="batchTarget=undefined">取消</button><button class="button" :class="batchTarget.operation==='archive'?'primary':'danger'" :disabled="busy" @click="confirmBatch">{{busy?'正在处理…':batchTarget.operation==='archive'?'确认批量移除':batchTarget.operation==='clear'&&batchTarget.stage===1?'继续确认':'确认永久删除'}}</button></footer></Modal></Transition>
  <Transition name="panel"><Modal v-if="showForm" :title="editing?'编辑物品':'登记物品'" :busy="busy||photoBusy" @close="closeForm"><form @submit.prevent="save"><p v-if="draft.restored.value" class="draft-notice">已恢复本机草稿，尚未保存到家庭数据。<button type="button" @click="draft.discard(true)">清空草稿</button></p><p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}}<button type="button" @click="draft.restoreConflict">恢复旧草稿并核对</button></p><p v-if="draft.error.value" class="field-error" role="status">{{draft.error.value}}</p><fieldset class="plain-fieldset" :disabled="busy"><div class="form-grid"><label class="full"><span>物品名称 *</span><input v-model.trim="form.name" name="name" required placeholder="例如：牛奶、备用钥匙"/></label><label><span>分类</span><SuggestedField v-model="form.category" name="category" label="分类" list="category-options" :values="options('category').map(option=>option.value)" placeholder="选择或填写"/></label><label><span>存放位置</span><SuggestedField v-model="form.location" name="location" label="存放位置" list="location-options" :values="options('location').map(option=>option.value)" placeholder="例如：玄关 / 抽屉"/></label><label><span>数量 *</span><input v-model.number="form.quantity" name="quantity" type="number" min="0" step="0.01" required/></label><label><span>单位</span><SuggestedField v-model="form.unit" name="unit" label="单位" list="unit-options" :values="itemUnits" placeholder="件、克、毫升、米…"/></label></div><aside v-if="similarItems.length" class="draft-notice duplicate-notice"><div><strong>家里已有同名物品</strong><p v-for="existing in similarItems" :key="existing.id">{{existing.location||'未填写位置'}} · {{existing.quantity}} {{existing.unit}}<button type="button" @click="useExisting(existing)">补入现有库存</button></p><small>日期或用途不同，可以继续保存为新批次。</small></div></aside><datalist id="unit-options"><option v-for="unit in itemUnits" :key="unit" :value="unit"/></datalist><section class="photo-editor" aria-label="物品主图"><div><strong>物品主图</strong><p class="muted small">一张图片更直观；自动压缩后随备份和同步保存。</p></div><img v-if="photoPreview" :src="photoPreview" alt="待保存的物品主图" class="photo-editor-preview"/><div class="photo-editor-actions"><label class="button secondary photo-file-button">{{photoBusy?'正在处理图片…':photoPreview?'更换图片':'选择图片'}}<input name="item-photo" type="file" accept="image/jpeg,image/png,image/webp" :disabled="busy||photoBusy" @change="choosePhoto"/></label><button v-if="photoPreview||editing?.photo_hash" class="button secondary" type="button" :disabled="busy||photoBusy" @click="removePhoto">移除图片</button></div><p v-if="photoError" class="field-error" role="alert">{{photoError}}</p></section>
  <details class="optional-fields" :open="Boolean(editing)"><summary>有效期、购买信息等（选填）</summary><p class="muted small">{{androidEditor?"按分类显示适合的字段。":"按分类显示适合的字段，可在设置中调整。"}}</p><div class="form-grid"><template v-if="fields.includes('expiry')"><label><span>到期日期</span><DateTimeField v-model="form.due_date" label="到期日期" name="due-date" /></label><label><span>提前几天提醒</span><input v-model.number="form.reminder_days" name="reminder-days" type="number" min="0" step="1" required/></label><label><span>每天提醒时刻</span><DateTimeField v-model="form.reminder_time" label="每天提醒时刻" name="reminder-time" type="time" required/></label></template><label><span>库存下限（留空不提醒）</span><input v-model.number="form.min_quantity" name="min-quantity" type="number" min="0" step="0.01" placeholder="例如：1"/></label><label v-if="fields.includes('purchase')"><span>购买时间</span><DateTimeField v-model="form.purchased_date" label="购买时间" name="purchased-date" /></label><label v-if="fields.includes('shelf_life')"><span>保质期（天）</span><input v-model.number="form.shelf_life_days" name="shelf-life-days" type="number" min="0" step="1"/></label><label v-if="fields.includes('price')"><span>购买总价（元）</span><input v-model.number="form.price" name="price" type="number" min="0" step="0.01"/></label><label v-if="fields.includes('season')"><span>使用季节</span><AppSelect v-model="form.season" label="使用季节" name="season" :options="[{value:'',label:'不限定'}, {value:'四季',label:'四季'}, {value:'春秋',label:'春秋'}, {value:'夏季',label:'夏季'}, {value:'冬季',label:'冬季'}] as const" /></label><label v-if="fields.includes('state')"><span>状态</span><SuggestedField v-model="form.state" name="state" label="状态" list="state-options" :values="options('state').map(option=>option.value)"/></label><label v-if="fields.includes('brand')"><span>品牌</span><SuggestedField v-model="form.brand" name="brand" label="品牌" list="brand-options" :values="options('brand').map(option=>option.value)"/></label><label class="full"><span>标签（用顿号或逗号分隔）</span><input v-model="form.tagsText" name="tags" placeholder="例如：常用、旅行"/></label><div class="full outfit-tag-buttons" role="group" aria-label="穿搭部位标签"><span class="muted small">衣物快捷标签</span><button v-for="t in outfitTags" :key="t" type="button" class="button secondary compact" :aria-pressed="form.tagsText.split(/[、,，|]/).map(x=>x.trim()).includes(t)" @click="toggleOutfitTag(t)">{{t}}</button></div><label v-for="f in customFields" :key="f.key"><span>{{f.label}}</span><DateTimeField v-if="f.type==='date'" :model-value="String(form.custom_values[f.key!]??'')" :label="f.label" :name="`custom-${f.key}`" @update:model-value="form.custom_values[f.key!]=$event"/><input v-else v-model="form.custom_values[f.key!]" :name="`custom-${f.key}`" :type="f.type==='number'?'number':'text'" :step="f.type==='number'?'any':undefined"/></label><label v-if="fields.includes('note')" class="full"><span>备注</span><textarea v-model="form.note" name="note" rows="2"/></label></div></details></fieldset><datalist v-for="kind in ['category','location','state','brand']" :id="`${kind}-options`" :key="kind"><option v-for="m in options(kind)" :key="m.id" :value="m.value"/></datalist><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button secondary" type="button" :disabled="busy||photoBusy" @click="closeForm">取消</button><button class="button primary" :disabled="busy||photoBusy" type="submit">{{busy?'正在保存…':'保存'}}</button></footer></form></Modal></Transition>
  <Transition name="panel"><Modal v-if="historyTarget" :title="historyTarget.name+'的记录'" @close="closeHistory"><p v-if="historyError" class="field-error" role="alert">{{historyError}}</p><p v-if="historyLoading" class="muted small" role="status">正在读取记录…</p><p v-else-if="!history.length&&!historyError" class="muted small">暂时没有操作记录。</p><ol class="history-list"><li v-for="h in historyRows" :key="h.id"><div><strong>{{h.detail}}</strong><small>{{h.member_name}} · {{historyDate(h.created_at)}}</small></div></li></ol><PageControls v-if="!historyLoading" v-model:page="historyPage" :total="history.length" :page-size="historyPageSize" label="物品记录"/></Modal></Transition>
</template>

<style scoped>
.saved-views{display:flex;align-items:center;gap:8px;margin:12px 0}.saved-views .select-field{max-width:320px;flex:1}.saved-views select{width:100%}
.inventory-workspace{min-width:0}.inventory-list-pane{min-width:0}.inventory-workspace.detail-open{display:grid;grid-template-columns:minmax(0,1fr) 390px;gap:24px;align-items:start}.detail-open .inventory-list-pane :deep(.item-grid){grid-template-columns:minmax(0,1fr)}
.draft-notice{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;background:var(--green-soft);border-radius:10px;color:var(--green-dark);font-size:13px;line-height:1.7}.draft-notice button{border:0;background:transparent;color:var(--green);min-height:44px;cursor:pointer;text-decoration:underline;white-space:nowrap}
@media(max-width:1099px){.inventory-workspace.detail-open{display:block}.detail-open .inventory-list-pane{display:none}}
.active-filter-chips{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:10px 0 14px}.active-filter-chips button{display:flex;align-items:center;gap:6px;max-width:100%;min-height:44px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--green-soft);color:var(--green-dark);font-size:12px;text-align:left}.active-filter-chips button>span{min-width:0;overflow-wrap:anywhere}.active-filter-chips svg{flex-shrink:0}.active-filter-chips .clear-filters{border-color:transparent;background:transparent;color:var(--muted)}
.filter-calendar-link{margin-top:16px}
.inventory-toolbar{display:flex;align-items:flex-end;gap:12px;flex-wrap:wrap;margin:12px 0}
.inventory-sort-field{display:flex;width:146px;max-width:100%;min-width:0;margin:0}

.inventory-sort-field select{width:100%;min-width:0;min-height:44px;padding:0 12px;font:inherit;line-height:normal}
.inventory-display-actions,.inventory-extra-actions{display:flex;align-items:flex-end;gap:8px;flex-wrap:wrap}
.inventory-extra-actions{margin-left:auto}
.inventory-toolbar .button{min-height:44px;white-space:normal;overflow-wrap:anywhere}
 .inventory-search-bar{align-items:center;gap:8px;margin-top:0}
 .inventory-search-bar .search-field{flex:1 1 220px;min-width:0;min-height:44px}
 .inventory-search-bar .select-field{flex:0 1 136px;min-width:0;margin:0}
 .inventory-search-bar .select-field select{width:100%}
 .inventory-workspace .summary-grid{margin:10px 0 12px;overflow:visible}
 .inventory-workspace .summary-card{justify-content:space-between;align-items:center;min-height:50px;padding:8px 10px}
 .inventory-workspace .summary-card strong{font-size:19px;font-variant-numeric:tabular-nums}
 .item-title-button{text-decoration:none}
 .item-title-button:hover{text-decoration:underline;text-underline-offset:3px}
 @media(max-width:700px){
  .toolbar.inventory-search-bar{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;margin:0 0 10px}
  .toolbar.inventory-search-bar>.select-field{display:none}
  .toolbar.inventory-search-bar>.button{min-height:44px;padding:7px 9px;white-space:nowrap;font-size:13px}
  .inventory-workspace .summary-card{justify-content:center;padding:5px 2px}
  .inventory-toolbar[aria-label]{display:flex;align-items:center;gap:6px;margin:8px 0;flex-wrap:wrap}
  .inventory-sort-field{width:auto;flex:1 1 108px}
  .inventory-display-actions{flex:1 1 auto;flex-wrap:nowrap;align-items:stretch;justify-content:flex-end;gap:5px}
  .inventory-display-actions :deep(.inventory-view-choice select){font-size:13px;padding:8px 23px 8px 32px;min-height:44px}
  .inventory-display-actions :deep(.view-choice-icon){left:9px}
  .inventory-display-actions :deep(.view-choice-arrow){right:5px}
  .inventory-sort-field select{font-size:13px;padding-inline:9px}
  .inventory-display-actions{min-width:176px}
  .inventory-workspace .summary-grid{gap:5px}
  .inventory-workspace .summary-card{flex-direction:column;gap:3px;min-height:58px!important}
  .inventory-workspace .summary-label{font-size:12px}
  .inventory-workspace .summary-card strong{font-size:18px}
  .inventory-display-actions .inventory-select-trigger{white-space:nowrap;flex-shrink:0}
  .inventory-display-actions .button{font-size:13px;padding:8px}
  .inventory-calendar-link{display:none}
  .inventory-extra-actions:not(:has(.danger-quiet)){display:none}
 }

.item-pagination{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin:22px 0;color:var(--muted);font-size:13px}.item-pagination>div{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
@media(max-width:420px){.item-pagination>div{width:100%;justify-content:space-between}}
</style>

<style scoped>
.compact-inventory {
 container-type: inline-size;
 border: 1px solid var(--line);
 box-shadow: var(--shadow-soft);
}
.compact-item {
 position: relative;
 display: grid;
 grid-template-columns: minmax(0, 1fr) auto;
 align-items: center;
 gap: 0 18px;
 padding: 12px 18px;
 min-height: 82px;
 transition: background-color var(--motion-fast);
}
@media(min-width: 900px) {
 .compact-item { content-visibility: auto; contain-intrinsic-block-size: auto 57px; }
}
.compact-item.is-current { box-shadow: inset 4px 0 var(--accent); background: var(--accent-soft); }
.compact-item-head { min-height: 54px; }
.compact-item-title { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; }
.compact-item-title h2 { font-size: 16px; grid-column: 1; }
.compact-item-title small { grid-column: 1; font-size: 13px; }
.compact-item-title .item-title-button { min-height: auto; line-height: 1.55; }
.compact-item-title .item-title-button::before { content: ""; position: absolute; inset: 0; }
.compact-item-title { position: relative; }
.stock-expiry { grid-column: 2; grid-row: 1/3; margin-left: 8px; }
.compact-quantity { min-width: 65px; max-width: 25%; white-space: normal; overflow-wrap: anywhere; }
.compact-quantity small { font-weight: 650; }
.compact-quick-actions { display: flex; gap: 8px; }
.compact-quick-actions .button { min-width: 80px; }
.compact-quick-actions .button:last-child { color: var(--accent-strong); background: var(--accent-soft); border-color: transparent; }
.compact-quick-actions .button:last-child:hover { border-color: var(--accent); }
.compact-quick-actions,.is-archived .compact-item-head { margin-right: 40px; }
.is-archived .compact-item-head { grid-column: 1/-1; }
.compact-details { grid-column: 1/-1; min-width: 0; }
.compact-details > summary {
 position: absolute; right: 8px; top: 18px;
 display: flex; align-items: center; justify-content: center;
 width: 44px; min-height: 44px; padding: 0; border-radius: 24px;
 list-style: none; font-size: 13px;
}
.compact-details > summary::-webkit-details-marker { display: none; }
.compact-details > summary:hover { color: var(--accent-strong); background: var(--surface-muted); }
.compact-details > summary svg { transition: transform var(--motion-local) var(--motion-ease); }
.compact-details > summary span { display: none; }
.compact-details[open] > summary svg { transform: rotate(180deg); }
.compact-details[open] { margin-top: 10px; padding: 12px; border-radius: var(--field-radius); background: var(--surface-muted); overflow-wrap: anywhere; }
.compact-detail-grid { grid-template-columns: repeat(auto-fit,minmax(min(100%,190px),1fr)); }
/* A stacked fallback also covers pre-container-query WebViews. */
@supports not (container-type: inline-size) {
 .compact-item { display:block; padding:12px; }
 .compact-item-head { margin-right:40px; }
 .compact-item-title { display:block; }
 .compact-quick-actions { margin:6px 0 0; justify-content:flex-end; }
}
@container (max-width: 630px) {
 .compact-item { grid-template-columns: minmax(0,1fr); padding: 12px; --glyph-size: 40px; }
 .compact-item-head { gap: 9px; }
 .compact-item-title { display: block; }
 .compact-item-title h2 { font-size: 15px; }
 .compact-item-title small { font-size: 12px; }
 .stock-expiry { margin: 4px 0 0; }
 .compact-quick-actions { margin: 8px 0 0; justify-content: flex-end; gap: 6px; }
 .compact-quick-actions .button { min-width: 74px; }
 .compact-item:not(.is-archived) .compact-details { position: relative; }
 .compact-item:not(.is-archived) .compact-details > summary {
  top: -44px; left: -4px; width: 70px; margin: 0;
 }
 .compact-item:not(.is-archived) summary span { display: inline; }
 .compact-item:not(.is-archived) .compact-details[open] > summary { top: -54px; }
}
</style>
