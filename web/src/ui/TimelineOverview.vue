<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { BookOpen, CalendarDays, ChevronLeft, ChevronRight, Undo2 } from 'lucide-vue-next'
import note from '../assets/timeline-note.svg'
import { dateOnDay, fullDayLabel, localDay, shiftDay } from '../calendar'
import { readSurfaceFrame, retireSurface, setSurfaceFrame } from '../motion'
import { useCalendarSwipe } from '../useCalendarSwipe'

const props = defineProps<{
  today: string
  total: number
  counts: Map<string, number>
  expanded: boolean
}>()
const offset = defineModel<number>('offset', { required: true })
const emit = defineEmits<{ calendar: [MouseEvent, Date]; select: [string] }>()
const shortDate = new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric' })
const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const days = computed(() => {
  const today = dateOnDay(props.today)
  const start = shiftDay(today, offset.value * 7 - today.getDay())
  return weekdays.map((weekday, index) => {
    const date = shiftDay(start, index)
    return { key: localDay(date), date, label: fullDayLabel.format(date), weekday }
  })
})
const range = computed(() => shortDate.format(days.value[0].date) + ' – ' + shortDate.format(days.value[6].date))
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
  moveWeek(-offset.value)
  void nextTick(() => windowElement.value?.querySelector<HTMLButtonElement>('[aria-current="date"]:not([tabindex="-1"])')?.focus({ preventScroll: true }))
}
</script>

<template>
  <section class="timeline-overview" aria-labelledby="timeline-title">
    <div class="timeline-feature">
      <div class="cover-copy">
        <h2 id="timeline-title">备忘时间线</h2>
        <p><BookOpen :size="15" aria-hidden="true" />共 {{ total }} 条备忘</p>
      </div>
      <img :src="note" alt="" width="260" height="188">
    </div>
    <div class="week-page">
      <div class="week-heading">
        <div class="week-nav">
          <button class="week-arrow" aria-label="上一周" @click="moveWeek(-1)"><ChevronLeft :size="19" aria-hidden="true" /></button>
          <span aria-live="polite">{{ range }}</span>
          <button class="week-arrow" aria-label="下一周" @click="moveWeek(1)"><ChevronRight :size="19" aria-hidden="true" /></button>
        </div>
        <button v-if="offset" class="week-reset" aria-label="回到本周" @click="resetWeek">
          <Undo2 :size="15" aria-hidden="true" />本周
        </button>
        <button class="week-calendar" aria-label="日历回看" aria-haspopup="dialog" :aria-expanded="expanded"
          @click="emit('calendar', $event, offset ? days[3].date : dateOnDay(today))">
          <CalendarDays :size="18" aria-hidden="true" /><span>日历回看</span>
        </button>
      </div>
      <div ref="windowElement" class="week-window" :class="{ 'calendar-previous': direction < 0 }" v-on="swipe">
        <Transition name="calendar-month" @before-leave="retireSurface">
          <div :key="days[0].key" class="week-days" role="group" :aria-label="days[3].date.getFullYear() + '年 ' + range">
            <button v-for="day in days" :key="day.key" class="week-day" :data-week-day="day.key"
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
