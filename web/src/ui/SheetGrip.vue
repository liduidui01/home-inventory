<script setup lang="ts">
import { onBeforeUnmount } from 'vue'

const props = defineProps<{ busy: boolean }>()
const emit = defineEmits<{ dismiss: [] }>()
let drag: { id: number; y: number; panel: HTMLElement } | undefined

function start(event: PointerEvent) {
  const grip = event.currentTarget as HTMLElement
  const panel = grip.parentElement
  if (!panel || props.busy || !event.isPrimary || event.button !== 0) return
  grip.setPointerCapture(event.pointerId)
  drag = { id: event.pointerId, y: event.clientY, panel }
  panel.classList.add('pulling')
}

function move(event: PointerEvent) {
  if (!drag || event.pointerId !== drag.id) return
  const distance = Math.max(0, event.clientY - drag.y)
  drag.panel.style.setProperty('--pull-y', distance + 'px')
}

function end(event?: PointerEvent) {
  if (!drag || (event && event.pointerId !== drag.id)) return
  const { panel, y } = drag
  drag = undefined
  const threshold = Math.min(92, panel.clientHeight * .28)
  if (!props.busy && event?.type === 'pointerup' && event.clientY - y > threshold) {
    emit('dismiss')
  }
  panel.classList.remove('pulling')
  panel.style.removeProperty('--pull-y')
}

onBeforeUnmount(() => end())
</script>

<template>
  <div class="sheet-grip" aria-hidden="true" @pointerdown.prevent="start" @pointermove="move"
    @pointerup="end" @pointercancel="end" @lostpointercapture="end"></div>
</template>
