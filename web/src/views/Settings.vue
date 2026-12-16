<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import {confirmAction} from '../lib/confirm'
import { ChevronRight,Plus,Pencil,Trash2,Users,Boxes,MonitorSmartphone,Database,Bot } from 'lucide-vue-next'
import { api,state,load,messageOf,download,today,DownloadCancelled } from '../store'
import { fieldLabels,metadataLabels } from '../types'
import type { Metadata,CustomField,Member } from '../types'
import SearchBox from '../components/SearchBox.vue'
import Modal from '../components/Modal.vue'
import AppSelect from '../components/AppSelect.vue'
import {isAndroid} from '../platform'
import DeviceSync from '../components/DeviceSync.vue'
import OrderImport from '../components/OrderImport.vue'
import PageControls from '../components/PageControls.vue'
import HouseholdImport from '../components/HouseholdImport.vue'
import AiSettings from '../components/AiSettings.vue'
import {vStateMotion} from '../lib/state-motion'
import {APP_VERSION} from '../version'
import NotificationSettings from '../components/NotificationSettings.vue'
import {useSuccessMessage} from '../lib/feedback'
const props=defineProps<{androidWorkspace?:boolean}>()
const busy=ref(false),error=ref(''),message=useSuccessMessage(),kind=ref('category'),show=ref(false),editing=ref<Metadata>(),formError=ref('')
const route=useRoute(),router=useRouter()
const groups=[
 {id:'storage',label:'收纳管理',description:'位置、分类与常用选项',icon:Boxes},
 {id:'family',label:'家庭与成员',description:'家庭名称、提醒与个人署名',icon:Users},
 {id:'devices',label:'设备与通知',description:'设备联动与本机通知',icon:MonitorSmartphone},
 {id:'ai',label:'AI 连接',description:'服务、密钥、模型与配置指南',icon:Bot},
 {id:'data',label:'数据管理',description:'AI 导入、导出与备份',icon:Database},
] as const
type SettingsSection=typeof groups[number]['id']
const visibleGroups=computed(()=>props.androidWorkspace?groups.filter(group=>group.id!=='storage'):groups)
function validSection(value:unknown):SettingsSection{return visibleGroups.value.some(g=>g.id===value)?value as SettingsSection:props.androidWorkspace?'family':'storage'}
const section=computed(()=>validSection(route.query.section))
const overview=computed(()=>props.androidWorkspace&&!route.query.section&&!route.hash)
const visited=ref(new Set<SettingsSection>())
watch(section,value=>visited.value.add(value),{immediate:true})
const currentGroup=computed(()=>groups.find(g=>g.id===section.value)!)
const childBusy=reactive({household:false,orders:false,devices:false,notifications:false,ai:false})
const confirmingRestore=ref(false)
const navigationBusy=computed(()=>busy.value||confirmingRestore.value||Object.values(childBusy).some(Boolean))
const sectionHeading=ref<HTMLElement>()
async function selectSection(next:SettingsSection){
 if(navigationBusy.value||(!overview.value&&next===section.value))return
 const location={query:{...route.query,section:next}}
 if(props.androidWorkspace)await router.replace(location)
 else await router.push(location)
 await nextTick();const heading=sectionHeading.value??document.getElementById('ai-settings-title');heading?.focus({preventScroll:true});if(next==='ai'&&window.innerWidth<=760)heading?.scrollIntoView({block:'start'})
}
// Router guards also cover the browser/Android back action while a transfer is active.
onBeforeRouteUpdate((to)=>!navigationBusy.value||validSection(to.query.section)===section.value)
onBeforeRouteLeave(()=>!navigationBusy.value)
const units=ref<string[]>([...state.value.units]),unitName=ref(''),unitError=ref('')
let savedUnits=JSON.stringify(state.value.units)
watch(()=>state.value.units,next=>{if(JSON.stringify(units.value)===savedUnits)units.value=[...next];savedUnits=JSON.stringify(next)})
function addUnit(){const value=unitName.value.trim();unitError.value='';if(!value)return;if(value.length>50||units.value.length>=100){unitError.value='最多保存100个常用单位，每个不超过50字';return}if(!units.value.includes(value))units.value.push(value);unitName.value=''}
async function saveUnits(){if(busy.value)return;busy.value=true;unitError.value='';try{await api('/settings','PUT',{family_name:state.value.family_name,reminder_days:state.value.reminder_days,units:units.value});await load();units.value=[...state.value.units];message.value='常用单位已保存'}catch(e){unitError.value=messageOf(e)}finally{busy.value=false}}
const meta=reactive({kind:'category',value:'',fields:[] as string[],custom_fields:[] as CustomField[]})
const metadataQuery=ref('')
const rows=computed(()=>state.value.metadata.filter(m=>m.kind===kind.value&&m.value.toLowerCase().includes(metadataQuery.value.trim().toLowerCase())))
const metadataPage=ref(1),pageSize=40
const metadataRows=computed(()=>rows.value.slice((metadataPage.value-1)*pageSize,metadataPage.value*pageSize))
watch(kind,()=>{metadataPage.value=1;metadataQuery.value=''})
watch(metadataQuery,()=>{metadataPage.value=1})
watch(()=>route.query.kind,value=>{if(typeof value==='string'&&Object.prototype.hasOwnProperty.call(metadataLabels,value))kind.value=value},{immediate:true})
const familyName=ref(state.value.family_name),reminderDays=ref(state.value.reminder_days)
let savedFamilyName=state.value.family_name,savedReminderDays=state.value.reminder_days,initialMeta=''
watch([()=>state.value.family_name,()=>state.value.reminder_days],([name,days])=>{
 if(familyName.value===savedFamilyName)familyName.value=name
 if(reminderDays.value===savedReminderDays)reminderDays.value=days
 savedFamilyName=name;savedReminderDays=days
})
async function closeMeta(){if(busy.value)return;if(JSON.stringify(meta)!==initialMeta&&!await confirmAction({title:'放弃修改',message:'尚未保存的收纳资料修改将丢失。',confirmText:'放弃修改',danger:true}))return;show.value=false}
function open(m?:Metadata){editing.value=m;formError.value='';Object.assign(meta,{kind:kind.value,value:m?.value||'',fields:m?[...m.fields]:['expiry','purchase','price','brand','tags','state','note'],custom_fields:m?m.custom_fields.map(f=>({...f})):[]});initialMeta=JSON.stringify(meta);show.value=true}
async function saveMeta(){if(busy.value)return;busy.value=true;formError.value='';try{await api('/metadata'+(editing.value?'/'+editing.value.id:''),editing.value?'PUT':'POST',meta);show.value=false;message.value='收纳资料已保存';await load();if(!editing.value)metadataPage.value=Math.max(1,Math.ceil(rows.value.length/pageSize))}catch(e){formError.value=messageOf(e)}finally{busy.value=false}}
async function removeMeta(m:Metadata){if(busy.value)return;if(!await confirmAction({title:'删除收纳选项',message:`删除“${m.value}”这个选项？已有物品记录会保留。`,confirmText:'删除选项',danger:true})||busy.value)return;busy.value=true;error.value='';try{await api('/metadata/'+m.id,'DELETE');await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
async function saveSettings(){if(busy.value)return;busy.value=true;error.value='';try{await api('/settings','PUT',{family_name:familyName.value,reminder_days:reminderDays.value});message.value='家庭设置已保存';await load()}catch(e){error.value=messageOf(e)}finally{busy.value=false}}
const selfId=computed(()=>state.value.self_member_id??state.value.current_member_id)
const selfName=computed(()=>state.value.members.find(member=>member.id===selfId.value)?.name??'')
const overviewGroups=computed(()=>[
 {label:'我的家',rows:[
  {...groups[1],description:[state.value.family_name,selfName.value,'提前 '+state.value.reminder_days+' 天提醒'].filter(Boolean).join(' · ')},
  {...groups[2],description:'手机通知和局域网传输'},
 ]},
 {label:'助手与数据',rows:[
  {...groups[3],description:'服务、模型和使用习惯'},
  {...groups[4],description:'导出、备份和恢复'},
 ]},
])
const nickname=ref(selfName.value)
watch(selfName,(name,previous)=>{if(nickname.value===previous)nickname.value=name})
async function saveNickname(){
 if(busy.value||!nickname.value.trim())return
 busy.value=true;error.value=''
 try{
  const result=await api<{name:string}>('/family/me','PUT',{name:nickname.value.trim()})
  await load();nickname.value=result.name;message.value='昵称已保存'
 }catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
const removingMember=ref<Member>()
const activeMembers=computed(()=>state.value.members.filter(member=>member.joined_at))
const memberChoice=ref(state.value.current_member_id)
watch(()=>state.value.current_member_id,id=>{memberChoice.value=id})
async function switchMember(id:number){
 if(busy.value)return
 busy.value=true;error.value=''
 try{
  await api('/family/switch','POST',{member_id:id})
  await load();message.value='已切换记录使用者'
 }catch(e){memberChoice.value=state.value.current_member_id;error.value=messageOf(e)}finally{busy.value=false}
}
async function removeMember(){
 if(!removingMember.value||busy.value)return
 busy.value=true;error.value=''
 try{
  await api('/family/members/'+removingMember.value.id,'DELETE')
  removingMember.value=undefined;await load();message.value='成员权限和关联设备已撤销'
 }catch(e){error.value=messageOf(e)}finally{busy.value=false}
}
async function exportCsv(){
 if(busy.value)return;busy.value=true;error.value='';try{
 const columns=['名称','位置','分类','状态','品牌','数量','单位','库存下限','提前提醒天数','提醒时刻','到期日期','购买时间','保质期天数','购买总价','使用季节','标签','备注']
 const escape=(value:unknown)=>{
  const text=String(value??'')
  const safe=typeof value==='string'&&/^\s*[=+\-@]/u.test(text)?"'"+text:text
  return `"${safe.replaceAll('"','""')}"`
 }
 const rows=state.value.items.filter(i=>!i.archived_at).map(i=>[i.name,i.location,i.category,i.state,i.brand,i.quantity,i.unit,i.min_quantity,i.reminder_days,i.reminder_time,i.due_date,i.purchased_date,i.shelf_life_days,i.price,i.season,i.tags.join('|'),i.note])
 await download('\uFEFF'+[columns,...rows].map(r=>r.map(escape).join(',')).join('\r\n'),'家中物品-'+today()+'.csv','text/csv;charset=utf-8')
 message.value='已导出当前物品清单'
 }catch(e){if(!(e instanceof DownloadCancelled))error.value=messageOf(e)}finally{busy.value=false}
}
async function backup(){if(busy.value)return;busy.value=true;error.value='';try{const data=await api('/backup');await download(JSON.stringify(data),'家庭完整备份-'+today()+'.json');message.value='完整备份已下载，包含归档、清单、自定义字段和历史'}catch(e){if(!(e instanceof DownloadCancelled))error.value=messageOf(e)}finally{busy.value=false}}
async function restore(event:Event){
 if(busy.value||confirmingRestore.value)return
 const input=event.target as HTMLInputElement,file=input.files?.[0]
 input.value=''
 if(!file)return
 busy.value=true;error.value=''
 try{
  if(file.size>40*1024*1024)throw new Error('备份不能超过 40 MB')
  let body:Record<string,unknown>
  try{body=JSON.parse(await file.text())}catch{throw new Error('无法读取备份，请选择家中物品导出的 JSON 文件。')}
  const info=await api<{family_name?:string;items:number;revision:string}>('/backup/validate','POST',body)
  confirmingRestore.value=true
  const family=info.family_name?`（${info.family_name}，${info.items} 条物品记录）`:''
  if(!await confirmAction({title:'从完整备份恢复',message:`将用「${file.name}」${family}替换此设备上的全部家庭数据，包括图片、清单和历史。可取消并先导出当前备份。`,confirmText:'替换并恢复',danger:true}))return
  await api('/backup/restore','POST',{...body,expected_revision:info.revision});await load()
  familyName.value=state.value.family_name;reminderDays.value=state.value.reminder_days;message.value='备份已恢复'
 }catch(e){error.value=messageOf(e)}finally{busy.value=false;confirmingRestore.value=false}
}
</script>
<template>
<div class="settings-shell" :class="{'android-settings':androidWorkspace}">
 <nav v-if="overview" class="android-settings-index" aria-label="设置分组">
  <section v-for="group in overviewGroups" :key="group.label">
   <h2>{{group.label}}</h2>
   <div>
    <button v-for="row in group.rows" :key="row.id" type="button" :data-section="row.id" @click="selectSection(row.id)">
     <component :is="row.icon" :size="22" aria-hidden="true"/>
     <span>{{row.label}}<small>{{row.description}}</small></span>
     <ChevronRight :size="18" aria-hidden="true"/>
    </button>
   </div>
  </section>
 </nav>
 <nav v-else class="settings-group-nav" :class="{'android-settings-groups':androidWorkspace}" aria-label="设置分组">
  <button v-for="group in visibleGroups" :key="group.id" type="button" :data-section="group.id"
   :aria-current="section===group.id?'page':undefined" :disabled="navigationBusy"
   @click="selectSection(group.id)">
   <component :is="group.icon" :size="19" aria-hidden="true"/>
   <span><strong>{{group.label.slice(0,2)}}<span :class="{'group-suffix':group.id!=='ai'}">{{group.label.slice(2)}}</span></strong><small>{{androidWorkspace&&group.id==='data'?'导出与备份':group.description}}</small></span>
  </button>
 </nav>
 <section v-if="!overview" class="settings-content" v-state-motion.local="section" :aria-labelledby="section==='ai'?'ai-settings-title':'settings-section-title'" :aria-busy="navigationBusy">
  <header v-if="section!=='ai'" class="settings-group-heading">
   <h2 id="settings-section-title" ref="sectionHeading" tabindex="-1">{{currentGroup.label}}</h2>
  </header>
  <p v-if="error" class="action-message action-error" role="alert">{{error}}</p>
  <p v-if="message" class="action-message action-success" role="status">{{message}}</p>
  <p v-if="navigationBusy" class="settings-progress muted small" role="status">正在处理，请完成后再切换设置分组。</p>
  <div v-if="!androidWorkspace&&visited.has('storage')" v-show="section==='storage'" class="settings-group" data-settings-group="storage">
<section id="storage-settings" class="panel"><div class="section-heading"><div><h2>收纳选项与分类字段</h2><p class="muted small">管理登记时可选的位置、分类等资料。</p></div><button class="button secondary" :disabled="busy" @click="open()"><Plus :size="17" aria-hidden="true"/>添加{{metadataLabels[kind]}}</button></div><div class="section-tabs" role="group" aria-label="收纳资料类型"><button v-for="(label,key) in metadataLabels" :key="key" :aria-pressed="kind===key" @click="kind=key">{{label}}</button></div><SearchBox class="metadata-search" v-model="metadataQuery" name="metadata-search" label="搜索收纳选项" :placeholder="'搜索'+metadataLabels[kind]"/><ul class="metadata-list"><li v-for="m in metadataRows" :key="m.id"><div><strong>{{m.value}}</strong><small v-if="m.kind==='category'">{{m.fields.map(f=>fieldLabels[f]).concat(m.custom_fields.map(f=>f.label)).join('、')||'只显示基本信息'}}</small></div><button class="icon-button subtle" :aria-label="'编辑'+m.value" :disabled="busy" @click="open(m)"><Pencil :size="17" aria-hidden="true"/></button><button class="icon-button subtle" :aria-label="'删除选项'+m.value" :disabled="busy" @click="removeMeta(m)"><Trash2 :size="17" aria-hidden="true"/></button></li></ul><p v-if="!rows.length" class="muted small" role="status">{{metadataQuery.trim()?'没有匹配的'+metadataLabels[kind]:'还没有'+metadataLabels[kind]}}</p><PageControls v-model:page="metadataPage" :total="rows.length" :page-size="pageSize" :disabled="busy" :label="metadataLabels[kind]"/></section>
<section id="unit-settings" class="panel"><div class="section-heading"><div><h2>常用单位</h2><p class="muted small">登记物品时可以选择，也可以直接填写。移除常用单位不会改变已有物品，不进行自动换算。</p></div></div><div class="unit-chips"><span v-for="(unit,index) in units" :key="unit">{{unit}}<button type="button" class="icon-button subtle" :aria-label="'移除常用单位'+unit" :disabled="busy" @click="units.splice(index,1)"><Trash2 :size="15" aria-hidden="true"/></button></span></div><form class="unit-form" @submit.prevent="addUnit"><label class="standalone-field"><span>新增单位</span><input v-model.trim="unitName" name="new-unit" maxlength="50" placeholder="例如：克、毫升、米" :disabled="busy"/></label><button class="button secondary" :disabled="busy||!unitName">添加单位</button></form><p v-if="unitError" class="field-error" role="alert">{{unitError}}</p><button class="button secondary" :disabled="busy" @click="saveUnits">保存常用单位</button></section>
  </div>
  <div v-if="visited.has('family')" v-show="section==='family'" class="settings-group" data-settings-group="family">
<section id="family-settings" class="panel"><div class="section-heading"><h2>家庭与提醒设置</h2></div><form class="form-grid" @submit.prevent="saveSettings"><label><span>家庭名称</span><input v-model.trim="familyName" name="family-name" required :disabled="busy"/></label><label><span>新物品默认提前提醒天数</span><input v-model.number="reminderDays" name="default-reminder-days" type="number" min="0" step="1" required :disabled="busy"/></label><button class="button secondary" :disabled="busy">保存设置</button></form></section>
<section class="panel">
  <div class="section-heading"><div><h2>个人署名</h2><p class="muted small">修改昵称后，你的已有记录也会显示新名字。</p></div></div>
  <form class="form-grid" @submit.prevent="saveNickname">
    <label><span>我的昵称</span><input v-model.trim="nickname" name="nickname" maxlength="100" required :disabled="busy"/></label>
    <button class="button primary" type="submit" :disabled="busy||!nickname.trim()||nickname===selfName">保存昵称</button>
  </form>
</section>
<section v-if="state.can_manage_members && activeMembers.some(member=>member.id!==1)" class="panel">
  <div class="section-heading"><h2>已有成员</h2></div>
  <label class="standalone-field select-member">
    <span>记录使用者</span>
    <AppSelect v-model="memberChoice" label="记录使用者" name="current-member" :options="activeMembers.map(member=>({value:member.id,label:member.name}))" :disabled="busy" @change="switchMember"/>
  </label>
  <ul class="metadata-list">
    <li v-for="member in activeMembers.filter(m=>m.id!==1)" :key="member.id">
      <span>{{member.name}}</span>
      <button class="button danger-quiet" :disabled="busy" @click="removingMember=member">移除</button>
    </li>
  </ul>
</section>
  </div>
  <div v-if="visited.has('devices')" v-show="section==='devices'" class="settings-group" data-settings-group="devices">
   <DeviceSync :active="section==='devices'" @busy="childBusy.devices=$event"/>
   <NotificationSettings v-if="isAndroid" @busy="childBusy.notifications=$event"/>
   <p v-else class="muted small settings-platform-note">电脑可以编辑提醒时间，同步到安卓后由手机发送后台通知。</p>
  </div>
  <div v-if="visited.has('ai')" v-show="section==='ai'" class="settings-group" data-settings-group="ai"><AiSettings @busy="childBusy.ai=$event"/></div>
  <div v-if="visited.has('data')" v-show="section==='data'" class="settings-group" data-settings-group="data">
   <HouseholdImport v-if="!props.androidWorkspace" @busy="childBusy.household=$event"/>
   <OrderImport v-if="!props.androidWorkspace" id="order-import" @busy="childBusy.orders=$event"/>
   <section id="backup-settings" class="panel">
    <div class="section-heading"><h2>导出与完整备份</h2></div>
    <div class="settings-data-action">
     <div><h3>当前物品 CSV</h3><p>适合用 Excel 查看，按安全文本导出。完整迁移请使用 JSON 备份。</p></div>
     <button class="button secondary" :disabled="navigationBusy" @click="exportCsv">导出 CSV</button>
    </div>
    <div class="settings-data-action">
     <div><h3>完整备份</h3><p>包含物品及图片、归档、提醒时刻、清单、分类字段和操作历史。</p></div>
     <button class="button secondary" :disabled="navigationBusy" @click="backup">下载完整备份</button>
    </div>
    <div v-if="isAndroid||state.can_manage_members" class="settings-data-action">
     <div><h3>从完整备份恢复</h3><p>选择此应用导出的 JSON，替换当前全部家庭数据。恢复失败时保留当前数据。</p></div>
     <label class="button secondary file-button" :class="{'settings-action-disabled':navigationBusy}">选择备份<input name="restore-file" type="file" accept=".json,application/json" :disabled="navigationBusy" @change="restore"/></label>
    </div>
   </section>

  </div>
 </section>
 <p class="settings-version">家中物品 v{{APP_VERSION}}</p>
<Transition name="panel"><Modal v-if="show" :title="(editing?'编辑':'添加')+metadataLabels[meta.kind]" :busy="busy" @close="closeMeta"><form @submit.prevent="saveMeta"><fieldset class="plain-fieldset" :disabled="busy"><label class="standalone-field"><span>名称 *</span><input v-model.trim="meta.value" name="value" required/></label><template v-if="meta.kind==='category'"><h3 class="subheading">这个分类需要哪些字段</h3><div class="field-checks"><label v-for="(label,key) in fieldLabels" :key="key"><input v-model="meta.fields" type="checkbox" :value="key"/>{{label}}</label></div><p class="muted small">名称、位置、数量、单位和库存下限始终可用。日均成本根据购买总价和已使用天数自动计算。</p><h3 class="subheading">自定义专属字段</h3><div v-for="(f,index) in meta.custom_fields" :key="index" class="custom-field-row"><input v-model.trim="f.label" :aria-label="`自定义字段${index+1}名称`" required placeholder="例如：尺码"/><AppSelect v-model="f.type" :label="`字段${index+1}类型`" :options="[{value:'text',label:'文字'},{value:'number',label:'数字'},{value:'date',label:'日期'}] as const"/><button class="icon-button" type="button" :aria-label="'移除字段'+f.label" @click="meta.custom_fields.splice(index,1)"><Trash2 :size="16" aria-hidden="true"/></button></div><button class="button secondary" type="button" :disabled="meta.custom_fields.length>=20" @click="meta.custom_fields.push({label:'',type:'text'})"><Plus :size="16" aria-hidden="true"/>增加字段</button></template></fieldset><p v-if="formError" class="field-error" role="alert">{{formError}}</p><footer><button class="button secondary" type="button" :disabled="busy" @click="closeMeta">取消</button><button class="button primary" :disabled="busy">保存</button></footer></form></Modal></Transition>
<Transition name="panel"><Modal v-if="removingMember" title="移除家庭成员" :busy="busy" @close="removingMember=undefined"><p>移除“{{removingMember.name}}”的访问权限？</p><p class="muted">关联设备将解绑。已登记的物品、历史和对方设备上的离线副本会保留。</p><footer><button autofocus class="button secondary" :disabled="busy" @click="removingMember=undefined">取消</button><button class="button danger" :disabled="busy" @click="removeMember">{{busy?'正在处理…':'确认撤销权限'}}</button></footer></Modal></Transition>
</div>
</template>

<style scoped>
.metadata-search{max-width:540px;margin:16px 0}.settings-version{grid-column:2;margin:0 0 0 8px;color:var(--muted);font-size:12px}

.settings-shell{display:grid;grid-template-columns:190px minmax(0,1fr);align-items:start;gap:24px;max-width:1240px}
.settings-group-nav{display:grid;gap:4px;position:sticky;top:24px;min-width:0}
.settings-group-nav button{display:flex;align-items:center;gap:12px;min-height:60px;min-width:0;padding:12px;text-align:left;border:0;border-radius:10px;background:transparent;color:var(--muted);font:inherit;cursor:pointer}
.settings-group-nav button[aria-current=page]{color:var(--green);background:var(--green-soft)}
.settings-group-nav button:hover:not(:disabled):not([aria-current]){background:var(--surface-muted);color:var(--green)}
.settings-group-nav button>svg{flex-shrink:0}.settings-group-nav strong{display:block;font-size:14px;line-height:1.6}.settings-group-nav small{display:block;font-size:12px;line-height:1.7;margin-top:2px;color:var(--muted)}
.settings-group-nav button:disabled{cursor:wait;opacity:.65}
.settings-content{min-width:0;width:100%;max-width:980px;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:24px;box-shadow:var(--shadow-soft)}.settings-group-heading{margin:0 0 20px}.settings-group-heading h2{font-size:21px;line-height:1.5;margin:0 0 4px}.settings-group-heading p{margin:0}.settings-progress{margin:0 0 16px}
.settings-group{display:flex;flex-direction:column;gap:0;min-width:0}
.settings-group>:deep(.panel),.settings-group>.panel{margin:0;border:0;border-radius:0;background:transparent;box-shadow:none;padding:0 0 24px;min-width:0}
.settings-group>:deep(.panel)+.panel,.settings-group>.panel+.panel{border-top:1px solid var(--line);padding-top:24px}
.settings-content :deep(.section-heading){gap:12px;flex-wrap:wrap;align-items:flex-start;margin-bottom:16px}.settings-content :deep(.section-heading h2){font-size:16px;line-height:1.65}.settings-content :deep(.section-heading p){max-width:65ch;line-height:1.75}
.settings-content :deep(.button){white-space:normal;text-align:center;overflow-wrap:anywhere;min-height:44px;max-width:100%;flex-shrink:0}.settings-content :deep(.icon-button){min-width:44px;min-height:44px;flex-shrink:0}
.settings-content :deep(.button svg){flex-shrink:0}.settings-content :deep(input),.settings-content :deep(select),.settings-content :deep(textarea){max-width:100%}.settings-content :deep(.metadata-tabs){flex-wrap:wrap}
.settings-content :deep(.metadata-list li>div){min-width:0;overflow-wrap:anywhere}.settings-content :deep(.metadata-list li>div small){overflow-wrap:anywhere}
.settings-content :deep(.form-grid){grid-template-columns:repeat(2,minmax(0,1fr));max-width:720px}.settings-content :deep(.form-grid>.button){justify-self:start}
.settings-data-action{display:flex;align-items:center;gap:20px;padding:18px 0;border-top:1px solid var(--line)}.settings-data-action>div{flex:1;min-width:0}.settings-data-action h3{margin:0 0 4px;font-size:14px;line-height:1.7}.settings-data-action p{margin:0;color:var(--muted);font-size:13px;line-height:1.8}.settings-data-action .button{margin:0}.settings-action-disabled{opacity:.55;cursor:wait}
.settings-platform-note{border-top:1px solid var(--line);padding-top:20px;line-height:1.8}
.unit-chips{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 18px}.unit-chips>span{display:inline-flex;align-items:center;gap:4px;background:var(--surface-muted);border:1px solid var(--line);border-radius:8px;padding-left:12px;font-size:14px;overflow-wrap:anywhere;max-width:100%}.unit-chips .icon-button{min-width:44px;min-height:44px}.unit-form{display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin-bottom:14px}.unit-form .standalone-field{margin:0;min-width:0;flex:1}.unit-form .button{min-height:44px}
@media(max-width:850px){.settings-shell{grid-template-columns:minmax(0,1fr);gap:12px}.settings-version{grid-column:1}.settings-group-nav{position:static;grid-template-columns:repeat(5,minmax(0,1fr));gap:2px;padding:2px;border:1px solid var(--line);border-radius:var(--control-radius);background:var(--surface)}.settings-group-nav button{justify-content:center;text-align:center;min-height:48px;padding:10px 6px;gap:6px}.settings-group-nav button>svg,.settings-group-nav small{display:none}.settings-group-nav strong{font-size:13px}.settings-content{max-width:none}}
@media(max-width:550px){.settings-content{padding:16px}.settings-content :deep(.form-grid){grid-template-columns:minmax(0,1fr)}.settings-group-nav{grid-template-columns:repeat(5,minmax(0,1fr))}.settings-group-nav button{padding:5px 3px}.settings-group-nav strong{font-size:12px;text-wrap:balance}.settings-group-nav button{min-height:44px}.settings-group-heading{margin-bottom:12px}.settings-content :deep(.section-heading){display:flex;align-items:flex-start}.settings-content :deep(.section-heading .button){align-self:flex-start}.settings-data-action{align-items:flex-start;flex-direction:column;gap:12px}.settings-data-action .button{width:100%}.unit-form{align-items:stretch}.unit-form .standalone-field{flex-basis:100%}.settings-content :deep(.family-member-list button){white-space:normal}}
@media(max-width: 550px) {
 .settings-shell:not(.android-settings) .group-suffix { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
 .settings-shell:not(.android-settings) .settings-group-nav { border-radius:20px; gap:0; padding:5px 2px; }
 .settings-shell:not(.android-settings) .settings-group-nav button {
  flex-direction:column; gap:3px; padding:4px 0; justify-content:flex-start;
 }
 .settings-shell:not(.android-settings) .settings-group-nav button svg { display:block; }
 .settings-shell:not(.android-settings) .settings-group-nav button strong { line-height:1.3; }
 .settings-content :deep(.section-tabs) { justify-content:space-between; width:100%; }
}
</style>

<style scoped>
.android-settings.settings-shell{gap:18px}
.android-settings-index h2 {font-size:.87rem;color:var(--muted);margin:18px 0 8px 8px}
.android-settings-index section>div {background:var(--surface);border-radius:22px;overflow:hidden}
.android-settings-index button {display:flex;align-items:center;gap:14px;text-align:left;width:100%;border:0;background:none;min-height:76px;color:var(--ink);padding:12px 16px;font-size:1rem;font-weight:650}
.android-settings-index button:active {background:var(--accent-soft)}
.android-settings-index button:focus-visible {outline-offset:-2px}
.android-settings-index button+button {border-top:1px solid var(--line)}
.android-settings-index button>svg {flex:none;color:var(--muted)}
.android-settings-index button>svg:first-child {color:var(--accent)}
.android-settings-index span {flex:1;min-width:0;overflow-wrap:anywhere}
.android-settings-index small {display:block;font-weight:400;font-size:.83rem;color:var(--muted);margin-top:4px}
.android-settings .settings-group-nav.android-settings-groups{
 grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;padding:0;border:0;background:transparent;
}
.android-settings .settings-group-nav button{justify-content:center;padding-inline:4px;border-radius:22px}
.android-settings .settings-group-nav button>svg{display:none}
.android-settings .settings-content{padding:4px 0 0;border:0;border-radius:0;background:transparent;box-shadow:none}
.android-settings .settings-group-heading{margin-bottom:14px}
.android-settings .settings-data-action{padding-block:14px;border-top:0}
.android-settings .settings-version{margin-left:0}
</style>
