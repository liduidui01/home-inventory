<script setup lang="ts">
import DateTimeField from "../components/DateTimeField.vue"
import AppSelect from "../components/AppSelect.vue"
import {computed,reactive,ref,watch} from 'vue'
import Modal from '../components/Modal.vue'
import {validDate} from '../lib/calendar'
import {saveUiForm,useFormDraft} from '../lib/drafts'
import {confirmAction} from '../lib/confirm'
import {getUiContext,matchesUiForm,uiBusy,uiPending,uiReceipt} from '../lib/ui-actions'
import type {UiReceipt} from '../lib/ui-actions'
import {load,messageOf,state} from '../store'

const props=defineProps<{kind:'item'|'reminder';date:string}>()
const emit=defineEmits<{close:[];saved:[result:{id:number;date:string;receipt:UiReceipt}]}>()
const reminder=props.kind==='reminder'
const form=reactive({name:'',due_date:props.date,reminder_days:state.value.reminder_days,reminder_time:'09:00',period_unit:'none',period_interval:1,note:''})
const saving=ref(false),closing=ref(false),error=ref('')
const busy=computed(()=>saving.value||uiBusy.value||closing.value)
const values=computed(()=>reminder?{...form}:{name:form.name,quantity:1,unit:'件'})
const initial=JSON.stringify(form)
const draft=useFormDraft(props.kind,ref(true),()=>({...form}),payload=>Object.assign(form,payload),'quick')
const opening=draft.begin()
let finished=false

async function finish(receipt:UiReceipt){
 if(finished)return
 finished=true
 await draft.discard()
 emit('saved',{id:Number(receipt.results[0]?.id)||0,date:form.due_date,receipt})
}

async function close(){
 if(busy.value)return
 closing.value=true
 try{
  await opening
  if(JSON.stringify(form)!==initial&&!await draft.flush()&&!await confirmAction({title:'放弃未保存的内容？',message:'本机草稿暂时无法保存。',confirmText:'放弃内容',danger:true}))return
  if(!finished)emit('close')
 }finally{closing.value=false}
}

watch(uiPending,(request,previous)=>{
 if(saving.value||request||!previous||!matchesUiForm(previous,props.kind,undefined,values.value))return
 const receipt=uiReceipt.value
 if(receipt?.request_id===previous.request_id&&receipt.status==='committed')void load().then(()=>finish(receipt))
})

async function save(){
 if(busy.value||uiPending.value||!form.name||reminder&&!validDate(form.due_date))return
 saving.value=true;error.value=''
 try{
  await opening
  const original=draft.context.value??await getUiContext()
  const receipt=await saveUiForm(props.kind,undefined,values.value,undefined,original.generation)
  await finish(receipt)
 }catch(failure){error.value=messageOf(failure)}
 finally{saving.value=false}
}
function revealInvalid(event:Event){
 if(!(event.target instanceof Element))return
 const details=event.target.closest<HTMLDetailsElement>('details')
 if(details)details.open=true
}
</script>

<template>
 <Modal :title="reminder?'新增待办':'新增物品'" :busy="busy" @close="close">
  <form class="android-quick-form" @submit.prevent="save" @invalid.capture="revealInvalid">
   <p v-if="draft.restored.value" class="draft-notice" role="status">已恢复上次草稿 <button type="button" :disabled="busy||!!uiPending" @click="draft.discard(true)">清空草稿</button></p>
   <p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}} <button type="button" :disabled="busy||!!uiPending" @click="draft.restoreConflict">恢复上次草稿</button></p>
   <p v-if="draft.error.value" class="field-error" role="status">{{draft.error.value}}</p>
   <fieldset :disabled="busy||!!uiPending">
    <label>名称<input v-model.trim="form.name" name="name" required :placeholder="reminder?'例如：更换净水器滤芯':'例如：厨房纸巾'"/></label>
    <template v-if="reminder">
     <label>日期<DateTimeField v-model="form.due_date" label="日期" name="due_date" required/></label>
     <details>
      <summary>更多选项</summary>
      <div class="android-quick-options">
       <label>提醒时间<DateTimeField v-model="form.reminder_time" label="提醒时间" name="reminder_time" type="time" required/></label>
       <label>提前天数<input v-model.number="form.reminder_days" name="reminder_days" type="number" min="0" step="1" required/></label>
       <label>重复<AppSelect v-model="form.period_unit" label="重复" name="period_unit" :options="[{value:'none',label:'不重复'}, {value:'day',label:'按天'}, {value:'week',label:'按周'}, {value:'month',label:'按月'}, {value:'year',label:'按年'}] as const" /></label>
       <label v-if="form.period_unit!=='none'">间隔<input v-model.number="form.period_interval" name="period_interval" type="number" min="1" step="1" required/></label>
       <label class="android-quick-note">备注<textarea v-model.trim="form.note" name="note" rows="2"/></label>
      </div>
     </details>
    </template>
    <p v-else class="muted small">默认 1 件</p>
   </fieldset>
   <p v-if="error" class="field-error" role="alert">{{error}}</p>
   <footer><button class="button primary" type="submit" :disabled="busy||!!uiPending||!form.name||reminder&&!validDate(form.due_date)">{{saving?'正在保存…':'保存'}}</button></footer>
  </form>
 </Modal>
</template>

<style scoped>
.android-quick-form fieldset {display:grid;gap:12px;min-width:0;padding:0;margin:0;border:0;}
.android-quick-form label {display:grid;gap:5px;min-width:0;font-size:.9rem;font-weight:600;}
.android-quick-form :is(input,select,textarea) {
 box-sizing:border-box;width:100%;min-width:0;min-height:44px;padding:8px 11px;font-size:16px;font-weight:400;
 color:var(--android-ink);background:var(--field);border:1px solid var(--android-rule);border-radius:10px;
}
.android-quick-form summary {display:list-item;align-content:center;min-height:44px;color:var(--android-accent);cursor:pointer;}
.android-quick-options {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}
.android-quick-note {grid-column:1/-1;}
.android-quick-form p {margin:0;}
.android-quick-form footer .button {min-width:96px;min-height:44px;}
</style>
