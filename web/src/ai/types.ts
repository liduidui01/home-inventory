export type AiVendor='openai'|'deepseek'|'qwen'
export type AiProvider=AiVendor|'custom'
export interface AiReasoning {mode:'default'|'off'|'on'|'effort';effort?:string}
export type AiProtocol='responses'|'chat_completions'|'anthropic_messages'
export type AiAuthType='bearer'|'x_api_key'
export type AiCatalogMode='standard'|'codex'
export type AiPurpose='intent'|'answer'
export interface AiRequestTiming {total_ms:number;headers_ms:number|null;first_body_ms:number|null;first_text_ms:number|null;request_bytes:number;response_bytes:number}
export type AiStreamEvent={request_id:string;seq:number}&(
 {type:'start';data:{purpose:AiPurpose}}|{type:'delta';data:{text:string}}|
 {type:'complete';data:{text:string;timing:AiRequestTiming}}|
 {type:'error'|'cancelled';data:{code:string;timing?:AiRequestTiming}})
export type AiMode='daily'|'setup'|'organize'
export type AiKeyAction='keep'|'replace'|'clear'
export type AiAction='capabilities'|'config.get'|'config.save'|'config.select'|'models.list'|'chat.generate'|'chat.cancel'|'history.load'|'history.save'|'history.clear'|'state.load'|'state.save'
export interface AiProfile {
 id:string;name:string;provider:AiProvider;protocol:AiProtocol;base_url:string;model:string;compatibility_mode:boolean;has_key:boolean
 reasoning?:AiReasoning;capability_provider?:AiVendor|null;model_catalog?:AiModel[];models_fetched_at?:string|null
 auth_type?:AiAuthType;model_catalog_mode?:AiCatalogMode
}
export interface AiProfileDraft extends AiProfile {key_action:AiKeyAction;api_key:string}
export interface AiConfig {version:1|2|3;active_profile_id:string|null;profiles:AiProfile[]}
export interface AiProfileWrite extends Omit<AiProfile,'has_key'> {key_action:AiKeyAction;api_key?:string}
export interface AiConfigWrite {version:1|2|3;active_profile_id:string|null;profiles:AiProfileWrite[]}
export interface AiModel {id:string;name:string}
export interface AiCapabilities {version:1|2;actions:AiAction[];features?:string[];stream_events?:string[]}
export interface AiSupport {available:boolean;platform:'browser'|'windows'|'android';message:string;capabilities:AiCapabilities|null}
export interface AiRawResponse {response:unknown}
export interface AiMessage {role:'user'|'assistant';content:string}
export interface AiOrganizerContext {
 mode:AiMode;local_date:string;locations:string[];units:string[];preferences?:string
 categories:Array<{value:string;fields:string[];custom_fields:Array<{key:string;label:string;type:'text'|'number'|'date'}>}>
}
export interface AiHttpRequest {path:'/responses'|'/chat/completions'|'/messages';body:Record<string,unknown>}
export interface AiGenerateCommand {profile_id:string;request_id:string;purpose?:AiPurpose;request:AiHttpRequest}
export interface AiGenerateResponse extends AiRawResponse {request_id:string;timing?:AiRequestTiming;text?:string;usage?:unknown}
export interface AiImportDocument {
 format:'household-import';version:1;metadata:Record<string,unknown>[];items:Array<Record<string,unknown>&{name:string;quantity:number}>
 reminders?:Array<Record<string,unknown>&{name:string;due_date?:string}>
 lists?:Array<Record<string,unknown>&{name:string;entries?:Record<string,unknown>[]}>
}
export interface AiDraft {version:1;action:'ask'|'add_items'|'setup_draft'|'organize_draft';reply:string;document:AiImportDocument|null;excluded?:Array<{name:string;reason:string}>}
