<script setup lang="ts">
import {computed,nextTick,onMounted,reactive,ref,watch} from 'vue'
import {ChevronDown,MapPin,Package,Plus} from 'lucide-vue-next'
import ReminderScheduleFields from '../components/ReminderScheduleFields.vue'
import DateTimeField from '../components/DateTimeField.vue'
import SuggestedField from '../components/SuggestedField.vue'
import QuantitySheet from '../components/QuantitySheet.vue'
import Modal from '../components/Modal.vue'
import {reminderForm,type ReminderForm} from '../lib/reminders'
import {validDate} from '../lib/calendar'
import {saveUiForm,useFormDraft} from '../lib/drafts'
import {confirmAction} from '../lib/confirm'
import {getUiContext,matchesUiForm,uiBusy,uiPending,uiReceipt} from '../lib/ui-actions'
import type {UiReceipt} from '../lib/ui-actions'
import {load,messageOf,state} from '../store'
import {androidKnownUnits} from '../ai/android-answers'
import {blankQuickItem,quickItemValues,recentOptions,type QuickItem} from './quick-item'
import type {Item} from '../types'

const props=defineProps<{kind:'item'|'reminder';date:string;name?:string}>()
const emit=defineEmits<{close:[];saved:[result:{id:number;date:string;receipt:UiReceipt}]}>()
const reminder=props.kind==='reminder'
const date=reminder&&validDate(props.date)?props.date:''
const task=reactive({...reminderForm(),due_date:date})
const item=reactive({...blankQuickItem(),name:reminder?'':props.name??''})
const form=reminder?task:item
const saving=ref(false),closing=ref(false),error=ref('')
const busy=computed(()=>saving.value||uiBusy.value||closing.value)
const values=computed(()=>reminder?{...task}:quickItemValues(item))
const initial=JSON.stringify(form)
const nameField=ref<HTMLInputElement>()
const expanded=ref<'amount'|'location'>()
const showMore=ref(false)
const restock=ref<Item>()
const stockRequest=ref('')
const locations=computed(()=>recentOptions(state.value,'location'))
const categories=computed(()=>recentOptions(state.value,'category'))
const units=computed(()=>androidKnownUnits(state.value))
const duplicates=computed(()=>{
 const name=item.name.trim().toLocaleLowerCase()
 if(!name)return []
 return state.value.items.filter(row=>!row.archived_at&&row.name.trim().toLocaleLowerCase()===name)
  .sort((a,b)=>Number(b.location===item.location)-Number(a.location===item.location)||b.updated_at.localeCompare(a.updated_at))
})
type Payload=ReminderForm|(QuickItem&{restockRequest?:string})
function snapshot():Payload{
 return reminder?{...task}:{...item,...(stockRequest.value?{restockRequest:stockRequest.value}:{})}
}
function restore(payload:Payload){
 if(reminder){Object.assign(task,payload);return}
 const restored=quickItemValues(payload as QuickItem)
 Object.assign(item,blankQuickItem(),restored)
 showMore.value=!!(item.due_date||item.purchased_date||item.category)
 expanded.value=undefined
}
const draft=useFormDraft(props.kind,ref(true),snapshot,restore,'quick')
const opening=draft.begin(undefined,undefined,payload=>reminder?payload.due_date===date:!props.name||payload.name===props.name)
onMounted(()=>{if(!reminder)nameField.value?.focus({preventScroll:true})})
async function toggle(field:'amount'|'location'){
 expanded.value=expanded.value===field?undefined:field
 if(!expanded.value)return
 await nextTick()
 const input=nameField.value?.form?.querySelector<HTMLInputElement>('[name='+(field==='amount'?'quantity':'location')+']')
 input?.focus()
 if(field==='amount')input?.select()
}
function cancelRestock(){
 restock.value=undefined
 void nextTick(()=>nameField.value?.focus({preventScroll:true}))
}
let finished=false
async function finish(receipt:UiReceipt){
 if(finished||receipt.status!=='committed')return
 finished=true
 closing.value=true
 await draft.discard()
 emit('saved',{id:Number(receipt.results[0]?.id)||0,date:task.due_date,receipt})
}
async function stocked({id}:{id:string}){
 if(finished||id!==stockRequest.value||uiReceipt.value?.request_id!==id||uiReceipt.value.status!=='committed')return
 finished=true
 closing.value=true
 await draft.discard()
 emit('close')
}
async function close(){
 if(busy.value)return
 if(restock.value&&!uiPending.value){cancelRestock();return}
 closing.value=true
 try{
  await opening
  if(JSON.stringify(form)!==initial&&!await draft.flush()){
   const message=draft.conflict.value?'上次草稿仍会保留，本次输入将丢失。':'本机草稿暂时无法保存。'
   if(!await confirmAction({title:'放弃未保存的内容？',message,confirmText:'放弃内容',danger:true}))return
  }
  if(!finished)emit('close')
 }finally{closing.value=false}
}
watch(uiPending,(request,previous)=>{
 if(request?.action==='restock'&&restock.value&&request.ids[0]===restock.value.id){
  stockRequest.value=request.request_id
  void draft.flush()
  return
 }
 if(saving.value||request||!previous||!matchesUiForm(previous,props.kind,undefined,values.value))return
 const receipt=uiReceipt.value
 if(receipt?.request_id===previous.request_id&&receipt.status==='committed')void load().then(()=>finish(receipt))
},{flush:'sync'})
const invalidQuantity=computed(()=>item.quantity===''||!Number.isFinite(item.quantity)||item.quantity<0)
const invalid=computed(()=>!form.name.trim()||(reminder?!!task.due_date&&!validDate(task.due_date):invalidQuantity.value))
const moreLabel=computed(()=>[item.category,item.purchased_date&&item.purchased_date+' 购买',item.due_date&&item.due_date+' 到期'].filter(Boolean).join(' · ')||'分类、购买日和到期日')
// Let the keyboard commit the chosen word, but ignore a submit triggered by that Enter.
let selectingWord=false
function onEnter(event:KeyboardEvent){
 if(!event.isComposing&&event.keyCode!==229)return
 selectingWord=true
 setTimeout(()=>{selectingWord=false},0)
}
async function save(){
 if(selectingWord||busy.value||uiPending.value||invalid.value)return
 saving.value=true;error.value=''
 try{
  await opening
  await draft.flush()
  const original=draft.context.value??await getUiContext()
  const receipt=await saveUiForm(props.kind,undefined,values.value,undefined,original.generation)
  await finish(receipt)
 }catch(failure){error.value=messageOf(failure)}
 finally{saving.value=false}
}
</script>

<template>
 <Modal class="android-create-sheet" :title="restock?'补入现有库存':reminder?'新增待办':'新增物品'" :busy="busy" :close-label="restock?'返回新增物品':undefined" @close="close">
  <QuantitySheet v-if="restock" :inert="closing" embedded hide-purchase :item="restock" mode="restock"
   :initial-quantity="item.unit===restock.unit&&Number(item.quantity)>0?Number(item.quantity):1" @saved="stocked"/>
  <form v-else class="android-quick-form" @submit.prevent="save" @keydown.enter="onEnter">
   <p v-if="draft.restored.value" class="draft-notice" role="status">已恢复上次草稿 <button type="button" :disabled="busy||!!uiPending" @click="draft.discard(true)">清空草稿</button></p>
   <p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}} <button type="button" :disabled="busy||!!uiPending" @click="draft.restoreConflict">恢复上次草稿</button></p>
   <p v-if="draft.error.value" class="field-error" role="status">{{draft.error.value}}</p>
   <fieldset :disabled="busy||!!uiPending">
    <label class="android-quick-name"><span class="sr-only">名称</span>
     <input ref="nameField" v-model.trim="form.name" name="name" required autocomplete="off" enterkeyhint="done" :placeholder="reminder?'要做什么？':'物品名称，例如厨房纸'"/>
    </label>
    <ReminderScheduleFields v-if="reminder" :form="task" :preferred-date="date"/>
    <template v-else>
     <div class="quick-tools">
      <button type="button" class="android-pill" :aria-expanded="expanded==='amount'" @click="toggle('amount')"><Package :size="17"/><span>{{item.quantity}} {{item.unit||'件'}}</span><ChevronDown :size="14"/></button>
      <button type="button" class="android-pill" :aria-expanded="expanded==='location'" @click="toggle('location')"><MapPin :size="17"/><span>{{item.location||'位置'}}</span><ChevronDown :size="14"/></button>
     </div>
     <div v-if="expanded==='amount'" class="quick-amount motion-reveal">
      <label>数量<input v-model.number="item.quantity" name="quantity" type="number" min="0" inputmode="decimal" step="any" required/></label>
      <label>单位<SuggestedField v-model="item.unit" name="unit" label="单位" list="quick-units" :values="units" placeholder="件"/></label>
     </div>
     <p v-if="invalidQuantity" class="field-error" role="alert">请填写数量，最少为 0。</p>
     <div v-if="expanded==='location'" class="motion-reveal">
      <SuggestedField v-model="item.location" name="location" label="位置" list="quick-locations" :values="locations" placeholder="放在哪里？"/>
      <div v-if="locations.length" class="quick-recent">
       <button v-for="place in locations.slice(0,3)" :key="place" type="button" class="android-text-button" @click="item.location=place;expanded=undefined">{{place}}</button>
      </div>
     </div>
     <div v-if="duplicates.length" class="quick-duplicates">
      <strong>家里已有{{duplicates.length>1?duplicates.length+' 批':''}}同名物品</strong>
      <button v-for="row in duplicates" :key="row.id" type="button" class="quick-match" @click="restock=row">
       <span>{{row.location||'未记位置'}} · {{row.quantity}} {{row.unit}}<small v-if="row.purchased_date||row.due_date">{{row.purchased_date?row.purchased_date+' 购买':''}} {{row.due_date?row.due_date+' 到期':''}}</small></span>
       <b><Plus :size="16"/>补货</b>
      </button>
     </div>
     <details class="optional-fields" :open="showMore" @toggle="showMore=($event.target as HTMLDetailsElement).open">
      <summary>{{moreLabel}}</summary>
      <label v-if="showMore">分类<SuggestedField v-model="item.category" name="category" label="分类" list="quick-categories" :values="categories" placeholder="选择或填写"/></label>
      <DateTimeField v-model="item.purchased_date" label="购买日期" name="purchased_date" inline-label/>
      <DateTimeField v-model="item.due_date" label="到期日期" name="due_date" inline-label/>
     </details>
    </template>
   </fieldset>
   <p v-if="error" class="field-error" role="alert">{{error}}</p>
   <footer><button class="button primary" type="submit" :disabled="busy||!!uiPending||invalid">{{saving?'正在保存…':duplicates.length?'另记一批':'保存'}}</button></footer>
  </form>
 </Modal>
</template>

<style scoped>
.android-quick-form fieldset,.quick-duplicates {display:grid;gap:10px;min-width:0;padding:0;margin:0;border:0}
.android-quick-form :deep(label) {display:grid;gap:5px;min-width:0;font-size:.9rem;font-weight:600}
.android-quick-form :deep(input),.android-quick-form :deep(textarea) {
 box-sizing:border-box;width:100%;min-width:0;min-height:48px;padding:8px 11px;font-size:16px;font-weight:400;color:var(--android-ink)
}
.android-quick-form .android-quick-name input {background:transparent;border-radius:0;padding-inline:4px;font-size:1.17rem;font-weight:600}
.quick-tools,.quick-recent {display:flex;align-items:center;gap:8px}
.quick-tools button {max-width:50%;min-width:0;background:var(--field);color:var(--ink);border-radius:18px}
.quick-tools button[aria-expanded=true] {background:var(--accent-soft);color:var(--accent-strong)}
.quick-tools span,.quick-recent button {overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.quick-tools svg,.quick-match b {flex:none}
.quick-amount {display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:12px}
.quick-duplicates {padding:12px;background:var(--surface-muted);border-radius:16px;font-size:.88rem;gap:4px}
.quick-match {min-width:0;display:flex;align-items:center;gap:6px;justify-content:space-between;text-align:left;min-height:48px;color:var(--ink);background:none;border:0;padding:3px 0;overflow-wrap:anywhere}
.quick-match b {display:flex;align-items:center;gap:4px;color:var(--accent-strong)}
.quick-match small {display:block;color:var(--muted)}
.android-quick-form .optional-fields {padding:0;border:0;margin:0;overflow-wrap:anywhere}
.optional-fields[open]>*+* {margin-top:8px}
.android-quick-form footer .button {width:100%;min-height:48px}
</style>
