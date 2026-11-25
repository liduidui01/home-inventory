<script setup lang="ts">
import ImportProgress from './ImportProgress.vue'
import {computed,nextTick,ref,watch} from 'vue'
import {Download,Upload,MessageCircle} from 'lucide-vue-next'
import {api,load,messageOf} from '../store'
import {isAndroid,saveNativeBinary} from '../platform'
import {useSuccessMessage} from '../lib/feedback'
import Modal from './Modal.vue'
import PageControls from './PageControls.vue'
interface Issue {section:string;row:number;field:string;message:string}
interface Summary {metadata:number;items:number;reminders:number;lists:number;list_entries:number;total_quantity:number}
interface Preview {records:{items:Array<{name:string;quantity:number;unit:string;location?:string;category?:string;due_date?:string}>};summary:Summary;errors:Issue[];warnings:Issue[];hash:string;duplicate:boolean;can_commit:boolean}
const imported=ref(false)
const content=ref(''),filename=ref(''),error=ref(''),message=useSuccessMessage(),busy=ref(false),preview=ref<Preview>(),confirming=ref(false)
const emit=defineEmits<{busy:[value:boolean]}>()
watch(()=>busy.value||confirming.value,value=>emit('busy',value),{immediate:true,flush:'sync'})
const resultHeading=ref<HTMLElement>(),issuePage=ref(1),itemPage=ref(1)
let document:Record<string,unknown>|undefined
const issues=computed(()=>[...(preview.value?.errors||[]).map(x=>({...x,level:'error'})),...(preview.value?.warnings||[]).map(x=>({...x,level:'warning'}))])
const visibleIssues=computed(()=>issues.value.slice((issuePage.value-1)*20,issuePage.value*20))
const visibleItems=computed(()=>preview.value?.records.items.slice((itemPage.value-1)*20,itemPage.value*20)||[])
watch(content,()=>{preview.value=undefined;document=undefined;imported.value=false;message.value='';error.value='';issuePage.value=itemPage.value=1})
async function chooseFile(event:Event){
 const input=event.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file||busy.value)return
 error.value='';preview.value=undefined
 try{if(file.size>5*1024*1024)throw new Error('家庭整理文件不能超过 5 MiB，请让 AI 按房间拆分。');content.value=await file.text();filename.value=file.name;await nextTick();await inspect()}catch(e){error.value=messageOf(e)}
}
async function inspect(){
 if(busy.value)return;busy.value=true;error.value='';message.value='';preview.value=undefined
 try{
  if(new Blob([content.value]).size>5*1024*1024)throw new Error('家庭整理文件不能超过 5 MiB。')
  const parsed=JSON.parse(content.value.replace(/^\uFEFF/,''));if(!parsed||Array.isArray(parsed)||typeof parsed!=='object')throw new Error('请选择 AI 生成的家庭整理 JSON 文件。')
  if(parsed.format==='household-backup')throw new Error('这是完整备份，请使用“从完整备份恢复”；AI 整理文件用于新增数据。')
  document=parsed;preview.value=await api<Preview>('/household-import/preview','POST',{document});await nextTick();resultHeading.value?.focus()
 }catch(e){error.value=e instanceof SyntaxError?'文件不是有效 JSON，请让 AI 检查后重新生成。':messageOf(e)}finally{busy.value=false}
}
async function commit(){
 if(busy.value||!preview.value?.can_commit||!document)return;busy.value=true;error.value=''
 try{
  const r=await api<{duplicate:boolean;summary:Summary}>('/household-import/commit','POST',{document,hash:preview.value.hash})
  imported.value=true;confirming.value=false;preview.value=undefined
  message.value=r.duplicate?'这份文件已经导入，没有重复添加。':`已导入 ${r.summary.items} 件物品、${r.summary.reminders} 条事项和 ${r.summary.lists} 张清单。`
  await load()
 }catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
async function downloadSkill(){
 if(busy.value)return;busy.value=true;error.value=''
 try{
  const response=await fetch(new URL('ai-household-skill.zip',new URL(import.meta.env.BASE_URL,window.location.href)))
  if(!response.ok)throw new Error('技能包读取失败，请稍后重试。')
  const bytes=new Uint8Array(await response.arrayBuffer())
  if(isAndroid){const result=await saveNativeBinary(bytes,'家庭物品整理-AI技能包.zip','application/zip');if(!result.saved)return}
  else{const url=URL.createObjectURL(new Blob([bytes],{type:'application/zip'})),link=window.document.createElement('a');link.href=url;link.download='家庭物品整理-AI技能包.zip';link.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000)}
  message.value='技能包已保存。解压后把 SKILL.md 和附带文件交给 AI 开始整理。'
 }catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
</script>
<template>
 <section id="household-import" class="panel household-import">
  <div class="section-heading"><div><h2><MessageCircle :size="20" aria-hidden="true"/> AI 整理与导入</h2><p class="muted small">可以用助手逐步整理，也可以导入已经准备好的家庭整理文件。</p></div></div>
  <ImportProgress :step="imported?3:confirming?2:preview?1:0"/>
  <details class="external-import-tools"><summary>使用外部 AI 整理文件</summary><ol class="ai-import-steps"><li>下载技能包，解压后交给你使用的 AI。</li><li>按提示描述物品和数量，不清楚的选填信息可以跳过。</li><li>核对 AI 汇总，保存它生成的家庭整理 JSON，再到这里预览。</li></ol><button class="button secondary" :disabled="busy" @click="downloadSkill"><Download :size="17" aria-hidden="true"/>下载 AI 整理技能包</button></details>
  <div class="ai-import-actions"><RouterLink class="button primary" to="/assistant?task=organize&amp;start=1">开始家庭整理</RouterLink><label class="button primary file-button" :class="{'is-disabled':busy}"><Upload :size="17" aria-hidden="true"/>选择家庭整理文件<input name="household-import-file" type="file" accept=".json,application/json" :disabled="busy" @change="chooseFile"/></label></div>
  <p v-if="filename" class="muted small">所选文件：{{filename}}</p>
  <details class="ai-import-paste"><summary>也可以粘贴 JSON 文件内容</summary><label class="standalone-field"><span>家庭整理 JSON</span><textarea v-model="content" name="household-import-content" rows="6" :disabled="busy" placeholder='{"format":"household-import","version":1,"items":[…]}'/></label><button class="button secondary" :disabled="busy||!content.trim()" @click="inspect">预览导入内容</button></details>
  <p v-if="busy" role="status" class="muted small">正在处理，请稍候…</p>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
  <div v-if="preview" class="ai-import-preview"><h3 ref="resultHeading" tabindex="-1">导入预览</h3>
   <div class="ai-import-counts"><span>物品 <strong>{{preview.summary.items}}</strong></span><span>事项 <strong>{{preview.summary.reminders}}</strong></span><span>清单 <strong>{{preview.summary.lists}}</strong></span><span>收纳资料 <strong>{{preview.summary.metadata}}</strong></span></div>
   <p class="muted small">只新增数据，不替换已有家庭。库存不足和到期提醒会根据导入后的数量、库存下限及日期自动显示。</p>
   <p v-if="preview.duplicate" class="action-message" role="status">这份文件已经导入，不会重复添加。</p>
   <ul v-if="issues.length" class="ai-import-issues"><li v-for="(issue,index) in visibleIssues" :key="index" :class="issue.level==='error'?'field-error':'muted'"><strong>{{issue.level==='error'?'需修正':'提醒'}}</strong> · {{({items:'物品',metadata:'收纳资料',reminders:'事项',lists:'清单'} as Record<string,string>)[issue.section]||issue.section}}<template v-if="issue.row">第 {{issue.row}} 条</template>：{{issue.message}}</li></ul>
   <PageControls v-model:page="issuePage" :total="issues.length" :page-size="20" :disabled="busy" label="导入问题"/>
   <ul class="ai-import-items"><li v-for="(item,index) in visibleItems" :key="index"><div><strong>{{item.name}}</strong><small>{{item.category||'未分类'}} · {{item.location||'未填写位置'}}<template v-if="item.due_date"> · {{item.due_date}} 到期</template></small></div><span>{{item.quantity}} {{item.unit}}</span></li></ul>
   <PageControls v-model:page="itemPage" :total="preview.records.items.length" :page-size="20" :disabled="busy" label="待导入物品"/>
   <p v-if="preview.errors.length" class="field-error">必要信息仍需修正；目前尚未导入任何记录。选填信息的警告不阻止导入。</p>
   <button class="button primary" :disabled="busy||!preview.can_commit||preview.duplicate" @click="confirming=true">确认并新增全部记录</button>
  </div>
  <Transition name="panel"><Modal v-if="confirming&&preview" title="导入家庭整理文件" :busy="busy" @close="confirming=false"><p>将新增 {{preview.summary.items}} 件物品、{{preview.summary.reminders}} 条事项、{{preview.summary.lists}} 张清单和 {{preview.summary.metadata}} 条收纳资料。</p><p class="muted">请确认这就是家中的实际情况。选填信息的错误将按预览中的警告忽略。</p><p v-if="error" class="field-error" role="alert">{{error}}</p><footer><button autofocus class="button secondary" :disabled="busy" @click="confirming=false">返回核对</button><button class="button primary" :disabled="busy" @click="commit">{{busy?'正在导入…':'确认导入'}}</button></footer></Modal></Transition>
 </section>
</template>
<style scoped>
.external-import-tools{margin:16px 0;color:var(--muted);font-size:14px}.external-import-tools summary{min-height:44px;display:flex;align-items:center;cursor:pointer}.external-import-tools summary:before{content:'›';margin-right:8px}.external-import-tools[open] summary:before{transform:rotate(90deg)}
.ai-import-steps{padding-left:22px;line-height:1.9;color:var(--muted);font-size:14px}.ai-import-actions{display:flex;flex-wrap:wrap;gap:10px}.ai-import-paste{margin-top:18px}.ai-import-paste summary{padding:12px 0;cursor:pointer}.ai-import-paste textarea{width:100%}.ai-import-preview{margin-top:20px;border-top:1px solid var(--line);padding-top:18px}.ai-import-counts{display:flex;flex-wrap:wrap;gap:12px 20px;font-size:14px}.ai-import-counts strong{font-size:20px;color:var(--green);margin-left:6px}.ai-import-issues{padding-left:20px;font-size:13px;line-height:1.8;overflow-wrap:anywhere}.ai-import-items{list-style:none;padding:0}.ai-import-items li{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid var(--line)}.ai-import-items small{display:block;color:var(--muted);font-size:12px;line-height:1.7}.ai-import-items strong{overflow-wrap:anywhere}.ai-import-items li>span{white-space:nowrap}.is-disabled{opacity:.6}@media(max-width:600px){.ai-import-actions .button{width:100%;min-height:44px}.ai-import-counts{gap:12px}.ai-import-counts>span{min-width:40%}}
</style>
