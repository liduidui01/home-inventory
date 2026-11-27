<script setup lang="ts">
import ReminderScheduleFields from "../components/ReminderScheduleFields.vue"
import {reminderForm} from "../lib/reminders"
import {computed,reactive,ref,watch} from 'vue'
import Modal from '../components/Modal.vue'
import {validDate} from '../lib/calendar'
import {saveUiForm,useFormDraft} from '../lib/drafts'
import {confirmAction} from '../lib/confirm'
import {getUiContext,matchesUiForm,uiBusy,uiPending,uiReceipt} from '../lib/ui-actions'
import type {UiReceipt} from '../lib/ui-actions'
import {load,messageOf} from '../store'

const props=defineProps<{kind:'item'|'reminder';date:string}>()
const emit=defineEmits<{close:[];saved:[result:{id:number;date:string;receipt:UiReceipt}]}>()
const reminder=props.kind==='reminder'
const date=reminder&&validDate(props.date)?props.date:''
const form=reactive({...reminderForm(),due_date:date})
const saving=ref(false),closing=ref(false),error=ref('')
const busy=computed(()=>saving.value||uiBusy.value||closing.value)
const values=computed(()=>reminder?{...form}:{name:form.name,quantity:1,unit:'件'})
const initial=JSON.stringify(form)
const draft=useFormDraft(props.kind,ref(true),()=>({...form}),payload=>Object.assign(form,payload),'quick')
const opening=draft.begin(undefined,undefined,reminder?payload=>payload.due_date===date:undefined)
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
 if(busy.value||uiPending.value||!form.name||reminder&&!!form.due_date&&!validDate(form.due_date))return
 saving.value=true;error.value=''
 try{
  await opening
  const original=draft.context.value??await getUiContext()
  const receipt=await saveUiForm(props.kind,undefined,values.value,undefined,original.generation)
  await finish(receipt)
 }catch(failure){error.value=messageOf(failure)}
 finally{saving.value=false}
}
</script>

<template>
 <Modal :title="reminder?'新增待办':'新增物品'" :busy="busy" @close="close">
  <form class="android-quick-form" @submit.prevent="save">
   <p v-if="draft.restored.value" class="draft-notice" role="status">已恢复上次草稿 <button type="button" :disabled="busy||!!uiPending" @click="draft.discard(true)">清空草稿</button></p>
   <p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}} <button type="button" :disabled="busy||!!uiPending" @click="draft.restoreConflict">恢复上次草稿</button></p>
   <p v-if="draft.error.value" class="field-error" role="status">{{draft.error.value}}</p>
   <fieldset :disabled="busy||!!uiPending">
    <label class="android-quick-name">名称
     <input v-model.trim="form.name" name="name" required :placeholder="reminder?'例如：更换净水器滤芯':'例如：厨房纸巾'"/>
    </label>
    <ReminderScheduleFields v-if="reminder" :form="form" :preferred-date="date"/>
    <p v-else class="muted small">默认 1 件</p>
   </fieldset>
   <p v-if="error" class="field-error" role="alert">{{error}}</p>
   <footer><button class="button primary" type="submit" :disabled="busy||!!uiPending||!form.name||reminder&&!!form.due_date&&!validDate(form.due_date)">{{saving?'正在保存…':'保存'}}</button></footer>
  </form>
 </Modal>
</template>

<style scoped>
.android-quick-form fieldset {display:grid;gap:16px;min-width:0;padding:0;margin:0;border:0;}
.android-quick-form :deep(label) {display:grid;gap:5px;min-width:0;font-size:.9rem;font-weight:600;}
.android-quick-form :deep(input),.android-quick-form :deep(textarea) {
 box-sizing:border-box;width:100%;min-width:0;min-height:44px;padding:8px 11px;font-size:16px;font-weight:400;
 color:var(--android-ink);
}
.android-quick-name input {background:transparent;border-radius:0;padding-inline:0;font-size:1.125rem;}
.android-quick-form footer .button {min-width:96px;min-height:44px;}
</style>
