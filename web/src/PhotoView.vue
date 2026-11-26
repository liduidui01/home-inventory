<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ImageOff } from 'lucide-vue-next'
import { whenNearViewport } from './motion'
import { readPhoto } from './store'

const props = defineProps<{ id: string; label: string; full?: boolean; lazy?: boolean; local?: Blob }>()
const host = ref<HTMLElement>()
const source = ref('')
const renderedLabel = ref('')
const failed = ref(false)
const waiting = ref(false)
let stopObservation: (() => void) | undefined
let revision = 0
const urls = new Set<string>()

function release(url: string) {
  if (urls.delete(url)) URL.revokeObjectURL(url)
}

function readyImage(url: string) {
  return new Promise<void>((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve()
    image.onerror = () => reject(new Error('无法显示照片'))
    image.src = url
  })
}

async function load() {
  const current = ++revision
  waiting.value = true
  let url = ''
  try {
    const photo = !props.local ? await readPhoto(props.id) : undefined
    if (current !== revision) return
    const media = props.local ?? (props.full ? photo?.original : photo?.thumbnail)
    if (!media) throw new Error('找不到照片')
    url = URL.createObjectURL(media)
    urls.add(url)
    await readyImage(url)
    if (current !== revision) return
    release(source.value)
    source.value = url
    renderedLabel.value = props.label
    failed.value = false
  } catch {
    if (current === revision) {
      release(source.value)
      source.value = ''
      failed.value = true
    }
  } finally {
    if (url !== source.value) release(url)
    if (current === revision) waiting.value = false
  }
}

function observe() {
  stopObservation?.()
  if (props.lazy && host.value && !source.value) {
    stopObservation = whenNearViewport(host.value, () => { void load() })
  } else {
    void load()
  }
}

onMounted(observe)
watch(() => [props.id, props.full, props.local] as const, ([id, full, local], [previousId, previousFull, previousLocal]) => {
  if (source.value && id === previousId && full === previousFull && previousLocal && !local) return
  observe()
})
onBeforeUnmount(() => {
  revision++
  stopObservation?.()
  for (const url of urls) release(url)
})
</script>

<template>
  <span ref="host" class="photo-view" :class="{ 'photo-full': full }" :aria-busy="full && waiting || undefined">
    <img v-if="source && !failed" :key="source" :src="source" :alt="renderedLabel">
    <span v-else-if="failed" class="photo-error">
      <ImageOff :size="20" aria-hidden="true" />
      <span v-if="full">暂时无法显示照片</span>
    </span>
  </span>
</template>
