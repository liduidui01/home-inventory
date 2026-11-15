<script setup lang="ts">
import {ref} from 'vue'
import {load,messageOf,api} from '../store'
import {newAiId} from '../ai/history'
import {previewHousehold,commitHousehold,receiptHousehold,cancelHousehold} from '../ai/household'
import type {HouseholdPending} from '../ai/household'
const emit=defineEmits<{done:[message:string]}>()
const props=defineProps<{id:number;name:string;unit:string}>()
const quantity=ref<number|null>(null),busy=ref(false),error=ref(''),success=ref(''),pending=ref<HouseholdPending|null>(null)
const key='household-restock-'+props.id
try{const raw=sessionStorage.getItem(key);if(raw){pending.value=JSON.parse(raw);quantity.value=Number(pending.value?.plan.operations[0]?.values?.quantity)||null}}catch{}
async function save(){
 if(busy.value)return
 if(!pending.value&&(!Number.isFinite(quantity.value)||Number(quantity.value)<=0)){error.value='请输入大于0的补货数量';return}
 busy.value=true;error.value='';success.value=''
 try{
  if(pending.value){try{await receiptHousehold(pending.value.id,pending.value.plan.generation);pending.value=null;sessionStorage.removeItem(key);success.value='已核对补货成功';emit('done',props.name+'：补货已核对成功');await load();return}catch(e){if((e as {status?:number}).status!==404)throw e}}
  if(!pending.value){const {generation}=await api<{generation:string}>('/ai/context');pending.value={id:newAiId('restock'),plan:{version:4,generation,operations:[{resource:'items',action:'restock',id:props.id,values:{quantity:Number(quantity.value)}}]},preview:null,confirmed:false};sessionStorage.setItem(key,JSON.stringify(pending.value))}
  pending.value.preview=await previewHousehold(pending.value.plan);sessionStorage.setItem(key,JSON.stringify(pending.value));await commitHousehold(pending.value);pending.value=null;sessionStorage.removeItem(key);quantity.value=null;success.value='补货已登记';emit('done',props.name+'：补货已登记');await load()
 }catch(e){error.value=messageOf(e)+(pending.value?'；再次点击会先核对原请求。':'')}finally{busy.value=false}
}
async function cancel(){if(!pending.value||busy.value)return;busy.value=true;error.value='';try{const r=await cancelHousehold(pending.value);if(r.receipt){emit('done',props.name+'：已核对补货成功');await load()}pending.value=null;sessionStorage.removeItem(key)}catch(e){if((e as {code?:string}).code==='AI_STALE_GENERATION'){pending.value=null;sessionStorage.removeItem(key)}else error.value=messageOf(e)}finally{busy.value=false}}
</script>
<template><form class="restock-control" :aria-label="'补充'+name" @submit.prevent="save"><label><span>补货数量（{{unit}}）</span><input v-model.number="quantity" type="number" min="0.000001" step="0.000001" inputmode="decimal" :disabled="busy||!!pending" :aria-label="name+'新增数量'"/></label><button class="button primary compact" :disabled="busy" type="submit">{{busy?'处理中…':pending?'核对／补货':'补货'}}</button><button v-if="pending" class="button secondary compact" :disabled="busy" type="button" @click="cancel">放弃本次</button><p v-if="error" class="field-error" role="alert">{{error}}</p><p v-if="success" role="status">{{success}}</p></form></template>
<style scoped>
.restock-control{display:flex;align-items:end;gap:8px;flex-wrap:wrap;max-width:100%}.restock-control label{display:flex;flex-direction:column;gap:4px;font-size:12px}.restock-control input{width:110px;min-height:44px}.restock-control button{min-height:44px}.restock-control p{flex-basis:100%;margin:0}@media(max-width:480px){.restock-control{flex-basis:100%}}
</style>
