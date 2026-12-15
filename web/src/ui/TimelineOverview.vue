<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { ChevronDown, ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { dateOnDay, fullDayLabel, localDay, shiftDay } from '../calendar'
import { readSurfaceFrame, retireSurface, setSurfaceFrame } from '../motion'
import { useCalendarSwipe } from '../useCalendarSwipe'

const props = defineProps<{
  today: string
  selected?: string
  counts: Map<string, number>
  expanded: boolean
}>()
const offset = defineModel<number>('offset', { required: true })
const emit = defineEmits<{ calendar: [MouseEvent, Date]; select: [string] }>()
const dateLabel = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' })
const shortLabel = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric' })
const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const days = computed(() => {
  const today = dateOnDay(props.today)
  const start = shiftDay(today, offset.value * 7 - today.getDay())
  return weekdays.map((weekday, index) => {
    const date = shiftDay(start, index)
    return { key: localDay(date), date, label: fullDayLabel.format(date), weekday }
  })
})
const anchor = computed(() => days.value.find(d => d.key === props.selected)?.date ??
  (offset.value ? days.value[3].date : dateOnDay(props.today)))
const range = computed(() => {
  if (!props.selected || !days.value.some(d => d.key === props.selected)) {
    const first = days.value[0].date, last = days.value[6].date
    return shortLabel.format(first) + ' – ' + (first.getMonth() === last.getMonth() ? last.getDate() + '日' : shortLabel.format(last))
  }
  const year = props.selected.slice(0, 4)
  return (props.today.startsWith(year) ? '' : year + '年') + dateLabel.format(anchor.value).replace('周', ' 周')
})
const windowElement = ref<HTMLElement>()
const direction = ref(1)
const swipe = useCalendarSwipe(moveWeek)

function moveWeek(delta: number, travel = 16) {
  direction.value = Math.sign(delta)
  const current = windowElement.value?.querySelector<HTMLElement>('.week-days:not([inert])')
  if (current) {
    setSurfaceFrame(current, 'retire', readSurfaceFrame(current))
    current.style.setProperty('--calendar-exit', -direction.value * travel + 'px')
  }
  offset.value += delta
}

function resetWeek() {
  if (offset.value) moveWeek(-offset.value)
  if (props.selected) emit('select', props.today)
  void nextTick(() => windowElement.value?.querySelector<HTMLButtonElement>('[aria-current="date"]:not([tabindex="-1"])')?.focus({ preventScroll: true }))
}
</script>

<template>
  <section class="timeline-overview" aria-label="周历">
    <div class="week-page">
      <div class="week-heading">
        <button class="week-arrow" aria-label="上一周" @click="moveWeek(-1)"><ChevronLeft :size="19" aria-hidden="true" /></button>
        <button class="week-calendar" aria-label="日历回看" aria-haspopup="dialog" :aria-expanded="expanded"
          @click="emit('calendar', $event, anchor)">
          <span aria-live="polite">{{ range }}</span><ChevronDown :size="16" aria-hidden="true" />
        </button>
        <button v-if="offset || (selected && selected !== today)" class="week-reset" aria-label="回到本周" @click="resetWeek">
          {{ selected ? '今天' : '本周' }}
        </button>
        <button class="week-arrow" aria-label="下一周" @click="moveWeek(1)"><ChevronRight :size="19" aria-hidden="true" /></button>
      </div>
      <div ref="windowElement" class="week-window" :class="{ 'calendar-previous': direction < 0 }" v-on="swipe">
        <Transition name="calendar-month" @before-leave="retireSurface">
          <div :key="days[0].key" class="week-days" role="group" :aria-label="days[3].date.getFullYear() + '年 ' + range">
            <button v-for="day in days" :key="day.key" class="week-day" :data-week-day="day.key" :aria-pressed="day.key === selected"
              :aria-current="day.key === today ? 'date' : undefined"
              :aria-label="day.label + '，' + (counts.get(day.key) ?? 0) + ' 条备忘'" @click="emit('select', day.key)">
              <span>{{ day.key === today ? '今天' : day.weekday }}</span>
              <strong>{{ day.date.getDate() }}</strong>
              <i v-if="counts.get(day.key)" aria-hidden="true"></i>
            </button>
          </div>
        </Transition>
      </div>
    </div>
  </section>
</template>
