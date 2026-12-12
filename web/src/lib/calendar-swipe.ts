import type { Directive } from 'vue'

type Step = (direction: number) => void
const dispose = new WeakMap<HTMLElement, () => void>()

/** Native vertical scrolling owns the gesture until a horizontal drag is clear.
 * Restrict this to date grids so row reorder and system edge gestures stay independent.
 */
export const vCalendarSwipe: Directive<HTMLElement, Step> = {
 mounted(grid, {value: step}) {
  let start: {x:number; y:number; id:number} | undefined
  let dragged = false
  let blockUntil = 0
  function down(event: PointerEvent) {
   cancel()
   dragged = false
   blockUntil = 0
   if (!event.isPrimary || event.pointerType !== 'touch' || event.clientX < 20 || event.clientX > window.innerWidth - 20) return
   start = {x:event.clientX, y:event.clientY, id:event.pointerId}
  }
  function move(event: PointerEvent) {
   if (!start || start.id !== event.pointerId) return
   const dx = event.clientX - start.x, dy = event.clientY - start.y
   if (!dragged) {
    if (Math.abs(dy) > 10 && Math.abs(dy) >= Math.abs(dx)) { cancel(); return }
    if (Math.abs(dx) < 10 || Math.abs(dx) < 1.5 * Math.abs(dy)) return
    dragged = true
    grid.classList.add('date-dragging')
   }
   grid.style.setProperty('--date-offset', Math.max(-14, Math.min(14, dx / 4)) + 'px')
  }
  function cancel() {
   start = undefined
   grid.classList.remove('date-dragging')
   grid.style.removeProperty('--date-offset')
  }
  function up(event: PointerEvent) {
   if (!start || start.id !== event.pointerId) return
   const dx = event.clientX - start.x, dy = event.clientY - start.y
   cancel()
   if (!dragged) return
   blockUntil = performance.now() + 450
   if (Math.abs(dx) >= 42 && Math.abs(dx) >= Math.abs(dy)*1.5) step(dx < 0 ? 1 : -1)
  }
  function click(event: MouseEvent) {
   if (event.detail && performance.now() < blockUntil) {
    event.preventDefault()
    event.stopPropagation()
   }
  }
  grid.addEventListener('pointerdown',down)
  grid.addEventListener('pointermove',move,{passive:true})
  grid.addEventListener('pointerup',up)
  grid.addEventListener('pointercancel',cancel)
  grid.addEventListener('click',click,true)
  dispose.set(grid,()=>{
   grid.removeEventListener('pointerdown',down)
   grid.removeEventListener('pointermove',move)
   grid.removeEventListener('pointerup',up)
   grid.removeEventListener('pointercancel',cancel)
   grid.removeEventListener('click',click,true)
  })
 },
 beforeUnmount(grid){ dispose.get(grid)?.(); dispose.delete(grid) },
}
