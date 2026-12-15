<script setup lang="ts">
import { computed, markRaw, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, shallowRef, watch } from 'vue'
import {
  Archive, Ellipsis, ArrowLeft, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, CirclePlus, FilePenLine, ImagePlus, NotebookPen,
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
  archiveId, moveMemo, commitMemo, deleteCategory, deleteMemo, discardDraft, makeId, newDraftId,
  normalizedName, readPhoto, readTimeline, writeCategory, writeDraft,
  type Category, type Draft, type Memo, type Photo,
} from './store'

type Workspace = 'memos' | 'mine'
type Panel = 'more' | 'categories' | 'choose' | 'manage' | 'category-edit' | 'category-delete' | 'memo-delete' | 'discard' | 'photo' | 'calendar'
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
const searchAll = ref(true)
const globalSearch = computed(() => searching.value && searchAll.value)
const visibleDay = computed(() => globalSearch.value ? undefined : dayFilter.value)
const visibleFilter = computed(() => globalSearch.value ? 'all' : filter.value)
const inbox = computed(() => visibleFilter.value === 'none' && !visibleDay.value)
const filing = ref(false)
const quickMemo = shallowRef<Memo>()
const archiveLabel = computed(() => categories.value.some(c => normalizedName(c.name) === '归档') ? '归档（系统）' : '归档')
const systemArchive = computed<Category>(() => ({ id: archiveId, name: archiveLabel.value, color: '#697A82' }))
const archiveAndCategories = computed(() => [systemArchive.value, ...sortedCategories.value])
const choosingId = computed(() => editor.value?.categoryId ?? quickMemo.value?.categoryId ?? null)
let priorDayFilter = 'all'
const weekFor = (day: string) => {
  const now = dateOnDay(today.value)
  const days = Math.round((dateOnDay(day).getTime() - now.getTime()) / 86400000)
  return Math.floor((days + now.getDay()) / 7)
}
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
const editorDateFormat = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' })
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
type RichView = typeof import('./RichEditor.vue')['default']
const richView = shallowRef<RichView>()
const rich = ref<InstanceType<RichView>>()
const plainMode = ref(false)
const readOnlyFallback = computed(() => plainMode.value && !!editor.value?.document)
const composing = ref(false)
const historyPhotos = new Map<string, Photo>()
void import('./RichEditor.vue').then(module => { richView.value = module.default }).catch(fallbackEditor)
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
const notice = shallowReactive<{ text: string; duration: number; action?: string; view?: () => void }>({ text: '', duration: 2700 })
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
const activeCategory = computed(() => archiveAndCategories.value.find(category => category.id === visibleFilter.value))
const editorCategory = computed(() => archiveAndCategories.value.find(category => category.id === editor.value?.categoryId))
const searchTerm = computed(() => normalizedName(query.value))
const readingScope = computed(() => JSON.stringify([visibleFilter.value, visibleDay.value ?? '', searchTerm.value]))
const orderedMemos = computed(() => [...memos.value].sort((a, b) => b.createdAt - a.createdAt || b.id.localeCompare(a.id)))
function matching(scope: string) {
  const term = searchTerm.value
  if (!term && scope === 'all') return orderedMemos.value
  return orderedMemos.value.filter(memo =>
    (scope === 'all' || (memo.categoryId ?? 'none') === scope) &&
    (!term || searchableBody(memo).includes(term)))
}
const matchingMemos = computed(() => matching(visibleFilter.value))
const memoDates = computed(() => new Map(memos.value.map(memo => [memo.id, localDay(new Date(memo.createdAt))])))
const filtered = computed(() => {
  const day = visibleDay.value
  return day ? matchingMemos.value.filter(memo => memoDates.value.get(memo.id) === day) : matchingMemos.value
})
const matchingDates = computed(() => {
  const counts = new Map<string, number>()
  for (const memo of inbox.value ? matching('all') : matchingMemos.value) {
    const day = memoDates.value.get(memo.id)
    if (day) counts.set(day, (counts.get(day) ?? 0) + 1)
  }
  return counts
})
const editorHasContent = computed(() => !!(composing.value || composingText.value.trim() || editor.value?.body.trim() || editor.value?.photoIds.length))
const isEditing = computed(() => editor.value?.id !== newDraftId)
const listLabel = computed(() => activeCategory.value?.name ?? (inbox.value ? '未分类' : '全部备忘'))
const calendarScope = computed(() => [activeCategory.value?.name, searchTerm.value && '搜索结果'].filter(Boolean).join(' · '))
const draftStatus = computed(() => {
  if (!editor.value || editorError.value) return ''
  if (composing.value || composingText.value) return '编辑中'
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
    if (!ready.value) {
      if (counts.value.get('none')) filter.value = 'none'
      else dayFilter.value = today.value
    }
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
  noticeTimer = setTimeout(() => { notice.text = ''; notice.view = undefined }, notice.duration)
}

function announce(message: string, view?: () => void, action = '查看', duration = view ? 6500 : 2700) {
  notice.duration = duration
  notice.action = action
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
    row?.querySelector<HTMLElement>('.entry-text')?.focus({ preventScroll: true })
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
  quickMemo.value = undefined
  panelHistory.length = 0
  setPanel()
}

function backPanel() {
  if (panelBusy.value) return
  if (panel.value === 'calendar' && calendar.value?.backToDays()) return
  if (panel.value === 'choose') quickMemo.value = undefined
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

watch(today, (current, previous) => {
  if (dayFilter.value === previous) dayFilter.value = current
  weekOffset.value = dayFilter.value ? weekFor(dayFilter.value) : 0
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
  if (searching.value) searchAll.value = false
  if (value === 'none') dayFilter.value = undefined
  filter.value = value
}

function showList(mode: 'none' | 'day' | 'all') {
  if (mode === 'day') {
    if (filter.value !== 'none') filter.value = 'all'
    selectDay(today.value)
    return
  }
  dayFilter.value = undefined
  weekOffset.value = 0
  applyFilter(mode)
}

function openCalendar(opener: Event, month?: Date) {
  if (month) calendarMonth.value = monthOf(month)
  else if (dayFilter.value) calendarMonth.value = monthOf(dateOnDay(dayFilter.value))
  else calendarMonth.value ??= monthOf(new Date())
  goPanel('calendar', opener)
}

function selectDay(day: string) {
  const sameDay = dayFilter.value === day
  calendarMonth.value = monthOf(dateOnDay(day))
  closePanels()
  if (globalSearch.value) filter.value = 'all'
  if (searching.value) searchAll.value = false
  if (!dayFilter.value) priorDayFilter = filter.value
  if (filter.value === 'none') filter.value = 'all'
  dayFilter.value = day
  weekOffset.value = weekFor(day)
  switchWorkspace('memos', sameDay)
  void nextTick(() => document.querySelector<HTMLElement>('.week-day[aria-pressed=true]')?.focus({ preventScroll: true }))
}

function clearCategory() {
  filter.value = 'all'
  void nextTick(() => document.querySelector<HTMLElement>('[data-open-categories]')?.focus({ preventScroll: true }))
}

function clearDay() {
  if (inbox.value) { showList('day'); return }
  dayFilter.value = undefined
  if (priorDayFilter === 'none' && filter.value === 'all' && counts.value.get('none')) filter.value = 'none'
  priorDayFilter = 'all'
  void nextTick(() => document.querySelector<HTMLElement>('[data-tab-memos]')?.focus({ preventScroll: true }))
}

async function openSearch() {
  searchAll.value = true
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

function openEditor(memo?: Memo) {
  if (filing.value || editor.value || !ready.value || loadError.value) return
  resumeEditor = departingEditor?.isConnected ? readSurfaceFrame(departingEditor) : undefined
  editorReadingTop = workspace.value === 'memos' ? timeline.value?.scrollTop ?? 0 : timelineAtExit
  editorTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  closePanels()
  const key = memo?.id ?? newDraftId
  if (richView.value) plainMode.value = false
  const savedDraft = drafts.value[key]
  const categoryId = null
  initialEditor.value = memo ?? { id: key, body: '', categoryId, photoIds: [] }
  const contents = savedDraft ?? initialEditor.value
  editor.value = {
    id: key,
    body: contents.body,
    document: contents.document,
    categoryId: contents.categoryId,
    photoIds: [...contents.photoIds],
  }
  editorId.value = memo?.id ?? makeId()
  composingText.value = ''
  removedPhoto.value = undefined
  restored.value = !!savedDraft
  editorError.value = ''
  photoNotice.value = ''
  composing.value = false
  pendingPhotos.clear()
  historyPhotos.clear()
  if (memo) void nextTick(() => editorShell.value?.querySelector('h1')?.focus({ preventScroll: true }))
  else if (plainMode.value) void focusEditor()
}

async function focusEditor() {
  await nextTick()
  rich.value?.focus()
  textarea.value?.focus({ preventScroll: true })
  if (isAndroid) {
    try { await memoHost.showKeyboard() } catch { /* The editor remains available to tap. */ }
  }
}

function fallbackEditor() {
  plainMode.value = true
  if (editor.value?.id === newDraftId && !readOnlyFallback.value) void focusEditor()
}

function updateDocument(doc: NonNullable<Draft['document']>, body: string, ids: string[]) {
  const current = editor.value
  if (!current) return
  for (const id of ids) {
    const photo = historyPhotos.get(id)
    if (photo && !current.photoIds.includes(id)) pendingPhotos.set(id, photo)
  }
  current.document = markRaw(doc)
  current.body = body
  current.photoIds = ids
  changed()
}

async function finishInput() {
  // Let the editor consume the last DOM mutation before blur disconnects its observer.
  await Promise.resolve()
  textarea.value?.blur()
  rich.value?.finishInput()
  await nextTick()
  rich.value?.sync()
}

function sameDraft(draft: Draft, saved?: Draft) {
  return !!saved && draft.body === saved.body &&
    (draft.document === saved.document || JSON.stringify(draft.document) === JSON.stringify(saved.document)) && draft.categoryId === saved.categoryId &&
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

function snapshotDraft(draft: Draft): Draft {
  return {
    ...draft, photoIds: [...draft.photoIds],
    document: draft.document ? JSON.parse(JSON.stringify(draft.document)) : undefined,
  }
}

function persistEditor(): Promise<boolean> {
  clearTimeout(draftTimer)
  const current = editor.value
  if (!current || composing.value || readOnlyFallback.value) return Promise.resolve(true)
  const snapshot = snapshotDraft(current)
  const dirty = editorDirty.value
  writes = writes.then(async () => {
    try {
      const previous = drafts.value[snapshot.id]
      // A draft-only image may be reclaimed by this transaction. Keep the blob until the
      // editor closes so keyboard deletion, undo and redo all share the same photo history.
      for (const id of previous?.photoIds ?? []) {
        if (snapshot.photoIds.includes(id) || historyPhotos.has(id) || initialEditor.value?.photoIds.includes(id)) continue
        const photo = await readPhoto(id)
        if (photo) historyPhotos.set(id, photo)
      }
      const additions = snapshot.photoIds
        .filter(id => !previous?.photoIds.includes(id))
        .map(id => pendingPhotos.get(id) ?? historyPhotos.get(id))
        .filter((photo): photo is Photo => !!photo)
      if (dirty && (!sameDraft(snapshot, previous) || additions.length)) {
        await writeDraft(snapshot, additions)
        for (const photo of additions) {
          historyPhotos.set(photo.id, photo)
          pendingPhotos.delete(photo.id)
        }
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
  historyPhotos.clear()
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
  leavingEditor.value = true
  try {
    await finishInput()
    if (!await persistEditor()) return false
    finishEditor()
    return true
  } finally {
    leavingEditor.value = false
  }
}

async function save() {
  if (!editor.value || !editorHasContent.value || editorBlocked.value) return
  if (readOnlyFallback.value) return
  const displayed = textarea.value?.value
  if (displayed !== undefined) editor.value.body = displayed
  saving.value = true
  try {
    await finishInput()
    composingText.value = ''
    if (!editor.value.body.trim() && !editor.value.photoIds.length) return
    if (!await persistEditor()) return
    const wasNew = editor.value.id === newDraftId
    const wasPending = !wasNew && !initialEditor.value?.categoryId
    const memo = await commitMemo(snapshotDraft(editor.value), editorId.value)
    delete drafts.value[editor.value.id]
    memos.value = [...memos.value.filter(item => item.id !== memo.id), memo]
    finishEditor()
    if (wasPending && memo.categoryId) afterFiling()
    const categoryName = archiveAndCategories.value.find(category => category.id === memo.categoryId)?.name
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
  const ids: string[] = []
  try {
    for (const file of files) {
      try {
        const photo = await copyPhoto(file)
        pendingPhotos.set(photo.id, photo)
        ids.push(photo.id)
      } catch {
        failed++
      }
    }
    if (ids.length) {
      if (rich.value) rich.value.insertPhotos(ids)
      else target.photoIds.push(...ids)
      await persistEditor()
    }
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
    if (photo) historyPhotos.set(id, photo)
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

function classify(memo: Memo, event: MouseEvent) {
  if (filing.value || editor.value) return
  quickMemo.value = memo
  goPanel('choose', event)
}

function afterFiling() {
  if (!inbox.value || searching.value || counts.value.get('none')) return false
  showList('day')
  return true
}

async function fileMemo(memo: Memo, id: string | null, undo = false) {
  if (filing.value || editor.value || id === memo.categoryId) return
  filing.value = true
  try {
    const result = await moveMemo(memo.id, memo.categoryId, id)
    memos.value = memos.value.map(item => item.id === memo.id ? result.memo : item)
    if (result.draft) drafts.value[memo.id] = result.draft
    const jumped = afterFiling()
    if (id === archiveId) {
      announce('已归档', async () => {
        const restore = jumped && dayFilter.value === today.value && !searching.value && filter.value === 'all'
        if (await fileMemo(result.memo, null, true) && restore) showList('none')
      }, '撤销', 2000)
    } else announce(undo ? '已撤销归档' : '已更新分类')
    return true
  } catch {
    announce('分类未更改，请重试')
    return false
  } finally { filing.value = false }
}

function selectCategory(id: string | null) {
  if (quickMemo.value) {
    void fileMemo(quickMemo.value, id)
    closePanels()
    return
  }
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
  if (!shortcutPending || shortcutRunning || !ready.value || loadError.value || editorBlocked.value || panelBusy.value || filing.value) return
  shortcutPending = false
  shortcutRunning = true
  try {
    if (editor.value?.id === newDraftId) {
      closePanels()
      await focusEditor()
    } else if (!editor.value || await exitEditor()) {
      openEditor()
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
  const atHome = inbox.value || (filter.value === 'all' && (!dayFilter.value || dayFilter.value === today.value && !counts.value.get('none')))
  const handled = !!(panel.value || editor.value || workspace.value !== 'memos' || searching.value || !atHome)
  if (!handled) return
  event?.preventDefault()
  if (panel.value) backPanel()
  else if (editor.value) { if (!rich.value?.closeTools()) void exitEditor() }
  else if (workspace.value !== 'memos') switchWorkspace('memos')
  else if (searching.value) clearSearch()
  else if (activeCategory.value) clearCategory()
  else clearDay()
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

watch([editorBlocked, panelBusy, filing], () => { void openShortcut() })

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
        <input ref="searchInput" v-model="query" type="search" :aria-label="globalSearch ? '搜索全部备忘' : '搜索当前范围'" :placeholder="globalSearch ? '搜索全部备忘' : '搜索当前范围'" enterkeyhint="search" @keydown.enter="finishSearch">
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

    <div v-if="ready && !loadError" class="view-tabs" role="group" :aria-label="searching ? '搜索范围' : '查看备忘'">
      <template v-if="searching">
        <button :aria-pressed="searchAll" @click="searchAll = true">全部</button>
        <button :aria-pressed="!searchAll" @click="searchAll = false">当前范围</button>
      </template>
      <template v-else>
        <button :aria-pressed="inbox" @click="showList('none')">未分类<small v-if="counts.get('none')">{{ counts.get('none') }}</small></button>
        <button :aria-pressed="!!dayFilter" @click="showList('day')">按日</button>
        <button :aria-pressed="!dayFilter && filter === 'all'" @click="showList('all')">全部</button>
      </template>
    </div>
    <div v-if="activeCategory" class="scope-bar">
      <div class="scope-chip">
        <button class="scope-value" @click="goPanel('categories', $event)" :aria-label="'更改分类：' + listLabel">
          <span class="category-dot" :style="{ '--entry-color': activeCategory?.color }" aria-hidden="true"></span>{{ listLabel }}
        </button>
        <button class="scope-clear" aria-label="清除分类筛选" @click="clearCategory"><X :size="16" aria-hidden="true" /></button>
      </div>
    </div>
    <main ref="timeline" class="timeline-scroll" aria-label="备忘时间线">
      <div class="timeline-layout" :class="{ 'with-overview': ready && !loadError && !searching }">
        <TimelineOverview v-if="ready && !loadError && !searching" v-model:offset="weekOffset" :today="today" :selected="visibleDay"
          :counts="matchingDates" :expanded="panel === 'calendar'" @calendar="openCalendar" @select="selectDay" />
        <div class="timeline-inner">
          <div v-if="ready && searching" class="result-heading">
            <h2 ref="resultHeading" tabindex="-1">{{ visibleDay ? dayLabel.format(dateOnDay(visibleDay)) : globalSearch ? '搜索结果' : listLabel }}<span>{{ filtered.length }} 条</span></h2>
            <button class="week-calendar" aria-label="日历回看" aria-haspopup="dialog" :aria-expanded="panel === 'calendar'" @click="openCalendar">
              <CalendarDays :size="17" aria-hidden="true" />日历回看
            </button>
          </div>
          <div v-else-if="visibleDay && weekOffset !== weekFor(visibleDay)" class="result-heading">
            <h2>{{ dayLabel.format(dateOnDay(visibleDay)) }}<span>{{ filtered.length }} 条</span></h2>
            <button class="week-calendar" @click="weekOffset = weekFor(visibleDay)">回到所选日</button>
          </div>
          <div v-if="loadError" class="empty" role="alert">
            <h2>暂时无法打开本机备忘</h2>
            <button class="text-button" @click="refresh">重试</button>
          </div>
          <UiProgress v-else-if="!ready" label="正在打开备忘" />
          <Timeline
            v-else :single-day="!!visibleDay" :inbox="inbox" :memos="filtered" :term="searchTerm" :categories="categories" :show-category="showCategoryLabels && visibleFilter === 'all'"
            :drafts="drafts" :today="today"
            :empty="searchTerm ? 'search' : !memos.length && !activeCategory && (!visibleDay || visibleDay === today) ? 'all' : visibleDay ? 'day' : visibleFilter === 'all' ? 'all' : 'category'"
            @archive="fileMemo($event, archiveId)" @classify="classify"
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
      <h1 tabindex="-1"><time :datetime="localDay(editorDate)">{{ editorDate.getFullYear() === dateOnDay(today).getFullYear() ? '' : editorDate.getFullYear() + '年' }}{{ editorDateFormat.format(editorDate).replace('周', ' 周') }}</time></h1>
      <button v-if="(isEditing || editorDirty) && !readOnlyFallback" class="icon-button" aria-label="更多操作" :disabled="editorBlocked" @click="goPanel('more', $event)">
        <Ellipsis :size="21" aria-hidden="true" />
      </button>
      <button class="save-button" :disabled="!editorHasContent || editorBlocked || readOnlyFallback || (!plainMode && !rich)" @click="save">
        {{ saving ? '保存中' : '保存' }}
      </button>
    </header>
    <p v-if="editorError" class="form-error editor-error" role="alert">{{ editorError }}</p>
    <div class="editor-tools">
      <button class="category-chip" :disabled="editorBlocked || readOnlyFallback" @click="goPanel('choose', $event)">
        <span class="category-dot" :style="{ '--entry-color': editorCategory?.color }" aria-hidden="true"></span>
        <span>{{ editorCategory?.name ?? '未分类' }}</span>
        <ChevronDown :size="16" aria-hidden="true" />
      </button>
      <span v-if="draftStatus" class="draft-hint">
        <component :is="draftStatus === '编辑中' ? FilePenLine : Check" :size="14" aria-hidden="true" />{{ draftStatus }}
      </span>
      <input ref="photoInput" hidden type="file" accept="image/*" multiple :disabled="editorBlocked || readOnlyFallback" @change="choosePhotos">
      <button v-if="plainMode && !readOnlyFallback" class="attach-photo" aria-label="添加照片" :disabled="editorBlocked" @click="photoInput?.click()">
        <ImagePlus :size="18" aria-hidden="true" />添加照片
      </button>
    </div>
    <UiProgress v-if="processingPhotos" label="正在保存照片…" />
    <p v-if="photoNotice" class="form-error editor-error" role="alert">{{ photoNotice }}</p>
    <component v-if="richView && !plainMode" :is="richView" ref="rich" :draft="editor" :local="pendingPhotos"
      :locked="editorLocked" :blocked="editorBlocked" @change="updateDocument" @composition="composing = $event"
      @photo="(id: string, event: MouseEvent) => openPhoto(editor!.photoIds, editor!.photoIds.indexOf(id), event)"
      @pick="photoInput?.click()" @ready="!isEditing && focusEditor()" @save="save" @failed="fallbackEditor" />
    <UiProgress v-else-if="!plainMode" label="正在打开编辑器" />
    <main v-else class="editor-scroll">
      <div class="editor-inner">
        <p role="status">{{ readOnlyFallback ? '暂时无法打开图文编辑器，原稿已保留，仅供阅读。' : '图文编辑器暂不可用，已切换到纯文字输入。' }}</p>
        <div class="writing-paper">
          <div class="editor-writing" :data-body="composingText || editor.body">
            <textarea
              ref="textarea" v-model="editor.body" data-memo-body rows="3" aria-label="备忘正文" placeholder="写点什么…"
              :readonly="editorLocked || readOnlyFallback" @input="bodyInput" @compositionend="composingText = ''; changed()"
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
              v-if="!readOnlyFallback" class="photo-remove" :aria-busy="removingPhotos.has(id) || undefined" :aria-label="'移除第 ' + (index + 1) + ' 张照片'" :disabled="editorBlocked"
              @click="removePhoto(id)"
            ><X :size="18" aria-hidden="true" /></button>
          </li>
        </ul>
        <div v-if="removedPhoto.value" class="photo-undo" aria-live="polite">
          <span>已移除照片</span>
          <button class="text-button" :disabled="editorBlocked" @click="undoRemovePhoto">撤销移除</button>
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
        <button class="category-row" :aria-pressed="visibleFilter === 'all'" @click="applyFilter('all')">
          <Layers :size="19" aria-hidden="true" /><span>全部备忘</span><span class="row-count">{{ memos.length }}</span>
        </button>
        <button class="category-row" :aria-pressed="visibleFilter === 'none'" @click="applyFilter('none')">
          <span class="category-dot" aria-hidden="true"></span><span>未分类</span><span class="row-count">{{ counts.get('none') ?? 0 }}</span>
        </button>
        <button class="category-row" :aria-pressed="visibleFilter === archiveId" @click="applyFilter(archiveId)">
          <Archive :size="19" aria-hidden="true" /><span>{{ archiveLabel }}</span><span class="row-count">{{ counts.get(archiveId) ?? 0 }}</span>
        </button>
        <button
          v-for="category in sortedCategories" :key="category.id" class="category-row"
          :aria-pressed="visibleFilter === category.id" @click="applyFilter(category.id)"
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
      v-else-if="panel === 'calendar' && calendarMonth" ref="calendar" :today="today" :month="calendarMonth" :selected="visibleDay"
      :counts="matchingDates" :scope="calendarScope" @month="calendarMonth = $event"
      @select="selectDay" @close="closePanels"
    />

    <div v-else-if="panel === 'more'" class="panel-content">
      <div class="panel-heading"><h2 id="panel-title-more">更多操作</h2>
        <button class="icon-button" aria-label="关闭更多操作" data-dialog-focus @click="backPanel"><X :size="21" /></button>
      </div>
      <button v-if="editorDirty" class="category-row" @click="goPanel('discard')"><X :size="18" />放弃草稿</button>
      <button v-if="isEditing" class="category-row destructive" @click="goPanel('memo-delete')"><Trash2 :size="18" />删除备忘</button>
    </div>

    <div v-else-if="panel === 'choose'" class="panel-content">
      <div class="panel-heading">
        <h2 id="panel-title-choose">选择分类</h2>
        <button class="icon-button" aria-label="关闭选择分类" data-dialog-focus @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <button class="category-row" :aria-pressed="!choosingId" @click="selectCategory(null)">
        <span class="category-dot" aria-hidden="true"></span><span>未分类</span>
        <Check v-if="!choosingId" :size="19" aria-hidden="true" />
      </button>
      <button class="category-row" :aria-pressed="choosingId === archiveId" @click="selectCategory(archiveId)">
        <Archive :size="18" aria-hidden="true" /><span>{{ archiveLabel }}</span>
        <Check v-if="choosingId === archiveId" :size="19" aria-hidden="true" />
      </button>
      <button
        v-for="category in sortedCategories" :key="category.id" class="category-row"
        :aria-pressed="choosingId === category.id" @click="selectCategory(category.id)"
      >
        <span class="category-dot" :style="{ '--entry-color': category.color }" aria-hidden="true"></span><span>{{ category.name }}</span>
        <Check v-if="choosingId === category.id" :size="19" aria-hidden="true" />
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
    <div v-if="notice.text && !editor" class="notice" :aria-hidden="!!panel || undefined" @focusin="pauseNoticeDismiss" @focusout="scheduleNoticeDismiss">
      <span class="notice-icon" aria-hidden="true"><Check :size="16" /></span>
      <span role="status">{{ notice.text }}</span>
      <button v-if="notice.view" type="button" @click="notice.view">{{ notice.action }}</button>
    </div>
  </Transition>
</template>
