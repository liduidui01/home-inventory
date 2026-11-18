import {AiError} from './errors'
import {normalizeAiReasoning} from './models'
import type {AiConfig,AiConfigWrite,AiModel,AiProfile,AiProfileDraft,AiProvider,AiProtocol} from './types'
export const AI_PRESETS={
 openai:{label:'OpenAI 官方',base_url:'https://api.openai.com/v1',protocol:'responses'},
 deepseek:{label:'DeepSeek 官方',base_url:'https://api.deepseek.com',protocol:'chat_completions'},
 qwen:{label:'千问（百炼）',base_url:'',protocol:'chat_completions'},
 custom:{label:'自定义中转站',base_url:'',protocol:'responses'},
} as const
export const AI_PROTOCOL_LABELS={responses:'Responses',chat_completions:'Chat Completions',anthropic_messages:'Anthropic Messages'} as const
const HX_BASE_URL='https://ai.maok.shop/v1'
export const AI_RELAY_PRESETS=[
 {id:'hx-chat',label:'HX',base_url:HX_BASE_URL,protocol:'chat_completions',hint:'使用 HX 的 GPT 密钥，采用 Chat Completions。',source:'https://ai.maok.shop/keys',model_catalog_mode:'standard'},
 {id:'gptch-gpt',label:'Cherry',base_url:'https://gptch.cloud/v1',protocol:'responses',hint:'使用 Cherry 的 GPT / Codex 分组密钥。',source:'https://does.gptch.cloud/cherry.html',model_catalog_mode:'standard'},
 {id:'gptch-deepseek',label:'Cherry · DeepSeek',base_url:'https://gptch.cloud/v1',protocol:'chat_completions',hint:'使用 Cherry 的 DeepSeek 分组密钥。',source:'https://gptch.cloud/docs/',model_catalog_mode:'standard'},
 {id:'hx-gpt',label:'HX · Codex',base_url:HX_BASE_URL,protocol:'responses',hint:'使用明确开放 Codex Responses 的 HX 密钥。',source:'https://ai.maok.shop/keys',model_catalog_mode:'codex'},
 {id:'gptch-claude',label:'GPTCH · Claude',base_url:'https://gptch.cloud/v1',protocol:'anthropic_messages',hint:'使用 Claude 分组令牌，不能与 GPT 专用令牌混用。',source:'https://does.gptch.cloud/cherry.html',model_catalog_mode:'standard'},
 {id:'hx-claude',label:'HX · Claude',base_url:'https://ai.maok.shop/v1',protocol:'anthropic_messages',hint:'使用 Claude 分组令牌；以“使用”窗口显示的地址为准。',source:'https://ai.maok.shop/keys',model_catalog_mode:'standard'},
 {id:'hx-antigravity',label:'HX · Antigravity Claude',base_url:'https://ai.maok.shop/antigravity/v1',protocol:'anthropic_messages',hint:'仅用于明确开放 Antigravity Claude 的分组，保留专用路径。',source:'https://ai.maok.shop/keys',model_catalog_mode:'standard'},
] as const
type ConnectionAddress=Pick<AiProfile,'provider'|'base_url'|'protocol'|'auth_type'>
function isHxGpt(profile:ConnectionAddress):boolean{
 return profile.base_url===HX_BASE_URL&&(profile.provider==='custom'||profile.provider==='openai')&&
  (profile.auth_type??'bearer')==='bearer'&&(profile.protocol==='responses'||profile.protocol==='chat_completions')
}
export function canKeepAiKey(previous:ConnectionAddress,next:ConnectionAddress):boolean{
 return previous.base_url===next.base_url&&(previous.auth_type??'bearer')===(next.auth_type??'bearer')&&
  (previous.protocol===next.protocol||isHxGpt(previous)&&isHxGpt(next))
}
export function inferredRelayPreset(profile:Pick<AiProfile,'base_url'|'protocol'|'auth_type'|'model_catalog_mode'>){
 if((profile.auth_type??'bearer')!=='bearer')return
 return AI_RELAY_PRESETS.find(p=>p.base_url===profile.base_url&&p.protocol===profile.protocol&&
  (p.id==='hx-gpt'||p.id==='hx-chat'||p.model_catalog_mode===(profile.model_catalog_mode??'standard')))
}

export function fixedAiConnectionNames(profiles:readonly AiProfile[]):Map<string,'Cherry'|'HX'>{
 const fixed=new Map<string,'Cherry'|'HX'>()
 for(const [id,preset,name] of [['builtin_cherry','gptch-deepseek','Cherry'],['builtin_hx','hx-chat','HX']] as const){
  // Upgrades can retain the profile that was saved before the built-in IDs existed.
  const matches=profiles.filter(profile=>inferredRelayPreset(profile)?.id===preset)
  const profile=matches.find(value=>value.id===id)??matches[0]
  if(profile)fixed.set(profile.id,name)
 }
 return fixed
}
export function preferredInitialModel(profile:AiProfile,models:AiModel[]):string|undefined{
 if(profile.model)return
 if(isHxGpt(profile))return models.find(model=>model.id==='gpt-6.1-sol')?.id
 if(profile.provider==='custom'&&inferredRelayPreset(profile)?.id==='gptch-deepseek'){
  const matches=models.filter(model=>/(?:^|\/)deepseek(?:[-.:/]|$)/iu.test(model.id))
  if(matches.length===1)return matches[0]?.id
 }
}
export function aiRequestUrl(profile:Pick<AiProfile,'base_url'|'protocol'>):string{
 return normalizeAiBaseUrl(profile.base_url)+({responses:'/responses',chat_completions:'/chat/completions',anthropic_messages:'/messages'}[profile.protocol])
}
/** Suggestions are displayed for confirmation; custom prefixes are never guessed. */
export function suggestAiBaseUrl(value:string,protocol:AiProtocol):{base_url:string;protocol:AiProtocol;reason:string}|null{
 let url:URL;try{url=new URL(value.trim())}catch{return null}
 if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash)return null
 const path=url.pathname.replace(/\/+$/u,''),match=path.match(/\/(responses|chat\/completions|messages|models)$/iu)
 if(match){const found=match[1]!.toLowerCase(),kind=found==='messages'?'anthropic_messages':found==='chat/completions'?'chat_completions':found==='responses'?'responses':protocol;return {base_url:url.origin+path.slice(0,-match[0].length),protocol:kind,reason:found==='models'?'这是模型目录端点。应用会分别补全模型与生成路径。':'这是完整接口端点。应用只保存它前面的 API 前缀，并选择对应接口。'}}
 if(!path&&['gptch.cloud','ai.maok.shop'].includes(url.hostname))return {base_url:url.origin+'/v1',protocol,reason:'此站点的标准文字接口需要 /v1 前缀。'}
 return null
}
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
 if(url.hostname==='does.gptch.cloud'||(url.hostname==='ai.maok.shop'&&path==='/home'))return fail('这是网站或文档页面，请从接入教程复制 API 地址，或选择对应站点预设。')
 if(/\/(responses|chat\/completions|messages|models)$/iu.test(path))return fail('请填写 API 前缀，不包含 responses、chat/completions、messages 或 models；可使用下方的地址修正建议。')
 return url.origin+path
}
export function normalizeAiProfile(value:unknown):AiProfile{
 if(!object(value)||'api_key' in value||'key_action' in value)throw new AiError('invalid_native_response')
 if(!['openai','deepseek','qwen','custom'].includes(String(value.provider))||!['responses','chat_completions','anthropic_messages'].includes(String(value.protocol))||typeof value.has_key!=='boolean'||typeof value.compatibility_mode!=='boolean')throw new AiError('invalid_native_response')
 if(typeof value.model!=='string'||value.model!==value.model.trim())return fail('模型编号首尾不能包含空白，请核对后重新填写。')
 const id=text(value.id,'连接编号',80);if(!/^[a-zA-Z0-9_-]+$/u.test(id))return fail('连接编号格式不正确。')
 const base_url=normalizeAiBaseUrl(text(value.base_url,'服务地址',2048))
 const relayOpenAi=value.provider==='custom'&&(value.auth_type??'bearer')==='bearer'&&
  (base_url===HX_BASE_URL&&(value.protocol==='responses'||value.protocol==='chat_completions')||
   base_url==='https://gptch.cloud/v1'&&value.protocol==='responses')
 const capability_provider=value.capability_provider??(relayOpenAi?'openai':null)
 if(capability_provider!==null&&(!['openai','qwen','deepseek'].includes(String(capability_provider))||value.provider!=='custom'))throw new AiError('invalid_native_response')
 if(value.provider==='qwen'&&value.protocol!=='chat_completions')return fail('千问预设使用 Chat Completions 接口。')
 const profile:AiProfile={id,name:text(value.name,'连接名称',80),provider:value.provider as AiProfile['provider'],protocol:value.protocol as AiProfile['protocol'],base_url,model:text(value.model,'模型编号',200,true),compatibility_mode:value.compatibility_mode,has_key:value.has_key,capability_provider:capability_provider as AiProfile['capability_provider']}
 if(value.auth_type!==undefined){if(!['bearer','x_api_key'].includes(String(value.auth_type))||(value.auth_type==='x_api_key'&&profile.protocol!=='anthropic_messages'))return fail('x-api-key 鉴权只用于 Anthropic Messages。');profile.auth_type=value.auth_type as AiProfile['auth_type']}
 if(value.model_catalog_mode!==undefined){if(!['standard','codex'].includes(String(value.model_catalog_mode)))return fail('请选择有效的模型目录格式。');profile.model_catalog_mode=value.model_catalog_mode as AiProfile['model_catalog_mode']}
 profile.reasoning=normalizeAiReasoning(value.reasoning,profile)
 profile.model_catalog=value.model_catalog===undefined?[]:normalizeAiModelCatalog(value.model_catalog)
 const stamp=value.models_fetched_at??null
 if(stamp!==null&&(typeof stamp!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/u.test(stamp)||!Number.isFinite(Date.parse(stamp))||new Date(stamp).toISOString()!==stamp.replace(/Z$/u,stamp.includes('.')?'Z':'.000Z')))throw new AiError('invalid_native_response')
 profile.models_fetched_at=stamp===null?null:new Date(stamp as string).toISOString()
 return profile
}
export function normalizeAiConfig(value:unknown):AiConfig{
 if(!object(value)||'api_key' in value||![1,2,3].includes(value.version as number)||!Array.isArray(value.profiles)||value.profiles.length>50)throw new AiError('invalid_native_response')
 if(value.version===3&&value.profiles.some(p=>!object(p)||p.auth_type===undefined||p.model_catalog_mode===undefined))throw new AiError('invalid_native_response')
 const profiles=value.profiles.map(normalizeAiProfile),ids=new Set(profiles.map(p=>p.id))
 if(ids.size!==profiles.length||!(value.active_profile_id===null?profiles.length===0:typeof value.active_profile_id==='string'&&ids.has(value.active_profile_id)))throw new AiError('invalid_native_response')
 return {version:value.version as 1|2|3,active_profile_id:value.active_profile_id as string|null,profiles}
}
export function createAiProfile(provider:AiProvider='openai'):AiProfileDraft{
 const bytes=new Uint8Array(16);crypto.getRandomValues(bytes)
 const preset=AI_PRESETS[provider]
 return {id:'ai_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join(''),name:preset.label+' 连接',provider,protocol:preset.protocol,base_url:preset.base_url,model:'',compatibility_mode:false,has_key:false,key_action:'replace',api_key:'',reasoning:{mode:'default'},capability_provider:null,model_catalog:[],models_fetched_at:null}
}
export function draftAiProfile(profile:AiProfile):AiProfileDraft{return {...profile,reasoning:profile.reasoning?{...profile.reasoning}:{mode:'default'},model_catalog:(profile.model_catalog??[]).map(m=>({...m})),key_action:'keep',api_key:''}}
export function prepareAiConfig(profiles:AiProfileDraft[],activeProfileId:string|null,version:1|2|3=2):AiConfigWrite{
 const normalized=profiles.map((draft,index)=>{
  let profile:AiProfile
  try{const {api_key:_secret,key_action:_action,...publicFields}=draft;profile=normalizeAiProfile(publicFields)}catch(e){throw new AiError('invalid_configuration',`第 ${index+1} 个连接：${e instanceof AiError?e.message:'配置格式不正确。'}`)}
  const {has_key:_hasKey,...allFields}=profile
  const {auth_type:_auth,model_catalog_mode:_catalog,...v2}=allFields
  const {reasoning:_reasoning,capability_provider:_provider,model_catalog:_models,models_fetched_at:_date,...legacy}=v2
  if(version===1&&profile.provider==='qwen')return fail('请更新本机 AI 组件后使用千问预设。')
  if(version<3&&(profile.protocol==='anthropic_messages'||(profile.auth_type??'bearer')!=='bearer'||(profile.model_catalog_mode??'standard')!=='standard'))return fail('请更新安装版后使用这些中转接入功能。')
  const fields=version===3?{...allFields,auth_type:profile.auth_type??'bearer',model_catalog_mode:profile.model_catalog_mode??'standard'}:version===2?v2:legacy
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
 if(!object(value))throw new AiError('invalid_response','服务返回的模型列表格式不正确，可手动填写模型编号。')
 const codex=!('data' in value),data=codex?value.models:value.data
 if(!Array.isArray(data)||data.length>10000)throw new AiError('invalid_response','服务返回的模型列表格式不正确，可手动填写模型编号。')
 const seen=new Set<string>(),models:AiModel[]=[]
 for(const entry of data){
  const id=object(entry)?codex?entry.slug??entry.id:entry.id:undefined
  if(!object(entry)||typeof id!=='string'||!id.trim()||id!==id.trim()||id.length>200||/[\u0000-\u001f\u007f-\u009f]/u.test(id))throw new AiError('invalid_response','服务返回的模型列表格式不正确，可手动填写模型编号。')
  if(seen.has(id))continue;seen.add(id)
  const name=entry.name??entry.display_name
  models.push({id,name:typeof name==='string'&&name.trim()&&name.length<=200&&!/[\u0000-\u001f\u007f-\u009f]/u.test(name)?name.trim():id})
 }
 return models
}
