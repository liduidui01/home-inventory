export type AiProvider='openai'|'deepseek'|'custom'
export type AiProtocol='responses'|'chat_completions'
export type AiMode='daily'|'setup'
export type AiKeyAction='keep'|'replace'|'clear'
export type AiAction='capabilities'|'config.get'|'config.save'|'models.list'|'chat.generate'|'chat.cancel'|'history.load'|'history.save'|'history.clear'
export interface AiProfile {
 id:string;name:string;provider:AiProvider;protocol:AiProtocol;base_url:string;model:string;compatibility_mode:boolean;has_key:boolean
}
export interface AiProfileDraft extends AiProfile {key_action:AiKeyAction;api_key:string}
export interface AiConfig {version:1;active_profile_id:string|null;profiles:AiProfile[]}
export interface AiProfileWrite extends Omit<AiProfile,'has_key'> {key_action:AiKeyAction;api_key?:string}
export interface AiConfigWrite {version:1;active_profile_id:string|null;profiles:AiProfileWrite[]}
export interface AiModel {id:string;name:string}
export interface AiCapabilities {version:1;actions:AiAction[]}
export interface AiSupport {available:boolean;platform:'browser'|'windows'|'android';message:string;capabilities:AiCapabilities|null}
export interface AiRawResponse {response:unknown}
export interface AiMessage {role:'user'|'assistant';content:string}
export interface AiOrganizerContext {
 mode:AiMode;local_date:string;locations:string[];units:string[]
 categories:Array<{value:string;fields:string[];custom_fields:Array<{key:string;label:string;type:'text'|'number'|'date'}>}>
}
export interface AiHttpRequest {path:'/responses'|'/chat/completions';body:Record<string,unknown>}
export interface AiGenerateCommand {profile_id:string;request_id:string;request:AiHttpRequest}
export interface AiGenerateResponse extends AiRawResponse {request_id:string}
export interface AiImportDocument {
 format:'household-import';version:1;metadata:Record<string,unknown>[];items:Array<Record<string,unknown>&{name:string;quantity:number}>
}
export interface AiDraft {version:1;action:'ask'|'add_items'|'setup_draft';reply:string;document:AiImportDocument|null}
