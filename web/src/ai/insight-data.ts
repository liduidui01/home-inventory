import type {Item,State} from '../types'

export type InsightScope='recent'|'full'
const recentLimit=20
const clip=(value:string,limit=100)=>Array.from(value).slice(0,limit).join('')
const recentItems=(items:Item[])=>items.filter(item=>!item.archived_at)
 .sort((a,b)=>b.updated_at.localeCompare(a.updated_at)||b.id-a.id).slice(0,recentLimit)
const clothing=(item:Item)=>/衣物|服装|衣服/u.test(item.category)
const food=(item:Item)=>/食品|食物|饮品|生鲜|零食/u.test(item.category)
const projectedItem=(item:Item)=>({
 id:item.id,name:clip(item.name),category:clip(item.category),location:clip(item.location),
 quantity:item.quantity,unit:clip(item.unit,24),purchased_date:item.purchased_date,due_date:item.due_date,
 low_stock:item.low_stock,days_left:item.days_left,attention:item.attention,
})

function inventoryTotals(items:Item[]){
 const byUnit=new Map<string,number>()
 for(const item of items)byUnit.set(item.unit,(byUnit.get(item.unit)??0)+item.quantity)
 const units=[...byUnit].sort(([a],[b])=>a.localeCompare(b)).slice(0,24)
 return {records:items.length,by_unit:units.map(([unit,quantity])=>({unit:clip(unit,24),quantity:Number(quantity.toFixed(12))})),unit_types:byUnit.size}
}

export function insightContext(scope:InsightScope,snapshot:State,date:string,topic:string){
 const reminders=snapshot.reminders.filter(row=>!row.done).sort((a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999')||a.id-b.id)
 const common={local_date:date,recent_topic:clip(topic,220),
  upcoming_reminders:reminders.slice(0,8).map(row=>({name:clip(row.name),...(row.due_date?{due_date:row.due_date}:{})}))}
 const recent=recentItems(snapshot.items)
 if(scope==='recent')return {...common,scope,inventory:recent.map(projectedItem)}
 const items=snapshot.items.filter(item=>!item.archived_at)
 const categories=new Map<string,Item[]>()
 for(const item of items){
  const key=item.category||'未分类'
  const group=categories.get(key)
  if(group)group.push(item);else categories.set(key,[item])
 }
 const due=items.filter(item=>item.days_left!==null&&item.attention)
  .sort((a,b)=>a.days_left!-b.days_left!||a.id-b.id)
 const low=items.filter(item=>item.low_stock)
 const inventory=[...new Map([...due.slice(0,8),...low.slice(0,5),...recent.slice(0,10)].map(row=>[row.id,row])).values()]
 return {...common,scope,inventory:inventory.map(projectedItem),
  totals:{
   ...inventoryTotals(items),category_count:categories.size,pending_reminders:reminders.length,lists:snapshot.lists.length,
   due_records:due.length,expired_records:due.filter(row=>row.days_left!<0).length,low_stock_records:low.length,
   food:inventoryTotals(items.filter(food)),clothing:inventoryTotals(items.filter(clothing)),
   largest_categories:[...categories].sort(([a,x],[b,y])=>y.length-x.length||a.localeCompare(b))
    .slice(0,16).map(([category,rows])=>({category:clip(category),records:rows.length})),
  },
 }
}

export function fallbackQuestions(snapshot:State,includeLists=true):string[]{
 const nearby=recentItems(snapshot.items)
 const candidates:string[]=[]
 if(nearby.some(item=>item.attention))candidates.push('家里有哪些物品快到期了？')
 if(nearby.some(item=>food(item)&&item.purchased_date))candidates.push('最近买了哪些食物？')
 if(nearby.some(clothing))candidates.push('衣物库存按单位各有多少？')
 if(nearby.some(item=>item.low_stock))candidates.push('哪些物品需要补货？')
 if(snapshot.reminders.some(row=>!row.done))candidates.push('接下来有哪些待办？')
 const location=nearby.find(item=>item.location&&Array.from(item.location).length<=32)?.location
 if(location)candidates.push(`「${location}」放了哪些物品？`)
 return [...candidates,'家里登记了多少条在库物品？','有哪些已登记的收纳位置？',includeLists?'有哪些随时可用的家庭清单？':'最近登记了哪些物品？'].slice(0,3)
}
