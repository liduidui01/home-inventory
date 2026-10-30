<script setup lang="ts">
import {computed,ref} from 'vue'
import {useRouter} from 'vue-router'
import {Search,Package,ArrowRight} from 'lucide-vue-next'
import {state} from '../store'
import {itemSearchText} from '../lib/search'
import Modal from './Modal.vue'
import ItemPhoto from './ItemPhoto.vue'
const emit=defineEmits<{close:[]}>(),router=useRouter()
const query=ref(''),archiveOnly=ref(false)
const searchable=computed(()=>state.value.items.map(item=>({item,text:itemSearchText(item)})))
const matches=computed(()=>{const term=query.value.trim().toLowerCase();return term?searchable.value.filter(row=>(archiveOnly.value?!!row.item.archived_at:!row.item.archived_at)&&row.text.includes(term)).map(row=>row.item):[]})
const rows=computed(()=>matches.value.slice(0,20))
async function openItem(id:number){await router.push({path:'/items',query:{q:query.value.trim(),item:String(id),...(archiveOnly.value?{scope:'archive'}:{})}});emit('close')}
async function openAll(){await router.push({path:'/items',query:{q:query.value.trim(),...(archiveOnly.value?{scope:'archive'}:{})}});emit('close')}
</script>
<template><Modal title="搜索家中物品" @close="emit('close')"><form @submit.prevent="openAll"><label class="search-field global-query"><Search :size="19" aria-hidden="true"/><span class="sr-only">全局物品搜索</span><input v-model="query" name="global-search" type="search" placeholder="名称、位置、标签或备注…" autocomplete="off"/></label><label class="search-archives"><input v-model="archiveOnly" type="checkbox"/>改为搜索已归档物品</label></form><p class="muted small" role="status">{{query.trim()?`找到 ${matches.length} 件物品${matches.length>20?'，先显示前20件':''}`:'输入关键词，快速找到家里的物品。'}}</p><ul class="global-results"><li v-for="item in rows" :key="item.id"><div class="global-result-photo"><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/><Package v-else :size="24" aria-hidden="true"/></div><button class="global-result-open" @click="openItem(item.id)"><strong>{{item.name}}</strong><small>{{item.location||'未填写位置'}} · {{item.quantity}} {{item.unit}}<template v-if="item.archived_at"> · 已归档</template></small></button><ArrowRight :size="17" aria-hidden="true"/></li></ul><p v-if="query.trim()&&!rows.length" class="muted">没有找到符合条件的物品，试试位置、品牌或其他关键词。</p><footer v-if="query.trim()"><button class="button primary" @click="openAll">查看全部结果</button></footer></Modal></template>
<style scoped>.global-query{min-width:0}.search-archives{display:flex;align-items:center;gap:8px;min-height:44px;font-size:13px;color:var(--muted)}.global-results{list-style:none;margin:0;padding:0;max-height:50vh;overflow:auto}.global-results li{display:flex;align-items:center;gap:12px;border-bottom:1px solid var(--line);padding:10px 0}.global-result-photo{width:48px;height:48px;flex-shrink:0;display:grid;place-items:center;background:var(--surface-muted);color:var(--muted);border-radius:8px;overflow:hidden}.global-result-photo :deep(.item-photo){width:48px;height:48px;margin:0;border-radius:0}.global-result-photo :deep(.item-photo-zoom){display:none}.global-result-open{min-width:0;min-height:48px;flex:1;text-align:left;background:transparent;border:0;color:var(--ink);padding:4px 0}.global-result-open strong{display:block;overflow-wrap:anywhere;font-size:15px}.global-result-open small{display:block;color:var(--muted);font-size:12px;margin-top:3px}.global-results li>svg{flex-shrink:0}</style>
