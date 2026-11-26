<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { CalendarDays, ChevronLeft, ChevronRight, X } from 'lucide-vue-next'
import { readSurfaceFrame, retireSurface, setSurfaceFrame, type SurfaceFrame } from './motion'
import { dateOnDay, fullDayLabel, localDay, monthDays, monthOf, shiftDay, shiftMonth } from './calendar'

const props = defineProps<{
  month: Date
  selected?: string
  counts: Map<string, number>
  scope?: string
}>()
const emit = defineEmits<{ month: [Date]; select: [string]; close: [] }>()

const today = localDay(new Date())
const weekdays = ['日', '一', '二', '三', '四', '五', '六']
const grid = ref<HTMLElement>()
const direction = ref(1)
const focusedDay = ref(initialFocus())
const monthLabel = computed(() => props.month.getFullYear() + '年' + (props.month.getMonth() + 1) + '月')
const currentMonth = computed(() => localDay(props.month).slice(0, 7))
const cells = computed(() => monthDays(props.month))
let pointer: { id: number; x: number; y: number; dx: number; horizontal: boolean } | undefined
let frame = 0
let ignorePointerClick = 0
let resumeMonth: SurfaceFrame | undefined

function initialFocus() {
  const month = localDay(props.month).slice(0, 7)
  if (props.selected?.slice(0, 7) === month) return props.selected
  if (today.slice(0, 7) === month) return today
  return localDay(props.month)
}

watch(() => props.month, () => {
  const month = localDay(props.month).slice(0, 7)
  if (focusedDay.value.slice(0, 7) !== month) focusedDay.value = initialFocus()
})

function navigate(month: Date, travel = 16) {
  if (month.valueOf() === props.month.valueOf()) return
  direction.value = month.valueOf() < props.month.valueOf() ? -1 : 1
  const current = grid.value?.querySelector<HTMLElement>('.calendar-grid:not([inert])')
  if (current) {
    setSurfaceFrame(current, 'retire', readSurfaceFrame(current))
    current.style.setProperty('--calendar-exit', (-direction.value * travel) + 'px')
  }
  const key = localDay(month).slice(0, 7)
  const retiring = grid.value?.querySelector<HTMLElement>('[inert][data-calendar-month="' + key + '"]')
  resumeMonth = retiring ? readSurfaceFrame(retiring) : undefined
  emit('month', month)
}

function prepareMonth(element: Element) {
  if (resumeMonth) setSurfaceFrame(element as HTMLElement, 'resume', resumeMonth)
  resumeMonth = undefined
}

function move(offset: number) {
  navigate(shiftMonth(props.month, offset))
}

function focusDay() {
  void nextTick(() => grid.value?.querySelector<HTMLElement>('.calendar-grid:not([inert]) [data-day="' + focusedDay.value + '"]')?.focus())
}

function goToday() {
  focusedDay.value = today
  navigate(monthOf(dateOnDay(today)))
  focusDay()
}

function select(day: string, event: MouseEvent) {
  if (event.detail && performance.now() < ignorePointerClick) return
  emit('select', day)
}

function useKeys(event: KeyboardEvent, day: string) {
  const date = dateOnDay(day)
  let target: Date
  switch (event.key) {
    case 'ArrowLeft': target = shiftDay(date, -1); break
    case 'ArrowRight': target = shiftDay(date, 1); break
    case 'ArrowUp': target = shiftDay(date, -7); break
    case 'ArrowDown': target = shiftDay(date, 7); break
    case 'Home': target = shiftDay(date, -date.getDay()); break
    case 'End': target = shiftDay(date, 6 - date.getDay()); break
    case 'PageUp':
    case 'PageDown': {
      const month = shiftMonth(date, event.key === 'PageUp' ? -1 : 1)
      const lastDay = shiftDay(shiftMonth(month, 1), -1).getDate()
      target = shiftDay(month, Math.min(date.getDate(), lastDay) - 1)
      break
    }
    default: return
  }
  event.preventDefault()
  focusedDay.value = localDay(target)
  const month = monthOf(target)
  if (month.valueOf() !== props.month.valueOf()) navigate(month)
  focusDay()
}

function beginDrag(event: PointerEvent) {
  if (event.isPrimary && event.button === 0) {
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, dx: 0, horizontal: false }
  }
}

function followDrag(event: PointerEvent) {
  if (!pointer || pointer.id !== event.pointerId) return
  const host = event.currentTarget as HTMLElement
  const dx = event.clientX - pointer.x
  const dy = event.clientY - pointer.y
  if (!pointer.horizontal) {
    if (Math.abs(dy) > 9 && Math.abs(dy) >= Math.abs(dx)) {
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

function endDrag(event: PointerEvent) {
  if (!pointer || pointer.id !== event.pointerId) return
  const host = event.currentTarget as HTMLElement
  const { dx, horizontal } = pointer
  pointer = undefined
  cancelAnimationFrame(frame)
  if (horizontal) ignorePointerClick = performance.now() + 200
  if (horizontal && event.type === 'pointerup' && Math.abs(dx) > Math.min(64, host.clientWidth * .18)) {
    navigate(shiftMonth(props.month, dx > 0 ? -1 : 1), Math.abs(dx * .48) + 16)
  }
  host.classList.remove('calendar-dragging')
  host.style.removeProperty('--calendar-drag')
}

function label(day: string, date: Date) {
  return fullDayLabel.format(date) + '，' + (props.counts.get(day) ?? 0) + ' 条备忘'
}

onBeforeUnmount(() => cancelAnimationFrame(frame))
</script>

<template>
  <div class="panel-content memo-calendar">
    <div class="panel-heading calendar-heading">
      <h2 id="panel-title-calendar"><CalendarDays :size="20" aria-hidden="true" />日历</h2>
      <button type="button" class="icon-button" aria-label="关闭日历" data-dialog-focus @click="emit('close')">
        <X :size="22" aria-hidden="true" />
      </button>
    </div>
    <div class="calendar-nav">
      <button type="button" class="icon-button" aria-label="上个月" @click="move(-1)"><ChevronLeft :size="22" aria-hidden="true" /></button>
      <span class="calendar-month" aria-live="polite">{{ monthLabel }}</span>
      <button type="button" class="icon-button" aria-label="下个月" @click="move(1)"><ChevronRight :size="22" aria-hidden="true" /></button>
    </div>
    <div class="calendar-weekdays" aria-hidden="true">
      <span v-for="day in weekdays" :key="day">{{ day }}</span>
    </div>
    <div
      ref="grid" class="calendar-window" :class="{ 'calendar-previous': direction < 0 }"
      @pointerdown="beginDrag" @pointermove="followDrag" @pointerup="endDrag"
      @pointercancel="endDrag" @lostpointercapture="endDrag"
    >
      <Transition name="calendar-month" @before-enter="prepareMonth" @before-leave="retireSurface">
        <div :key="currentMonth" :data-calendar-month="currentMonth" class="calendar-grid" role="group" :aria-label="monthLabel">
          <button
            v-for="cell in cells" :key="cell.key" type="button" class="calendar-day"
            :class="{ 'outside-month': !cell.inMonth }"
            :data-day="cell.key" :aria-pressed="selected === cell.key"
            :aria-current="cell.key === today ? 'date' : undefined"
            :aria-label="label(cell.key, cell.date)" :tabindex="focusedDay === cell.key ? 0 : -1"
            @click="select(cell.key, $event)" @focus="focusedDay = cell.key" @keydown="useKeys($event, cell.key)"
          >
            <span class="calendar-day-number">{{ cell.date.getDate() }}</span>
            <span v-if="counts.get(cell.key)" class="calendar-mark" aria-hidden="true"></span>
          </button>
        </div>
      </Transition>
    </div>
    <div class="calendar-footer">
      <span v-if="scope" class="calendar-scope">{{ scope }}</span>
      <button type="button" class="text-button" @click="goToday">回到今天</button>
    </div>
  </div>
</template>
