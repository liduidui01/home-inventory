import { onBeforeUnmount } from 'vue'

/** A week or month can be paged without capturing vertical scrolling or a tap on a day. */
export function useCalendarSwipe(page: (offset: number, travel: number) => void) {
  let pointer: { id: number; x: number; y: number; dx: number; horizontal: boolean } | undefined
  let frame = 0
  let suppressClick = false

  function start(event: PointerEvent) {
    if (!event.isPrimary || event.button !== 0) return
    suppressClick = false
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, dx: 0, horizontal: false }
  }

  function move(event: PointerEvent) {
    if (!pointer || pointer.id !== event.pointerId) return
    const host = event.currentTarget as HTMLElement
    const dx = event.clientX - pointer.x
    const dy = event.clientY - pointer.y
    if (!pointer.horizontal) {
      if (Math.abs(dy) >= 9 && Math.abs(dy) >= Math.abs(dx)) {
        pointer = undefined
        return
      }
      if (Math.abs(dx) < 9) return
      host.setPointerCapture(event.pointerId)
      pointer.horizontal = true
      host.classList.add('calendar-dragging')
    }
    pointer.dx = dx
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(() => host.style.setProperty('--calendar-drag', dx * .48 + 'px'))
  }

  function end(event: PointerEvent) {
    if (!pointer || pointer.id !== event.pointerId) return
    // Touch capture moves from the pressed day to its parent when the drag begins.
    if (event.type === 'lostpointercapture' && event.target !== event.currentTarget) return
    const host = event.currentTarget as HTMLElement
    const { dx, horizontal } = pointer
    pointer = undefined
    if (!horizontal) return
    suppressClick = true
    cancelAnimationFrame(frame)
    if (event.type === 'pointerup' && Math.abs(dx) > Math.min(64, host.clientWidth * .18)) {
      page(dx > 0 ? -1 : 1, Math.abs(dx * .48) + 16)
    }
    host.classList.remove('calendar-dragging')
    host.style.removeProperty('--calendar-drag')
  }

  function clickCapture(event: MouseEvent) {
    if (suppressClick && event.detail) {
      event.preventDefault()
      event.stopPropagation()
    }
  }

  function touchmove(event: TouchEvent) {
    // A native fling can swallow the next tap even when the calendar owns the swipe.
    if (pointer?.horizontal && event.cancelable) event.preventDefault()
  }

  onBeforeUnmount(() => cancelAnimationFrame(frame))
  return { pointerdown: start, pointermove: move, pointerup: end, pointercancel: end, lostpointercapture: end, touchmove, clickCapture }
}
