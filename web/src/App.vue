<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, watch } from 'vue'
import {
  ArrowLeft, Check, ChevronDown, ChevronLeft, ChevronRight, CirclePlus, ImagePlus,
  Layers, Menu, Pencil, Search, SlidersHorizontal, Trash2, X,
} from 'lucide-vue-next'
import PhotoView from './PhotoView.vue'
import Timeline from './Timeline.vue'
import { isAndroid, memoHost } from './host'
import { copyPhoto } from './photos'
import {
  commitMemo, deleteCategory, deleteMemo, discardDraft, makeId, newDraftId,
  normalizedName, readTimeline, writeCategory, writeDraft,
  type Category, type Draft, type Memo, type Photo,
} from './store'

type Panel = 'categories' | 'choose' | 'manage' | 'category-edit' | 'category-delete' | 'memo-delete' | 'discard' | 'photo'
const palette = [
  { name: '苔绿', color: '#497A64' },
  { name: '海蓝', color: '#507D9C' },
  { name: '藤紫', color: '#8164A0' },
  { name: '赭黄', color: '#A57237' },
  { name: '石榴红', color: '#AF6566' },
  { name: '青灰', color: '#697A82' },
]
const sortNames = new Intl.Collator('zh-CN')
const memos = ref<Memo[]>([])
const categories = ref<Category[]>([])
const drafts = ref<Record<string, Draft>>({})
const filter = ref<'all' | 'none' | string>('all')
const query = ref('')
const searching = ref(false)
const ready = ref(false)
const loadError = ref(false)
const timeline = ref<HTMLElement>()
const searchInput = ref<HTMLInputElement>()

const editor = ref<Draft>()
const editorId = ref('')
const editorDirty = ref(false)
const restored = ref(false)
const editorError = ref('')
const photoNotice = ref('')
const processingPhotos = ref(false)
const saving = ref(false)
const textarea = ref<HTMLTextAreaElement>()
const photoInput = ref<HTMLInputElement>()
const pendingPhotos = shallowReactive(new Map<string, Photo>())
let draftTimer: ReturnType<typeof setTimeout> | undefined
let writes: Promise<boolean> = Promise.resolve(true)

const panel = ref<Panel>()
const panelHistory: Panel[] = []
const dialog = ref<HTMLDialogElement>()
const categoryForm = ref<Category>()
const categoryNameInput = ref<HTMLInputElement>()
const categoryError = ref('')
const panelBusy = ref(false)
const viewer = ref<{ ids: string[]; index: number }>()
const notice = ref('')
let noticeTimer: ReturnType<typeof setTimeout> | undefined
let shortcutPending = false
let shortcutRunning = false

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
const filtered = computed(() => {
  const term = normalizedName(query.value)
  return memos.value
    .filter(memo => (
      (filter.value === 'all' || (memo.categoryId ?? 'none') === filter.value) &&
      (!term || normalizedName(memo.body).includes(term))
    ))
    .sort((a, b) => b.createdAt - a.createdAt || b.id.localeCompare(a.id))
})
const editorHasContent = computed(() => !!(editor.value?.body.trim() || editor.value?.photoIds.length))
const isEditing = computed(() => editor.value?.id !== newDraftId)
const listLabel = computed(() => activeCategory.value?.name ?? (filter.value === 'none' ? '未分类' : '全部备忘'))

async function refresh() {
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

function announce(message: string) {
  clearTimeout(noticeTimer)
  notice.value = message
  noticeTimer = setTimeout(() => { notice.value = '' }, 2700)
}

function goPanel(next: Panel) {
  if (panel.value && panel.value !== next) panelHistory.push(panel.value)
  panel.value = next
}

function closePanels() {
  panelHistory.length = 0
  panel.value = undefined
}

function backPanel() {
  if (panelBusy.value) return
  panel.value = panelHistory.pop()
}

watch(panel, current => {
  if (!current) {
    dialog.value?.close()
    return
  }
  if (!dialog.value?.open) dialog.value?.showModal()
  if (current === 'category-edit') categoryNameInput.value?.focus()
  else dialog.value?.querySelector<HTMLElement>('[data-dialog-focus]')?.focus()
}, { flush: 'post' })

function applyFilter(value: string) {
  filter.value = value
  closePanels()
  if (timeline.value) timeline.value.scrollTop = 0
}

async function openSearch() {
  searching.value = true
  await nextTick()
  searchInput.value?.focus()
}

function clearSearch() {
  query.value = ''
  searching.value = false
}

watch(query, () => { if (timeline.value) timeline.value.scrollTop = 0 })

function openEditor(memo?: Memo, fromShortcut = false) {
  if (!ready.value || loadError.value) return
  closePanels()
  const key = memo?.id ?? newDraftId
  const savedDraft = drafts.value[key]
  const categoryId = fromShortcut ? null : activeCategory.value?.id ?? null
  const contents = savedDraft ?? memo ?? { id: key, body: '', categoryId, photoIds: [] }
  editor.value = {
    id: key,
    body: contents.body,
    categoryId: contents.categoryId,
    photoIds: [...contents.photoIds],
  }
  editorId.value = memo?.id ?? makeId()
  editorDirty.value = !!savedDraft
  restored.value = !!savedDraft
  editorError.value = ''
  photoNotice.value = ''
  pendingPhotos.clear()
  void focusEditor()
}

async function focusEditor() {
  await nextTick()
  textarea.value?.focus()
  if (isAndroid) {
    try { await memoHost.showKeyboard() } catch { /* The editor remains available to tap. */ }
  }
}

function changed() {
  editorDirty.value = true
  clearTimeout(draftTimer)
  draftTimer = setTimeout(() => { void persistEditor() }, 180)
}

function persistEditor(): Promise<boolean> {
  clearTimeout(draftTimer)
  const current = editor.value
  if (!current || !editorDirty.value) return writes
  const snapshot: Draft = { ...current, photoIds: [...current.photoIds] }
  const additions = snapshot.photoIds
    .map(id => pendingPhotos.get(id))
    .filter((photo): photo is Photo => !!photo)
  writes = writes.then(async () => {
    try {
      await writeDraft(snapshot, additions)
      for (const photo of additions) pendingPhotos.delete(photo.id)
      drafts.value[snapshot.id] = snapshot
      editorError.value = ''
      return true
    } catch {
      editorError.value = '没能保存草稿。请检查存储空间后重试。'
      return false
    }
  })
  return writes
}

function finishEditor() {
  clearTimeout(draftTimer)
  editor.value = undefined
  editorDirty.value = false
  pendingPhotos.clear()
}

async function exitEditor() {
  if (saving.value || processingPhotos.value) return false
  saving.value = true
  try {
    if (!await persistEditor()) return false
    finishEditor()
    return true
  } finally {
    saving.value = false
  }
}

async function save() {
  if (!editor.value || !editorHasContent.value || saving.value || processingPhotos.value) return
  saving.value = true
  try {
    if (!await persistEditor()) return
    const wasNew = editor.value.id === newDraftId
    const memo = await commitMemo({ ...editor.value, photoIds: [...editor.value.photoIds] }, editorId.value)
    delete drafts.value[editor.value.id]
    memos.value = [...memos.value.filter(item => item.id !== memo.id), memo]
    finishEditor()
    if (wasNew && filtered.value.some(item => item.id === memo.id)) {
      void nextTick(() => { if (timeline.value) timeline.value.scrollTop = 0 })
    }
    const categoryName = categories.value.find(category => category.id === memo.categoryId)?.name
    announce(wasNew && categoryName ? '已保存到「' + categoryName + '」' : '已保存')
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
        editorDirty.value = true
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

function removePhoto(id: string) {
  if (!editor.value || saving.value || processingPhotos.value) return
  editor.value.photoIds = editor.value.photoIds.filter(photoId => photoId !== id)
  pendingPhotos.delete(id)
  changed()
}

function openPhoto(ids: string[], index: number) {
  viewer.value = { ids, index }
  goPanel('photo')
}

function selectCategory(id: string | null) {
  if (!editor.value || saving.value) return
  if (editor.value.categoryId !== id) {
    editor.value.categoryId = id
    changed()
  }
  closePanels()
}

function editCategory(category?: Category) {
  categoryError.value = ''
  categoryForm.value = category
    ? { ...category }
    : { id: makeId(), name: '', color: palette[categories.value.length % palette.length].color }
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
    const next = categories.value.filter(item => item.id !== category.id)
    categories.value = [...next, category]
    if (panelHistory[panelHistory.length - 1] === 'choose') selectCategory(category.id)
    else {
      panel.value = panelHistory.pop()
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
  const category = categoryForm.value
  if (!category || panelBusy.value) return
  panelBusy.value = true
  categoryError.value = ''
  try {
    await deleteCategory(category.id)
    categories.value = categories.value.filter(item => item.id !== category.id)
    memos.value = memos.value.map(memo => memo.categoryId === category.id ? { ...memo, categoryId: null } : memo)
    for (const draft of Object.values(drafts.value)) {
      if (draft.categoryId === category.id) draft.categoryId = null
    }
    if (filter.value === category.id) filter.value = 'all'
    if (editor.value?.categoryId === category.id) editor.value.categoryId = null
    panelHistory.pop() // Skip the form for the deleted category.
    panel.value = panelHistory.pop()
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
  if (!shortcutPending || shortcutRunning || !ready.value || loadError.value || processingPhotos.value || saving.value || panelBusy.value) return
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
  const handled = !!(panel.value || editor.value || searching.value)
  if (!handled) return
  event?.preventDefault()
  if (panel.value) backPanel()
  else if (editor.value) void exitEditor()
  else clearSearch()
}

function flushWhenHidden(event: Event) {
  if (!saving.value && !panelBusy.value && (event.type === 'pagehide' || document.hidden)) void persistEditor()
}

function escapeKey(event: KeyboardEvent) {
  if (event.key === 'Escape' && !panel.value) back(event)
}

function updateVisibleHeight() {
  const viewport = window.visualViewport
  if (viewport && viewport.height && viewport.scale === 1) {
    document.documentElement.style.setProperty('--visible-height', Math.floor(viewport.height) + 'px')
  }
}

onMounted(() => {
  void refresh()
  updateVisibleHeight()
  window.visualViewport?.addEventListener('resize', updateVisibleHeight)
  window.addEventListener('shijian-back', back)
  window.addEventListener('keydown', escapeKey)
  window.addEventListener('pagehide', flushWhenHidden)
  document.addEventListener('visibilitychange', flushWhenHidden)
  if (isAndroid) {
    window.addEventListener('shijian-shortcut', readShortcut)
    void readShortcut()
  }
})

watch([saving, panelBusy, processingPhotos], () => { void openShortcut() })

onBeforeUnmount(() => {
  clearTimeout(draftTimer)
  clearTimeout(noticeTimer)
  window.removeEventListener('shijian-shortcut', readShortcut)
  window.visualViewport?.removeEventListener('resize', updateVisibleHeight)
  window.removeEventListener('shijian-back', back)
  window.removeEventListener('keydown', escapeKey)
  window.removeEventListener('pagehide', flushWhenHidden)
  document.removeEventListener('visibilitychange', flushWhenHidden)
})
</script>

<template>
  <div v-show="!editor" class="app-shell">
    <header class="topbar">
      <button class="icon-button" aria-label="分类" :aria-expanded="panel === 'categories'" @click="goPanel('categories')">
        <Menu :size="22" aria-hidden="true" />
      </button>
      <div v-if="searching" class="search-field">
        <Search :size="17" aria-hidden="true" />
        <input ref="searchInput" v-model="query" type="search" aria-label="搜索正文" placeholder="搜索备忘" enterkeyhint="search">
      </div>
      <div v-else class="brand">
        <h1>时笺</h1>
        <span v-if="filter !== 'all'" class="current-category">{{ listLabel }}</span>
      </div>
      <button v-if="searching" class="icon-button" aria-label="关闭搜索" @click="clearSearch">
        <X :size="21" aria-hidden="true" />
      </button>
      <button v-else class="icon-button" aria-label="搜索" @click="openSearch">
        <Search :size="22" aria-hidden="true" />
      </button>
    </header>

    <main ref="timeline" class="timeline-scroll" aria-label="备忘时间线">
      <div class="timeline-inner">
        <div v-if="loadError" class="empty" role="alert">
          <h2>暂时无法打开本机备忘</h2>
          <button class="text-button" @click="refresh">重试</button>
        </div>
        <div v-else-if="!ready" class="empty" role="status">正在打开备忘</div>
        <Timeline
          v-else :memos="filtered" :categories="categories"
          :empty="query.trim() ? 'search' : filter === 'all' ? 'all' : 'category'"
          @edit="openEditor" @photo="openPhoto" @compose="openEditor()" @reset-search="clearSearch"
        />
      </div>
    </main>
    <div v-if="ready && !loadError" class="compose-dock">
      <button class="compose-button" type="button" @click="openEditor()">
        <Pencil :size="20" aria-hidden="true" />
        {{ drafts[newDraftId] ? '继续草稿' : '新建' }}
      </button>
    </div>
  </div>

  <div v-if="editor" class="editor-shell">
    <header class="topbar editor-bar">
      <button class="icon-button" aria-label="返回时间线" :disabled="saving || processingPhotos" @click="exitEditor">
        <ArrowLeft :size="23" aria-hidden="true" />
      </button>
      <h1>{{ isEditing ? '编辑备忘' : '新建备忘' }}</h1>
      <button class="save-button" :disabled="!editorHasContent || saving || processingPhotos" @click="save">
        {{ saving ? '保存中' : '保存' }}
      </button>
    </header>
    <main class="editor-scroll">
      <div class="editor-inner">
        <div class="editor-tools">
          <button class="category-chip" :disabled="saving || processingPhotos" @click="goPanel('choose')">
            <span class="category-dot" :style="{ '--entry-color': editorCategory?.color }" aria-hidden="true"></span>
            <span>{{ editorCategory?.name ?? '未分类' }}</span>
            <ChevronDown :size="16" aria-hidden="true" />
          </button>
          <input ref="photoInput" hidden type="file" accept="image/*" multiple @change="choosePhotos">
          <button class="icon-button" aria-label="添加照片" :disabled="saving || processingPhotos" @click="photoInput?.click()">
            <ImagePlus :size="22" aria-hidden="true" />
          </button>
        </div>
        <p v-if="restored" class="draft-hint">已恢复草稿</p>
        <textarea
          ref="textarea" v-model="editor.body" rows="6" aria-label="备忘正文" placeholder="写点什么…"
          :readonly="saving" @input="changed"
          @keydown.ctrl.enter.prevent="event => { if (!event.isComposing) save() }"
          @keydown.meta.enter.prevent="event => { if (!event.isComposing) save() }"
        ></textarea>
        <ul v-if="editor.photoIds.length" class="editor-photos" aria-label="已选照片">
          <li v-for="(id, index) in editor.photoIds" :key="id">
            <button class="photo-tile" :aria-label="'查看第 ' + (index + 1) + ' 张照片'" @click="openPhoto(editor.photoIds, index)">
              <PhotoView :id="id" :local="pendingPhotos.get(id)?.thumbnail" label="" />
            </button>
            <button
              class="photo-remove" :aria-label="'移除第 ' + (index + 1) + ' 张照片'" :disabled="saving || processingPhotos"
              @click="removePhoto(id)"
            ><X :size="18" aria-hidden="true" /></button>
          </li>
        </ul>
        <p v-if="processingPhotos" class="draft-hint" role="status">正在保存照片…</p>
        <p v-if="photoNotice" class="form-error" role="alert">{{ photoNotice }}</p>
        <p v-if="editorError" class="form-error" role="alert">{{ editorError }}</p>
        <div v-if="isEditing || editorDirty" class="editor-actions">
          <button v-if="editorDirty" class="text-button" :disabled="saving || processingPhotos" @click="goPanel('discard')">放弃草稿</button>
          <button v-if="isEditing" class="text-button destructive" :disabled="saving || processingPhotos" @click="goPanel('memo-delete')">
            <Trash2 :size="17" aria-hidden="true" />删除备忘
          </button>
        </div>
      </div>
    </main>
  </div>

  <dialog
    ref="dialog" class="panel"
    :class="{ drawer: panel === 'categories', 'viewer-panel': panel === 'photo' }"
    :aria-label="panel === 'photo' ? '照片预览' : panel === 'categories' ? '备忘分类' : undefined"
    :aria-labelledby="panel !== 'photo' && panel !== 'categories' ? 'panel-title' : undefined"
    @cancel.prevent="backPanel" @click.self="backPanel"
  >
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

    <div v-else-if="panel === 'choose'" class="panel-content">
      <div class="panel-heading">
        <h2 id="panel-title">选择分类</h2>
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
        <h2 id="panel-title">管理分类</h2>
        <button class="icon-button" aria-label="返回分类侧栏" data-dialog-focus @click="backPanel"><ArrowLeft :size="22" aria-hidden="true" /></button>
      </div>
      <button v-for="category in sortedCategories" :key="category.id" class="category-row" @click="editCategory(category)">
        <span class="category-dot" :style="{ '--entry-color': category.color }" aria-hidden="true"></span>
        <span>{{ category.name }}</span><Pencil :size="16" aria-hidden="true" />
      </button>
      <button class="text-button panel-add" @click="editCategory()"><CirclePlus :size="20" aria-hidden="true" />新建分类</button>
    </div>

    <form v-else-if="panel === 'category-edit' && categoryForm" class="panel-content" @submit.prevent="saveCategory">
      <div class="panel-heading">
        <h2 id="panel-title">{{ categories.some(category => category.id === categoryForm?.id) ? '编辑分类' : '新建分类' }}</h2>
        <button type="button" class="icon-button" aria-label="返回" :disabled="panelBusy" @click="backPanel"><X :size="22" aria-hidden="true" /></button>
      </div>
      <label class="field-label" for="category-name">分类名称</label>
      <input id="category-name" ref="categoryNameInput" v-model="categoryForm.name" class="name-input" maxlength="32"
        :aria-invalid="!!categoryError" :aria-describedby="categoryError ? 'category-error' : undefined"
        enterkeyhint="done" :readonly="panelBusy" @input="categoryError = ''">
      <fieldset class="palette">
        <legend>颜色</legend>
        <label v-for="choice in palette" :key="choice.color" class="swatch" :style="{ '--swatch': choice.color }">
          <input v-model="categoryForm.color" type="radio" name="category-color" :value="choice.color" :aria-label="choice.name" :disabled="panelBusy">
          <span><Check v-if="categoryForm.color === choice.color" :size="17" aria-hidden="true" /></span>
        </label>
      </fieldset>
      <p v-if="categoryError" id="category-error" class="form-error" role="alert">{{ categoryError }}</p>
      <div class="panel-actions">
        <button v-if="categories.some(category => category.id === categoryForm?.id)" type="button" class="text-button destructive"
          :disabled="panelBusy" @click="categoryError = ''; goPanel('category-delete')">删除分类</button>
        <button class="save-button" type="submit" :disabled="panelBusy">保存分类</button>
      </div>
    </form>

    <div v-else-if="panel === 'category-delete' && categoryForm" class="panel-content confirmation">
      <h2 id="panel-title">删除「{{ categoryForm.name }}」？</h2>
      <p>这个分类的备忘会移到「未分类」。</p>
      <p v-if="categoryError" class="form-error" role="alert">{{ categoryError }}</p>
      <div class="panel-actions">
        <button class="text-button" data-dialog-focus :disabled="panelBusy" @click="backPanel">取消</button>
        <button class="danger-button" :disabled="panelBusy" @click="confirmCategoryDeletion">删除分类</button>
      </div>
    </div>

    <div v-else-if="panel === 'memo-delete' || panel === 'discard'" class="panel-content confirmation">
      <h2 id="panel-title">{{ panel === 'memo-delete' ? '删除这条备忘？' : '放弃这次修改？' }}</h2>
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
      <PhotoView :id="viewer.ids[viewer.index]" :local="pendingPhotos.get(viewer.ids[viewer.index])?.original" :label="'第 ' + (viewer.index + 1) + ' 张照片'" full />
      <div v-if="viewer.ids.length > 1" class="viewer-navigation">
        <button class="icon-button" aria-label="上一张" :disabled="viewer.index === 0" @click="viewer.index--">
          <ChevronLeft :size="24" aria-hidden="true" />
        </button>
        <button class="icon-button" aria-label="下一张" :disabled="viewer.index === viewer.ids.length - 1" @click="viewer.index++">
          <ChevronRight :size="24" aria-hidden="true" />
        </button>
      </div>
    </div>
  </dialog>
  <div v-if="notice" class="notice" role="status">{{ notice }}</div>
</template>
