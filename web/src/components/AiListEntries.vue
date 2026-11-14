<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import PageControls from './PageControls.vue'
const props=defineProps<{entries:Record<string,unknown>[];busy?:boolean}>()
const page=ref(1),expanded=ref(false)
const visible=computed(()=>props.entries.slice((page.value-1)*20,page.value*20))
watch(()=>props.entries,()=>{page.value=1})
const slot=(value:unknown)=>({upper:'上身',lower:'下身',shoes:'鞋子',accessory:'配饰'} as Record<string,string>)[String(value)]||String(value)
</script>
<template><details class="organize-list-entries" @toggle="expanded=($event.target as HTMLDetailsElement).open"><summary>查看 {{entries.length}} 个项目</summary><template v-if="expanded"><p v-for="(entry,index) in visible" :key="index">{{entry.title}}<span v-if="entry.quantity"> × {{entry.quantity}}</span><span v-if="entry.slot"> · {{slot(entry.slot)}}</span><span v-if="entry.item_key"> · 关联本次物品 {{entry.item_key}}</span></p><PageControls v-model:page="page" :total="entries.length" :page-size="20" :disabled="busy" label="清单项目"/></template></details></template>
<style scoped>.organize-list-entries{margin-top:8px}.organize-list-entries>summary{cursor:pointer;min-height:44px;display:list-item;padding:10px 0}.organize-list-entries>p{padding:6px 0;margin:0;overflow-wrap:anywhere}</style>
