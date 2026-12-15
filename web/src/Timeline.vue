<script setup lang="ts">
import { computed } from 'vue'
import { Archive, Camera, ChevronDown, FolderPlus, NotebookPen, SearchX } from 'lucide-vue-next'
import emptyNote from './assets/empty-note.webp'
import { dateOnDay, localDay } from './calendar'
import { searchExcerpt } from './search'
import PhotoView from './PhotoView.vue'
import { useArchiveSwipe } from './useArchiveSwipe'
import { summarize } from './document'
import { archiveId, newDraftId, type Category, type Draft, type Memo } from './store'

const props = defineProps<{
  memos: Memo[]
  singleDay: boolean
  inbox: boolean
  term: string
  categories: Category[]
  empty: 'search' | 'category' | 'all' | 'day'
  showCategory: boolean
  drafts: Record<string, Draft>
  today: string
}>()
const draftIds = computed(() => new Set(Object.keys(props.drafts)))
const hasDraft = computed(() => draftIds.value.has(newDraftId))
const emit = defineEmits<{
  edit: [memo: Memo]
  archive: [memo: Memo]
  classify: [memo: Memo, event: MouseEvent]
  calendar: [opener: MouseEvent, month: Date]
  photo: [ids: string[], index: number, opener: MouseEvent]
  resetSearch: []
  clearDay: []
}>()

const swipe = useArchiveSwipe(memo => emit('archive', memo))
const previews = new WeakMap<Memo, string>()
function preview(memo: Memo) {
  if (!memo.document) return memo.body.trim()
  if (!previews.has(memo)) previews.set(memo, summarize(memo.document, true).body.trim())
  return previews.get(memo)
}

interface Day {
  key: string
  number: number
  weekday: string
  entries: { memo: Memo; excerpt?: ReturnType<typeof searchExcerpt> }[]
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
      day = { key: dayKey, number: date.getDate(), weekday: weekday.format(date), entries: [] }
      monthGroup.days.push(day)
    }
    day.entries.push({ memo, excerpt: props.term ? searchExcerpt(memo, props.term) : undefined })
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
    <h2>{{ empty === 'search' ? '没有找到备忘' : empty === 'category' ? (inbox ? '已整理完' : '此分类还没有备忘') : empty === 'day' ? '这天没有备忘' : '还没有备忘' }}</h2>
    <button v-if="empty === 'search'" class="text-button" @click="emit('resetSearch')">清除搜索</button>
    <button v-else-if="empty === 'category' && inbox" class="text-button" @click="emit('clearDay')">看今天</button>
    <button v-else-if="empty === 'day'" class="text-button" @click="emit('clearDay')">回到时间线</button>
    <p v-else>{{ hasDraft ? '可以从右下角继续草稿。' : '点右下角，记下第一条。' }}</p>
  </div>
  <section v-for="month in months" :key="month.key" class="month" :class="{ 'single-day': singleDay }" :aria-labelledby="singleDay ? undefined : 'month-' + month.key">
    <h2 v-if="!singleDay" :id="'month-' + month.key" class="month-title">
      <button class="month-link" aria-haspopup="dialog" :aria-label="'查看' + month.label + '日历'"
        @click="emit('calendar', $event, dateOnDay(month.days[0].key))">
        {{ month.label }}<ChevronDown :size="16" aria-hidden="true" />
      </button>
      <span class="month-count">{{ month.count }} 条</span>
    </h2>
    <div v-for="day in month.days" :key="day.key" class="day">
      <div v-if="!singleDay" class="day-label" :aria-current="day.key === today ? 'date' : undefined">
        <strong>{{ day.number }}</strong>
        <span>{{ day.key === today ? '今天' : day.weekday }}</span>
      </div>
      <ul class="day-entries" @touchmove="swipe.touchmove">
        <li
          v-for="{ memo, excerpt } in day.entries" :key="memo.id" class="entry" :data-memo="memo.id"
          @pointerdown="swipe.start($event, memo)" @pointermove="swipe.move" @pointerup="swipe.end"
          @pointercancel="swipe.end" @lostpointercapture="swipe.end" @click.capture="swipe.click"
          :style="{ '--entry-color': categoryFor(memo)?.color }"
        >
          <div class="entry-clip">
          <div v-if="!memo.categoryId" class="archive-underlay" aria-hidden="true"><Archive :size="18" />归档</div>
          <div class="entry-face" :class="{ sortable: !memo.categoryId }">
          <button v-if="!memo.categoryId" class="quick-sort" aria-label="选择备忘分类" aria-haspopup="dialog"
            @click="emit('classify', memo, $event)"><FolderPlus :size="15" />分类</button>
          <button class="entry-text" @click="openMemo(memo, $event)">
            <span class="entry-meta">
              <time :datetime="new Date(memo.createdAt).toISOString()">{{ time.format(memo.createdAt) }}</time>
              <span v-if="draftIds.has(memo.id)" class="entry-draft">有草稿</span>
              <span v-if="memo.categoryId && showCategory" class="entry-category">{{ memo.categoryId === archiveId ? '已归档' : categoryFor(memo)?.name }}</span>
            </span>
            <span v-if="excerpt" class="entry-body" data-memo-body>{{ excerpt.before }}<mark>{{ excerpt.match }}</mark>{{ excerpt.after }}</span>
            <span v-else-if="memo.body.trim()" class="entry-body" data-memo-body>{{ preview(memo) }}</span>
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
          </div>
          </div>
        </li>
      </ul>
    </div>
  </section>
</template>
