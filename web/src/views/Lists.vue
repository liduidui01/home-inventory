<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ListChecks, Plus, RotateCcw, Trash2, Pencil, Search } from 'lucide-vue-next'
import { api, state, load, messageOf } from '../store'
import type { Checklist, ListEntry } from '../types'
import Modal from '../components/Modal.vue'
import PageControls from '../components/PageControls.vue'
const selected = ref<number>()
const current = computed(() => state.value.lists.find(list => list.id===selected.value) || state.value.lists[0])
const busy=ref(false),error=ref(''),show=ref(false),editing=ref<Checklist>(),formError=ref('')
const form=reactive({name:'',note:''}),entry=reactive({item_id:'',title:'',quantity:1})
const itemQuery=ref(''),entryPage=ref(1),pageSize=50
const checking=ref(new Set<number>()),checkedValues=ref(new Map<number,boolean>())
const processing=computed(()=>busy.value||checking.value.size>0)
const isChecked=(entry:ListEntry)=>checkedValues.value.get(entry.id)??Boolean(entry.checked)
const doneCounts=computed(()=>new Map(state.value.lists.map(list=>[list.id,list.entries.reduce((count,entry)=>count+(isChecked(entry)?1:0),0)])))
const readyCount=computed(()=>current.value?doneCounts.value.get(current.value.id)??0:0)
const entryRows=computed(()=>current.value?.entries.slice((entryPage.value-1)*pageSize,entryPage.value*pageSize)||[])
const available=computed(()=>state.value.items.filter(item=>!item.archived_at))
const availableById=computed(()=>new Map(available.value.map(item=>[item.id,item])))
const searchItems=computed(()=>available.value.map(item=>({item,search:(item.name+'\n'+item.location).toLowerCase()})))
const itemMatches=computed(()=>{
  const query=itemQuery.value.trim().toLowerCase()
  return query?searchItems.value.filter(row=>row.search.includes(query)).map(row=>row.item):available.value
})
const itemChoices=computed(()=>{
  const choices=itemMatches.value.slice(0,80)
  const selected=availableById.value.get(Number(entry.item_id))
  return selected&&!choices.some(item=>item.id===selected.id)?[selected,...choices.slice(0,79)]:choices
})
watch(()=>current.value?.id,()=>{entry.item_id='';entry.title='';entry.quantity=1;itemQuery.value='';entryPage.value=1})
let initial=''
function open(list?:Checklist){editing.value=list;form.name=list?.name||'';form.note=list?.note||'';formError.value='';initial=JSON.stringify(form);show.value=true}
function close(){if(processing.value)return;if(JSON.stringify(form)!==initial&&!confirm('放弃尚未保存的修改？'))return;show.value=false}
async function save(){if(processing.value)return;busy.value=true;formError.value='';try{const result=await api<{id:number}>('/lists'+(editing.value?'/'+editing.value.id:''),editing.value?'PUT':'POST',form);selected.value=result.id;show.value=false;await load()}catch(e){formError.value=messageOf(e)}finally{busy.value=false}}
async function add(){if(!current.value||processing.value)return;busy.value=true;error.value='';try{await api('/lists/'+current.value.id+'/entries','POST',entry);entry.item_id='';entry.title='';entry.quantity=1;itemQuery.value='';await load();entryPage.value=Math.max(1,Math.ceil((current.value?.entries.length||0)/pageSize))}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
async function toggle(entry:ListEntry,checked:boolean){
  if(busy.value||checking.value.has(entry.id))return
  checking.value.add(entry.id);checkedValues.value.set(entry.id,checked);error.value=''
  try{await api('/list-entries/'+entry.id,'PUT',{checked});await load()}
  catch(e){error.value=messageOf(e);await load()}
  finally{checking.value.delete(entry.id);checkedValues.value.delete(entry.id)}
}
async function removeEntry(entry:ListEntry){if(processing.value)return;busy.value=true;error.value='';try{await api('/list-entries/'+entry.id,'DELETE');await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
async function removeList(){if(!current.value||processing.value||!confirm(`删除清单“${current.value.name}”？物品本身会保留。`))return;busy.value=true;error.value='';try{await api('/lists/'+current.value.id,'DELETE');selected.value=undefined;await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
async function reset(){if(!current.value||processing.value||!confirm('取消这张清单的全部勾选，准备下一次使用？'))return;busy.value=true;error.value='';try{await api('/lists/'+current.value.id+'/reset','POST');await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
</script>
<template>
  <div class="list-tools"><p class="muted">把需要的东西放在一张清单里，准备好一件就勾选一件。</p><button class="button primary" :disabled="processing" @click="open()"><Plus :size="18" aria-hidden="true"/>新建清单</button></div>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p>
  <div v-if="state.lists.length" class="checklist-layout">
    <label class="select-field checklist-selector"><span>选择清单</span><select name="list-selection" :value="current?.id" :disabled="processing" @change="selected=Number(($event.target as HTMLSelectElement).value)"><option v-for="list in state.lists" :key="list.id" :value="list.id">{{list.name}}（{{doneCounts.get(list.id)||0}} / {{list.entries.length}}）</option></select></label>
    <nav class="checklist-nav" aria-label="选择清单"><button v-for="list in state.lists" :key="list.id" class="checklist-choice" :class="{selected:current?.id===list.id}" :aria-pressed="current?.id===list.id" :disabled="processing" @click="selected=list.id"><ListChecks :size="18" aria-hidden="true"/><span>{{list.name}}<small>{{doneCounts.get(list.id)||0}} / {{list.entries.length}} 已准备</small></span></button></nav>
    <section v-if="current" class="panel">
      <div class="section-heading"><div><h2>{{current.name}}</h2><p v-if="current.note" class="muted small">{{current.note}}</p></div><div class="left-actions"><button class="icon-button" :aria-label="'编辑'+current.name" :disabled="processing" @click="open(current)"><Pencil :size="17" aria-hidden="true"/></button><button class="icon-button" :aria-label="'删除'+current.name" :disabled="processing" @click="removeList"><Trash2 :size="17" aria-hidden="true"/></button></div></div>
      <p class="list-count" aria-live="polite">已准备 {{readyCount}} / {{current.entries.length}} 项<span v-if="checking.size"> · 正在保存…</span></p>
      <div v-if="current.entries.length" class="checklist-progress" aria-hidden="true"><span :style="{width:`${readyCount/current.entries.length*100}%`}"/></div>
      <ul class="checklist-entries"><li v-for="entry in entryRows" :key="entry.id"><label :class="{done:isChecked(entry)}"><input type="checkbox" :checked="isChecked(entry)" :disabled="busy||checking.has(entry.id)" :aria-label="`勾选${entry.title}`" @change="toggle(entry,($event.target as HTMLInputElement).checked)"/><span><strong>{{entry.title}}</strong><small>{{entry.quantity}} {{entry.unit||'项'}}<template v-if="entry.item_id"> · {{entry.location||'未填写位置'}} · 现有 {{entry.available}} {{entry.unit}}<span v-if="entry.archived_at"> · 已归档</span></template></small></span></label><button class="icon-button subtle" :aria-label="'从清单移除'+entry.title" :disabled="processing" @click="removeEntry(entry)"><Trash2 :size="16" aria-hidden="true"/></button></li></ul>
      <p v-if="!current.entries.length" class="muted small">清单还是空的。在下方选择物品，或手写一个要准备的项目。</p>
      <PageControls v-model:page="entryPage" :total="current.entries.length" :page-size="pageSize" :disabled="processing" label="清单项目"/>
      <form class="entry-form" @submit.prevent="add">
        <div class="item-picker"><label class="search-field"><Search :size="16" aria-hidden="true"/><span class="sr-only">查找要加入清单的物品</span><input v-model="itemQuery" name="list-item-search" type="search" :disabled="busy" placeholder="按物品名称或位置查找…"/></label><label class="select-field"><span>选择家中物品（可选）</span><select v-model="entry.item_id" name="list-item" :disabled="busy"><option value="">手写一个项目</option><option v-for="item in itemChoices" :key="item.id" :value="item.id">{{item.name}} · {{item.location||'未填写位置'}}</option></select></label><p v-if="itemMatches.length>80" class="muted small">显示前 80 条匹配物品，输入更具体的名称或位置可以继续查找。</p><p v-else-if="itemQuery&&!itemMatches.length" class="muted small">没有找到对应物品，仍可手写项目加入清单。</p></div>
        <label class="standalone-field"><span>{{entry.item_id?'显示名称（留空沿用物品名）':'项目名称 *'}}</span><input v-model.trim="entry.title" name="entry-title" :required="!entry.item_id" :disabled="busy" placeholder="例如：身份证、出门关窗"/></label><label class="standalone-field"><span>数量</span><input v-model.number="entry.quantity" name="entry-quantity" type="number" min="0.01" step="0.01" required :disabled="busy"/></label><button class="button primary" :disabled="processing" type="submit">添加项目</button>
      </form>
      <button v-if="current.entries.length" class="button secondary" :disabled="processing" @click="reset"><RotateCcw :size="17" aria-hidden="true"/>重置勾选，再用一次</button>
    </section>
  </div>
  <div v-else class="empty-state"><span class="empty-icon"><ListChecks :size="28" aria-hidden="true"/></span><h2>建立一张出门清单</h2><p>从出门必带的钥匙、证件开始，也可以整理旅行用品或应急包。</p><button class="button primary" @click="open()">新建第一张清单</button></div>
  <Modal v-if="show" :title="editing?'编辑清单':'新建清单'" :busy="busy" @close="close"><form @submit.prevent="save"><fieldset class="plain-fieldset" :disabled="busy"><div class="form-grid"><label class="full"><span>清单名称 *</span><input v-model.trim="form.name" name="name" required placeholder="例如：出门必带"/></label><label class="full"><span>备注</span><textarea v-model="form.note" rows="2"/></label></div></fieldset><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button secondary" type="button" :disabled="busy" @click="close">取消</button><button class="button primary" :disabled="busy">保存</button></footer></form></Modal>
</template>
