import {api,state,today} from '../store'
import {parseAiAnswer} from './protocol'
import type {AiImportDocument,AiProtocol} from './types'

export type HouseholdResource='items'|'metadata'|'reminders'|'lists'|'list_entries'
export interface HouseholdOperation {resource:HouseholdResource;action:'create'|'update'|'delete'|'archive'|'restore'|'consume'|'restock'|'complete'|'renew'|'reset';id?:number;values?:Record<string,unknown>}
export interface HouseholdChange {table:string;id:number|string;before:Record<string,unknown>|null;after:Record<string,unknown>|null}
export interface HouseholdPlan {version:4;generation:string;operations:HouseholdOperation[]}
export interface HouseholdPreview {version:4;generation:string;hash:string;can_commit:boolean;irreversible:boolean;operations:HouseholdOperation[];changes:HouseholdChange[]}
export interface HouseholdReceipt {version:4;generation:string;request_id:string;status:'committed'|'undone';created_at:string;operations:HouseholdOperation[];changes:HouseholdChange[];can_undo:boolean}
export interface HouseholdPending {id:string;plan:HouseholdPlan;preview:HouseholdPreview|null;confirmed:boolean}
const resources=['items','metadata','reminders','lists','list_entries']
export const householdInstructions=`你可以主动理解家庭管理需求、合理分类、设计清单和事项，充分使用下面的家庭工具，普通解释与建议也可以自然回答。
在原有version:2动作之外，可输出以下version:3完整JSON：
{"version":3,"action":"answer","reply":"自然语言答复","payload":null} 用于一般解释、创意建议、澄清，不得没有数据库证据就声称执行成功；
{"version":3,"action":"household_query","reply":"","payload":{"resource":"history|items|metadata|reminders|lists|list_entries","text":"可选关键词","ids":[已知编号],"from":"可选YYYY-MM-DD","to":"可选YYYY-MM-DD","limit":100,"offset":0}} 用于查详情、操作记录、登记了吗等；
{"version":3,"action":"household_actions","reply":"","payload":{"operations":[{"resource":"items|metadata|reminders|lists|list_entries","action":"create|update|delete|archive|restore|consume|restock|complete|renew|reset","id":已有目标编号,"values":{实际业务字段}}]}} 用于业务操作预览，create不填id，其他动作必须来自下面的已知目标。含糊或同名先问清楚，不猜编号。
items字段与原新增字段一致；consume/restock的values={quantity:新增或消耗数量}；普通删除物品使用archive。可以restore归档物品。
需要永久删除、解绑设备、覆盖或回退家庭数据时，准备入口让用户在相应页面核对确认：
{"version":3,"action":"open_management","reply":"","payload":{"kind":"delete_item|remove_metadata|delete_reminder|delete_list|restore_backup|device_transfer|device_unbind|device_rollback","item_id":已知物品编号}}。仅 delete_item 可用 item_id，目标不明时先追问。不能声称已执行。
metadata使用kind/value/fields/custom_fields；reminders使用name/due_date/reminder_days/reminder_time/period_unit/period_interval/note，complete完成，renew使用values:{renew_date:日期}。新增待办只需name；用户没给可确定日期或提醒时刻就省略相应字段，不自动设置通知或重复。要设置重复或提醒时刻须有日期。用户要求清除日期时同时清除提醒时刻并改为不重复。lists使用name/kind(outing或outfit)/scene(travel/work/sport/custom)/note/entries；list_entries使用list_id(创建时必填)/item_id/title/quantity/checked/slot；勾选用update，重置清单用reset。
update只输出要改的字段，其他信息保留。衣物清单部位为upper/lower/shoes/accessory，不使用checked；出门清单不填slot。可在同一operations中执行多项已知目标操作。工具未执行前只能说待核对，不声称成功。
新增物品仍优先使用原add_items动作。分类：用户指定优先，否则自主判断；纸巾、普通暖宝宝通常归日用品。优先复用合适的已有分类，没有合适分类就声明metadata自动创建，不需追问是否允许建分类。未知购买日默认local_date，明确日期优先；其他未知有效期/数量不能编造。`

export function prepareAiDocument(document:AiImportDocument):AiImportDocument{
 const copy=JSON.parse(JSON.stringify(document)) as AiImportDocument
 const known=new Set(state.value.metadata.filter(m=>m.kind==='category').map(m=>m.value))
 const declared=new Set(copy.metadata.filter(m=>m.kind==='category').map(m=>String(m.value)))
 for(const item of copy.items){
  if(!item.purchased_date)item.purchased_date=today()
  const category=typeof item.category==='string'?item.category.trim():''
  if(category&&category!=='未分类'&&!known.has(category)&&!declared.has(category)){
   copy.metadata.push({kind:'category',value:category,fields:category==='衣物'?['purchase','price','season','daily_cost','brand','tags','state','note']:['食品','药品','日用品'].includes(category)?['expiry','purchase','shelf_life','price','brand','tags','state','note']:['purchase','price','brand','tags','state','note'],custom_fields:[]});declared.add(category)
  }
 }
 return copy
}
export function householdContext(){
 const s=state.value
 return {items:s.items.map(i=>({id:i.id,name:i.name,location:i.location,category:i.category,brand:i.brand,quantity:i.quantity,unit:i.unit,archived:!!i.archived_at})),metadata:s.metadata,reminders:s.reminders,lists:s.lists}
}
export function parseHouseholdIntent(protocol:AiProtocol,response:unknown):{action:'answer'|'household_query'|'household_actions'|'open_management';reply:string;payload:Record<string,unknown>|null}|null{
 const raw:unknown=JSON.parse(parseAiAnswer(protocol,response))
 if(!raw||typeof raw!=='object'||Array.isArray(raw))return null
 const r=raw as Record<string,unknown>;if(r.version!==3)return null
 if(!['answer','household_query','household_actions','open_management'].includes(String(r.action))||typeof r.reply!=='string'||Object.keys(r).some(k=>!['version','action','reply','payload'].includes(k)))throw new Error('AI 家庭工具回复格式不正确')
 if(r.action==='answer'){if(!r.reply.trim()||r.payload!==null)throw new Error('AI 回答为空');return {action:'answer',reply:r.reply,payload:null}}
 if(!r.payload||typeof r.payload!=='object'||Array.isArray(r.payload))throw new Error('AI 工具参数格式不正确')
 return {action:r.action as 'household_query'|'household_actions'|'open_management',reply:r.reply,payload:r.payload as Record<string,unknown>}
}
const managementPages={
 delete_item:{url:'/items?scope=archive',label:'打开物品与归档'},
 remove_metadata:{url:'/settings?section=storage',label:'打开收纳管理'},
 delete_reminder:{url:'/reminders',label:'打开待办'},
 delete_list:{url:'/lists',label:'打开清单'},
 restore_backup:{url:'/settings?section=data#backup-settings',label:'打开备份与恢复'},
 device_transfer:{url:'/settings?section=devices',label:'打开局域网传输'},
 device_unbind:{url:'/settings?section=devices',label:'打开设备解绑'},
 device_rollback:{url:'/settings?section=devices',label:'打开覆盖回退'},
} as const
export function managementPage(payload:unknown){
 if(!payload||typeof payload!=='object'||Array.isArray(payload))return
 const value=payload as Record<string,unknown>
 if(typeof value.kind!=='string'||!Object.hasOwn(managementPages,value.kind)||Object.keys(value).some(k=>k!=='kind'&&k!=='item_id'))return
 const kind=value.kind as keyof typeof managementPages
 if(value.item_id!==undefined){
  if(kind!=='delete_item'||typeof value.item_id!=='number'||!Number.isSafeInteger(value.item_id)||value.item_id<1)return
  const item=state.value.items.find(row=>row.id===value.item_id)
  if(item)return {url:'/items/'+item.id,label:'核对物品：'+item.name}
 }
 return managementPages[kind]
}
export function managementMessage(content?:string){
 try{return managementPage(JSON.parse(content??''))}catch{return undefined}
}
export function readHouseholdPlan(generation:string,payload:Record<string,unknown>):HouseholdPlan{
 const operations=payload.operations
 if(!Array.isArray(operations)||!operations.length||operations.length>100)throw new Error('一次操作需要1至100项')
 const context=householdContext()
 for(const op of operations){
  if(!op||typeof op!=='object'||!resources.includes(op.resource)||!['create','update','delete','archive','restore','consume','restock','complete','renew','reset'].includes(op.action)||Object.keys(op).some(k=>!['resource','action','id','values'].includes(k)))throw new Error('家庭操作格式不正确')
  const rows=op.resource==='list_entries'?state.value.lists.flatMap(l=>l.entries):context[op.resource as keyof typeof context]
  if(op.action!=='create'&&(!Number.isSafeInteger(op.id)||!rows?.some(r=>r.id===op.id)))throw new Error('操作目标不在当前家庭数据中，请重新查询')
  if(op.values!==undefined&&(!op.values||typeof op.values!=='object'||Array.isArray(op.values)))throw new Error('操作字段应为对象')
  if(op.resource==='items'&&op.action==='create')op.values={...op.values,purchased_date:op.values?.purchased_date||today()}
 }
 return {version:4,generation,operations:JSON.parse(JSON.stringify(operations))}
}
function validate<T extends {version:4;generation:string}>(raw:T,generation:string):T{if(raw?.version!==4||raw.generation!==generation)throw new Error('家庭操作结果不完整，请重新核对');return raw}
export async function previewHousehold(plan:HouseholdPlan){const v=validate(await api<HouseholdPreview>('/ai/household/preview','POST',plan),plan.generation);if(!Array.isArray(v.changes)||typeof v.hash!=='string'||typeof v.irreversible!=='boolean')throw new Error('家庭操作预览格式不正确');return v}
export async function commitHousehold(pending:HouseholdPending){return validate(await api<HouseholdReceipt>('/ai/household/commit','POST',{...pending.plan,request_id:pending.id,preview_hash:pending.preview?.hash,confirmed_delete:pending.preview?.irreversible===true&&pending.confirmed}),pending.plan.generation)}
export async function receiptHousehold(id:string,generation:string){const r=validate(await api<HouseholdReceipt>('/ai/household/'+encodeURIComponent(id)+'?generation='+generation),generation);if(r.request_id!==id||!['committed','undone'].includes(r.status)||!Array.isArray(r.changes)||!Array.isArray(r.operations)||typeof r.can_undo!=='boolean')throw new Error('数据库操作回执格式不正确');return r}
export async function undoHousehold(id:string,generation:string){return validate(await api<HouseholdReceipt>('/ai/household/'+encodeURIComponent(id)+'/undo','POST',{generation}),generation)}
export async function cancelHousehold(pending:HouseholdPending){return api<{cancelled:boolean;receipt?:HouseholdReceipt}>('/ai/household/'+encodeURIComponent(pending.id)+'/cancel','POST',{generation:pending.plan.generation})}
export async function queryHousehold(generation:string,payload:Record<string,unknown>){return validate(await api<{version:4;generation:string;resource:string;matched_count:number;rows:unknown[];history_note:string}>('/ai/household/query','POST',{...payload,generation}),generation)}
