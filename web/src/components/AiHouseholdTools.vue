<script setup lang="ts">
import {computed} from 'vue'
import {isAndroid} from '../platform'
import type {HouseholdChange,HouseholdOperation,HouseholdPreview,HouseholdReceipt} from '../ai/household'
const props=defineProps<{preview?:HouseholdPreview|null;receipt?:HouseholdReceipt;busy:boolean;uncertain?:boolean}>()
defineEmits<{confirm:[];cancel:[];check:[];undo:[id:string]}>()
const data=computed(()=>props.receipt??props.preview)
const names:Record<string,string>={items:'物品',metadata:'基础资料',reminders:'事项',lists:'清单',list_entries:'清单项目'}
const actions:Record<string,string>={create:'新增',update:'修改',delete:'永久删除',archive:'移除',restore:'恢复',consume:'用掉',restock:'补货',complete:'完成',renew:'续期',reset:'重置'}
const rows=computed(()=>data.value?.changes.filter(c=>names[c.table])??[])
const label=(row:Record<string,unknown>|null)=>String(row?.name??row?.value??row?.title??'记录')
const itemActions=computed(()=>{
 const actions=new Map<number,HouseholdOperation|null>()
 if(isAndroid&&props.receipt?.status==='committed'){
  for(const op of props.receipt.operations){
   if(op.resource==='items'&&op.id)actions.set(op.id,actions.has(op.id)?null:op)
  }
 }
 return actions
})
function changeSummary(change:HouseholdChange){
 const {before,after}=change
 if(change.table!=='items'||!before||!after||before.unit!==after.unit)return ''
 const operation=itemActions.value.get(Number(change.id))
 const action=operation?.action
 if(action!=='consume'&&action!=='restock')return ''
 const amount=operation?.values?.quantity
 if(typeof amount!=='number'||typeof after.quantity!=='number')return ''
 return label(after)+'已'+actions[action]+' '+amount+' '+after.unit+'，现有 '+after.quantity+' '+after.unit
}
</script>
<template>
 <section class="panel household-tools" :aria-label="receipt?'家庭操作数据库回执':'家庭操作预览'">
  <h3 tabindex="-1">{{receipt?(receipt.status==='undone'?'这次家庭操作已撤销':'家庭操作已完成'):'核对家庭操作'}}</h3>
  <p class="muted small">{{receipt?'数据库回执 · '+new Date(receipt.created_at).toLocaleString():uncertain?'提交结果尚待核对，请先核对原请求。':'以下为实际业务预览，确认后保存。'}}</p>
  <ul><li v-for="(op,index) in data?.operations" :key="index">{{actions[op.action]||op.action}}{{names[op.resource]||op.resource}}<span v-if="op.values?.name">：{{op.values.name}}</span></li></ul>
  <article v-for="c in rows" :key="c.table+':'+c.id" class="household-change"><strong v-if="changeSummary(c)">{{changeSummary(c)}}</strong><strong v-else>{{names[c.table]}}：{{label(c.after??c.before)}}</strong><p v-if="!changeSummary(c)&&c.before&&c.after&&c.before.quantity!==c.after.quantity">数量：{{c.before.quantity}} → {{c.after.quantity}} {{c.after.unit}}</p><p v-if="c.after?.category">分类：{{c.after.category}}</p><p v-if="c.after?.purchased_date">购买日期：{{c.after.purchased_date}}</p><p v-if="c.after?.due_date">日期：{{c.after.due_date}}</p><p v-if="!c.before">本次新增</p><p v-else-if="!c.after">将永久删除</p><details><summary>完整变更详情</summary><pre>{{JSON.stringify({之前:c.before,之后:c.after},null,2)}}</pre></details></article>
  <p v-if="preview?.irreversible" class="field-error">包含永久删除，确认时还会核对删除操作。此操作无法撤销。</p>
  <footer v-if="!receipt"><button class="button secondary" :disabled="busy" @click="$emit('cancel')">取消操作</button><button class="button secondary" :disabled="busy" @click="$emit('check')">核对原请求</button><button class="button primary" :disabled="busy||!preview?.can_commit||uncertain" @click="$emit('confirm')">确认执行</button></footer>
  <button v-else-if="receipt.can_undo&&receipt.status==='committed'" class="button secondary" :disabled="busy" @click="$emit('undo',receipt.request_id)">撤销这次操作</button>
 </section>
</template>
<style scoped>
.household-tools{margin:12px 0;padding:16px;max-width:100%;min-width:0}.household-tools h3{margin:0 0 8px}.household-tools ul{padding-left:20px}.household-change{padding:10px 0;border-top:1px solid var(--line)}.household-change p{margin:5px 0}.household-tools footer{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.household-tools pre{max-height:300px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}.household-tools summary{cursor:pointer;min-height:44px;display:flex;align-items:center}
</style>
