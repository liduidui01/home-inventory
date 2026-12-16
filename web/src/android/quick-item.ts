import type {State} from '../types'

export function blankQuickItem(){
 return {name:'',quantity:1 as number|'',unit:'件',location:'',category:'',purchased_date:'',due_date:''}
}
export type QuickItem=ReturnType<typeof blankQuickItem>

// Old quick drafts used the reminder form. Only pick fields belonging to an item.
// Omit empty optional values to match pending requests from previous releases.
export function quickItemValues(item:Partial<QuickItem>){
 return {
  name:item.name?.trim()??'',quantity:item.quantity??1,unit:item.unit?.trim()||'件',
  ...(item.location?.trim()?{location:item.location.trim()}:{}),
  ...(item.category?.trim()?{category:item.category.trim()}:{}),
  ...(item.purchased_date?{purchased_date:item.purchased_date}:{}),
  ...(item.due_date?{due_date:item.due_date}:{}),
 }
}

export function recentOptions(state:State,field:'location'|'category'){
 const used=new Map<string,string>()
 for(const row of state.items){
  const value=row[field]
  if(value&&(!used.has(value)||(used.get(value)??'')<row.updated_at))used.set(value,row.updated_at)
 }
 const recent=[...used.keys()].sort((a,b)=>used.get(b)!.localeCompare(used.get(a)!))
 return [...new Set([...recent,...state.metadata.filter(m=>m.kind===field).map(m=>m.value)])]
}
