import {AiError} from './errors'
import type {AiModel,AiProfile,AiProtocol,AiReasoning,AiVendor} from './types'

export function aiModelChoices(catalog:readonly AiModel[],current=''):AiModel[]{
 const items=current&&!catalog.some(model=>model.id===current)?[{id:current,name:current},...catalog]:catalog
 const names=new Map<string,number>()
 for(const model of items){const name=model.name.toLowerCase();names.set(name,(names.get(name)??0)+1)}
 return items.map(model=>(names.get(model.name.toLowerCase())??0)>1?{id:model.id,name:model.id}:model)
}

export const AI_MODELS_VERIFIED_AT='2026-11-06'
const OPENAI='https://developers.openai.com/api/docs/models/'
const QWEN='https://help.aliyun.com/zh/model-studio/deep-thinking'
const DEEPSEEK='https://api-docs.deepseek.com/guides/thinking_mode/'
interface ModelCapability {
 provider:AiVendor;id:string;protocols:AiProtocol[];off:boolean;on:boolean;efforts:string[];source:string
}
const openai=(id:string,off=true,efforts=['low','medium','high','xhigh','max']):ModelCapability=>({provider:'openai',id,off,on:false,efforts,protocols:['responses','chat_completions'],source:OPENAI+id})
export const AI_MODEL_CAPABILITIES:readonly ModelCapability[]=[
 openai('gpt-6-luna'),openai('gpt-6-sol'),openai('gpt-6.1-terra'),openai('gpt-6.1-sol',false),openai('gpt-6-astra',false),openai('gpt-5.5',true,['low','medium','high','xhigh']),
 ...['qwen-flash','qwen3.8-flash'].map(id=>({provider:'qwen' as const,id,off:true,on:true,efforts:[],protocols:['chat_completions'] as AiProtocol[],source:QWEN})),
 ...['deepseek-flash','deepseek-v4-pro'].map(id=>({provider:'deepseek' as const,id,off:true,on:true,efforts:['low','high','max'],protocols:['chat_completions'] as AiProtocol[],source:DEEPSEEK})),
]
export const AI_MODEL_RECOMMENDATIONS=[
 {provider:'qwen' as const,id:'qwen-flash',label:'千问 Flash',description:'日常登记和分类，推荐关闭思考。',source:QWEN},
 {provider:'qwen' as const,id:'qwen3.8-flash',label:'千问 3.8 Flash',description:'较新的 Flash 型号，需明确关闭默认思考。',source:QWEN},
 {provider:'deepseek' as const,id:'deepseek-flash',label:'DeepSeek Flash',description:'日常中文整理，需明确关闭默认思考。',source:DEEPSEEK},
 {provider:'openai' as const,id:'gpt-6-luna',label:'GPT-6 Luna',description:'高频整理任务，推荐关闭推理。',source:OPENAI+'gpt-6-luna'},
] as const
export function effectiveAiVendor(profile:Pick<AiProfile,'provider'|'capability_provider'>):AiVendor|null{
 return profile.provider==='custom'?profile.capability_provider??null:profile.provider
}
export function getAiModelCapability(profile:AiProfile):ModelCapability|undefined{
 const provider=effectiveAiVendor(profile)
 return AI_MODEL_CAPABILITIES.find(c=>c.provider===provider&&c.id===profile.model&&c.protocols.includes(profile.protocol))
}
export function normalizeAiReasoning(value:unknown,profile:AiProfile):AiReasoning{
 if(value===undefined)return {mode:'default'}
 if(!value||typeof value!=='object'||Array.isArray(value))throw new AiError('invalid_configuration')
 const raw=value as Record<string,unknown>
 if(Object.keys(raw).some(k=>!['mode','effort'].includes(k)))throw new AiError('invalid_configuration')
 const cap=getAiModelCapability(profile),mode=raw.mode
 if(mode==='default'&&!('effort' in raw))return {mode:'default'}
 if(mode==='off'&&cap?.off&&!('effort' in raw))return {mode:'off'}
 if(mode==='on'&&cap?.on&&!('effort' in raw))return {mode:'on'}
 if(mode==='effort'&&typeof raw.effort==='string'&&cap?.efforts.includes(raw.effort))return {mode:'effort',effort:raw.effort}
 throw new AiError('invalid_configuration','此模型不支持所选思考设置，请重新选择。')
}
export function aiReasoningOptions(profile:AiProfile):Array<{value:string;label:string}>{
 const cap=getAiModelCapability(profile),options=[{value:'default',label:'服务默认'}]
 if(cap?.off)options.push({value:'off',label:'关闭思考（优先速度）'})
 if(cap?.on)options.push({value:'on',label:'开启思考'})
 const labels:Record<string,string>={low:'低',medium:'中',high:'高',xhigh:'很高',max:'最高'}
 for(const effort of cap?.efforts??[])options.push({value:'effort:'+effort,label:'推理强度：'+labels[effort]})
 return options
}
export function aiReasoningLabel(profile:AiProfile):string {
 const reasoning=profile.reasoning
 if(!reasoning||reasoning.mode==='default')return ''
 const value=reasoning.mode==='effort'?'effort:'+reasoning.effort:reasoning.mode
 return aiReasoningOptions(profile).find(option=>option.value===value)?.label.replace('推理强度：','')??''
}
export function aiReasoningParameters(profile:AiProfile):Record<string,unknown>{
 const reasoning=normalizeAiReasoning(profile.reasoning,profile)
 if(reasoning.mode==='default')return {}
 const vendor=effectiveAiVendor(profile)
 if(vendor==='qwen')return {enable_thinking:reasoning.mode==='on'}
 if(vendor==='deepseek')return {...(reasoning.mode==='effort'?{reasoning_effort:reasoning.effort}:{}),thinking:{type:reasoning.mode==='off'?'disabled':'enabled'}}
 const effort=reasoning.mode==='off'?'none':reasoning.effort
 return profile.protocol==='responses'?{reasoning:{effort}}:{reasoning_effort:effort}
}
export function aiUsesJsonMode(profile:AiProfile):boolean{
 if(profile.protocol==='anthropic_messages')return false
 if(profile.compatibility_mode)return false
 // A conservative local policy for Qwen thinking; the prompt and local validator still require JSON.
 if(getAiModelCapability(profile)?.provider==='qwen'){
  const mode=profile.reasoning?.mode??'default'
  if(mode==='on'||(mode==='default'&&profile.model==='qwen3.8-flash'))return false
 }
 return true
}
