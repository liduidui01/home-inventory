import type { JSONContent } from '@tiptap/core'
import type { Draft } from './store'

export function readDocument(draft: Draft): JSONContent {
  if (draft.document) return draft.document
  const content: JSONContent[] = draft.body.split('\n').map(line => ({
    type: 'paragraph', ...(line ? { content: [{ type: 'text', text: line }] } : {}),
  }))
  if (draft.photoIds.length) {
    if (!draft.body) content.length = 0
    for (const id of draft.photoIds) content.push({ type: 'photo', attrs: { id } })
    content.push({ type: 'paragraph' })
  }
  return { type: 'doc', content }
}

// Empty list markers must not make a blank draft savable. The timeline alone needs markers.
export function summarize(doc: JSONContent, markers = false) {
  const photoIds: string[] = []
  const lines: string[] = []
  function walk(node: JSONContent, prefix = '') {
    const children = node.content ?? []
    if (node.type === 'photo') {
      photoIds.push(node.attrs!.id)
    } else if (node.type === 'paragraph') {
      lines.push(prefix + children.map(item => item.type === 'hardBreak' ? '\n' : item.text ?? '').join(''))
    } else {
      children.forEach((child, index) => {
        let label = index === 0 ? prefix : ''
        if (markers) {
          if (node.type === 'taskList') label = child.attrs?.checked ? '☑ ' : '☐ '
          if (node.type === 'orderedList') label = ((node.attrs?.start ?? 1) + index) + '. '
          if (node.type === 'bulletList') label = '• '
        }
        walk(child, label)
      })
    }
  }
  walk(doc)
  return { body: lines.join('\n'), photoIds }
}

export function webAddress(input: string) {
  try {
    const url = new URL(input.trim())
    if (url.protocol === 'https:' || url.protocol === 'http:') return url.href
  } catch { /* Incomplete address */ }
  return ''
}
