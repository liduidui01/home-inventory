import { computed, ref } from 'vue'
import type { State } from './types'
export const state=ref<State>({items:[],metadata:[],reminders:[],lists:[],members:[],current_member_id:1,family_name:'我的家',reminder_days:7,demo:false})
export const loading=ref(true), loadError=ref('')
export async function api<T=Record<string,unknown>>(path:string,method='GET',body?:unknown):Promise<T>{
  const response=await fetch('/api/v1'+path,{method,credentials:'same-origin',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)})
  const data=await response.json().catch(()=>({error:'服务返回了无法识别的内容'}))
  if(!response.ok)throw new Error(data.error||'操作失败，请重试')
  return data
}
let version=0
export async function load(){const token=++version;loadError.value='';try{const data=await api<State>('/state');if(token===version)state.value=data}catch(e){if(token===version)loadError.value=String(e instanceof Error?e.message:e)}finally{if(token===version)loading.value=false}}
export const currentMember=computed(()=>state.value.members.find(m=>m.id===state.value.current_member_id)?.name||'我')
export const messageOf=(e:unknown)=>e instanceof Error?e.message:'操作失败'
export function download(content:string,name:string,type='application/json'){const url=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
export function daysText(days:number|null){return days===null?'无到期日':days<0?`已过期 ${-days} 天`:days===0?'今天到期':`还有 ${days} 天`}
export const dateText=(date:string|null)=>date||'未填写'
export const today=()=>new Date().toLocaleDateString('sv-SE')
