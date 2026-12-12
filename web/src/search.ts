import { normalizedName, type Memo } from './store'

// Saving a memo replaces its immutable timeline snapshot. Old snapshots can be collected.
const indexedBodies = new WeakMap<Memo, string>()
export function searchableBody(memo: Memo) {
  let text = indexedBodies.get(memo)
  if (text === undefined) {
    text = normalizedName(memo.body)
    indexedBodies.set(memo, text)
  }
  return text
}

/** Map normalized search offsets back to the original spelling, including ligatures and combining marks. */
function lastPrefix(text: string, limit: number) {
  let low = 0
  let high = text.length
  while (low < high) {
    const mid = Math.ceil((low + high) / 2)
    const length = text.slice(0, mid).normalize('NFKC').toLowerCase().length
    if (length <= limit) low = mid
    else high = mid - 1
  }
  return low
}

export function searchExcerpt(memo: Memo, term: string) {
  const text = memo.body.trim()
  const normalized = searchableBody(memo)
  const index = normalized.indexOf(term)
  if (!term || index < 0) return
  let start = index
  let end = index + term.length
  if (normalized !== text && normalizedName(text.slice(start, end)) !== term) {
    start = lastPrefix(text, index)
    end = Math.max(start + 1, lastPrefix(text, end - 1) + 1, lastPrefix(text, end))
  }
  // Keep the first hit visible even when it is below the three-line preview.
  const lineStart = text.lastIndexOf('\n', start - 1) + 1
  const lead = Array.from(text.slice(Math.max(lineStart, start - 24), start)).slice(-12).join('')
  const prefix = start > lead.length ? '…' : ''
  return { before: prefix + lead, match: text.slice(start, end), after: text.slice(end, end + 180) }
}
