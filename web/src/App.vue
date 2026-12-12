<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, shallowRef, watch } from 'vue'
import {
  ArrowLeft, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, CirclePlus, FilePenLine, ImagePlus, NotebookPen,
  Layers, Menu, Pencil, Search, SlidersHorizontal, Trash2, X,
} from 'lucide-vue-next'
import { version } from '../package.json'
import TimelineOverview from './ui/TimelineOverview.vue'
import SheetGrip from './ui/SheetGrip.vue'
import { useToday } from './useToday'
import { searchableBody } from './search'
import ActionTile from './ui/ActionTile.vue'
import UiProgress from './ui/UiProgress.vue'
import UiSwitch from './ui/UiSwitch.vue'
import WorkspaceNav from './ui/WorkspaceNav.vue'
import MemoCalendar from './MemoCalendar.vue'
import { dateOnDay, dayLabel, localDay, monthOf } from './calendar'
import PhotoView from './PhotoView.vue'
import Timeline from './Timeline.vue'
import { isAndroid, memoHost } from './host'
import { copyPhoto } from './photos'
import { readSurfaceFrame, retireSurface, setSurfaceFrame, type SurfaceFrame } from './motion'
import {
  commitMemo, deleteCategory, deleteMemo, discardDraft, makeId, newDraftId,
  normalizedName, readPhoto, readTimeline, writeCategory, writeDraft,
  type Category, type Draft, type Memo, type Photo,
} from './store'

type Workspace = 'memos' | 'mine'
type Panel = 'categories' | 'choose' | 'manage' | 'category-edit' | 'category-delete' | 'memo-delete' | 'discard' | 'photo' | 'calendar'
const palette = [
  { name: '苔绿', color: '#497A64' },
  { name: '海蓝', color: '#507D9C' },
  { name: '藤紫', color: '#8164A0' },
  { name: '赭黄', color: '#A57237' },
  { name: '石榴红', color: '#AF6566' },
  { name: '青灰', color: '#697A82' },
]
const sortNames = new Intl.Collator('zh-CN')
const today = useToday()
const memos = shallowRef<Memo[]>([])
const categories = shallowRef<Category[]>([])
const drafts = ref<Record<string, Draft>>({})
const filter = ref<'all' | 'none' | string>('all')
const query = ref('')
const dayFilter = ref<string>()
const calendarMonth = ref<Date>()
const weekOffset = ref(0)
const searching = ref(false)
const ready = ref(false)
const workspace = ref<Workspace>('memos')
const categoryLabelsKey = 'shijian.timeline.category-labels'
const showCategoryLabels = ref(true)
let timelineAtExit = 0
const loadError = ref(false)
const timeline = ref<HTMLElement>()
const searchInput = ref<HTMLInputElement>()
const resultHeading = ref<HTMLElement>()

const editor = ref<Draft>()
const editorId = ref('')
const initialEditor = ref<Draft & { createdAt?: number }>()
const editorDate = computed(() => {
  const createdAt = initialEditor.value?.createdAt
  return createdAt === undefined ? dateOnDay(today.value) : new Date(createdAt)
})
const editorDateFormat = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'short' })
const composingText = ref('')
const removedPhoto = shallowReactive<{ value?: { photo: Photo; index: number } }>({})
const removingPhotos = shallowReactive(new Set<string>())
const editorDirty = computed(() => {
  const current = editor.value
  if (!current) return false
  if (current.id === newDraftId && !current.body.trim() && !current.photoIds.length) return false
  return !sameDraft(current, initialEditor.value)
})
const restored = ref(false)
const editorError = ref('')
const photoNotice = ref('')
const processingPhotos = ref(false)
const saving = ref(false)
const leavingEditor = ref(false)
const editorLocked = computed(() => saving.value || leavingEditor.value)
const editorBlocked = computed(() => editorLocked.value || processingPhotos.value || !!removingPhotos.size)
const editorShell = ref<HTMLElement>()
let departingEditor: HTMLElement | undefined
let resumeEditor: SurfaceFrame | undefined
const textarea = ref<HTMLTextAreaElement>()
const photoInput = ref<HTMLInputElement>()
const pendingPhotos = shallowReactive(new Map<string, Photo>())
let draftTimer: ReturnType<typeof setTimeout> | undefined
let writes: Promise<boolean> = Promise.resolve(true)

const calendar = ref<InstanceType<typeof MemoCalendar>>()
const panel = ref<Panel>()
const panelHistory: Panel[] = []
const overlayKind = computed(() => panelKind(panel.value))
const departingPanels = new Map<string, HTMLDialogElement>()
let resumePanel: SurfaceFrame | undefined
let drag: { id: number; x: number; y: number; delta: number; horizontal: boolean; surface: 'drawer' | 'photo' } | undefined
let suppressDrawerClick = false
let dragFrame = 0
const dialog = ref<HTMLDialogElement>()
let panelTrigger: HTMLElement | null = null
const categoryForm = ref<Category>()
const categoryNameInput = ref<HTMLInputElement>()
const categoryError = ref('')
const categoryBeingDeleted = computed(() => categories.value.find(category => category.id === categoryForm.value?.id))
const panelBusy = ref(false)
const viewer = ref<{ ids: string[]; index: number }>()
const notice = shallowReactive<{ text: string; view?: () => void }>({ text: '' })
let noticeTimer: ReturnType<typeof setTimeout> | undefined
let shortcutPending = false
let shortcutRunning = false
const readingPositions = new Map<string, number>()
let revealInProgress = false
let editorTrigger: HTMLElement | null = null
let editorReadingTop = 0

const sortedCategories = computed(() => [...categories.value].sort((a, b) => sortNames.compare(a.name, b.name)))
const counts = computed(() => {
  const totals = new Map<string, number>()
  for (const memo of memos.value) {
    const key = memo.categoryId ?? 'none'
    totals.set(key, (totals.get(key) ?? 0) + 1)
  }
  return totals
})
const activeCategory = computed(() => categories.value.find(category => category.id === filter.value))
const editorCategory = computed(() => categories.value.find(category => category.id === editor.value?.categoryId))
const searchTerm = computed(() => normalizedName(query.value))
const readingScope = computed(() => JSON.stringify([filter.value, dayFilter.value ?? '', searchTerm.value]))
const orderedMemos = computed(() => [...memos.value].sort((a, b) => b.createdAt - a.createdAt || b.id.localeCompare(a.id)))
const matchingMemos = computed(() => {
  const term = searchTerm.value
  if (!term && filter.value === 'all') return orderedMemos.value
  return orderedMemos.value.filter(memo =>
    (filter.value === 'all' || (memo.categoryId ?? 'none') === filter.value) &&
    (!term || searchableBody(memo).includes(term)))
})
const memoDates = computed(() => new Map(memos.value.map(memo => [memo.id, localDay(new Date(memo.createdAt))])))
const filtered = computed(() => {
  const day = dayFilter.value
  return day ? matchingMemos.value.filter(memo => memoDates.value.get(memo.id) === day) : matchingMemos.value
})
const matchingDates = computed(() => {
  const counts = new Map<string, number>()
  for (const memo of matchingMemos.value) {
    const day = memoDates.value.get(memo.id)
    if (day) counts.set(day, (counts.get(day) ?? 0) + 1)
  }
  return counts
})
const selectedDayLabel = computed(() => dayFilter.value ? dayLabel.format(dateOnDay(dayFilter.value)) : '')
const editorHasContent = computed(() => !!(composingText.value.trim() || editor.value?.body.trim() || editor.value?.photoIds.length))
const isEditing = computed(() => editor.value?.id !== newDraftId)
const listLabel = computed(() => activeCategory.value?.name ?? (filter.value === 'none' ? '未分类' : '全部备忘'))
const calendarScope = computed(() => query.value.trim() ? listLabel.value + ' · 搜索结果' : filter.value !== 'all' ? listLabel.value : undefined)

const scoped = computed(() => !!searchTerm.value || !!dayFilter.value || filter.value !== 'all')
const draftStatus = computed(() => {
  if (!editor.value || editorError.value) return ''
  if (composingText.value) return '编辑中'
  if (restored.value) return '已恢复草稿'
  if (!editorDirty.value) return ''
  return sameDraft(editor.value, drafts.value[editor.value.id]) ? '草稿已存本机' : '编辑中'
})

async function refresh() {
  if (ready.value && !loadError.value) return true
  loadError.value = false
  try {
    const snapshot = await readTimeline()
    memos.value = snapshot.memos
    categories.value = snapshot.categories
    const cachedDrafts: Record<string, Draft> = {}
    for (const draft of snapshot.drafts) cachedDrafts[draft.id] = draft
    drafts.value = cachedDrafts
    loadError.value = false
    ready.value = true
    void openShortcut()
    return true
  } catch {
    loadError.value = true
    return false
  }
}

function pauseNoticeDismiss() {
  clearTimeout(noticeTimer)
}

function scheduleNoticeDismiss() {
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { notice.text = ''; notice.view = undefined }, notice.view ? 6500 : 2700)
}

function announce(message: string, view?: () => void) {
  notice.text = message
  notice.view = view
  scheduleNoticeDismiss()
}

async function revealMemo(memo: Memo) {
  revealInProgress = true
  try {
    if (searching.value) {
      searching.value = false
      query.value = ''
    }
    if (filter.value !== 'all' && (memo.categoryId ?? 'none') !== filter.value) filter.value = 'all'
    if (dayFilter.value !== localDay(new Date(memo.createdAt))) dayFilter.value = undefined
    switchWorkspace('memos', false)
    await nextTick()
    const row = timeline.value?.querySelector<HTMLElement>('[data-memo="' + memo.id + '"]')
    row?.scrollIntoView({ block: 'nearest' })
    row?.querySelector('button')?.focus({ preventScroll: true })
    clearTimeout(noticeTimer)
    notice.text = ''
    notice.view = undefined
  } finally {
    revealInProgress = false
  }
}

function panelKind(value: Panel | undefined) {
  return value === 'categories' || value === 'photo' || value === 'calendar' ? value : 'sheet'
}

function rememberDeparture(element?: HTMLElement) {
  if (element?.isConnected) setSurfaceFrame(element, 'retire', readSurfaceFrame(element))
}

function setPanel(next?: Panel, opener?: Event) {
  if (panel.value === next) return
  if (!panel.value && next) {
    const trigger = opener?.currentTarget ?? document.activeElement
    panelTrigger = trigger instanceof HTMLElement ? trigger : null
  }
  if (next === undefined || panel.value === undefined || panelKind(next) !== overlayKind.value) {
    if (panel.value) rememberDeparture(dialog.value)
    const retiring = next && departingPanels.get(panelKind(next))
    resumePanel = retiring && retiring.isConnected ? readSurfaceFrame(retiring) : undefined
  }
  panel.value = next
  if (!next) {
    const trigger = panelTrigger
    panelTrigger = null
    void nextTick(() => {
      if (!panel.value && trigger?.getClientRects().length) trigger.focus({ preventScroll: true })
    })
  }
}

function goPanel(next: Panel, opener?: Event) {
  if (editor.value && editorLocked.value) return
  if (panel.value && panel.value !== next) panelHistory.push(panel.value)
  setPanel(next, opener)
}

function closePanels() {
  panelHistory.length = 0
  setPanel()
}

function backPanel() {
  if (panelBusy.value) return
  if (panel.value === 'calendar' && calendar.value?.backToDays()) return
  setPanel(panelHistory.pop())
}

function focusPanel(element: HTMLDialogElement) {
  const focus = panel.value === 'category-edit'
    ? categoryNameInput.value
    : element.querySelector<HTMLElement>('[data-dialog-focus]:not([tabindex="-1"])')
  focus?.focus({ preventScroll: true })
}

function preparePanel(element: Element) {
  if (resumePanel) setSurfaceFrame(element as HTMLElement, 'resume', resumePanel)
  resumePanel = undefined
}

function presentPanel(element: Element) {
  const surface = element as HTMLDialogElement
  // Putting the whole document into the native modal's inert state restyles every timeline row.
  surface.show()
  focusPanel(surface)
}

function retirePanelContent(element: Element) {
  retireSurface(element)
  for (const title of element.querySelectorAll('[id^="panel-title-"]')) title.removeAttribute('id')
}

function dismissPanel(element: Element) {
  drag = undefined
  cancelAnimationFrame(dragFrame)
  const surface = element as HTMLDialogElement
  if (surface.dataset.surface) departingPanels.set(surface.dataset.surface, surface)
  surface.close()
  retirePanelContent(element)
}

function clearDepartingPanel(element: Element) {
  const surface = element as HTMLDialogElement
  const kind = surface.dataset.surface
  if (kind && departingPanels.get(kind) === surface) departingPanels.delete(kind)
}

watch(panel, current => {
  if (current && dialog.value?.open) focusPanel(dialog.value)
}, { flush: 'post' })

function scrollAfterRender(top: number) {
  timelineAtExit = top
  void nextTick(() => { if (timeline.value && workspace.value === 'memos') timeline.value.scrollTop = top })
}

function switchWorkspace(next: Workspace, restore = true) {
  if (workspace.value === next) return
  if (workspace.value === 'memos' && !editor.value) timelineAtExit = timeline.value?.scrollTop ?? 0
  workspace.value = next
  if (next === 'memos' && restore) scrollAfterRender(timelineAtExit)
}

function navigateWorkspace(next: Workspace) {
  if (workspace.value !== next) {
    switchWorkspace(next)
    return
  }
  const scroller = next === 'memos' ? timeline.value : document.querySelector('.workspace-scroll')
  const reduce = document.documentElement.hasAttribute('data-reduce-motion') ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  scroller?.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' })
}

watch(today, () => {
  weekOffset.value = 0
  if (panel.value !== 'calendar') calendarMonth.value = undefined
})

watch(readingScope, (scope, previous) => {
  const top = timeline.value?.getClientRects().length ? timeline.value.scrollTop : timelineAtExit
  if (top > 0) readingPositions.set(previous, top)
  else readingPositions.delete(previous)
  if (!revealInProgress) scrollAfterRender(readingPositions.get(scope) ?? 0)
})

function applyFilter(value: string) {
  closePanels()
  filter.value = value
}

function openCalendar(opener: Event, month?: Date) {
  if (month) calendarMonth.value = monthOf(month)
  else if (dayFilter.value) calendarMonth.value = monthOf(dateOnDay(dayFilter.value))
  else calendarMonth.value ??= monthOf(new Date())
  goPanel('calendar', opener)
}

function selectDay(day: string) {
  calendarMonth.value = monthOf(dateOnDay(day))
  closePanels()
  const changedDate = dayFilter.value !== day
  dayFilter.value = day
  switchWorkspace('memos', !changedDate)
  void nextTick(() => document.querySelector<HTMLElement>('.date-filter')?.focus({ preventScroll: true }))
}

function clearCategory() {
  filter.value = 'all'
  void nextTick(() => document.querySelector<HTMLElement>('[data-open-categories]')?.focus({ preventScroll: true }))
}

function clearDay() {
  dayFilter.value = undefined
  void nextTick(() => document.querySelector<HTMLElement>('[data-tab-memos]')?.focus({ preventScroll: true }))
}

async function openSearch() {
  searching.value = true
  await nextTick()
  searchInput.value?.focus({ preventScroll: true })
}

function finishSearch(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || !searchTerm.value) return
  event.preventDefault()
  resultHeading.value?.focus()
}

function resetQuery() {
  query.value = ''
  searchInput.value?.focus({ preventScroll: true })
}

function clearSearch() {
  query.value = ''
  searching.value = false
  void nextTick(() => document.querySelector<HTMLElement>('[data-open-search]')?.focus())
}

function openEditor(memo?: Memo, fromShortcut = false) {
  if (editor.value || !ready.value || loadError.value) return
  resumeEditor = departingEditor?.isConnected ? readSurfaceFrame(departingEditor) : undefined
  editorReadingTop = workspace.value === 'memos' ? timeline.value?.scrollTop ?? 0 : timelineAtExit
  editorTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  closePanels()
  const key = memo?.id ?? newDraftId
  const savedDraft = drafts.value[key]
  const categoryId = fromShortcut || workspace.value !== 'memos' ? null : activeCategory.value?.id ?? null
  initialEditor.value = memo ?? { id: key, body: '', categoryId, photoIds: [] }
  const contents = savedDraft ?? initialEditor.value
  editor.value = {
    id: key,
    body: contents.body,
    categoryId: contents.categoryId,
    photoIds: [...contents.photoIds],
  }
  editorId.value = memo?.id ?? makeId()
  composingText.value = ''
  removedPhoto.value = undefined
  restored.value = !!savedDraft
  editorError.value = ''
  photoNotice.value = ''
  pendingPhotos.clear()
  if (memo) void nextTick(() => editorShell.value?.querySelector('h1')?.focus({ preventScroll: true }))
  else void focusEditor()
}

async function focusEditor() {
  await nextTick()
  textarea.value?.focus({ preventScroll: true })
  if (isAndroid) {
    try { await memoHost.showKeyboard() } catch { /* The editor remains available to tap. */ }
  }
}

function sameDraft(draft: Draft, saved?: Draft) {
  return !!saved && draft.body === saved.body && draft.categoryId === saved.categoryId &&
    draft.photoIds.length === saved.photoIds.length && draft.photoIds.every((id, i) => id === saved.photoIds[i])
}

function changed() {
  restored.value = false
  clearTimeout(draftTimer)
  draftTimer = setTimeout(() => { void persistEditor() }, 180)
}

function bodyInput(event: Event) {
  const field = event.target as HTMLTextAreaElement & { composing?: boolean }
  if (field.composing || (event as InputEvent).isComposing) {
    composingText.value = field.value
    return
  }
  composingText.value = ''
  changed()
}

function persistEditor(): Promise<boolean> {
  clearTimeout(draftTimer)
  const current = editor.value
  if (!current) return Promise.resolve(true)
  const snapshot: Draft = { ...current, photoIds: [...current.photoIds] }
  const dirty = editorDirty.value
  const additions = snapshot.photoIds
    .map(id => pendingPhotos.get(id))
    .filter((photo): photo is Photo => !!photo)
  writes = writes.then(async () => {
    try {
      const previous = drafts.value[snapshot.id]
      if (dirty && (!sameDraft(snapshot, previous) || additions.length)) {
        await writeDraft(snapshot, additions)
        for (const photo of additions) pendingPhotos.delete(photo.id)
        drafts.value[snapshot.id] = snapshot
      } else if (!dirty && previous) {
        await discardDraft(snapshot.id)
        delete drafts.value[snapshot.id]
      }
      editorError.value = ''
      return true
    } catch {
      editorError.value = '草稿暂未保存。请检查存储空间，再试一次。'
      return false
    }
  })
  return writes
}

function prepareEditor(element: Element) {
  if (resumeEditor) setSurfaceFrame(element as HTMLElement, 'resume', resumeEditor)
  resumeEditor = undefined
}

function dismissEditor(element: Element) {
  departingEditor = element as HTMLElement
  retireSurface(element)
}

function forgetEditor(element: Element) {
  if (departingEditor === element) departingEditor = undefined
}

function finishEditor() {
  rememberDeparture(editorShell.value)
  clearTimeout(draftTimer)
  editor.value = undefined
  initialEditor.value = undefined
  composingText.value = ''
  removedPhoto.value = undefined
  pendingPhotos.clear()
  const trigger = editorTrigger
  const top = editorReadingTop
  editorTrigger = null
  void nextTick(() => {
    if (editor.value) return
    if (timeline.value && workspace.value === 'memos') timeline.value.scrollTop = top
    if (trigger?.isConnected) trigger.focus({ preventScroll: true })
  })
}

async function exitEditor() {
  if (editorBlocked.value) return false
  textarea.value?.blur()
  leavingEditor.value = true
  try {
    await nextTick()
    if (!await persistEditor()) return false
    finishEditor()
    return true
  } finally {
    leavingEditor.value = false
  }
}

async function save() {
  if (!editor.value || !editorHasContent.value || editorBlocked.value) return
  // A direct Save can commit the text currently shown by the keyboard.
  const displayed = textarea.value?.value
  if (displayed !== undefined) editor.value.body = displayed
  textarea.value?.blur()
  composingText.value = ''
  if (!editor.value.body.trim() && !editor.value.photoIds.length) return
  saving.value = true
  try {
    if (!await persistEditor()) return
    const wasNew = editor.value.id === newDraftId
    const memo = await commitMemo({ ...editor.value, photoIds: [...editor.value.photoIds] }, editorId.value)
    delete drafts.value[editor.value.id]
    memos.value = [...memos.value.filter(item => item.id !== memo.id), memo]
    finishEditor()
    const categoryName = categories.value.find(category => category.id === memo.categoryId)?.name
    const hidden = workspace.value !== 'memos' || !filtered.value.some(item => item.id === memo.id)
    const readingHistory = wasNew && editorReadingTop > 160
    announce(
      categoryName ? '已保存到「' + categoryName + '」' : '已保存',
      hidden || readingHistory ? () => { void revealMemo(memo) } : undefined,
    )
  } catch {
    editorError.value = '没能保存备忘。内容已保留，请重试。'
  } finally {
    saving.value = false
  }
}

async function choosePhotos(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!editor.value || !files.length) return
  const target = editor.value
  processingPhotos.value = true
  photoNotice.value = ''
  let failed = 0
  try {
    for (const file of files) {
      try {
        const photo = await copyPhoto(file)
        pendingPhotos.set(photo.id, photo)
        target.photoIds.push(photo.id)
      } catch {
        failed++
      }
    }
    if (failed < files.length) await persistEditor()
    if (failed) photoNotice.value = failed + ' 张照片无法读取。可以重新选择。'
  } finally {
    processingPhotos.value = false
    // A warm launcher intent may arrive while the picker is returning.
    void openShortcut()
  }
}

async function removePhoto(id: string) {
  const current = editor.value
  if (!current || editorBlocked.value) return
  removingPhotos.add(id)
  try {
    const photo = pendingPhotos.get(id) ?? await readPhoto(id)
    if (editor.value !== current || editorLocked.value) return
    const index = current.photoIds.indexOf(id)
    if (index < 0) return
    removedPhoto.value = photo ? { photo, index } : undefined
    current.photoIds.splice(index, 1)
    pendingPhotos.delete(id)
    changed()
  } catch {
    photoNotice.value = '暂时无法移除照片。请再试一次。'
  } finally {
    removingPhotos.delete(id)
  }
}

function undoRemovePhoto() {
  const current = editor.value
  const removed = removedPhoto.value
  if (!current || !removed || editorBlocked.value) return
  pendingPhotos.set(removed.photo.id, removed.photo)
  current.photoIds.splice(removed.index, 0, removed.photo.id)
  removedPhoto.value = undefined
  changed()
}

function openPhoto(ids: string[], index: number, opener: Event) {
  if (editor.value && editorBlocked.value) return
  viewer.value = { ids: [...ids], index }
  goPanel('photo', opener)
}

function selectCategory(id: string | null) {
  if (!editor.value || editorBlocked.value) return
  if (editor.value.categoryId !== id) {
    editor.value.categoryId = id
    changed()
  }
  closePanels()
}

function stepPhoto(delta: number) {
  const current = viewer.value
  if (!current) return
  current.index = Math.max(0, Math.min(current.ids.length - 1, current.index + delta))
}

function startDrag(event: PointerEvent, surface: 'drawer' | 'photo') {
  if (!event.isPrimary || event.button !== 0 || event.target === dialog.value) return
  if (surface === 'photo' && (viewer.value?.ids.length ?? 0) < 2) return
  suppressDrawerClick = false
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, delta: 0, horizontal: false, surface }
}

function moveDrag(event: PointerEvent) {
  if (!drag || drag.id !== event.pointerId) return
  const element = event.currentTarget as HTMLElement
  const dx = event.clientX - drag.x
  const dy = event.clientY - drag.y
  if (!drag.horizontal) {
    if (Math.abs(dy) > 9 && Math.abs(dy) >= Math.abs(dx)) {
      drag = undefined
      return
    }
    if (Math.abs(dx) < 9) return
    drag.horizontal = true
    element.setPointerCapture(event.pointerId)
    element.classList.add('is-dragging')
  }
  drag.delta = dx
  const photo = viewer.value
  const offset = drag.surface === 'drawer'
    ? Math.min(0, dx) + Math.max(0, dx) * .12
    : dx * (photo && (dx > 0 ? photo.index === 0 : photo.index === photo.ids.length - 1) ? .18 : .64)
  cancelAnimationFrame(dragFrame)
  dragFrame = requestAnimationFrame(() => element.style.setProperty('--drag-x', offset + 'px'))
}

function endDrag(event: PointerEvent) {
  if (!drag || drag.id !== event.pointerId) return
  if (event.type === 'lostpointercapture' && event.target !== event.currentTarget) return
  const element = event.currentTarget as HTMLElement
  const { delta, surface, horizontal } = drag
  drag = undefined
  cancelAnimationFrame(dragFrame)
  element.classList.remove('is-dragging')
  const threshold = Math.min(64, element.clientWidth * .18)
  if (surface === 'drawer' && horizontal) {
    suppressDrawerClick = true
    if (event.type === 'pointerup' && delta < -threshold) {
      backPanel()
      return
    }
  }
  element.style.removeProperty('--drag-x')
  if (surface === 'photo' && event.type === 'pointerup' && Math.abs(delta) > threshold) {
    stepPhoto(delta < 0 ? 1 : -1)
  }
}

function prepareDrawerClick(event: MouseEvent) {
  if (panel.value !== 'categories' || event.detail === 0 || !suppressDrawerClick) return
  event.preventDefault()
  event.stopPropagation()
}

const categoryForms = new Map<string, Category>()

function editCategory(category?: Category) {
  categoryError.value = ''
  const unusedColor = palette.find(choice => !categories.value.some(existing => existing.color === choice.color))
  const key = category?.id ?? 'new'
  categoryForm.value = categoryForms.get(key) ?? (category
    ? { ...category }
    : { id: makeId(), name: '', color: unusedColor?.color ?? palette[categories.value.length % palette.length].color })
  categoryForms.set(key, categoryForm.value)
  goPanel('category-edit')
}

async function saveCategory() {
  if (!categoryForm.value || panelBusy.value) return
  const category = { ...categoryForm.value, name: categoryForm.value.name.trim() }
  categoryError.value = ''
  if (!category.name) {
    categoryError.value = '请输入分类名称。'
    categoryNameInput.value?.focus()
    return
  }
  panelBusy.value = true
  try {
    await writeCategory(category)
    categoryForms.delete(categories.value.some(item => item.id === category.id) ? category.id : 'new')
    const next = categories.value.filter(item => item.id !== category.id)
    categories.value = [...next, category]
    if (panelHistory[panelHistory.length - 1] === 'choose') selectCategory(category.id)
    else {
      setPanel(panelHistory.pop())
      announce('分类已保存')
    }
  } catch (error) {
    categoryError.value = error instanceof Error && error.message === '已存在同名分类。'
      ? error.message
      : '没能保存分类，请重试。'
  } finally {
    panelBusy.value = false
  }
}

async function confirmCategoryDeletion() {
  const category = categoryBeingDeleted.value
  if (!category || panelBusy.value) return
  panelBusy.value = true
  categoryError.value = ''
  try {
    await deleteCategory(category.id)
    categoryForms.delete(category.id)
    categories.value = categories.value.filter(item => item.id !== category.id)
    memos.value = memos.value.map(memo => memo.categoryId === category.id ? { ...memo, categoryId: null } : memo)
    for (const draft of Object.values(drafts.value)) {
      if (draft.categoryId === category.id) draft.categoryId = null
    }
    if (filter.value === category.id) filter.value = 'all'
    if (editor.value?.categoryId === category.id) editor.value.categoryId = null
    panelHistory.pop() // Skip the form for the deleted category.
    setPanel(panelHistory.pop())
    announce('分类已删除')
  } catch {
    categoryError.value = '没能删除分类，请重试。'
  } finally {
    panelBusy.value = false
  }
}

async function confirmMemoDeletion() {
  const id = editor.value?.id
  if (!id || id === newDraftId || panelBusy.value) return
  panelBusy.value = true
  try {
    clearTimeout(draftTimer)
    await writes
    await deleteMemo(id)
    memos.value = memos.value.filter(memo => memo.id !== id)
    delete drafts.value[id]
    closePanels()
    finishEditor()
    announce('备忘已删除')
  } catch {
    editorError.value = '没能删除备忘，请重试。'
    closePanels()
  } finally {
    panelBusy.value = false
  }
}

async function confirmDiscard() {
  const id = editor.value?.id
  if (!id || panelBusy.value) return
  panelBusy.value = true
  try {
    clearTimeout(draftTimer)
    await writes
    await discardDraft(id)
    delete drafts.value[id]
    closePanels()
    finishEditor()
  } catch {
    editorError.value = '没能清除草稿，请重试。'
    closePanels()
  } finally {
    panelBusy.value = false
  }
}

async function openShortcut() {
  if (!shortcutPending || shortcutRunning || !ready.value || loadError.value || editorBlocked.value || panelBusy.value) return
  shortcutPending = false
  shortcutRunning = true
  try {
    if (editor.value?.id === newDraftId) {
      closePanels()
      await focusEditor()
    } else if (!editor.value || await exitEditor()) {
      openEditor(undefined, true)
    }
  } finally {
    shortcutRunning = false
    if (shortcutPending) void openShortcut()
  }
}

async function readShortcut() {
  try {
    if ((await memoHost.consumeShortcut()).compose) {
      shortcutPending = true
      await openShortcut()
    }
  } catch { /* The ordinary app entry is still usable. */ }
}

function back(event?: Event) {
  const handled = !!(panel.value || editor.value || workspace.value !== 'memos' || searching.value || dayFilter.value || filter.value !== 'all')
  if (!handled) return
  event?.preventDefault()
  if (panel.value) backPanel()
  else if (editor.value) void exitEditor()
  else if (workspace.value !== 'memos') switchWorkspace('memos')
  else if (searching.value) clearSearch()
  else if (dayFilter.value) clearDay()
  else clearCategory()
}

function flushWhenHidden(event: Event) {
  if (!saving.value && !leavingEditor.value && !panelBusy.value && (event.type === 'pagehide' || document.hidden)) void persistEditor()
}

function markPointerInput() {
  const root = document.documentElement
  if (!root.hasAttribute('data-pointer-input')) root.setAttribute('data-pointer-input', '')
}

const displayTextEvents = ['selectstart', 'contextmenu', 'dragstart']

function suppressDisplayTextGesture(event: Event) {
  const target = event.target instanceof Element ? event.target :
    event.target instanceof Node ? event.target.parentElement : null
  if (target && !target.closest('[data-memo-body]')) event.preventDefault()
}

function handleKey(event: KeyboardEvent) {
  if (event.key === 'Tab' || event.key.startsWith('Arrow')) {
    document.documentElement.removeAttribute('data-pointer-input')
  }
  if (event.defaultPrevented || event.isComposing) return
  if (event.key === 'Escape') back(event)
  if (event.key !== 'Tab' || !panel.value || !dialog.value?.open) return
  const controls = Array.from(dialog.value.querySelectorAll<HTMLElement>(
    'button, input, textarea, select, a[href], [tabindex]',
  )).filter(control => control.tabIndex >= 0 && !control.matches(':disabled') && control.getClientRects().length)
  const active = document.activeElement
  if (!controls.includes(active as HTMLElement) || active === controls[event.shiftKey ? 0 : controls.length - 1]) {
    event.preventDefault()
    controls[event.shiftKey ? controls.length - 1 : 0]?.focus()
  }
}

function containPanelFocus(event: FocusEvent) {
  const surface = dialog.value
  if (panel.value && surface?.open && !surface.contains(event.target as Node)) focusPanel(surface)
}

async function syncHostPreferences() {
  try {
    const preferences = await memoHost.systemPreferences()
    const root = document.documentElement
    root.dataset.hostTheme = preferences.dark ? 'dark' : 'light'
    if (preferences.reduceMotion) root.setAttribute('data-reduce-motion', '')
    else root.removeAttribute('data-reduce-motion')
  } catch { /* CSS follows the browser's system preferences. */ }
}

function updateVisibleHeight() {
  const viewport = window.visualViewport
  if (viewport && viewport.height && viewport.scale === 1) {
    document.documentElement.style.setProperty('--visible-height', Math.floor(viewport.height) + 'px')
  }
}

onMounted(() => {
  try {
    showCategoryLabels.value = localStorage.getItem(categoryLabelsKey) !== 'off'
  } catch { /* The default is available if browser storage is restricted. */ }
  void refresh()
  updateVisibleHeight()
  window.visualViewport?.addEventListener('resize', updateVisibleHeight)
  window.addEventListener('shijian-back', back)
  window.addEventListener('keydown', handleKey)
  window.addEventListener('focusin', containPanelFocus)
  window.addEventListener('pointerdown', markPointerInput, { capture: true, passive: true })
  window.addEventListener('pagehide', flushWhenHidden)
  document.addEventListener('visibilitychange', flushWhenHidden)
  displayTextEvents.forEach(type => document.addEventListener(type, suppressDisplayTextGesture, true))
  if (isAndroid) {
    window.addEventListener('shijian-shortcut', readShortcut)
    window.addEventListener('shijian-preferences', syncHostPreferences)
    void syncHostPreferences()
    void readShortcut()
  }
})

watch(showCategoryLabels, enabled => {
  try { localStorage.setItem(categoryLabelsKey, enabled ? 'on' : 'off') } catch { /* Keep the setting for this session. */ }
})

watch([editorBlocked, panelBusy], () => { void openShortcut() })

onBeforeUnmount(() => {
  clearTimeout(draftTimer)
  clearTimeout(noticeTimer)
  cancelAnimationFrame(dragFrame)
  window.removeEventListener('shijian-shortcut', readShortcut)
  window.removeEventListener('shijian-preferences', syncHostPreferences)
  window.visualViewport?.removeEventListener('resize', updateVisibleHeight)
  window.removeEventListener('shijian-back', back)
  window.removeEventListener('keydown', handleKey)
  window.removeEventListener('focusin', containPanelFocus)
  window.removeEventListener('pointerdown', markPointerInput, true)
  window.removeEventListener('pagehide', flushWhenHidden)
  document.removeEventListener('visibilitychange', flushWhenHidden)
  displayTextEvents.forEach(type => document.removeEventListener(type, suppressDisplayTextGesture, true))
})
</script>

<template>
  <div v-show="!editor" class="app-shell" :aria-hidden="!!panel || undefined">
    <div v-show="workspace === 'memos'" class="workspace-screen timeline-screen">
    <header class="topbar">
      <button class="icon-button" data-open-categories aria-haspopup="dialog" aria-label="分类" :aria-expanded="panel === 'categories'" @click="goPanel('categories', $event)">
        <Menu :size="22" aria-hidden="true" />
      </button>
      <div v-if="searching" class="memo-field search-field" role="search">
        <Search :size="17" aria-hidden="true" />
        <input ref="searchInput" v-model="query" type="search" :aria-label="filter === 'all' ? '搜索备忘正文' : '搜索「' + listLabel + '」的备忘正文'" :placeholder="filter === 'all' ? '搜索备忘' : '在' + listLabel + '中搜索'" enterkeyhint="search" @keydown.enter="finishSearch">
        <button v-if="query" type="button" class="icon-button search-clear" aria-label="清除搜索词" @pointerdown.prevent @click="resetQuery">
          <X :size="16" aria-hidden="true" />
        </button>
      </div>
      <div v-else class="brand">
        <span class="brand-mark"><NotebookPen :size="20" aria-hidden="true" /></span>
        <h1>时笺</h1>
      </div>
      <button v-if="searching" class="icon-button" aria-label="关闭搜索" @click="clearSearch">
        <X :size="21" aria-hidden="true" />
      </button>
      <button v-else class="icon-button" aria-label="搜索" data-open-search @click="openSearch">
        <Search :size="22" aria-hidden="true" />
      </button>
    </header>

    <div v-if="dayFilter || filter !== 'all'" class="scope-bar">
      <div v-if="filter !== 'all'" class="scope-chip">
        <button class="scope-value" @click="goPanel('categories', $event)" :aria-label="'更改分类：' + listLabel">
          <span class="category-dot" :style="{ '--entry-color': activeCategory?.color }" aria-hidden="true"></span>{{ listLabel }}
        </button>
        <button class="scope-clear" aria-label="清除分类筛选" @click="clearCategory"><X :size="16" aria-hidden="true" /></button>
      </div>
      <div v-if="dayFilter" class="scope-chip date-scope">
        <button class="scope-value date-filter" @click="openCalendar" aria-label="更改正在查看的日期">
          <CalendarDays :size="15" aria-hidden="true" />{{ selectedDayLabel }}
        </button>
        <button class="scope-clear" aria-label="清除日期" @click="clearDay"><X :size="16" aria-hidden="true" /></button>
      </div>
    </div>
    <main ref="timeline" class="timeline-scroll" aria-label="备忘时间线">
      <div class="timeline-layout" :class="{ 'with-overview': ready && !loadError && !scoped }">
        <TimelineOverview v-if="ready && !loadError && !scoped" v-model:offset="weekOffset" :today="today" :total="memos.length"
          :counts="matchingDates" :expanded="panel === 'calendar'" @calendar="openCalendar" @select="selectDay" />
        <div class="timeline-inner">
          <div v-if="ready && scoped" class="result-heading">
            <h2 ref="resultHeading" tabindex="-1">{{ searchTerm ? '搜索结果' : '筛选结果' }}<span>{{ filtered.length }} 条</span></h2>
            <button class="week-calendar" aria-label="日历回看" aria-haspopup="dialog" :aria-expanded="panel === 'calendar'" @click="openCalendar">
              <CalendarDays :size="17" aria-hidden="true" />日历回看
            </button>
          </div>
          <div v-if="loadError" class="empty" role="alert">
            <h2>暂时无法打开本机备忘</h2>
            <button class="text-button" @click="refresh">重试</button>
          </div>
          <UiProgress v-else-if="!ready" label="正在打开备忘" />
          <Timeline
            v-else :memos="filtered" :term="searchTerm" :categories="categories" :show-category="showCategoryLabels && filter === 'all'"
            :drafts="drafts" :today="today"
            :empty="dayFilter ? 'day' : query.trim() ? 'search' : filter === 'all' ? 'all' : 'category'"
            @edit="openEditor" @photo="openPhoto" @reset-search="resetQuery" @clear-day="clearDay" @calendar="openCalendar"
          />
        </div>
      </div>
    </main>
    </div>
    <div v-if="workspace === 'mine'" class="workspace-screen mine-screen">
      <header class="topbar mine-bar">
        <span class="local-avatar" aria-hidden="true"><NotebookPen :size="24" /><i v-if="ready && !loadError"></i></span>
        <h1>我的</h1>
      </header>
      <main class="workspace-scroll" aria-label="我的备忘">
        <div class="mine-inner">
          <dl v-if="ready && !loadError" class="memo-summary">
            <div><dt>备忘</dt><dd>{{ memos.length }}</dd></div>
            <div><dt>分类</dt><dd>{{ categories.length }}</dd></div>
          </dl>
          <div class="mine-tiles">
            <ActionTile :icon="CalendarDays" title="日历" detail="回看某一天" tone="blue" aria-label="打开日历"
              :aria-expanded="panel === 'calendar'" :disabled="!ready || loadError" @click="openCalendar" />
            <ActionTile :icon="SlidersHorizontal" title="管理分类" detail="新建、改名与换色" tone="yellow" aria-label="管理分类"
              :disabled="!ready || loadError" @click="goPanel('manage', $event)" />
          </div>
          <section class="mine-preferences" aria-labelledby="mine-preferences">
            <h2 id="mine-preferences">显示设置</h2>
            <UiSwitch v-model="showCategoryLabels">在时间线显示分类标签</UiSwitch>
          </section>
          <p class="app-version">时笺 {{ version }}</p>
        </div>
      </main>
    </div>

    <div class="compose-dock">
      <WorkspaceNav :active="workspace" @navigate="navigateWorkspace" />
      <button v-if="ready && !loadError" class="compose-button" type="button"
        :aria-label="drafts[newDraftId] ? '继续草稿' : '新建'" @click="openEditor()">
        <Pencil :size="21" aria-hidden="true" />
        <span>{{ drafts[newDraftId] ? '继续草稿' : '新建' }}</span>
        <i v-if="drafts[newDraftId]" class="dock-draft-mark" aria-hidden="true"></i>
      </button>
    </div>
  </div>

  <Transition name="page" @before-enter="prepareEditor" @before-leave="dismissEditor" @after-leave="forgetEditor">
  <div v-if="editor" ref="editorShell" class="editor-shell" :aria-hidden="!!panel || undefined">
    <header class="topbar editor-bar">
      <button class="icon-button" :aria-label="workspace === 'mine' ? '返回我的' : '返回时间线'" :disabled="editorBlocked" @click="exitEditor">
        <ArrowLeft :size="23" aria-hidden="true" />
      </button>
      <h1 tabindex="-1">{{ isEditing ? '编辑备忘' : '新建备忘' }}</h1>
      <button class="save-button" :disabled="!editorHasContent || editorBlocked" @click="save">
        {{ saving ? '保存中' : '保存' }}
      </button>
    </header>
    <p v-if="editorError" class="form-error editor-error" role="alert">{{ editorError }}</p>
    <main class="editor-scroll">
      <div class="editor-inner">
        <div class="writing-paper">
          <div class="paper-heading">
            <time :datetime="localDay(editorDate)">{{ editorDateFormat.format(editorDate) }}</time>
            <span v-if="draftStatus" class="draft-hint">
              <component :is="draftStatus === '编辑中' ? FilePenLine : Check" :size="14" aria-hidden="true" />{{ draftStatus }}
            </span>
          </div>
          <div class="editor-tools">
            <button class="category-chip" :disabled="editorBlocked" @click="goPanel('choose', $event)">
              <span class="category-dot" :style="{ '--entry-color': editorCategory?.color }" aria-hidden="true"></span>
              <span>{{ editorCategory?.name ?? '未分类' }}</span>
              <ChevronDown :size="16" aria-hidden="true" />
            </button>
            <input ref="photoInput" hidden type="file" accept="image/*" multiple :disabled="editorBlocked" @change="choosePhotos">
            <button class="attach-photo" aria-label="添加照片" :disabled="editorBlocked" @click="photoInput?.click()">
              <ImagePlus :size="18" aria-hidden="true" />添加照片
            </button>
          </div>
          <div class="editor-writing" :data-body="composingText || editor.body">
            <textarea
              ref="textarea" v-model="editor.body" data-memo-body rows="3" aria-label="备忘正文" placeholder="写点什么…"
              :readonly="editorLocked" @input="bodyInput" @compositionend="composingText = ''; changed()"
              @keydown.ctrl.enter.prevent="event => { if (!event.isComposing) save() }"
              @keydown.meta.enter.prevent="event => { if (!event.isComposing) save() }"
            ></textarea>
          </div>
        </div>
        <ul v-if="editor.photoIds.length" class="editor-photos" aria-label="已选照片">
          <li v-for="(id, index) in editor.photoIds" :key="id">
            <button class="photo-tile" :disabled="editorBlocked" :aria-label="'查看第 ' + (index + 1) + ' 张照片'" @click="openPhoto(editor.photoIds, index, $event)">
              <PhotoView :id="id" :local="pendingPhotos.get(id)?.thumbnail" label="" />
            </button>
            <button
              class="photo-remove" :aria-busy="removingPhotos.has(id) || undefined" :aria-label="'移除第 ' + (index + 1) + ' 张照片'" :disabled="editorBlocked"
              @click="removePhoto(id)"
            ><X :size="18" aria-hidden="true" /></button>
          </li>
        </ul>
        <div v-if="removedPhoto.value" class="photo-undo" aria-live="polite">
          <span>已移除照片</span>
          <button class="text-button" :disabled="editorBlocked" @click="undoRemovePhoto">撤销移除</button>
        </div>
        <UiProgress v-if="processingPhotos" label="正在保存照片…" />
        <p v-if="photoNotice" class="form-error" role="alert">{{ photoNotice }}</p>
        <div v-if="isEditing || editorDirty" class="editor-actions">
          <button v-if="editorDirty" class="text-button" :disabled="editorBlocked" @click="goPanel('discard', $event)">放弃草稿</button>
          <button v-if="isEditing" class="text-button destructive" :disabled="editorBlocked" @click="goPanel('memo-delete', $event)">
            <Trash2 :size="17" aria-hidden="true" />删除备忘
          </button>
        </div>
      </div>
    </main>
  </div>

  </Transition>
  <Transition name="veil">
    <div v-if="panel" class="panel-veil" aria-hidden="true" @click="backPanel"></div>
  </Transition>
  <Transition name="overlay" @before-enter="preparePanel" @enter="presentPanel" @before-leave="dismissPanel" @after-leave="clearDepartingPanel">
  <dialog
    v-if="panel" :key="overlayKind" :data-surface="overlayKind" ref="dialog" class="panel"
    :class="{ drawer: panel === 'categories', 'viewer-panel': panel === 'photo', 'calendar-panel': panel === 'calendar' }"
    aria-modal="true" :aria-label="panel === 'photo' ? '照片预览' : panel === 'categories' ? '备忘分类' : undefined"
    :aria-labelledby="panel !== 'photo' && panel !== 'categories' ? 'panel-title-' + panel : undefined"
    @cancel.prevent="backPanel" @click.self="backPanel" @click.capture="prepareDrawerClick"
    @pointerdown="panel === 'categories' && startDrag($event, 'drawer')"
    @pointermove="panel === 'categories' && moveDrag($event)"
    @pointerup="panel === 'categories' && endDrag($event)"
    @pointercancel="panel === 'categories' && endDrag($event)"
    @lostpointercapture="panel === 'categories' && endDrag($event)"
    @keydown.left="panel === 'photo' && stepPhoto(-1)" @keydown.right="panel === 'photo' && stepPhoto(1)"
  >
    <SheetGrip v-if="panel === 'calendar' || panel === 'manage' || panel === 'choose' || panel === 'category-edit'"
      :key="panel" :busy="panelBusy" @dismiss="panel === 'calendar' ? closePanels() : backPanel()" />
    <Transition name="replace" @before-leave="retirePanelContent">
    <div v-if="panel === 'categories'" class="panel-content drawer-content">
      <div class="panel-heading">
        <h2>分类</h2>
        <button class="icon-button" aria-label="关闭分类" data-dialog-focus @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <div class="drawer-list">
        <button class="category-row" :aria-pressed="filter === 'all'" @click="applyFilter('all')">
          <Layers :size="19" aria-hidden="true" /><span>全部备忘</span><span class="row-count">{{ memos.length }}</span>
        </button>
        <button class="category-row" :aria-pressed="filter === 'none'" @click="applyFilter('none')">
          <span class="category-dot" aria-hidden="true"></span><span>未分类</span><span class="row-count">{{ counts.get('none') ?? 0 }}</span>
        </button>
        <button
          v-for="category in sortedCategories" :key="category.id" class="category-row"
          :aria-pressed="filter === category.id" @click="applyFilter(category.id)"
        >
          <span class="category-dot" :style="{ '--entry-color': category.color }" aria-hidden="true"></span>
          <span>{{ category.name }}</span><span class="row-count">{{ counts.get(category.id) ?? 0 }}</span>
        </button>
      </div>
      <button class="manage-button" @click="goPanel('manage')">
        <SlidersHorizontal :size="19" aria-hidden="true" />管理分类
      </button>
    </div>

    <MemoCalendar
      v-else-if="panel === 'calendar' && calendarMonth" ref="calendar" :today="today" :month="calendarMonth" :selected="dayFilter"
      :counts="matchingDates" :scope="calendarScope" @month="calendarMonth = $event"
      @select="selectDay" @close="closePanels"
    />

    <div v-else-if="panel === 'choose'" class="panel-content">
      <div class="panel-heading">
        <h2 id="panel-title-choose">选择分类</h2>
        <button class="icon-button" aria-label="关闭选择分类" data-dialog-focus @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <button class="category-row" :aria-pressed="!editor?.categoryId" @click="selectCategory(null)">
        <span class="category-dot" aria-hidden="true"></span><span>未分类</span>
        <Check v-if="!editor?.categoryId" :size="19" aria-hidden="true" />
      </button>
      <button
        v-for="category in sortedCategories" :key="category.id" class="category-row"
        :aria-pressed="editor?.categoryId === category.id" @click="selectCategory(category.id)"
      >
        <span class="category-dot" :style="{ '--entry-color': category.color }" aria-hidden="true"></span><span>{{ category.name }}</span>
        <Check v-if="editor?.categoryId === category.id" :size="19" aria-hidden="true" />
      </button>
      <button class="text-button panel-add" @click="editCategory()"><CirclePlus :size="20" aria-hidden="true" />新建分类</button>
    </div>

    <div v-else-if="panel === 'manage'" class="panel-content">
      <div class="panel-heading">
        <h2 id="panel-title-manage">管理分类</h2>
        <button class="icon-button" :aria-label="panelHistory.length ? '返回分类侧栏' : '关闭分类管理'" data-dialog-focus @click="backPanel"><ArrowLeft :size="22" aria-hidden="true" /></button>
      </div>
      <button v-for="category in sortedCategories" :key="category.id" class="category-row" @click="editCategory(category)">
        <span class="category-dot" :style="{ '--entry-color': category.color }" aria-hidden="true"></span>
        <span>{{ category.name }}</span><Pencil :size="16" aria-hidden="true" />
      </button>
      <button class="text-button panel-add" @click="editCategory()"><CirclePlus :size="20" aria-hidden="true" />新建分类</button>
    </div>

    <form v-else-if="panel === 'category-edit' && categoryForm" class="panel-content category-form" @submit.prevent="saveCategory">
      <div class="panel-heading">
        <h2 id="panel-title-category-edit">{{ categories.some(category => category.id === categoryForm?.id) ? '编辑分类' : '新建分类' }}</h2>
        <button type="button" class="icon-button" aria-label="返回" :disabled="panelBusy" @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <div class="category-name-field">
        <label class="field-label" for="category-name">分类名称</label>
        <input id="category-name" ref="categoryNameInput" v-model="categoryForm.name" class="memo-field name-input"
          placeholder="例如：旅行" maxlength="32" :aria-invalid="!!categoryError"
          :aria-describedby="categoryError ? 'category-error' : undefined"
          enterkeyhint="done" :readonly="panelBusy" @input="categoryError = ''">
        <p v-if="categoryError" id="category-error" class="form-error" role="alert">{{ categoryError }}</p>
      </div>
      <fieldset class="palette">
        <legend>颜色</legend>
        <label v-for="choice in palette" :key="choice.color" class="swatch" :style="{ '--swatch': choice.color }">
          <input v-model="categoryForm.color" type="radio" name="category-color" :value="choice.color" :aria-label="choice.name" :disabled="panelBusy">
          <span><Check v-if="categoryForm.color === choice.color" :size="17" aria-hidden="true" /></span>
        </label>
      </fieldset>
      <div class="panel-actions">
        <button v-if="categories.some(category => category.id === categoryForm?.id)" type="button" class="text-button destructive"
          :disabled="panelBusy" @click="categoryError = ''; goPanel('category-delete')">删除分类</button>
        <button class="save-button" type="submit" :disabled="panelBusy">保存分类</button>
      </div>
    </form>

    <div v-else-if="panel === 'category-delete' && categoryBeingDeleted" class="panel-content confirmation">
      <h2 id="panel-title-category-delete">删除「{{ categoryBeingDeleted.name }}」？</h2>
      <p>这个分类的备忘会移到「未分类」。</p>
      <p v-if="categoryError" class="form-error" role="alert">{{ categoryError }}</p>
      <div class="panel-actions">
        <button class="text-button" data-dialog-focus :disabled="panelBusy" @click="backPanel">取消</button>
        <button class="danger-button" :disabled="panelBusy" @click="confirmCategoryDeletion">删除分类</button>
      </div>
    </div>

    <div v-else-if="panel === 'memo-delete' || panel === 'discard'" class="panel-content confirmation">
      <h2 :id="'panel-title-' + panel">{{ panel === 'memo-delete' ? '删除这条备忘？' : '放弃这次修改？' }}</h2>
      <p>{{ panel === 'memo-delete' ? '正文和附带的照片将从时笺删除。' : '本次未保存的内容将清除。' }}</p>
      <div class="panel-actions">
        <button class="text-button" data-dialog-focus :disabled="panelBusy" @click="backPanel">取消</button>
        <button class="danger-button" :disabled="panelBusy"
          @click="panel === 'memo-delete' ? confirmMemoDeletion() : confirmDiscard()">
          {{ panel === 'memo-delete' ? '删除备忘' : '放弃草稿' }}
        </button>
      </div>
    </div>

    <div v-else-if="panel === 'photo' && viewer" class="panel-content viewer">
      <div class="viewer-bar">
        <span>{{ viewer.index + 1 }} / {{ viewer.ids.length }}</span>
        <button class="icon-button" aria-label="关闭照片" data-dialog-focus @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <div class="viewer-stage" @pointerdown="startDrag($event, 'photo')" @pointermove="moveDrag"
        @pointerup="endDrag" @pointercancel="endDrag" @lostpointercapture="endDrag">
        <PhotoView :id="viewer.ids[viewer.index]" :local="pendingPhotos.get(viewer.ids[viewer.index])?.original" :label="'第 ' + (viewer.index + 1) + ' 张照片'" full />
      </div>
      <div v-if="viewer.ids.length > 1" class="viewer-navigation">
        <button class="icon-button" aria-label="上一张" :disabled="viewer.index === 0" @click="stepPhoto(-1)">
          <ChevronLeft :size="24" aria-hidden="true" />
        </button>
        <button class="icon-button" aria-label="下一张" :disabled="viewer.index === viewer.ids.length - 1" @click="stepPhoto(1)">
          <ChevronRight :size="24" aria-hidden="true" />
        </button>
      </div>
    </div>
    </Transition>
  </dialog>
  </Transition>
  <Transition name="feedback">
    <div v-if="notice.text" class="notice" :aria-hidden="!!panel || undefined" @focusin="pauseNoticeDismiss" @focusout="scheduleNoticeDismiss">
      <span class="notice-icon" aria-hidden="true"><Check :size="16" /></span>
      <span role="status">{{ notice.text }}</span>
      <button v-if="notice.view" type="button" @click="notice.view">查看</button>
    </div>
  </Transition>
</template>
