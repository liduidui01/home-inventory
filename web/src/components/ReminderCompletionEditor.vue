<script setup lang="ts">
import {ref} from 'vue'
import {changeCompletion,type CompletionRecord} from '../lib/reminders'
import {getUiContext,uiError,uiMessage,uiReceipt} from '../lib/ui-actions'
import {messageOf} from '../store'
import Modal from './Modal.vue'

const props=defineProps<{record:CompletionRecord}>()
const emit=defineEmits<{close:[];saved:[]}>()
const name=ref(props.record.name),note=ref(props.record.note),busy=ref(false),error=ref('')
const context=getUiContext().catch(failure=>{error.value=messageOf(failure)})
async function save(){
 if(!name.value||busy.value)return
 busy.value=true
 try{
  const current=await context
  if(!current)return
  error.value=''
  await changeCompletion(props.record,current.generation,{name:name.value,note:note.value})
  uiReceipt.value=null;uiError.value='';uiMessage.value='完成记录已保存';emit('saved')
 }catch(failure){error.value=messageOf(failure)}
 finally{busy.value=false}
}
</script>

<template>
 <Modal title="编辑完成记录" :busy="busy" @close="emit('close')">
  <form class="completion-form" @submit.prevent="save">
   <fieldset class="plain-fieldset completion-form" :disabled="busy">
    <label class="standalone-field"><span>名称</span><input v-model.trim="name" name="history-name" required/></label>
    <label class="standalone-field"><span>备注</span><textarea v-model="note" name="history-note" rows="2"/></label>
   </fieldset>
   <p v-if="error" class="field-error" role="alert">{{error}}</p>
   <footer><button class="button secondary" type="button" :disabled="busy" @click="emit('close')">取消</button><button class="button primary" :disabled="busy||!name">保存</button></footer>
  </form>
 </Modal>
</template>

<style scoped>
.completion-form{display:grid;gap:12px}
</style>
