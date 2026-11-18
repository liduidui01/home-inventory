export type AiErrorCode='unavailable'|'unsupported'|'stream_unsupported'|'invalid_configuration'|'invalid_native_response'|'invalid_response'|'cancelled'|'unauthorized'|'rate_limited'|'model_not_found'|'endpoint_or_model_not_found'|'network_error'|'storage_error'|'request_failed'|'busy'|'provider_rejected_request'|'quota_exceeded'|'provider_unavailable'
const messages:Record<AiErrorCode,string>={
 unavailable:'此设备的内置 AI 连接暂不可用，物品管理和文件导入可继续使用。',
 unsupported:'当前 AI 组件不支持这项操作。',
 stream_unsupported:'此服务未提供可用的流式回复。可在连接设置中开启简化兼容模式，再手动重试。',
 invalid_configuration:'请检查 AI 连接配置。',
 invalid_native_response:'本机 AI 组件返回的格式不正确，请重新打开应用后重试。',
 invalid_response:'AI 返回的内容不完整或格式不正确，请重试；尚未登记物品。',
 cancelled:'已停止本次 AI 请求。',
 unauthorized:'密钥无效或没有访问权限，请检查连接配置。',
 rate_limited:'服务暂时限流或额度不足，请检查服务账户后手动重试。',
 quota_exceeded:'服务账户的用量不足，请检查余额或套餐。',
 provider_rejected_request:'服务拒绝了这次请求。请核对接口类型、密钥分组和所选模型，可先用「服务默认」推理强度重试。',
 provider_unavailable:'AI 服务暂时无法处理请求，请稍后重试。',
 model_not_found:'当前服务无法使用这个模型，请检查模型编号。',
 endpoint_or_model_not_found:'服务未找到接口或模型。请核对最终请求地址、接口类型、模型编号和令牌分组。',
 network_error:'无法连接 AI 服务，请检查网络和服务地址后重试。',
 storage_error:'本机 AI 配置保存失败，请重试。',
 request_failed:'AI 组件操作失败，请检查连接后重试。',
 busy:'另一个 AI 请求正在处理，请稍候或先停止该请求。',
}
export class AiError extends Error {
 constructor(public readonly code:AiErrorCode,message=messages[code]){super(message);this.name='AiError'}
}
/** Never display arbitrary native/HTTP exception text: it can echo credentials. */
export function aiMessage(error:unknown):string{return error instanceof AiError?error.message:messages.request_failed}
export function aiNativeError(code:unknown):AiError{
 return new AiError(typeof code==='string'&&Object.prototype.hasOwnProperty.call(messages,code)?code as AiErrorCode:'request_failed')
}
