import type {Item} from '../types'
export function itemSearchText(item:Item):string{return [item.name,item.location,item.category,item.note,item.brand,item.state,...item.tags].join('\n').toLowerCase()}
export function matchesItem(item:Item,query:string):boolean{return itemSearchText(item).includes(query.trim().toLowerCase())}
