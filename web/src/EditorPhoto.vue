<script setup lang="ts">
import { computed } from 'vue'
import { NodeViewWrapper, nodeViewProps } from '@tiptap/vue-3'
import { X } from 'lucide-vue-next'
import { closeHistory } from '@tiptap/pm/history'
import PhotoView from './PhotoView.vue'

const props = defineProps(nodeViewProps)
const options = props.extension.options
const id = computed<string>(() => props.node.attrs.id)
function removePhoto() {
  props.editor.view.dispatch(closeHistory(props.editor.state.tr))
  props.deleteNode()
}
</script>

<template>
  <NodeViewWrapper class="editor-image" contenteditable="false">
    <button type="button" class="photo-tile" :disabled="options.blocked()"
      :aria-label="'查看第 ' + options.index(id) + ' 张照片'" @click="options.open(id, $event)">
      <PhotoView :id="id" :local="options.local(id)" label="" lazy />
    </button>
    <button type="button" class="photo-remove" :disabled="options.blocked()"
      :aria-label="'移除第 ' + options.index(id) + ' 张照片'" @click="removePhoto">
      <X :size="18" aria-hidden="true" />
    </button>
  </NodeViewWrapper>
</template>
