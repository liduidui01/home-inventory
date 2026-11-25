<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {FolderTree,MapPin,RefreshCw,Check} from 'lucide-vue-next'
import {state} from '../store'
import {fieldLabels,metadataLabels} from '../types'
import type {AiImportDocument} from '../ai/types'
import type {AiPreview} from '../ai/business'
import PageControls from './PageControls.vue'
import AiListEntries from './AiListEntries.vue'
const props=defineProps<{draft:{id:string;generation:string;document:AiImportDocument;stale:boolean;needs_revision?:boolean;excluded?:Array<{name:string;reason:string}>};preview:AiPreview|null;busy:boolean;canConfirm:boolean;full?:boolean}>()
const emit=defineEmits<{confirm:[revision:string];cancel:[];inspect:[];correct:[]}>()
const page=ref(1),itemPage=ref(1),metadataPage=ref(1),pageSize=60
const paths=computed(()=>{
 const existing=new Set(state.value.metadata.filter(row=>row.kind==='location').map(row=>row.value))
 const unique=new Set<string>()
 for(const row of props.draft.document.metadata)if(row.kind==='location'&&typeof row.value==='string')unique.add(row.value.trim())
 return [...unique].sort((a,b)=>a.localeCompare(b,'zh-CN',{numeric:true})).map(value=>({value,existing:existing.has(value),depth:Math.min(4,value.split(/\s*\/\s*/u).length-1)}))
})
const visiblePaths=computed(()=>paths.value.slice((page.value-1)*pageSize,page.value*pageSize))
const otherMetadata=computed(()=>props.draft.document.metadata.filter(row=>row.kind!=='location'))
const items=computed(()=>props.preview?.records?.items||props.draft.document.items)
const visibleItems=computed(()=>items.value.slice((itemPage.value-1)*pageSize,itemPage.value*pageSize))
const reminderPage=ref(1),listPage=ref(1),excludedPage=ref(1)
const reminders=computed(()=>props.preview?.records?.reminders??props.draft.document.reminders??[])
const lists=computed(()=>props.preview?.records?.lists??props.draft.document.lists??[])
const visibleReminders=computed(()=>reminders.value.slice((reminderPage.value-1)*20,reminderPage.value*20))
const visibleLists=computed(()=>lists.value.slice((listPage.value-1)*20,listPage.value*20))
const visibleExcluded=computed(()=>(props.draft.excluded??[]).slice((excludedPage.value-1)*20,excludedPage.value*20))
function listEntries(list:Record<string,unknown>){return Array.isArray(list.entries)?list.entries as Record<string,unknown>[]:[]}
watch(()=>props.draft.id,()=>{reminderPage.value=listPage.value=excludedPage.value=1})
const visibleMetadata=computed(()=>otherMetadata.value.slice((metadataPage.value-1)*pageSize,metadataPage.value*pageSize))
const alreadyPresent=computed(()=>!!props.preview&&!props.preview.can_commit&&props.preview.summary?.metadata===0&&props.preview.summary.items===0&&props.preview.errors.length>0&&props.preview.errors.every(issue=>issue.section==='document'&&issue.row===0))
watch(()=>props.draft.id,()=>{page.value=1;itemPage.value=1;metadataPage.value=1})
const label=(key:unknown)=>metadataLabels[String(key)]||'收纳资料'
const existingMetadata=(row:Record<string,unknown>)=>state.value.metadata.find(value=>value.kind===row.kind&&value.value===(typeof row.value==='string'?row.value.trim():row.value))
function configuration(row:Record<string,unknown>){
 const normalized=props.preview?.records?.metadata.find(value=>value.kind===row.kind&&value.value===(typeof row.value==='string'?row.value.trim():row.value))
 const source=existingMetadata(row)||normalized||row
 const fields=Array.isArray(source.fields)?source.fields.filter((value):value is string=>typeof value==='string').map(value=>fieldLabels[value]||value):[]
 const custom=Array.isArray(source.custom_fields)?source.custom_fields.filter(value=>value&&typeof value==='object'&&'label' in value).map(value=>String(value.label)):[]
 return [...fields,...custom].join('、')
}
function details(item:Record<string,unknown>){
 const labels:Record<string,string>={min_quantity:'库存下限',reminder_days:'提前提醒天数',reminder_time:'提醒时刻',due_date:'到期日期',purchased_date:'购买日期',shelf_life_days:'保质期天数',price:'购买总价',state:'状态',brand:'品牌',season:'季节',note:'备注',tags:'标签'}
 const values=Object.entries(labels).filter(([key])=>item[key]!==null&&item[key]!==undefined&&item[key]!==''&&(!Array.isArray(item[key])||(item[key] as unknown[]).length)).map(([key,title])=>({title,value:Array.isArray(item[key])?(item[key] as unknown[]).join('、'):String(item[key])}))
 if(item.custom_values&&typeof item.custom_values==='object'&&!Array.isArray(item.custom_values))for(const [key,value] of Object.entries(item.custom_values)){if(value===null||value==='')continue;values.push({title:`自定义：${key}`,value:String(value)})}
 return values
}
</script>
<template>
 <section class="ai-setup-preview" aria-labelledby="setup-preview-title" :data-revision="draft.id">
  <p class="muted small">新增物品未提供购买日期时按草稿生成当天补齐；分类自动判断，可在确认前更正。</p>
  <header class="setup-preview-heading"><span><FolderTree :size="22" aria-hidden="true"/></span><div><h2 id="setup-preview-title" tabindex="-1">{{full?'核对家庭整理草稿':'核对收纳草稿'}}</h2><p>还没有写入家庭。可以继续说哪里需要更正，确认后整批新增。</p></div></header>
  <p v-if="draft.stale" class="setup-stale" role="status">家庭数据已被替换，这份旧草稿已失效。请重新描述收纳空间。</p>
  <p v-else-if="draft.needs_revision" class="setup-stale" role="status">更正尚未完成，请继续回答。当前显示的是上一份草稿，暂不能确认新增。</p>
  <div class="setup-counts"><span>本次新增资料 <strong>{{preview?.summary?.metadata??'待检查'}}</strong></span><span>本次新增物品 <strong>{{preview?.summary?.items??'待检查'}}</strong></span></div>
  <div v-if="full" class="setup-counts"><span>待办 <strong>{{preview?.summary?.reminders??'待检查'}}</strong></span><span>组合清单 <strong>{{preview?.summary?.lists??'待检查'}}</strong></span></div>
  <p class="setup-preserve">已有位置和分类保留原配置。下方缩进只帮助查看路径，不会移动已有物品。</p>
  <details v-if="paths.length" class="setup-path-section" :open="paths.length<=6"><summary>位置路径 <small>{{paths.length}} 项</small><span v-if="paths.length>6" class="muted small"> · 展开核对完整路径</span></summary><ul class="setup-paths"><li v-for="path in visiblePaths" :key="path.value" :data-setup-path="path.value" :data-existing="path.existing" :style="{'--path-indent':`${path.depth*12}px`}"><MapPin :size="16" aria-hidden="true"/><span>{{path.value}}</span><small :class="{existing:path.existing}">{{path.existing?'已有 · 保留':'新增'}}</small></li></ul><PageControls v-model:page="page" :total="paths.length" :page-size="pageSize" label="收纳路径" :disabled="busy"/></details>
  <details v-if="otherMetadata.length" class="setup-other"><summary>分类与其他资料（{{otherMetadata.length}}）</summary><ul><li v-for="(row,index) in visibleMetadata" :key="index"><strong>{{label(row.kind)}}：{{row.value}}</strong><span>{{existingMetadata(row)?'已有，保留原配置':'新增'}}</span><p v-if="configuration(row)">字段：{{configuration(row)}}</p></li></ul><PageControls v-model:page="metadataPage" :total="otherMetadata.length" :page-size="pageSize" label="其他收纳资料" :disabled="busy"/></details>
  <details v-if="items.length" class="setup-other"><summary>同时新增的物品（{{items.length}}）</summary><ul><li v-for="(item,index) in visibleItems" :key="index"><strong>{{item.name}}　{{item.quantity}} {{item.unit||'件'}}</strong><p>{{item.location||'未填写位置'}} · {{item.category||'未分类'}}</p><dl><template v-for="entry in details(item)" :key="entry.title"><dt>{{entry.title}}</dt><dd>{{entry.value}}</dd></template></dl></li></ul><PageControls v-model:page="itemPage" :total="items.length" :page-size="pageSize" label="草稿物品" :disabled="busy"/></details>
  <p v-else class="setup-no-items">这份草稿没有物品，不会自动填入物品或数量。</p>
  <details v-if="full&&reminders.length" class="setup-other" open><summary>待办（{{reminders.length}}）</summary><ul><li v-for="(row,index) in visibleReminders" :key="index"><strong>{{row.name}}</strong><p>{{[row.due_date||'未安排日期',row.reminder_time&&row.reminder_time+' 提醒'].filter(Boolean).join(' · ')}}<span v-if="row.period_unit&&row.period_unit!=='none'"> · 每 {{row.period_interval||1}} {{({day:'天',week:'周',month:'月',year:'年'} as Record<string,string>)[String(row.period_unit)]||row.period_unit}}</span></p><p v-if="row.note">{{row.note}}</p></li></ul><PageControls v-model:page="reminderPage" :total="reminders.length" :page-size="20" :disabled="busy" label="草稿事项"/></details>
  <details v-if="full&&lists.length" class="setup-other" open><summary>组合清单（{{lists.length}}）</summary><ul><li v-for="(row,index) in visibleLists" :key="index"><strong>{{row.name}} · {{row.kind==='outfit'?'衣物穿搭':'出门准备'}}</strong><p v-if="row.note">{{row.note}}</p><AiListEntries :entries="listEntries(row)" :busy="busy"/></li></ul><PageControls v-model:page="listPage" :total="lists.length" :page-size="20" :disabled="busy" label="草稿清单"/></details>
  <details v-if="full&&draft.excluded?.length" class="setup-other setup-warnings" open><summary>本次未纳入（{{draft.excluded.length}}）</summary><ul><li v-for="(row,index) in visibleExcluded" :key="index"><strong>{{row.name}}</strong><p>{{row.reason}}</p></li></ul><PageControls v-model:page="excludedPage" :total="draft.excluded.length" :page-size="20" :disabled="busy" label="未纳入记录"/></details>
  <p v-if="alreadyPresent" class="setup-preserve" role="status">这些资料已经存在，无需重复新增。可以继续补充新的位置，或取消草稿。</p>
  <div v-else-if="preview?.errors.length" class="setup-issues error" role="alert"><strong>草稿暂不能新增</strong><ul><li v-for="(issue,index) in preview.errors" :key="index">{{issue.message}}</li></ul></div>
  <details v-if="preview?.warnings.length" class="setup-other setup-warnings"><summary>核对说明（{{preview.warnings.length}}）</summary><ul><li v-for="(issue,index) in preview.warnings" :key="index">{{issue.message}}</li></ul></details>
  <footer class="setup-preview-actions"><button type="button" class="button primary" :disabled="busy||!canConfirm||draft.stale||draft.needs_revision" @click="emit('confirm',draft.id)"><Check :size="17" aria-hidden="true"/>确认新增</button><button type="button" class="button secondary" :disabled="busy||draft.stale" @click="emit('correct')">继续更正</button><button v-if="!canConfirm&&!draft.stale&&!draft.needs_revision" type="button" class="button secondary" :disabled="busy" @click="emit('inspect')"><RefreshCw :size="16" aria-hidden="true"/>重新检查草稿</button><button type="button" class="button secondary" :disabled="busy" @click="emit('cancel')">取消这份草稿</button></footer>
 </section>
</template>
<style scoped>
.ai-setup-preview{padding:22px 24px;margin:0 24px 22px;border:1px solid var(--line-strong);border-radius:12px;background:var(--surface-muted);min-width:0;overflow-wrap:anywhere}.setup-preview-heading{display:flex;align-items:flex-start;gap:12px}.setup-preview-heading>span{color:var(--green);padding-top:2px;flex-shrink:0}.setup-preview-heading h2{font-size:19px;margin:0 0 6px;line-height:1.5}.setup-preview-heading p{font-size:13px;color:var(--muted);line-height:1.8;margin:0}.setup-counts{display:flex;flex-wrap:wrap;gap:12px 24px;margin:20px 0 10px;font-size:13px}.setup-counts strong{margin-left:8px;font-size:22px;color:var(--green-dark);font-variant-numeric:tabular-nums}.setup-preserve,.setup-no-items{font-size:12px;line-height:1.8;color:var(--muted);margin:10px 0 16px}.setup-path-section>summary{min-height:48px;cursor:pointer;font-size:14px;margin:20px 0 8px}.setup-path-section>summary small{font-size:12px;font-weight:400;color:var(--muted);margin-left:6px}.setup-paths{list-style:none;padding:0;margin:0}.setup-paths li{display:flex;align-items:flex-start;gap:8px;padding:12px 0 12px var(--path-indent);border-top:1px solid var(--line);font-size:14px;line-height:1.8;min-height:48px}.setup-paths li>svg{flex-shrink:0;color:var(--green);margin-top:5px}.setup-paths li>span{flex:1;min-width:0}.setup-paths li>small{font-size:11px;color:var(--green);padding:3px 7px;background:var(--green-soft);border-radius:5px;flex-shrink:0}.setup-paths li>small.existing{color:var(--muted);background:var(--surface)}.setup-other{font-size:13px;line-height:1.8;border-top:1px solid var(--line);margin-top:12px}.setup-other>summary{min-height:48px;padding:12px 0;cursor:pointer;font-weight:600}.setup-other ul{list-style:none;padding:0;margin:0 0 12px}.setup-other li{padding:10px 0;border-top:1px solid var(--line)}.setup-other li>span{display:block;color:var(--muted);font-size:12px}.setup-other p{font-size:12px;color:var(--muted);margin:5px 0 0}.setup-other dl{display:grid;grid-template-columns:auto minmax(0,1fr);font-size:12px;gap:4px 10px;margin:8px 0}.setup-other dt{color:var(--muted)}.setup-other dd{margin:0;white-space:pre-wrap}.setup-warnings{color:var(--amber)}.setup-issues,.setup-stale{padding:12px 14px;font-size:13px;line-height:1.8;border-radius:8px;margin:14px 0;background:var(--amber-soft);color:var(--amber)}.setup-issues.error{color:var(--red);background:var(--red-soft)}.setup-issues ul{margin:8px 0 0;padding-left:18px}.setup-preview-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:20px;padding-top:16px;border-top:1px solid var(--line)}.setup-preview-actions>.button{min-height:48px}
@media(max-width:700px){.ai-setup-preview{margin:0 16px 18px;padding:18px 14px}.setup-preview-heading h2{font-size:17px}.setup-counts{gap:8px 20px}.setup-counts strong{font-size:20px}.setup-paths li{padding-left:min(var(--path-indent),24px);gap:6px;font-size:13px;flex-wrap:wrap}.setup-paths li>small{font-size:11px}.setup-preview-actions>.button{flex:1 1 40%;font-size:13px;padding:10px 9px}.setup-preview-actions{gap:10px}.setup-other dl{grid-template-columns:minmax(0,1fr)}.setup-other dd{padding-left:10px}}
</style>
