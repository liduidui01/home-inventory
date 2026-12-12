<script setup lang="ts">
import {hasAssistantHost} from '../platform'
import {computed,reactive,ref,watch} from 'vue'
import {ListChecks,Plus,RotateCcw,Trash2,Pencil,Search,Shirt,Package,ImagePlus,Ellipsis} from 'lucide-vue-next'
import {useRoute,useRouter,onBeforeRouteLeave} from 'vue-router'
import {uiPending,uiReceipt,matchesUiForm} from '../lib/ui-actions'
import {useFormDraft,saveUiForm} from '../lib/drafts'
import {api,state,load,messageOf} from '../store'
import type {Checklist,ListEntry,ListKind,OutfitSlot,OutingScene,Item} from '../types'
import Modal from '../components/Modal.vue'
import PageControls from '../components/PageControls.vue'
import {vStateMotion} from '../lib/state-motion'
import SegmentedControl from '../components/SegmentedControl.vue'
import ItemPhoto from '../components/ItemPhoto.vue'
import IllustratedEmpty from '../components/IllustratedEmpty.vue'
import checklistArt from '../assets/checklist-line-art.webp'
import {confirmAction as askConfirm} from '../lib/confirm'
import {useSuccessMessage} from '../lib/feedback'
import {preparePhoto} from '../lib/photos'
import {scenes,slots} from '../lib/outings'
import '../views.css'
interface DraftEntry {item_id:number|null;title:string;quantity:number;slot:OutfitSlot|null;checked:boolean}
const selected=ref<number>(),typeFilter=ref<'all'|ListKind>('all')
const listTypes=[
 {value:'all',label:'全部'},
 {value:'outfit',label:'衣物穿搭'},
 {value:'outing',label:'出门清单'},
] as const
const lists=computed(()=>state.value.lists.filter(list=>typeFilter.value==='all'||list.kind===typeFilter.value))
const current=computed(()=>lists.value.find(list=>list.id===selected.value)||lists.value[0])
const busy=ref(false),error=ref(''),show=ref(false),editing=ref<Checklist>(),formError=ref(''),message=useSuccessMessage()
const form=reactive({name:'',note:'',kind:'outing' as ListKind,scene:'custom' as OutingScene|null,entries:[] as DraftEntry[]})
const entry=reactive({title:'',quantity:1}),entryPage=ref(1),draftPage=ref(1),pageSize=50
const pickerSlot=ref<OutfitSlot>('upper'),itemQuery=ref(''),showUntagged=ref(false),pickerPage=ref(1)
const checking=ref(new Set<number>()),checkedValues=ref(new Map<number,boolean>())
const processing=computed(()=>busy.value||checking.value.size>0)
const isChecked=(row:ListEntry)=>checkedValues.value.get(row.id)??Boolean(row.checked)
const doneCounts=computed(()=>new Map(state.value.lists.map(list=>[list.id,list.entries.reduce((n,row)=>n+(isChecked(row)?1:0),0)])))
const readyCount=computed(()=>current.value?doneCounts.value.get(current.value.id)??0:0)
const entryRows=computed(()=>current.value?.entries.slice((entryPage.value-1)*pageSize,entryPage.value*pageSize)||[])
const draftRows=computed(()=>form.entries.slice((draftPage.value-1)*pageSize,draftPage.value*pageSize))
const itemsById=computed(()=>new Map(state.value.items.map(item=>[item.id,item])))
const candidateItems=computed(()=>{
 const text=itemQuery.value.trim().toLowerCase(),label=slots[pickerSlot.value]
 return state.value.items.filter(item=>!item.archived_at&&(item.tags.includes(label)||(showUntagged.value&&!Object.values(slots).some(tag=>item.tags.includes(tag))))&&(!text||[item.name,item.location,item.category,...item.tags].join('\n').toLowerCase().includes(text)))
})
const pickerItems=computed(()=>candidateItems.value.slice((pickerPage.value-1)*30,pickerPage.value*30))
const selectedKeys=computed(()=>new Set(form.entries.filter(row=>row.item_id!==null).map(row=>`${row.slot}:${row.item_id}`)))
const outfitSections=computed(()=>Object.entries(slots).map(([key,label])=>({key:key as OutfitSlot,label,entries:current.value?.entries.filter(row=>row.slot===key)||[]})))
watch([pickerSlot,itemQuery,showUntagged],()=>{pickerPage.value=1})
watch(()=>current.value?.id,()=>{entry.title='';entry.quantity=1;entryPage.value=1})
const route=useRoute(),router=useRouter()
const draft=useFormDraft('list',show,()=>JSON.parse(JSON.stringify(form)) as typeof form,payload=>Object.assign(form,payload))
watch(uiPending,async(value,previous)=>{if(!value&&previous?.action==='save_list'&&show.value&&!busy.value&&matchesUiForm(previous,'list',editing.value?.id,listFormValues())&&uiReceipt.value?.request_id===previous.request_id&&uiReceipt.value.status==='committed'){show.value=false;await draft.discard();void clearFormRoute()}})
let initial='',formSession=0,closingForm=false
function entryFrom(row:ListEntry):DraftEntry{return {item_id:row.item_id,title:row.title,quantity:row.quantity,slot:row.slot||null,checked:Boolean(row.checked)}}
function open(list?:Checklist){formSession++;
 if(processing.value)return
 editing.value=list;formError.value='';Object.assign(form,{name:list?.name||'',note:list?.note||'',kind:list?.kind||'outing',scene:list?.scene??(list?.kind==='outfit'?null:'custom'),entries:list?list.entries.map(entryFrom):[]})
 itemQuery.value='';pickerSlot.value='upper';showUntagged.value=false;draftPage.value=pickerPage.value=1;initial=JSON.stringify(form);show.value=true;void draft.begin(list?.id,list)
}
async function close(){if(processing.value||closingForm)return;const session=formSession;closingForm=true;try{if(JSON.stringify(form)!==initial&&!await draft.flush()&&!await askConfirm({title:'草稿未能保存',message:'离开会丢失本次修改。',confirmText:'放弃修改',danger:true}))return;if(session!==formSession)return;show.value=false;await clearFormRoute()}finally{closingForm=false}}
async function clearFormRoute(){if(route.query.add||route.query.edit){const q={...route.query};delete q.add;delete q.edit;await router.replace({path:route.path,query:q})}}
let formRoute=''
watch(()=>route.fullPath,()=>{if(formRoute===route.fullPath)return;formRoute=route.fullPath;if(route.query.list)selected.value=Number(route.query.list);if(route.query.add==='1')open();else if(route.query.edit){const list=state.value.lists.find(l=>String(l.id)===route.query.edit);if(list)open(list)}},{immediate:true})
onBeforeRouteLeave(async()=>{if(processing.value)return false;if(show.value&&JSON.stringify(form)!==initial&&!await draft.flush())return askConfirm({title:'草稿未能保存',message:'离开会丢失本次输入。',confirmText:'放弃修改'});return true})
async function changeKind(kind:ListKind){
 if(editing.value||form.kind===kind||processing.value)return
 if(form.entries.length&&!await askConfirm({title:'切换清单类型？',message:'切换后会清除这次尚未保存的项目。',confirmText:'切换类型'}))return
 form.kind=kind;form.scene=kind==='outfit'?null:'custom';form.entries=[];draftPage.value=1
}
async function chooseScene(event:Event){
 const value=(event.target as HTMLSelectElement).value as OutingScene,previous=form.scene||'custom'
 if(editing.value){form.scene=value;return}
 if(form.entries.length&&!await askConfirm({title:'使用另一份场景模板？',message:'将用所选场景替换这次尚未保存的项目，之后仍可修改。',confirmText:'替换项目'})){(event.target as HTMLSelectElement).value=previous;return}
 if(!form.name||form.name===scenes[previous].label+'清单')form.name=value==='custom'?'':scenes[value].label+'清单'
 form.scene=value;form.entries=scenes[value].items.map(title=>({item_id:null,title,quantity:1,slot:null,checked:false}));draftPage.value=1
}
function addDraft(){form.entries.push({item_id:null,title:'',quantity:1,slot:null,checked:false});draftPage.value=Math.ceil(form.entries.length/pageSize)}
function removeDraft(index:number){form.entries.splice(index,1);draftPage.value=Math.min(draftPage.value,Math.max(1,Math.ceil(form.entries.length/pageSize)))}
function pick(item:Item){
 const index=form.entries.findIndex(row=>row.slot===pickerSlot.value&&row.item_id===item.id)
 if(index>=0)form.entries.splice(index,1)
 else form.entries.push({item_id:item.id,title:item.name,quantity:1,slot:pickerSlot.value,checked:false})
}
async function tagItem(item:Item){
 if(processing.value)return;busy.value=true;formError.value=''
 try{const fresh=itemsById.value.get(item.id);if(!fresh)throw new Error('这件物品已不存在');await api('/items/'+item.id,'PUT',{...fresh,tags:[...new Set([...fresh.tags,slots[pickerSlot.value]])]});await load();message.value='已补充衣物部位标签'}catch(e){formError.value=messageOf(e)}finally{busy.value=false}
}
async function uploadPhoto(item:Item,event:Event){
 const input=event.target as HTMLInputElement,file=input.files?.[0];input.value='';if(!file||processing.value)return
 busy.value=true;formError.value=''
 try{await api('/items/'+item.id+'/photo','PUT',await preparePhoto(file));await load();message.value='衣物主图已保存，穿搭会引用这张图片'}catch(e){formError.value=messageOf(e)}finally{busy.value=false}
}
function listFormValues(){return {...form,entries:form.entries.map(row=>({...row,checked:form.kind==='outfit'?false:row.checked}))}}
async function save(){
 if(processing.value)return;busy.value=true;formError.value=''
 try{const receipt=await saveUiForm('list',editing.value?.id,listFormValues(),editing.value,draft.context.value?.generation);await draft.discard();selected.value=Number(receipt.results[0]?.id);typeFilter.value='all';show.value=false;clearFormRoute();message.value=form.kind==='outfit'?'穿搭已保存':'出门清单已保存';await load()}catch(e){formError.value=messageOf(e)}finally{busy.value=false}
}
async function add(){
 if(!current.value||current.value.kind==='outfit'||processing.value)return;busy.value=true;error.value=''
 try{await api('/lists/'+current.value.id+'/entries','POST',entry);entry.title='';entry.quantity=1;await load();entryPage.value=Math.max(1,Math.ceil((current.value?.entries.length||0)/pageSize))}catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
async function toggle(row:ListEntry,checked:boolean){
 if(!current.value||current.value.kind==='outfit'||busy.value)return
 checkedValues.value.set(row.id,checked)
 if(checking.value.has(row.id))return
 checking.value.add(row.id);error.value=''
 let saved=Boolean(row.checked)
 try{
  do{
   while(checkedValues.value.get(row.id)!==saved){
    const intended=checkedValues.value.get(row.id)!
    await api('/list-entries/'+row.id,'PUT',{checked:intended})
    saved=intended
   }
   await load()
  }while(checkedValues.value.get(row.id)!==saved)
 }catch(e){error.value=messageOf(e);await load()}
 finally{checking.value.delete(row.id);checkedValues.value.delete(row.id)}
}
const entryMenu=ref<ListEntry>()
watch(current,()=>{entryMenu.value=undefined})
async function removeEntry(row:ListEntry){
 if(processing.value)return
 entryMenu.value=undefined
 if(!await askConfirm({title:'移除清单项目？',message:`将从清单移除「${row.title}」。已关联的家庭物品会保留。`,confirmText:'移除项目',danger:true})||processing.value)return
 busy.value=true;error.value=''
 try{await api('/list-entries/'+row.id,'DELETE');await load();message.value='已移除清单项目'}
 catch(e){error.value=messageOf(e)}
 finally{busy.value=false}
}
async function removeList(){
 const list=current.value;if(!list||processing.value)return
 if(!await askConfirm({title:list.kind==='outfit'?'删除这套穿搭？':'删除这张清单？',message:`将删除“${list.name}”及其项目，家中物品和衣物本身会保留。`,confirmText:'确认删除',danger:true})||processing.value)return
 busy.value=true;error.value='';try{await api('/lists/'+list.id,'DELETE');selected.value=undefined;message.value='清单已删除';await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
async function reset(){
 const list=current.value;if(!list||list.kind==='outfit'||processing.value)return
 if(!await askConfirm({title:'重新准备这张清单？',message:'取消全部勾选，保留项目内容，方便下次复用。',confirmText:'重置勾选'})||processing.value)return
 busy.value=true;error.value='';try{await api('/lists/'+list.id+'/reset','POST');message.value='清单已重置';await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
</script>
<template>
 <div class="list-tools">
  <SegmentedControl v-model="typeFilter" :options="listTypes" label="清单类型筛选"/>
  <RouterLink v-if="hasAssistantHost" class="utility-link" :to="{path:'/assistant',query:{prompt:'帮我按家里已有物品规划一张出门准备清单。'}}">和助手一起准备</RouterLink>
 </div>
 <p v-if="error" class="action-message action-error" role="alert">{{error}}</p><p v-if="message" class="action-message action-success" role="status">{{message}}</p>
 <div v-if="lists.length" class="checklist-layout" :class="{'single-list':lists.length===1}">
  <label v-if="lists.length>1" class="select-field checklist-selector"><span>选择清单</span><select name="list-selection" :value="current?.id" :disabled="processing" @change="selected=Number(($event.target as HTMLSelectElement).value)"><option v-for="list in lists" :key="list.id" :value="list.id">{{list.name}} · {{list.kind==='outfit'?'衣物穿搭':`${doneCounts.get(list.id)||0} / ${list.entries.length}`}}</option></select></label>
  <nav v-if="lists.length>1" class="checklist-nav" aria-label="选择清单"><button v-for="list in lists" :key="list.id" class="checklist-choice" :class="{selected:current?.id===list.id}" :aria-pressed="current?.id===list.id" :disabled="processing" @click="selected=list.id"><component :is="list.kind==='outfit'?Shirt:ListChecks" :size="18" aria-hidden="true"/><span>{{list.name}}<small>{{list.kind==='outfit'?`衣物穿搭 · ${list.entries.length} 件`:`${doneCounts.get(list.id)||0} / ${list.entries.length} 已准备`}}</small></span></button></nav>
  <section v-if="current" v-state-motion.local.subtle="current.id" class="panel checklist-content">
   <div class="section-heading list-detail-header"><div><span class="list-kind-chip">{{current.kind==='outfit'?'衣物穿搭':`出门清单 · ${scenes[current.scene||'custom']?.label||'自定义'}`}}</span><h2>{{current.name}}</h2></div><div class="left-actions"><button class="icon-button" :aria-label="'编辑'+current.name" :disabled="processing" @click="open(current)"><Pencil :size="17" aria-hidden="true"/></button><button class="icon-button" :aria-label="'删除'+current.name" :disabled="processing" @click="removeList"><Trash2 :size="17" aria-hidden="true"/></button></div></div>
   <p v-if="current.note" class="list-note muted small">{{current.note}}</p>
   <template v-if="current.kind==='outfit'"><p class="muted small">引用家中的衣物，不扣减库存。点击图片可以放大。</p><div class="outfit-sections"><section v-for="section in outfitSections" :key="section.key" class="outfit-slot-panel"><h3>{{section.label}} <span class="muted small">{{section.entries.length}} 件</span></h3><div class="outfit-pieces"><article v-for="piece in section.entries" :key="piece.id" class="outfit-piece"><ItemPhoto v-if="piece.item_id&&itemsById.get(piece.item_id)?.photo_hash" :id="piece.item_id" :hash="itemsById.get(piece.item_id)!.photo_hash!" :name="itemsById.get(piece.item_id)!.name"/><div v-else class="outfit-photo-empty"><Shirt :size="26" aria-hidden="true"/></div><strong>{{piece.item_id?itemsById.get(piece.item_id)?.name||piece.title:piece.title}}</strong><small>{{piece.quantity}} {{piece.unit||'件'}}<template v-if="piece.archived_at"> · 已移除</template><template v-if="!piece.item_id"> · 原衣物已删除</template><template v-if="piece.available===0"> · 当前库存为0</template></small><RouterLink v-if="piece.item_id" class="button secondary compact" :to="{path:'/items',query:{item:String(piece.item_id)}}">{{itemsById.get(piece.item_id)?.photo_hash?'查看衣物':'给衣物补图'}}</RouterLink></article></div><p v-if="!section.entries.length" class="muted small">尚未选择{{section.label}}。</p></section></div><button class="button secondary" :disabled="processing" style="margin-top:18px" @click="open(current)">调整这套搭配</button></template>
   <template v-else><p class="list-count" aria-live="polite">已准备 {{readyCount}} / {{current.entries.length}} 项<span v-if="checking.size"> · 正在保存…</span></p><template v-if="current.entries.length"><progress class="checklist-progress sr-only" :value="readyCount" :max="current.entries.length" aria-label="清单准备进度"/><div class="checklist-progress-track" aria-hidden="true"><span :style="{transform:'scaleX('+readyCount/current.entries.length+')'}"/></div></template>
    <ul class="checklist-entries"><li v-for="row in entryRows" :key="row.id"><label :class="{done:isChecked(row)}"><input type="checkbox" :checked="isChecked(row)" :disabled="busy" :aria-label="`勾选${row.title}`" @change="toggle(row,($event.target as HTMLInputElement).checked)"/><span><strong>{{row.title}}</strong><small>{{row.quantity}} {{row.unit||'项'}}<template v-if="row.item_id"> · {{row.location||'未填写位置'}} · 现有 {{row.available}} {{row.unit}}<span v-if="row.archived_at"> · 已移除</span></template></small></span></label><button class="icon-button subtle" type="button" :aria-label="'更多操作：'+row.title" :disabled="processing" @click="entryMenu=row"><Ellipsis :size="16" aria-hidden="true"/></button></li></ul>
    <p v-if="!current.entries.length" class="muted small">清单还是空的，可以在下方手写一个项目。</p><PageControls v-model:page="entryPage" :total="current.entries.length" :page-size="pageSize" :disabled="processing" label="清单项目"/>
    <form class="entry-form outing-entry-form" @submit.prevent="add"><label class="standalone-field"><span>项目名称 *</span><input v-model.trim="entry.title" name="entry-title" required :disabled="busy" placeholder="例如：身份证、出门关窗"/></label><label class="standalone-field"><span>数量</span><input v-model.number="entry.quantity" name="entry-quantity" type="number" min="0.000001" step="any" required :disabled="busy"/></label><button class="button primary" :disabled="processing" type="submit">添加项目</button></form><button v-if="readyCount" class="button secondary" :disabled="processing" @click="reset"><RotateCcw :size="17" aria-hidden="true"/>重置勾选，再用一次</button>
   </template>
  </section>
 </div>
 <IllustratedEmpty v-else :art="checklistArt" :title="state.lists.length?'还没有这种清单':'从出门准备或一套穿搭开始'" description="旅游、上班或运动可用场景模板。也可以按部位选衣物，存成一套穿搭。">
  <button class="button primary" type="button" @click="open()">{{state.lists.length?'新建清单':'新建第一张清单'}}</button>
 </IllustratedEmpty>
 <Transition name="panel"><Modal v-if="entryMenu" :title="entryMenu.title" @close="entryMenu=undefined"><footer><button type="button" class="button danger-quiet" @click="removeEntry(entryMenu)">移除项目</button></footer></Modal></Transition>
 <Transition name="panel"><Modal v-if="show" :title="editing?'编辑清单':'新建清单'" :busy="processing" @close="close"><form @submit.prevent="save"><p v-if="draft.restored.value" class="draft-notice">已恢复本机草稿，尚未保存。<button type="button" @click="draft.discard(true)">清空草稿</button></p><p v-if="draft.conflict.value" class="draft-notice">{{draft.conflictMessage.value}}<button type="button" @click="draft.restoreConflict">恢复旧草稿并核对</button></p><p v-if="draft.error.value" class="field-error">{{draft.error.value}}</p><fieldset class="plain-fieldset" :disabled="processing">
  <div v-if="!editing" class="list-kind-options" role="group" aria-label="新建清单类型"><button type="button" aria-label="新建出门清单" :aria-pressed="form.kind==='outing'" @click="changeKind('outing')"><strong>出门清单</strong><small>按场景准备，逐项勾选。</small></button><button type="button" aria-label="新建衣物穿搭" :aria-pressed="form.kind==='outfit'" @click="changeKind('outfit')"><strong>衣物穿搭</strong><small>按部位选衣物，保存整套搭配。</small></button></div>
  <div class="form-grid"><label v-if="form.kind==='outing'"><span>出门场景</span><select name="list-scene" :value="form.scene" @change="chooseScene"><option v-for="(scene,key) in scenes" :key="key" :value="key">{{scene.label}}</option></select></label><label :class="{full:form.kind==='outfit'}"><span>清单名称 *</span><input v-model.trim="form.name" name="name" required placeholder="例如：周末出游、周一通勤"/></label><label class="full"><span>备注</span><textarea v-model="form.note" name="list-note" rows="2"/></label></div>
  <template v-if="form.kind==='outing'"><h3 class="subheading">核对项目</h3><p v-if="!editing&&form.scene!=='custom'" class="muted small">可以调整模板中的项目。</p><ul class="outing-drafts"><li v-for="(row,index) in draftRows" :key="(draftPage-1)*pageSize+index"><input v-model.trim="row.title" :name="`draft-title-${(draftPage-1)*pageSize+index}`" :aria-label="`项目${(draftPage-1)*pageSize+index+1}名称`" required placeholder="项目名称"/><input v-model.number="row.quantity" type="number" min="0.000001" step="any" required :aria-label="`项目${index+1}数量`"/><button class="icon-button" type="button" :aria-label="'移除草稿项目'+row.title" @click="removeDraft((draftPage-1)*pageSize+index)"><Trash2 :size="16" aria-hidden="true"/></button></li></ul><PageControls v-model:page="draftPage" :total="form.entries.length" :page-size="pageSize" :disabled="processing" label="清单草稿"/><button type="button" class="button secondary" @click="addDraft"><Plus :size="16" aria-hidden="true"/>增加项目</button></template>
  <template v-else><h3 class="subheading outfit-form-heading">按部位搭配</h3><p class="muted small">每个部位可以选多件，未填齐也能保存；衣物本身和主图会被复用。</p><div class="outfit-picker-tabs" role="group" aria-label="选择搭配部位"><button v-for="(label,key) in slots" :key="key" class="button" type="button" :class="pickerSlot===key?'primary':'secondary'" :aria-pressed="pickerSlot===key" @click="pickerSlot=key">{{label}}</button></div><label class="search-field"><Search :size="17" aria-hidden="true"/><span class="sr-only">搜索搭配衣物</span><input v-model="itemQuery" name="outfit-search" type="search" placeholder="按衣物名称、位置或标签搜索"/></label><label class="outfit-untagged"><input v-model="showUntagged" name="outfit-untagged" type="checkbox"/>也显示尚未标记部位的物品</label>
   <div class="outfit-picker-grid"><div v-for="item in pickerItems" :key="item.id" class="outfit-picker-card" :class="{'outfit-piece-selected':selectedKeys.has(`${pickerSlot}:${item.id}`)}"><label class="outfit-check"><input type="checkbox" :checked="selectedKeys.has(`${pickerSlot}:${item.id}`)" :aria-label="`选择${slots[pickerSlot]}衣物${item.name}`" @change="pick(item)"/></label><ItemPhoto v-if="item.photo_hash" :id="item.id" :hash="item.photo_hash" :name="item.name"/><Package v-else :size="26" aria-hidden="true"/><div class="outfit-picker-label"><strong>{{item.name}}</strong><small>{{item.location||'未填写位置'}} · {{item.quantity}} {{item.unit}}</small><small v-if="item.quantity===0">当前库存为0，仍可记录搭配</small><div class="outfit-picker-actions"><button v-if="!item.tags.includes(slots[pickerSlot])" type="button" class="button secondary compact" @click="tagItem(item)">标为{{slots[pickerSlot]}}</button><label class="button secondary compact photo-file-button"><ImagePlus :size="14" aria-hidden="true"/>{{item.photo_hash?'换图':'补图'}}<input type="file" accept="image/jpeg,image/png,image/webp" :aria-label="`给${item.name}补图`" @change="uploadPhoto(item,$event)"/></label></div></div></div></div><p v-if="!candidateItems.length" class="outfit-picker-empty">没有符合条件的衣物。可显示未标记物品，给衣物补上“{{slots[pickerSlot]}}”标签，再选择搭配。</p><PageControls v-model:page="pickerPage" :total="candidateItems.length" :page-size="30" :disabled="processing" label="候选衣物"/>
   <h3 class="subheading">已选择 {{form.entries.length}} 件</h3><ul class="outfit-picked-list"><li v-for="(piece,index) in form.entries" :key="`${piece.slot}:${piece.item_id}:${index}`"><span>{{slots[piece.slot||'accessory']}} · {{piece.item_id?itemsById.get(piece.item_id)?.name||piece.title:piece.title}}<small v-if="!piece.item_id">（原衣物已删除）</small></span><button class="icon-button" type="button" :aria-label="'移除搭配'+piece.title" @click="form.entries.splice(index,1)"><Trash2 :size="16" aria-hidden="true"/></button></li></ul>
  </template>
 </fieldset><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button secondary" type="button" :disabled="processing" @click="close">取消</button><button class="button primary" :disabled="processing" type="submit">{{busy?'正在保存…':'保存'}}</button></footer></form></Modal></Transition>
</template>

<style scoped>
.list-tools{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px 16px;margin-bottom:14px}
.checklist-choice{min-height:58px;padding:10px 12px}
.single-list { grid-template-columns:minmax(0,1fr); }
.list-detail-header { flex-wrap:nowrap; gap:6px; margin-bottom:10px; }
.list-detail-header > :first-child { min-width:0; }
.list-detail-header .left-actions { gap:0; }
.list-note { margin:8px 0 14px; overflow-wrap:anywhere; }
.checklist-content { border:1px solid var(--line); }
.checklist-content .list-count { margin-block:10px 7px; font-weight:650; }
.checklist-content .checklist-entries { margin-top:10px; }
.checklist-content .checklist-entries label { min-height:68px; padding:9px 0; }
.checklist-content .checklist-entries strong { font-size:15px; }
.checklist-content .checklist-entries input {
 appearance:none; width:23px; height:23px; margin:0 2px; display:grid; place-items:center;
 border-radius:50%; border:2px solid var(--line-strong); cursor:pointer;
 transition:background-color var(--motion-fast),border-color var(--motion-fast);
}
.checklist-entries input:checked { background:var(--green-ink); border-color:var(--green-ink); }
.checklist-entries input::before {
 content:""; width:10px; height:5px; border:solid var(--surface); border-width:0 0 2.5px 2.5px;
 transform:translateY(-1px) rotate(-45deg) scale(0);
 transition:transform var(--motion-local) var(--motion-spring);
}
.checklist-entries input:checked::before { transform:translateY(-1px) rotate(-45deg) scale(1); }
@media(forced-colors:active) { .checklist-content .checklist-entries input { appearance:auto; } }
.checklist-choice.selected{border-color:var(--line);background:var(--green-soft)}
.checklist-progress-track{display:block;width:100%;height:6px;border:0;border-radius:8px;background:var(--surface-muted);overflow:hidden;appearance:none}
@media(max-width:767px){.checklist-layout{gap:12px}.list-tools{margin-bottom:8px}}
</style>
