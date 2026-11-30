<script setup lang="ts">
import { computed } from 'vue'
import { Camera, NotebookPen, SearchX } from 'lucide-vue-next'
import emptyNote from './assets/empty-note.webp'
import { localDay } from './calendar'
import PhotoView from './PhotoView.vue'
import type { Category, Memo } from './store'

const props = defineProps<{ memos: Memo[]; categories: Category[]; empty: 'search' | 'category' | 'all' | 'day'; showCategory: boolean; hasDraft: boolean }>()
const emit = defineEmits<{
  edit: [memo: Memo]
  photo: [ids: string[], index: number, opener: MouseEvent]
  resetSearch: []
  clearDay: []
}>()

interface Day {
  key: string
  number: number
  weekday: string
  memos: Memo[]
}

interface Month {
  key: string
  label: string
  count: number
  days: Day[]
}

const weekday = new Intl.DateTimeFormat('zh-CN', { weekday: 'short' })
const time = new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
const categoriesById = computed(() => new Map(props.categories.map(category => [category.id, category])))

const months = computed(() => {
  const groups: Month[] = []
  for (const memo of props.memos) {
    const date = new Date(memo.createdAt)
    const year = date.getFullYear()
    const month = date.getMonth() + 1
    const dayKey = localDay(date)
    const key = dayKey.slice(0, 7)
    let monthGroup = groups[groups.length - 1]
    if (!monthGroup || monthGroup.key !== key) {
      monthGroup = { key, label: year + '年' + month + '月', count: 0, days: [] }
      groups.push(monthGroup)
    }
    monthGroup.count++
    let day = monthGroup.days[monthGroup.days.length - 1]
    if (!day || day.key !== dayKey) {
      day = { key: dayKey, number: date.getDate(), weekday: weekday.format(date), memos: [] }
      monthGroup.days.push(day)
    }
    day.memos.push(memo)
  }
  return groups
})

function categoryFor(memo: Memo) {
  return memo.categoryId ? categoriesById.value.get(memo.categoryId) : undefined
}

function openMemo(memo: Memo, event: MouseEvent) {
  const selection = window.getSelection()
  const entry = event.currentTarget as HTMLElement
  if (event.detail && selection && !selection.isCollapsed && entry.contains(selection.anchorNode)) return
  emit('edit', memo)
}
</script>

<template>
  <div v-if="!months.length" class="empty">
    <img v-if="empty === 'all' && !hasDraft" class="empty-note" :src="emptyNote" alt="" width="96" height="80">
    <span v-else class="empty-icon">
      <SearchX v-if="empty === 'search'" :size="27" aria-hidden="true" />
      <NotebookPen v-else :size="27" aria-hidden="true" />
    </span>
    <h2>{{ empty === 'search' ? '没有找到备忘' : empty === 'category' ? '此分类还没有备忘' : empty === 'day' ? '这天没有符合条件的备忘' : '还没有备忘' }}</h2>
    <button v-if="empty === 'search'" class="text-button" @click="emit('resetSearch')">清除搜索</button>
    <button v-else-if="empty === 'day'" class="text-button" @click="emit('clearDay')">回到时间线</button>
    <p v-else>{{ hasDraft ? '可以从右下角继续草稿。' : '点右下角，记下第一条。' }}</p>
  </div>
  <section v-for="month in months" :key="month.key" class="month" :aria-labelledby="'month-' + month.key">
    <h2 :id="'month-' + month.key" class="month-title">
      {{ month.label }}<span class="month-count">{{ month.count }} 条</span>
    </h2>
    <div v-for="day in month.days" :key="day.key" class="day">
      <div class="day-label">
        <strong>{{ day.number }}</strong>
        <span>{{ day.weekday }}</span>
      </div>
      <ul class="day-entries">
        <li
          v-for="memo in day.memos" :key="memo.id" class="entry" :data-memo="memo.id"
          :style="{ '--entry-color': categoryFor(memo)?.color }"
        >
          <button class="entry-text" @click="openMemo(memo, $event)">
            <span class="entry-meta">
              <time :datetime="new Date(memo.createdAt).toISOString()">{{ time.format(memo.createdAt) }}</time>
              <span v-if="showCategory" class="entry-category">{{ categoryFor(memo)?.name ?? '未分类' }}</span>
            </span>
            <span v-if="memo.body.trim()" class="entry-body" data-memo-body>{{ memo.body.trim() }}</span>
            <span v-else class="entry-body entry-photo-only">
              <Camera :size="15" aria-hidden="true" />{{ memo.photoIds.length }} 张照片
            </span>
          </button>
          <div v-if="memo.photoIds.length" class="entry-photos" :class="{ 'one-photo': memo.photoIds.length === 1 }">
            <button
              v-for="(id, index) in memo.photoIds.slice(0, 3)" :key="id" class="photo-tile"
              :aria-label="'查看第 ' + (index + 1) + ' 张照片'" @click="emit('photo', memo.photoIds, index, $event)"
            >
              <PhotoView :id="id" label="" lazy />
              <span v-if="index === 2 && memo.photoIds.length > 3" class="photo-count" aria-hidden="true">
                +{{ memo.photoIds.length - 3 }}
              </span>
            </button>
          </div>
        </li>
      </ul>
    </div>
  </section>
</template>
