import {readAiTiming} from './events'
import type {AiPurpose,AiRequestTiming} from './types'

export interface AiRequestMetric {
 request_id:string;profile_id:string;model:string;purpose:AiPurpose
 terminal:'complete'|'error'|'cancelled';timing:AiRequestTiming|null;bridge_ms:number;firstVisibleMs:number|null
}
// Volatile, bounded diagnostics only. Never hand a profile, prompt or response to this store.
const metrics:AiRequestMetric[]=[]
const duration=(value:number)=>Number.isFinite(value)&&value>=0?value:0
export function recordAiMetric(value:AiRequestMetric):void{
 const metric:AiRequestMetric={request_id:value.request_id,profile_id:value.profile_id,model:value.model,purpose:value.purpose,terminal:value.terminal,timing:value.timing?readAiTiming(value.timing):null,bridge_ms:duration(value.bridge_ms),firstVisibleMs:value.purpose==='intent'||value.firstVisibleMs===null?null:duration(value.firstVisibleMs)}
 metrics.push(metric)
 if(metrics.length>32)metrics.splice(0,metrics.length-32)
}
export function markAiMetricVisible(requestId:string,elapsed:number):void{
 const metric=metrics.find(value=>value.request_id===requestId)
 if(metric&&metric.purpose==='answer'&&metric.firstVisibleMs===null)metric.firstVisibleMs=duration(elapsed)
}
export function readAiMetrics():AiRequestMetric[]{return metrics.map(value=>({...value,timing:value.timing?{...value.timing}:null}))}
