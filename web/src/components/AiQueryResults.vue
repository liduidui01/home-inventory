<script setup lang="ts">
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {Package,MapPin,RefreshCw,ChevronLeft,ChevronRight,ArrowUpRight,AlertCircle} from 'lucide-vue-next'
import ItemPhoto from './ItemPhoto.vue'
import Modal from './Modal.vue'
import {queryInventory} from '../ai/query'
import type {AiQueryItem,AiQueryResult} from '../ai/query'
const props=defineProps<{result:AiQueryResult;currentGeneration:string;busy:boolean}>()
const emit=defineEmits<{page:[page:number]}>()
const stale=computed(()=>props.result.generation!==props.currentGeneration)
const pages=computed(()=>Math.max(1,Math.ceil(props.result.matched_count/props.result.page_size)))
const totalUnits=computed(()=>Object.entries(props.result.quantity_by_unit).sort(([a],[b])=>a.localeCompare(b)))
const detailOpen=ref(false),detail=ref<AiQueryItem|null>(null),detailError=ref(''),detailLoading=ref(false)
let request=0
function close(){request++;detailOpen.value=false;detailLoading.value=false;detail.value=null;detailError.value=''}
async function inspect(id:number){
 if(stale.value)return
 const token=++request,generation=props.result.generation
 detailOpen.value=true;detailLoading.value=true;detailError.value='';detail.value=null
 try{
  const result=await queryInventory(generation,{ids:[id],scope:'all'},1,undefined,1)
  if(token!==request||generation!==props.currentGeneration)return
  if(result.items.length===0)detailError.value='这件物品已不存在，请重新查询。'
  else detail.value=result.items[0]!
 }catch(error){if(token===request)detailError.value=error instanceof Error?error.message:'未能读取当前记录，请重试。'}
 finally{if(token===request)detailLoading.value=false}
}
watch(()=>props.currentGeneration,()=>{request++;if(detailOpen.value){detail.value=null;detailError.value='家庭数据已被替换，请关闭后重新查询。';detailLoading.value=false}})
onBeforeUnmount(()=>request++)
</script>
<template>
 <section class="ai-query-results" :data-query-page="result.page" :data-matched-count="result.matched_count" aria-label="本机库存查询结果">
  <header class="ai-query-heading"><div><strong>本机查询结果</strong><span>共 {{result.matched_count}} 条物品记录</span></div><button type="button" class="button secondary compact" :disabled="busy||stale" @click="emit('page',0)"><RefreshCw :size="15" aria-hidden="true"/>重新查询</button></header>
  <p class="ai-query-snapshot">{{result.local_date}} 的查询快照 · 数量、位置和日期来自本机记录</p>
  <p v-if="stale" class="ai-query-warning" role="status"><AlertCircle :size="16" aria-hidden="true"/>家庭数据已被替换，以下仅是旧查询记录。请在输入框重新提问，查询当前家庭。</p>
  <p v-if="totalUnits.length" class="ai-query-totals"><span>筛选结果数量</span><strong v-for="[unit,total] in totalUnits" :key="unit">{{total}} {{unit||'（未填单位）'}}</strong></p>
  <p v-if="result.matched_count===0" class="ai-query-empty">没有找到符合条件的物品。可以换个名称、位置或分类再问。</p>
  <p v-else-if="!result.items.length" class="ai-query-empty">这一页没有记录，共有 {{result.matched_count}} 条符合条件的物品。</p>
  <ul v-else class="ai-query-items">
   <li v-for="item in result.items" :key="item.id" :data-query-item="item.id">
    <ItemPhoto v-if="item.photo_hash&&!stale" :id="item.id" :hash="item.photo_hash" :name="item.name"/><span v-else class="ai-query-item-icon"><Package :size="24" aria-hidden="true"/></span>
    <div class="ai-query-item-info"><div class="ai-query-item-title"><strong>{{item.name}}</strong><span>{{item.quantity}} {{item.unit}}</span></div><p>{{item.category||'未分类'}}<span v-if="item.archived_at"> · 已归档</span></p><p><MapPin :size="13" aria-hidden="true"/>{{item.location||'未填写位置'}}</p><p v-if="item.due_date||item.purchased_date" class="ai-query-dates"><span v-if="item.due_date">到期 {{item.due_date}}</span><span v-if="item.purchased_date">购买 {{item.purchased_date}}</span></p></div>
    <button type="button" class="ai-query-detail-button" :disabled="stale" :aria-label="`查看${item.name}当前详情`" @click="inspect(item.id)"><span>详情</span><ArrowUpRight :size="16" aria-hidden="true"/></button>
   </li>
  </ul>
  <footer v-if="result.matched_count>0" class="ai-query-pagination" aria-label="查询结果分页"><span>第 {{result.page}} / {{pages}} 页 · 每页 {{result.page_size}} 条</span><div><button type="button" class="icon-button" aria-label="上一页查询结果" :disabled="busy||stale||result.page<=1" @click="emit('page',result.page-1)"><ChevronLeft :size="19" aria-hidden="true"/></button><button type="button" class="icon-button" aria-label="下一页查询结果" :disabled="busy||stale||result.page>=pages" @click="emit('page',result.page+1)"><ChevronRight :size="19" aria-hidden="true"/></button></div></footer>
  <p v-if="result.provider_context.truncated" class="ai-query-summary-note">AI 摘要最多参考前 {{result.provider_context.shown_count}} 条；本机列表可分页查看全部 {{result.matched_count}} 条。</p>
 </section>
 <Transition name="panel"><Modal v-if="detailOpen" title="当前物品详情" @close="close">
  <div class="ai-query-detail" :aria-busy="detailLoading"><p v-if="detailLoading" role="status">正在读取本机当前记录…</p><p v-else-if="detailError" class="field-error" role="alert">{{detailError}}</p><template v-else-if="detail"><ItemPhoto v-if="detail.photo_hash" :id="detail.id" :hash="detail.photo_hash" :name="detail.name"/><h3>{{detail.name}}</h3><p class="muted small">这是重新读取的本机当前记录，可能与先前查询快照不同。</p><dl><div><dt>数量</dt><dd>{{detail.quantity}} {{detail.unit}}</dd></div><div><dt>位置</dt><dd>{{detail.location||'未填写'}}</dd></div><div><dt>分类</dt><dd>{{detail.category||'未分类'}}</dd></div><div v-if="detail.brand"><dt>品牌</dt><dd>{{detail.brand}}</dd></div><div v-if="detail.state"><dt>状态</dt><dd>{{detail.state}}</dd></div><div v-if="detail.purchased_date"><dt>购买日期</dt><dd>{{detail.purchased_date}}</dd></div><div v-if="detail.due_date"><dt>到期日期</dt><dd>{{detail.due_date}} · 提前 {{detail.reminder_days}} 天，{{detail.reminder_time}} 提醒</dd></div><div v-if="detail.min_quantity!==null"><dt>库存下限</dt><dd>{{detail.min_quantity}} {{detail.unit}}</dd></div><div v-if="detail.tags.length"><dt>标签</dt><dd>{{detail.tags.join('、')}}</dd></div><div v-if="detail.archived_at"><dt>归档时间</dt><dd>{{detail.archived_at}}</dd></div></dl><RouterLink class="button secondary" :to="{path:'/items',query:{item:String(detail.id)}}" @click="close">前往物品页面<ArrowUpRight :size="16" aria-hidden="true"/></RouterLink></template></div>
 </Modal></Transition>
</template>
<style scoped>
.ai-query-results{border:1px solid var(--line);border-radius:12px;background:var(--surface);overflow:hidden;margin-top:8px}.ai-query-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px 6px}.ai-query-heading>div{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px}.ai-query-heading strong{font-size:14px}.ai-query-heading>div>span{font-size:12px;color:var(--muted)}.ai-query-heading .button{min-height:44px;white-space:nowrap}.ai-query-snapshot,.ai-query-summary-note{margin:0;padding:0 16px 12px;font-size:11px;line-height:1.8;color:var(--muted)}.ai-query-warning{display:flex;align-items:flex-start;gap:8px;margin:5px 16px 12px;padding:10px;color:var(--amber);background:var(--amber-soft);border-radius:7px;font-size:12px;line-height:1.7}.ai-query-warning>svg{flex-shrink:0;margin-top:2px}.ai-query-totals{display:flex;flex-wrap:wrap;gap:8px 12px;padding:0 16px 12px;margin:0;font-size:12px;line-height:1.8}.ai-query-totals>span{color:var(--muted)}.ai-query-totals strong{font-weight:600;color:var(--green-dark)}.ai-query-empty{padding:12px 16px 24px;font-size:13px;line-height:1.8;color:var(--muted);margin:0}.ai-query-items{list-style:none;margin:0;padding:0 16px}.ai-query-items>li{display:flex;align-items:center;gap:12px;padding:12px 0;border-top:1px solid var(--line);min-width:0}.ai-query-item-icon{display:grid;place-items:center;flex-shrink:0;width:48px;height:48px;color:var(--green);background:var(--green-soft);border-radius:8px}.ai-query-items :deep(.item-photo){width:48px;height:56px;min-height:0;flex-shrink:0;margin:0;border-radius:6px}.ai-query-items :deep(.item-photo img){object-fit:contain}.ai-query-item-info{flex:1;min-width:0}.ai-query-item-title{display:flex;align-items:baseline;justify-content:space-between;gap:12px}.ai-query-item-title>strong{font-size:14px;overflow-wrap:anywhere}.ai-query-item-title>span{font-size:13px;font-weight:600;flex-shrink:0}.ai-query-item-info p{display:flex;align-items:center;gap:5px;font-size:12px;line-height:1.7;color:var(--muted);margin:3px 0 0;overflow-wrap:anywhere}.ai-query-item-info p>svg{flex-shrink:0}.ai-query-item-info .ai-query-dates{flex-wrap:wrap;gap:3px 10px;font-size:11px}.ai-query-detail-button{display:inline-flex;align-items:center;justify-content:center;gap:4px;flex-shrink:0;min-width:44px;min-height:44px;border:0;background:transparent;color:var(--green);font-size:12px;border-radius:6px;padding:6px}.ai-query-detail-button:hover{background:var(--green-soft)}.ai-query-pagination{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 16px;border-top:1px solid var(--line)}.ai-query-pagination>span{font-size:11px;color:var(--muted)}.ai-query-pagination>div{display:flex;gap:8px}.ai-query-pagination .icon-button{min-width:44px;min-height:44px}.ai-query-summary-note{padding-top:6px}.ai-query-detail{padding:4px 24px 24px;overflow-wrap:anywhere}.ai-query-detail :deep(.item-photo){height:160px;max-width:240px;margin:14px 0}.ai-query-detail h3{margin:16px 0 8px}.ai-query-detail dl{margin:16px 0}.ai-query-detail dl>div{display:grid;grid-template-columns:80px minmax(0,1fr);padding:10px 0;border-top:1px solid var(--line);font-size:14px;line-height:1.7}.ai-query-detail dt{color:var(--muted)}.ai-query-detail dd{margin:0;white-space:pre-wrap}.ai-query-detail>.button{min-height:44px}
@media(max-width:700px){.ai-query-heading{padding:10px 12px 6px;gap:6px}.ai-query-heading>div{gap:3px}.ai-query-heading strong{font-size:13px}.ai-query-heading .button{font-size:11px;padding:6px 8px}.ai-query-snapshot,.ai-query-summary-note{padding-left:12px;padding-right:12px}.ai-query-totals{padding-left:12px;padding-right:12px}.ai-query-items{padding:0 12px}.ai-query-items>li{gap:8px}.ai-query-item-icon{width:36px;height:44px}.ai-query-items :deep(.item-photo){width:36px;height:48px}.ai-query-item-title{display:block}.ai-query-item-title>strong,.ai-query-item-title>span{display:block}.ai-query-item-title>strong{font-size:13px;line-height:1.6}.ai-query-item-title>span{font-size:12px;margin-top:2px}.ai-query-item-info p{font-size:11px}.ai-query-detail-button>span{display:none}.ai-query-pagination{padding:8px 12px}.ai-query-warning{margin-left:12px;margin-right:12px}.ai-query-detail{padding:4px 18px 20px}}
</style>
