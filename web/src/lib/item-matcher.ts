import { computed, type Ref } from 'vue'
import type { Item } from '../types'
import { itemSearchText, searchTerms } from './search'

// The store replaces snapshots. Build the index lazily, and split the search
// once per edit rather than once per inventory row.
export function useItemMatcher(items: () => Item[], query: Ref<string>) {
 const index = computed(() => new Map(items().map(item => [item.id, itemSearchText(item)])))
 return computed(() => {
  const terms = searchTerms(query.value)
  if (!terms.length) return (_item: Item) => true
  const rows = index.value
  return (item: Item) => {
   const text = rows.get(item.id) ?? ''
   return terms.every(term => text.includes(term))
  }
 })
}
