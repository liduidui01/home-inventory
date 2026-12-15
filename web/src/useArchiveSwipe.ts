import type { Memo } from './store'

/** One active pointer for the entire list. Move only the touched card, never rerender the list on move. */
export function useArchiveSwipe(archive: (memo: Memo) => void) {
  let drag: { id: number; x: number; y: number; start: number; row: HTMLElement; memo: Memo; dx: number; width: number } | undefined
  let suppress: HTMLElement | undefined

  function reset() {
    if (!drag) return
    drag.row.style.removeProperty('--slide')
    drag.row.classList.remove('sliding', 'archive-ready')
    drag = undefined
  }

  function start(event: PointerEvent, memo: Memo) {
    reset()
    suppress = undefined
    if (memo.categoryId || !event.isPrimary || event.button !== 0 || event.pointerType === 'mouse') return
    const row = event.currentTarget as HTMLElement
    if (!(event.target as Element).closest('.entry-text') || window.getSelection()?.isCollapsed === false) return
    drag = { row, memo, x: event.clientX, y: event.clientY, id: event.pointerId, dx: 0, width: 0, start: event.timeStamp }
  }

  function move(event: PointerEvent) {
    if (!drag || event.pointerId !== drag.id) return
    const { row, x, y, start } = drag
    const dx = x - event.clientX
    const dy = Math.abs(y - event.clientY)
    if (window.getSelection()?.isCollapsed === false) return reset()
    if (!drag.dx) {
      if (dy >= 9 && dy >= dx || dx < -9 || event.timeStamp - start > 380) return reset()
      if (dx < 10 || dx < dy * 1.4) return
      drag.width = row.clientWidth
      row.setPointerCapture(event.pointerId)
      row.classList.add('sliding')
      suppress = row
    }
    drag.dx = Math.max(.1, dx)
    row.style.setProperty('--slide', -Math.min(drag.width, drag.dx) + 'px')
    row.classList.toggle('archive-ready', drag.dx >= drag.width / 3)
  }

  function end(event: PointerEvent) {
    if (!drag || event.pointerId !== drag.id) return
    if (event.type === 'lostpointercapture' && event.target !== drag.row) return
    const { width, dx, memo } = drag
    reset()
    if (event.type === 'pointerup' && width && dx >= width / 3 && window.getSelection()?.isCollapsed !== false) archive(memo)
  }

  function touchmove(event: TouchEvent) {
    // Once a card owns the horizontal drag, a native fling can swallow the next tap on Undo.
    if (drag?.dx && event.cancelable) event.preventDefault()
  }

  function click(event: MouseEvent) {
    if (suppress === event.currentTarget && event.detail) {
      event.stopPropagation()
      event.preventDefault()
    }
    suppress = undefined
  }
  return { start, move, end, touchmove, click }
}
