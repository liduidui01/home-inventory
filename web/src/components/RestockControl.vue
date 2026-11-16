<script setup lang="ts">
import {computed,ref} from 'vue'
import {useRouter} from 'vue-router'
import {state} from '../store'
import {uiBusy,uiMessage,uiPending} from '../lib/ui-actions'
import QuantitySheet from './QuantitySheet.vue'
const emit=defineEmits<{done:[message:string]}>()
const props=defineProps<{id:number;name:string;unit:string}>(),router=useRouter()
const opened=ref(false),item=computed(()=>state.value.items.find(i=>i.id===props.id))
function close(){opened.value=false;if(uiMessage.value)emit('done',uiMessage.value)}
function purchase(quantity:number){opened.value=false;void router.push({path:'/items',query:{add:'1',from:String(props.id),quantity:String(quantity)}})}
</script>
<template><button class="button secondary compact" :disabled="uiBusy||!!uiPending||!item" :aria-label="'补货'+name" @click="opened=true">补货</button><QuantitySheet v-if="opened&&item" :item="item" mode="restock" @close="close" @purchase="purchase"/></template>
