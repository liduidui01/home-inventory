import {AiError} from './errors'
import {normalizeAiReasoning} from './models'
import type {AiConfig,AiConfigWrite,AiModel,AiProfile,AiProfileDraft,AiProvider} from './types'
export const AI_PRESETS={
 openai:{label:'OpenAI',base_url:'https://api.openai.com/v1',protocol:'responses'},
 deepseek:{label:'DeepSeek',base_url:'https://api.deepseek.com',protocol:'chat_completions'},
 qwen:{label:'千问（百炼）',base_url:'',protocol:'chat_completions'},
 custom:{label:'自定义中转站',base_url:'',protocol:'responses'},
} as const
const object=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function fail(message:string):never{throw new AiError('invalid_configuration',message)}
function text(value:unknown,label:string,max:number,empty=false):string{
 if(typeof value!=='string'||value.trim().length>max||/[\u0000-\u001f\u007f-\u009f]/u.test(value))return fail(label+'格式不正确。')
 const result=value.trim();if(!empty&&!result)return fail('请填写'+label+'。');return result
}
export function normalizeAiBaseUrl(value:string):string{
 const raw=value.trim();if(!raw||/\s/u.test(raw))return fail('请填写有效的 HTTPS 基础地址。')
 let url:URL;try{url=new URL(raw)}catch{return fail('请填写有效的 HTTPS 基础地址。')}
 if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash)return fail('基础地址须使用 HTTPS，且不能包含账号、密码、查询参数或片段。')
 const path=url.pathname.replace(/\/+$/u,'')
 if(/\/(responses|chat\/completions|models)$/iu.test(path))return fail('请填写 API 基础地址，不包含 responses、chat/completions 或 models。')
 return url.origin+path
}
export function normalizeAiProfile(value:unknown):AiProfile{
 if(!object(value)||'api_key' in value||'key_action' in value)throw new AiError('invalid_native_response')
 if(!['openai','deepseek','qwen','custom'].includes(String(value.provider))||!['responses','chat_completions'].includes(String(value.protocol))||typeof value.has_key!=='boolean'||typeof value.compatibility_mode!=='boolean')throw new AiError('invalid_native_response')
 if(typeof value.model!=='string'||value.model!==value.model.trim())return fail('模型编号首尾不能包含空白，请核对后重新填写。')
 const id=text(value.id,'连接编号',80);if(!/^[a-zA-Z0-9_-]+$/u.test(id))return fail('连接编号格式不正确。')
 const capability_provider=value.capability_provider??null
 if(capability_provider!==null&&(!['openai','qwen','deepseek'].includes(String(capability_provider))||value.provider!=='custom'))throw new AiError('invalid_native_response')
 if(value.provider==='qwen'&&value.protocol!=='chat_completions')return fail('千问预设使用 Chat Completions 接口。')
 const profile:AiProfile={id,name:text(value.name,'连接名称',80),provider:value.provider as AiProfile['provider'],protocol:value.protocol as AiProfile['protocol'],base_url:normalizeAiBaseUrl(text(value.base_url,'服务地址',2048)),model:text(value.model,'模型编号',200,true),compatibility_mode:value.compatibility_mode,has_key:value.has_key,capability_provider:capability_provider as AiProfile['capability_provider']}
 profile.reasoning=normalizeAiReasoning(value.reasoning,profile)
 profile.model_catalog=value.model_catalog===undefined?[]:normalizeAiModelCatalog(value.model_catalog)
 const stamp=value.models_fetched_at??null
 if(stamp!==null&&(typeof stamp!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/u.test(stamp)||!Number.isFinite(Date.parse(stamp))||new Date(stamp).toISOString()!==stamp.replace(/Z$/u,stamp.includes('.')?'Z':'.000Z')))throw new AiError('invalid_native_response')
 profile.models_fetched_at=stamp===null?null:new Date(stamp as string).toISOString()
 return profile
}
export function normalizeAiConfig(value:unknown):AiConfig{
 if(!object(value)||'api_key' in value||![1,2].includes(value.version as number)||!Array.isArray(value.profiles)||value.profiles.length>50)throw new AiError('invalid_native_response')
 const profiles=value.profiles.map(normalizeAiProfile),ids=new Set(profiles.map(p=>p.id))
 if(ids.size!==profiles.length||!(value.active_profile_id===null?profiles.length===0:typeof value.active_profile_id==='string'&&ids.has(value.active_profile_id)))throw new AiError('invalid_native_response')
 return {version:value.version as 1|2,active_profile_id:value.active_profile_id as string|null,profiles}
}
export function createAiProfile(provider:AiProvider='openai'):AiProfileDraft{
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 const preset=AI_PRESETS[provider]
 return {id:'ai_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join(''),name:preset.label+' 连接',provider,protocol:preset.protocol,base_url:preset.base_url,model:'',compatibility_mode:false,has_key:false,key_action:'replace',api_key:'',reasoning:{mode:'default'},capability_provider:null,model_catalog:[],models_fetched_at:null}
}
export function draftAiProfile(profile:AiProfile):AiProfileDraft{return {...profile,reasoning:profile.reasoning?{...profile.reasoning}:{mode:'default'},model_catalog:(profile.model_catalog??[]).map(m=>({...m})),key_action:'keep',api_key:''}}
export function prepareAiConfig(profiles:AiProfileDraft[],activeProfileId:string|null,version:1|2=2):AiConfigWrite{
 const normalized=profiles.map((draft,index)=>{
  let profile:AiProfile
  try{const {api_key:_secret,key_action:_action,...publicFields}=draft;profile=normalizeAiProfile(publicFields)}catch(e){throw new AiError('invalid_configuration',`第 ${index+1} 个连接：${e instanceof AiError?e.message:'配置格式不正确。'}`)}
  const {has_key:_hasKey,...allFields}=profile
  const {reasoning:_reasoning,capability_provider:_provider,model_catalog:_models,models_fetched_at:_date,...legacy}=allFields
  if(version===1&&profile.provider==='qwen')return fail('请更新本机 AI 组件后使用千问预设。')
  const fields=version===2?allFields:legacy
  if(!['keep','replace','clear'].includes(draft.key_action))return fail('请选择密钥处理方式。')
  if(draft.key_action!=='replace')return {...fields,key_action:draft.key_action}
  const secret=draft.api_key.trim()
  if(!secret||secret.length>8192||/[\s\u0000-\u001f\u007f-\u009f]/u.test(secret))return fail('替换密钥时请填写完整密钥，不包含空格或 Bearer 前缀。')
  return {...fields,key_action:draft.key_action,api_key:secret}
 })
 const ids=new Set(normalized.map(p=>p.id))
 if(normalized.length>50||ids.size!==normalized.length||!(activeProfileId===null?normalized.length===0:ids.has(activeProfileId)))return fail('请选择一个有效的当前连接。')
 return {version,active_profile_id:activeProfileId,profiles:normalized}
}
export function normalizeAiModelCatalog(value:unknown):AiModel[]{
 if(!Array.isArray(value)||value.length>10000)throw new AiError('invalid_native_response')
 const models:AiModel[]=[],seen=new Set<string>()
 for(const entry of value){
  if(!object(entry)||Object.keys(entry).some(k=>!['id','name'].includes(k)))throw new AiError('invalid_native_response')
  const id=text(entry.id,'模型编号',200),name=text(entry.name,'模型名称',200)
  if(id!==entry.id)throw new AiError('invalid_native_response')
  if(!seen.has(id)){models.push({id,name});seen.add(id)}
 }
 return models
}
export function parseAiModels(value:unknown):AiModel[]{
 if(!object(value)||!Array.isArray(value.data)||value.data.length>10000)throw new AiError('invalid_response','服务返回的模型列表格式不正确，可手动填写模型编号。')
 const seen=new Set<string>(),models:AiModel[]=[]
 for(const entry of value.data){
  if(!object(entry)||typeof entry.id!=='string'||!entry.id.trim()||entry.id!==entry.id.trim()||entry.id.length>200||/[\u0000-\u001f\u007f-\u009f]/u.test(entry.id))throw new AiError('invalid_response','服务返回的模型列表格式不正确，可手动填写模型编号。')
  if(seen.has(entry.id))continue;seen.add(entry.id)
  models.push({id:entry.id,name:typeof entry.name==='string'&&entry.name.trim()&&entry.name.length<=200&&!/[\u0000-\u001f\u007f-\u009f]/u.test(entry.name)?entry.name.trim():entry.id})
 }
 return models
}
