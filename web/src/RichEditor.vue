<script setup lang="ts">
import './editorCompat'
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { Editor, EditorContent, VueNodeViewRenderer } from '@tiptap/vue-3'
import { Node, type JSONContent } from '@tiptap/core'
import { TextSelection } from '@tiptap/pm/state'
import { closeHistory } from '@tiptap/pm/history'
import StarterKit from '@tiptap/starter-kit'
import Highlight from '@tiptap/extension-highlight'
import { TaskItem, TaskList } from '@tiptap/extension-list'
import {
  Bold, Check, ChevronDown, Highlighter, ImagePlus, Link2, List, ListChecks, ListOrdered,
  Redo2, RemoveFormatting, Strikethrough, TextQuote, Undo2, X,
} from 'lucide-vue-next'
import { readDocument, summarize, webAddress } from './document'
import type { Draft, Photo } from './store'
import { isAndroid, memoHost } from './host'
import EditorPhoto from './EditorPhoto.vue'

const props = defineProps<{
  draft: Draft
  local: Map<string, Photo>
  locked: boolean
  blocked: boolean
}>()
const emit = defineEmits<{
  change: [document: JSONContent, body: string, ids: string[]]
  composition: [active: boolean]
  photo: [id: string, event: MouseEvent]
  pick: []
  save: []
  ready: []
  failed: []
}>()
const editor = shallowRef<Editor>()
const formatting = ref(false)
const editingLink = ref(false)
const linkAddress = ref('')
const linkLabel = ref('')
const linkError = ref('')
const addressField = ref<HTMLInputElement>()
const undoPhoto = ref(false)
let lastDoc: Editor['state']['doc'] | undefined
let composing = false
let selectedLink = false

const photo = Node.create({
  name: 'photo',
  group: 'block',
  atom: true,
  draggable: false,
  addAttributes: () => ({ id: { default: null, rendered: false } }),
  // External HTML must never be able to reference another memo's private photo.
  renderHTML: () => ['span', { class: 'memo-image' }, '[照片]'],
  addOptions: () => ({
    blocked: () => props.blocked,
    index: (id: string) => props.draft.photoIds.indexOf(id) + 1,
    local: (id: string) => props.local.get(id)?.thumbnail,
    open: (id: string, event: MouseEvent) => emit('photo', id, event),
  }),
  addNodeView: () => VueNodeViewRenderer(EditorPhoto),
})

function sync() {
  const e = editor.value
  if (!e || composing || e.state.doc === lastDoc) return
  const doc = e.getJSON()
  const { body, photoIds } = summarize(doc)
  undoPhoto.value = photoIds.length < props.draft.photoIds.length
  lastDoc = e.state.doc
  emit('change', doc, body, photoIds)
}

function setComposition(active: boolean) {
  composing = active
  emit('composition', active)
  if (!active) void nextTick(sync)
}

function focus() {
  editor.value?.commands.focus(undefined, { scrollIntoView: false })
}

function finishInput() {
  editor.value?.view.dom.blur()
  if (composing) setComposition(false)
}

function insertPhotos(ids: string[]) {
  const e = editor.value
  if (!e || !ids.length) return
  e.view.dispatch(closeHistory(e.state.tr))
  const { from } = e.state.selection
  const chain = e.chain().insertContentAt(from, ids.map(id => ({ type: 'photo', attrs: { id } })))
  chain.command(({ tr }) => {
    let after = 0
    tr.doc.descendants((node, pos) => {
      if (node.type.name === 'photo' && node.attrs.id === ids[ids.length - 1]) after = pos + node.nodeSize
    })
    if (!after) return false
    if (!tr.doc.nodeAt(after)?.isTextblock) tr.insert(after, tr.doc.type.schema.nodes.paragraph.create())
    tr.setSelection(TextSelection.near(tr.doc.resolve(after), 1))
    return true
  }).scrollIntoView().run()
  focus()
}

function showLink() {
  const e = editor.value
  if (!e || props.blocked) return
  if (e.isActive('link')) e.commands.extendMarkRange('link')
  const { from, to } = e.state.selection
  selectedLink = e.isActive('link')
  linkAddress.value = e.getAttributes('link').href ?? ''
  linkLabel.value = e.state.doc.textBetween(from, to, ' ')
  linkError.value = ''
  formatting.value = false
  editingLink.value = true
  void nextTick(() => addressField.value?.focus())
}

function closeTools() {
  if (!editingLink.value && !formatting.value) return false
  editingLink.value = formatting.value = false
  return true
}

function saveLink(remove = false) {
  const e = editor.value
  if (!e) return
  const href = webAddress(linkAddress.value)
  if (!href && !remove) {
    linkError.value = '请输入以 http:// 或 https:// 开头的网址'
    return
  }
  const label = linkLabel.value.trim() || href
  const chain = e.chain().focus()
  if (remove) chain.unsetLink().run()
  else if (label === e.state.doc.textBetween(e.state.selection.from, e.state.selection.to, ' ')) {
    chain.setLink({ href }).run()
  } else {
    chain.insertContent({ type: 'text', text: label, marks: [{ type: 'link', attrs: { href } }] }).unsetMark('link').run()
  }
  closeTools()
}

async function openLink(url: string) {
  const href = webAddress(url)
  if (!href) return
  if (isAndroid) {
    try { await memoHost.openWebLink({ url: href }) }
    catch { linkError.value = '无法打开网页，请检查浏览器设置。' }
  } else window.open(href, '_blank', 'noopener,noreferrer')
}

function keepCaretVisible() {
  const e = editor.value
  if (!e || !e.isFocused || composing) return
  e.commands.scrollIntoView()
}

onMounted(() => {
  try {
    const e = new Editor({
      extensions: [
        StarterKit.configure({
          code: false, codeBlock: false, heading: false, horizontalRule: false, italic: false, underline: false,
          link: { openOnClick: false, defaultProtocol: 'https', isAllowedUri: url => !!webAddress(url) },
        }),
        Highlight, TaskList, TaskItem.configure({
          a11y: { checkboxLabel: (_, checked) => checked ? '取消完成' : '标记完成' },
        }), photo,
      ],
      content: readDocument(props.draft),
      enableContentCheck: true,
      onContentError: ({ error }) => { throw error },
      editorProps: {
        attributes: {
          role: 'textbox', 'aria-label': '备忘正文', 'aria-multiline': 'true',
          'data-memo-body': '', 'data-placeholder': '写点什么…', spellcheck: 'false',
        },
        handleDOMEvents: {
          compositionstart: () => { setComposition(true); return false },
          compositionend: () => { setComposition(false); return false },
          click: (view, event) => {
            const anchor = (event.target as Element).closest('a')
            if (!anchor) return false
            event.preventDefault()
            editor.value?.chain().setTextSelection(view.posAtDOM(anchor, 0)).extendMarkRange('link').run()
            showLink()
            return true
          },
        },
        handleKeyDown: (_, event) => {
          if (event.key !== 'Enter' || !(event.ctrlKey || event.metaKey) || event.isComposing || composing) return false
          emit('save')
          return true
        },
      },
      onUpdate: sync,
    })
    lastDoc = e.state.doc
    editor.value = e
    window.visualViewport?.addEventListener('resize', keepCaretVisible)
    void nextTick(() => emit('ready'))
  } catch {
    emit('failed')
  }
})

onBeforeUnmount(() => {
  window.visualViewport?.removeEventListener('resize', keepCaretVisible)
  editor.value?.destroy()
})
defineExpose({ focus, finishInput, sync, insertPhotos, closeTools })
</script>

<template>
  <main class="editor-scroll" :inert="locked || undefined">
    <div class="editor-inner">
      <slot />
      <EditorContent v-if="editor" :editor="editor" class="rich-writing" :class="{ blank: editor.isEmpty }" />
    </div>
  </main>
  <div v-if="editor" class="editor-dock" :inert="locked || undefined">
    <div v-if="undoPhoto" class="remove-feedback" role="status">已移除照片
      <button class="text-button" :disabled="blocked" @click="editor.commands.undo()">撤销移除</button>
    </div>
    <form v-if="editingLink" class="link-sheet" @submit.prevent="saveLink()">
      <input ref="addressField" v-model="linkAddress" type="url" class="memo-field" aria-label="网址" placeholder="https://" required>
      <input v-model="linkLabel" class="memo-field" aria-label="显示文字" placeholder="显示文字（可选）">
      <p v-if="linkError" role="alert" class="form-error">{{ linkError }}</p>
      <div class="link-actions">
        <button v-if="selectedLink" class="text-button" type="button" @click="openLink(linkAddress)">打开</button>
        <button v-if="selectedLink" class="text-button" type="button" @click="saveLink(true)">移除链接</button>
        <button type="button" class="icon-button" aria-label="取消链接" @click="closeTools"><X /></button>
        <button type="submit" class="icon-button" aria-label="确定链接"><Check /></button>
      </div>
    </form>
    <template v-else>
      <div v-if="formatting" class="format-row" role="group" aria-label="文字格式" @mousedown.prevent>
        <button aria-label="粗体" :aria-pressed="editor.isActive('bold')" @click="editor.chain().focus().toggleBold().run()"><Bold /></button>
        <button aria-label="删除线" :aria-pressed="editor.isActive('strike')" @click="editor.chain().focus().toggleStrike().run()"><Strikethrough /></button>
        <button aria-label="高亮" :aria-pressed="editor.isActive('highlight')" @click="editor.chain().focus().toggleHighlight().run()"><Highlighter /></button>
        <button aria-label="引用" :aria-pressed="editor.isActive('blockquote')" @click="editor.chain().focus().toggleBlockquote().run()"><TextQuote /></button>
        <button aria-label="清除格式" @click="editor.chain().focus().unsetAllMarks().clearNodes().run()"><RemoveFormatting /></button>
      </div>
      <div class="tool-row" role="group" aria-label="编辑工具" @mousedown.prevent>
        <div class="tool-scroll">
          <button aria-label="添加照片" :disabled="blocked" @click="emit('pick')"><ImagePlus /></button>
          <button aria-label="链接" :aria-pressed="editor.isActive('link')" @click="showLink"><Link2 /></button>
          <button aria-label="待办" :aria-pressed="editor.isActive('taskList')" @click="editor.chain().focus().toggleTaskList().run()"><ListChecks /></button>
          <button aria-label="编号列表" :aria-pressed="editor.isActive('orderedList')" @click="editor.chain().focus().toggleOrderedList().run()"><ListOrdered /></button>
          <button aria-label="圆点列表" :aria-pressed="editor.isActive('bulletList')" @click="editor.chain().focus().toggleBulletList().run()"><List /></button>
          <button aria-label="格式" :aria-expanded="formatting" @click="formatting = !formatting">Aa</button>
          <button aria-label="撤销" :disabled="!editor.can().undo()" @click="editor.chain().focus().undo().run()"><Undo2 /></button>
          <button aria-label="重做" :disabled="!editor.can().redo()" @click="editor.chain().focus().redo().run()"><Redo2 /></button>
        </div>
        <button class="hide-keyboard" aria-label="收起键盘" @click="closeTools(); finishInput()"><ChevronDown /></button>
      </div>
    </template>
  </div>
</template>
