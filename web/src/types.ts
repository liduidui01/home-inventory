export const fieldLabels: Record<string,string> = { expiry:'到期日期',purchase:'购买时间',shelf_life:'保质期天数',price:'购买总价',season:'使用季节',daily_cost:'日均成本',brand:'品牌',tags:'标签',state:'状态',note:'备注' }
export const metadataLabels: Record<string,string> = { location:'位置',category:'分类',state:'状态',tag:'标签',brand:'品牌' }
export interface CustomField { key?:string; label:string; type:'text'|'number'|'date' }
export interface Metadata { id:number; kind:string; value:string; fields:string[]; custom_fields:CustomField[] }
export interface Item { id:number; name:string; location:string; category:string; state:string; brand:string; quantity:number; unit:string; min_quantity:number|null; due_date:string|null; reminder_days:number; reminder_time:string; photo_hash:string|null; purchased_date:string|null; shelf_life_days:number|null; price:number|null; season:string; tags:string[]; custom_values:Record<string,string|number>; note:string; archived_at:string|null; days_left:number|null; attention:boolean; low_stock:boolean; daily_cost:number|null; updated_by_name:string; updated_at:string }
export interface Reminder { id:number; name:string; due_date:string; reminder_days:number; reminder_time:string; period_unit:string; period_interval:number; note:string; done:number; days_left:number|null; attention:boolean; sort_order?:number|null }
export type ListKind = 'outing'|'outfit'
export type OutingScene = 'travel'|'work'|'sport'|'custom'
export type OutfitSlot = 'upper'|'lower'|'shoes'|'accessory'
export interface ListEntry { slot:OutfitSlot|null; id:number; item_id:number|null; title:string; quantity:number; checked:number; location:string|null; available:number|null; unit:string|null; archived_at:string|null }
export interface Checklist { kind:ListKind; scene:OutingScene|null; id:number; name:string; note:string; entries:ListEntry[] }
export interface Member { id:number; name:string; joined_at:string|null; status?:'active'|'pending'|'removed' }
export interface State { items:Item[]; metadata:Metadata[]; reminders:Reminder[]; lists:Checklist[]; members:Member[]; current_member_id:number; self_member_id?:number; family_name:string; reminder_days:number; units:string[]; demo:boolean; can_manage_members?:boolean; today?:string }
