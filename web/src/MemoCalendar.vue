<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, X } from 'lucide-vue-next'
import { useCalendarSwipe } from './useCalendarSwipe'
import { readSurfaceFrame, retireSurface, setSurfaceFrame, type SurfaceFrame } from './motion'
import { dateOnDay, fullDayLabel, localDay, monthDays, monthOf, shiftDay, shiftMonth } from './calendar'

const props = defineProps<{
  month: Date
  today: string
  selected?: string
  counts: Map<string, number>
  scope?: string
}>()
const emit = defineEmits<{ month: [Date]; select: [string]; close: [] }>()

const pickingMonth = ref(false)
const browseYear = ref(props.month.getFullYear())
const monthToggle = ref<HTMLButtonElement>()
const monthPicker = ref<HTMLElement>()
const monthTotals = computed(() => {
  const totals = Array<number>(12).fill(0)
  for (const [day, count] of props.counts) {
    const [year, month] = day.split('-').map(Number)
    if (year === browseYear.value) totals[month - 1] += count
  }
  return totals
})
const weekdays = ['日', '一', '二', '三', '四', '五', '六']
const grid = ref<HTMLElement>()
const direction = ref(1)
const focusedDay = ref(initialFocus())
const monthLabel = computed(() => props.month.getFullYear() + '年' + (props.month.getMonth() + 1) + '月')
const currentMonth = computed(() => localDay(props.month).slice(0, 7))
const cells = computed(() => monthDays(props.month))
const swipe = useCalendarSwipe((offset, travel) => navigate(shiftMonth(props.month, offset), travel))
let resumeMonth: SurfaceFrame | undefined

function initialFocus() {
  const month = localDay(props.month).slice(0, 7)
  if (props.selected?.slice(0, 7) === month) return props.selected
  if (props.today.slice(0, 7) === month) return props.today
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

function backToDays() {
  if (!pickingMonth.value) return false
  pickingMonth.value = false
  void nextTick(() => monthToggle.value?.focus({ preventScroll: true }))
  return true
}

function toggleMonths() {
  if (backToDays()) return
  browseYear.value = props.month.getFullYear()
  pickingMonth.value = true
  void nextTick(() => monthPicker.value?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus())
}

function pickMonth(index: number) {
  pickingMonth.value = false
  navigate(new Date(browseYear.value, index, 1, 12))
  focusDay()
}

defineExpose({ backToDays })

function goToday() {
  focusedDay.value = props.today
  pickingMonth.value = false
  navigate(monthOf(dateOnDay(props.today)))
  focusDay()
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

function label(day: string, date: Date) {
  return fullDayLabel.format(date) + '，' + (props.counts.get(day) ?? 0) + ' 条备忘'
}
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
      <button type="button" class="icon-button" :aria-label="pickingMonth ? '上一年' : '上个月'"
        @click="pickingMonth ? browseYear-- : move(-1)"><ChevronLeft :size="22" aria-hidden="true" /></button>
      <button ref="monthToggle" type="button" class="calendar-month" :aria-expanded="pickingMonth"
        :aria-label="pickingMonth ? '返回日期视图' : monthLabel + '，选择年月'" @click="toggleMonths">
        <span aria-live="polite">{{ pickingMonth ? browseYear + '年' : monthLabel }}</span>
        <ChevronDown :size="16" aria-hidden="true" />
      </button>
      <button type="button" class="icon-button" :aria-label="pickingMonth ? '下一年' : '下个月'"
        @click="pickingMonth ? browseYear++ : move(1)"><ChevronRight :size="22" aria-hidden="true" /></button>
    </div>
    <div v-if="pickingMonth" ref="monthPicker" class="calendar-months" role="group" :aria-label="browseYear + '年，选择月份'">
      <button v-for="(count, index) in monthTotals" :key="index" class="month-choice"
        :aria-pressed="browseYear === month.getFullYear() && index === month.getMonth()"
        :aria-label="browseYear + '年' + (index + 1) + '月，' + count + ' 条备忘'"
        @click="pickMonth(index)">
        <strong>{{ index + 1 }}月</strong><small v-if="count">{{ count }} 条</small>
      </button>
    </div>
    <div v-else class="calendar-days">
      <div class="calendar-weekdays" aria-hidden="true">
        <span v-for="day in weekdays" :key="day">{{ day }}</span>
      </div>
      <div
        ref="grid" class="calendar-window" :class="{ 'calendar-previous': direction < 0 }"
        v-on="swipe"
      >
        <Transition name="calendar-month" @before-enter="prepareMonth" @before-leave="retireSurface">
          <div :key="currentMonth" :data-calendar-month="currentMonth" class="calendar-grid" role="group" :aria-label="monthLabel">
            <button
              v-for="cell in cells" :key="cell.key" type="button" class="calendar-day"
              :class="{ 'outside-month': !cell.inMonth }"
              :data-day="cell.key" :aria-pressed="selected === cell.key"
              :aria-current="cell.key === today ? 'date' : undefined"
              :aria-label="label(cell.key, cell.date)" :tabindex="focusedDay === cell.key ? 0 : -1"
              @click="emit('select', cell.key)" @focus="focusedDay = cell.key" @keydown="useKeys($event, cell.key)"
            >
              <span class="calendar-day-number">{{ cell.date.getDate() }}</span>
              <span v-if="counts.get(cell.key)" class="calendar-mark" aria-hidden="true"></span>
            </button>
          </div>
        </Transition>
      </div>
    </div>
    <div class="calendar-footer">
      <span v-if="scope" class="calendar-scope">{{ scope }}</span>
      <button type="button" class="text-button" @click="goToday">回到今天</button>
    </div>
  </div>
</template>
