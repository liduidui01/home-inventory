<script setup lang="ts" generic="T extends string">
import { computed } from 'vue'

const props = defineProps<{
  label: string
  options: ReadonlyArray<{ value: T; label: string }>
}>()
const model = defineModel<T>({ required: true })
const index = computed(() => props.options.findIndex(option => option.value === model.value))

function move(event: KeyboardEvent) {
  const offset = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
  if ((!offset && event.key !== 'Home' && event.key !== 'End') || event.altKey || event.metaKey || event.ctrlKey) return
  const group = event.currentTarget as HTMLElement
  const buttons = Array.from(group.querySelectorAll('button'))
  const current = buttons.indexOf(event.target as HTMLButtonElement)
  if (current < 0) return
  event.preventDefault()
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 :
    (current + buttons.length + offset) % buttons.length
  model.value = props.options[next]!.value
  buttons[next]?.focus()
}
</script>

<template>
  <div class="section-tabs segmented-control" role="group" :aria-label="label"
    :style="{ '--segment-count': options.length, '--segment-index': index }" @keydown="move">
    <button v-for="option in options" :key="option.value" type="button"
      :aria-pressed="model === option.value" @click="model = option.value">
      {{ option.label }}
    </button>
  </div>
</template>
