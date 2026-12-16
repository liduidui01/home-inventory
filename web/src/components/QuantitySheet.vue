<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import Modal from './Modal.vue'
import {isAndroid} from '../platform'
import type {Item} from '../types'
import {state,loadError,messageOf} from '../store'
import {runUiAction,uiBusy,uiPending,uiMessage,uiReceipt} from '../lib/ui-actions'
const props=defineProps<{item:Item;mode:'consume'|'restock';embedded?:boolean;initialQuantity?:number;hidePurchase?:boolean}>()
const emit=defineEmits<{close:[];purchase:[quantity:number];saved:[result:{id:string;message:string}]}>()
const quantity=ref(props.initialQuantity??1),error=ref(''),busy=computed(()=>uiBusy.value||!!uiPending.value)
const after=computed(()=>props.item.quantity+(props.mode==='restock'?1:-1)*Number(quantity.value||0))
const presets=computed(()=>[1,2,5].filter(n=>props.mode==='restock'||n<=props.item.quantity))
let saving=false,recovered=''
function saved(id:string,value:number){
 const current=state.value.items.find(item=>item.id===props.item.id)
 const message=`${isAndroid?props.item.name:''}已${props.mode==='restock'?'补货':'用掉'} ${value} ${props.item.unit}${current&&!loadError.value?'，剩余 '+current.quantity+' '+current.unit:''}`
 uiMessage.value=message
 if(props.embedded)emit('saved',{id,message})
 else emit('close')
}
watch(uiPending,(value,previous)=>{
 if(!saving&&!value&&previous?.action===props.mode&&previous.ids.includes(props.item.id)
  &&uiReceipt.value?.request_id===previous.request_id&&uiReceipt.value.status==='committed'){
  recovered=previous.request_id
  quantity.value=Number(previous.values.quantity)
 }
})
watch(uiBusy,value=>{
 if(!value&&recovered){
  const id=recovered;recovered=''
  saved(id,quantity.value)
 }
})
async function save(value=quantity.value){
 if(busy.value)return
 error.value='';saving=true
 try{
  const receipt=await runUiAction(props.mode,[props.item.id],{quantity:Number(value)},undefined,false)
  if(receipt.status==='committed')saved(receipt.request_id,Number(value))
 }catch(e){error.value=messageOf(e)}
 finally{saving=false}
}
</script>
<template><component :is="embedded?'div':Modal" v-bind="embedded?{}:{title:mode==='restock'?'补充库存':'记录用量',busy:uiBusy}" @close="emit('close')"><div class="quantity-sheet"><p class="quantity-item-name">{{item.name}}</p><p class="muted">目前 {{item.quantity}} {{item.unit}} · {{item.location||'未填写位置'}}</p><div v-if="presets.length" class="quantity-presets" aria-label="常用数量"><button v-for="n in presets" :key="n" class="button secondary" :disabled="busy" @click="save(n)">{{mode==='restock'?'补':'用掉'}} {{n}} {{item.unit}}</button></div><form @submit.prevent="save()"><label class="standalone-field"><span>自定义数量（{{item.unit}}）</span><input v-model.number="quantity" name="action-quantity" type="number" inputmode="decimal" min="0.000001" step="any" :max="mode==='consume'?item.quantity:undefined" :disabled="busy" required/></label><p class="quantity-after" aria-live="polite">{{mode==='restock'?'补充':'使用'}}后 <strong>{{Number.isFinite(after)?after:'—'}}</strong> {{item.unit}}</p><p v-if="mode==='restock'" class="muted small">补入这一批库存，原购买日和到期日保留。{{hidePurchase?'日期不同，可返回另记一批。':'日期不同，可另记新批次。'}}</p><p v-if="error" class="field-error motion-reveal" role="alert">{{error}}</p><footer><button v-if="mode==='restock'&&!hidePurchase" type="button" class="button secondary" :disabled="busy" @click="emit('purchase',quantity)">另记新批次</button><button class="button primary" :disabled="busy||after<0">{{uiBusy?'正在保存…':mode==='restock'?'确认补货':'确认用量'}}</button></footer></form></div></component></template>
<style scoped>.quantity-item-name{font-size:19px;font-weight:600;margin:0 0 4px;overflow-wrap:anywhere}.quantity-sheet>.muted{font-size:14px}.quantity-presets{display:flex;gap:10px;flex-wrap:wrap;margin:20px 0}.quantity-presets .button{flex:1;min-height:52px;white-space:nowrap}.quantity-after{margin:18px 0;font-size:15px;color:var(--muted)}.quantity-after strong{font-size:24px;color:var(--ink);font-variant-numeric:tabular-nums}.quantity-sheet footer{flex-wrap:wrap}</style>
