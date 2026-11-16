import type {Item} from '../types'
export function itemSearchText(item:Item):string{return [item.name,item.location,item.category,item.note,item.brand,item.state,...item.tags].join('\n').toLowerCase()}
export function searchTerms(query:string):string[]{return query.trim().toLowerCase().split(/\s+/).filter(Boolean)}
export function matchesText(text:string,query:string):boolean{return searchTerms(query).every(term=>text.toLowerCase().includes(term))}
export function matchesItem(item:Item,query:string):boolean{return matchesText(itemSearchText(item),query)}
