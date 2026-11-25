<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {Archive,Check,MapPin,PencilLine,RefreshCw,AlertCircle} from 'lucide-vue-next'
import PageControls from './PageControls.vue'
import type {AiOperationPreview} from '../ai/operations'

interface Candidate {id:number;name:string;location:string;quantity:number;unit:string;category:string}
const props=withDefaults(defineProps<{
 draft:{id:string;operation:'update_items'|'archive_items';stale:boolean;needs_revision?:boolean}
 preview:AiOperationPreview|null;busy:boolean;canConfirm:boolean;canCancel?:boolean;pending?:boolean;candidates?:Candidate[]
}>(),{canCancel:true,pending:false})
const emit=defineEmits<{confirm:[id:string];cancel:[];inspect:[];choose:[id:number];correct:[]}>()
const page=ref(1),candidatePage=ref(1),pageSize=60
const archived=computed(()=>props.draft.operation==='archive_items')
const rows=computed(()=>props.preview?.records.items??[])
const visibleRows=computed(()=>rows.value.slice((page.value-1)*pageSize,page.value*pageSize))
const choices=computed(()=>props.candidates??[])
const visibleCandidates=computed(()=>choices.value.slice((candidatePage.value-1)*pageSize,candidatePage.value*pageSize))
watch(()=>props.draft.id,()=>{page.value=1;candidatePage.value=1})
const labels:Record<string,string>={name:'名称',quantity:'数量',unit:'单位',location:'位置',category:'分类',state:'状态',brand:'品牌',min_quantity:'库存下限',reminder_days:'提前提醒天数',reminder_time:'提醒时刻',due_date:'到期日期',purchased_date:'购买日期',shelf_life_days:'保质期天数',price:'购买总价',season:'季节',tags:'标签',custom_values:'自定义字段',note:'备注'}
function value(raw:unknown):string{
 if(raw===null||raw===undefined||raw===''||Array.isArray(raw)&&raw.length===0||typeof raw==='object'&&!Array.isArray(raw)&&Object.keys(raw).length===0)return '清空'
 if(Array.isArray(raw))return raw.map(v=>String(v)).join('、')
 if(typeof raw==='object')return Object.entries(raw).map(([key,v])=>`${key}：${v===null||v===''?'清空':String(v)}`).join('；')
 return String(raw)
}
</script>
<template>
 <section class="ai-operation-preview" :data-operation-draft="draft.id" :data-operation="draft.operation" aria-labelledby="operation-preview-title">
  <header class="operation-heading"><span><Archive v-if="archived" :size="22" aria-hidden="true"/><PencilLine v-else :size="22" aria-hidden="true"/></span><div><h2 id="operation-preview-title" tabindex="-1">{{choices.length?'先确认是哪件物品':archived?'核对移除物品':'核对物品修改'}}</h2><p>{{choices.length?'有多条匹配记录。请明确选择一件，再核对操作内容。':'家庭数据尚未改变，确认后才会整批执行。'}}</p></div></header>
  <p v-if="draft.stale" class="operation-warning" role="status"><AlertCircle :size="17" aria-hidden="true"/><span>家庭数据已被替换，这份旧操作已失效。请重新描述要操作的物品。</span></p>
  <p v-else-if="draft.needs_revision" class="operation-warning" role="status"><AlertCircle :size="17" aria-hidden="true"/><span>物品或相关资料已有变化，请重新检查并核对最新内容后再确认。</span></p>
  <template v-if="choices.length">
   <p class="operation-preserve">只会选择你点选的这一件，不会把同名物品一起修改或移除。</p>
   <ul class="operation-candidates"><li v-for="item in visibleCandidates" :key="item.id" :data-operation-candidate="item.id"><div><strong>{{item.name}}</strong><span>{{item.quantity}} {{item.unit}}</span><p><MapPin :size="14" aria-hidden="true"/>{{item.location||'未填写位置'}} · {{item.category||'未分类'}}</p></div><button type="button" class="button secondary" :disabled="busy||draft.stale" :aria-label="`选择${item.name}，${item.location||'未填写位置'}`" @click="emit('choose',item.id)">选择这件</button></li></ul>
   <PageControls v-model:page="candidatePage" :total="choices.length" :page-size="pageSize" label="同名候选物品" :disabled="busy"/>
  </template>
  <template v-else>
   <div class="operation-counts"><span>本次{{archived?'移除':'修改'}} <strong>{{preview?.summary.items??'待检查'}}</strong> 条物品记录</span></div>
   <p v-if="preview?.summary.metadata" class="operation-preserve">同时新增 {{preview.summary.metadata}} 项收纳资料，已有资料保持原配置。</p>
   <p class="operation-preserve">{{archived?'移除后移出当前物品和提醒，保留照片、清单关联及历史，可在「已移除」恢复。':'只更改下方列出的字段，其他信息保持原值。'}}</p>
   <ul v-if="rows.length" class="operation-rows"><li v-for="row in visibleRows" :key="row.id" :data-operation-target="row.id"><header><strong>{{row.before.name}}</strong><span>{{row.before.quantity}} {{row.before.unit}}</span></header><p class="operation-location"><MapPin :size="14" aria-hidden="true"/>{{row.before.location||'未填写位置'}} · {{row.before.category||'未分类'}}</p><p v-if="archived" class="operation-archive-note">当前物品 → 已移除</p><dl v-else class="operation-diff"><template v-for="key in Object.keys(row.changes)" :key="key"><dt>{{labels[key]||key}}</dt><dd><span class="operation-before" aria-label="修改前">{{value(row.before[key])}}</span><span class="operation-arrow" aria-hidden="true">→</span><strong class="operation-after" aria-label="修改后">{{value(row.after?.[key])}}</strong></dd></template></dl></li></ul>
   <PageControls v-model:page="page" :total="rows.length" :page-size="pageSize" label="操作目标物品" :disabled="busy"/>
   <details v-if="preview?.records.metadata.length" class="operation-details"><summary>将新增的收纳资料（{{preview.records.metadata.length}}）</summary><ul><li v-for="(row,index) in preview.records.metadata" :key="index">{{row.kind==='location'?'位置':row.kind==='category'?'分类':row.kind==='state'?'状态':row.kind==='tag'?'标签':'品牌'}}：{{row.value}}</li></ul></details>
   <div v-if="preview?.errors.length" class="operation-issues" role="alert"><strong>暂不能执行</strong><ul><li v-for="(issue,index) in preview.errors" :key="index">{{issue.message}}</li></ul></div>
   <details v-if="preview?.warnings.length" class="operation-details"><summary>核对说明（{{preview.warnings.length}}）</summary><ul><li v-for="(issue,index) in preview.warnings" :key="index">{{issue.message}}</li></ul></details>
  </template>
  <p v-if="pending" class="operation-preserve" role="status">结果尚待核对。取消会先核对数据库：未执行时取消请求，已执行时显示实际回执，需要另行撤销，不会假装未执行。</p>
  <footer class="operation-actions"><button v-if="!choices.length" type="button" class="button primary" :disabled="busy||!canConfirm||draft.stale||draft.needs_revision" @click="emit('confirm',draft.id)"><Check :size="17" aria-hidden="true"/>{{archived?'确认移除':'确认修改'}}</button><button v-if="!choices.length&&!canConfirm&&!draft.stale&&!pending" type="button" class="button secondary" :disabled="busy" @click="emit('inspect')"><RefreshCw :size="16" aria-hidden="true"/>重新检查操作</button><button type="button" class="button secondary" :disabled="busy||!canCancel||pending" @click="emit('correct')">继续说明</button><button type="button" class="button secondary" :disabled="busy||!canCancel" @click="emit('cancel')">取消这次操作</button></footer>
 </section>
</template>
<style scoped>
.ai-operation-preview{padding:20px;margin:20px 0 6px;border:1px solid var(--line-strong);border-radius:12px;background:var(--surface-muted);min-width:0;overflow-wrap:anywhere}.operation-heading{display:flex;align-items:flex-start;gap:12px}.operation-heading>span{color:var(--green);flex-shrink:0;padding-top:2px}.operation-heading h2{font-size:19px;line-height:1.5;margin:0 0 6px}.operation-heading p,.operation-preserve{font-size:13px;line-height:1.8;color:var(--muted);margin:0}.operation-preserve{margin:12px 0}.operation-counts{font-size:13px;margin:18px 0 10px}.operation-counts strong{font-size:23px;font-variant-numeric:tabular-nums;color:var(--green-dark);margin:0 7px}.operation-warning{display:flex;align-items:flex-start;gap:8px;margin:14px 0;padding:12px 14px;color:var(--amber);background:var(--amber-soft);border-radius:8px;font-size:13px;line-height:1.8}.operation-warning svg{flex-shrink:0;margin-top:3px}.operation-rows,.operation-candidates{list-style:none;margin:0;padding:0}.operation-rows>li,.operation-candidates>li{padding:14px 0;border-top:1px solid var(--line)}.operation-rows header{display:flex;align-items:baseline;justify-content:space-between;gap:12px}.operation-rows header strong{font-size:15px;line-height:1.6}.operation-rows header>span{font-size:13px;white-space:nowrap}.operation-location,.operation-candidates p{display:flex;align-items:flex-start;gap:6px;font-size:12px;line-height:1.8;color:var(--muted);margin:6px 0 10px}.operation-location svg,.operation-candidates p svg{flex-shrink:0;margin-top:3px}.operation-diff{display:grid;grid-template-columns:minmax(70px,auto) minmax(0,1fr);gap:8px 12px;margin:12px 0 2px;font-size:13px;line-height:1.8}.operation-diff dt{color:var(--muted)}.operation-diff dd{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:start;gap:10px;margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.operation-before{color:var(--muted)}.operation-after{font-weight:600;color:var(--green-dark)}.operation-arrow{color:var(--muted)}.operation-archive-note{font-size:13px;color:var(--green-dark);margin:8px 0 0}.operation-issues{padding:12px 14px;margin:14px 0;background:var(--red-soft);color:var(--red);border-radius:8px;font-size:13px;line-height:1.8}.operation-issues ul{margin:8px 0 0;padding-left:18px}.operation-details{border-top:1px solid var(--line);margin-top:12px;font-size:13px;line-height:1.8}.operation-details summary{min-height:44px;padding:10px 0;cursor:pointer}.operation-candidates>li{display:flex;align-items:center;gap:16px}.operation-candidates>li>div{flex:1;min-width:0}.operation-candidates strong{display:block;font-size:14px;line-height:1.6}.operation-candidates>li>div>span{display:block;font-size:13px;margin-top:4px}.operation-candidates p{margin-bottom:0}.operation-candidates .button{flex-shrink:0;min-height:44px}.operation-actions{display:flex;flex-wrap:wrap;gap:10px;padding-top:16px;margin-top:16px;border-top:1px solid var(--line)}.operation-actions>.button{min-height:44px}
@media(max-width:700px){.ai-operation-preview{padding:16px 12px}.operation-heading h2{font-size:17px}.operation-heading p,.operation-preserve{font-size:12px}.operation-diff{grid-template-columns:minmax(0,1fr);gap:3px}.operation-diff dd{padding-left:8px;margin-bottom:8px;gap:8px}.operation-rows header{display:block}.operation-rows header>span{display:block;margin-top:4px}.operation-candidates>li{gap:8px;align-items:flex-start}.operation-candidates .button{font-size:12px;padding:10px 9px}.operation-actions>.button{flex:1 1 42%;font-size:13px;padding:10px 8px}}
</style>
