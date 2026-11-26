<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ImageOff } from 'lucide-vue-next'
import { readPhoto } from './store'

const props = defineProps<{ id: string; label: string; full?: boolean; lazy?: boolean; local?: Blob }>()
const host = ref<HTMLElement>()
const source = ref('')
const failed = ref(false)
let observer: IntersectionObserver | undefined
let revision = 0

function clear() {
  if (source.value) URL.revokeObjectURL(source.value)
  source.value = ''
  failed.value = false
}

async function load() {
  const version = ++revision
  clear()
  if (props.local) {
    source.value = URL.createObjectURL(props.local)
    return
  }
  try {
    const photo = await readPhoto(props.id)
    if (version !== revision) return
    if (photo) source.value = URL.createObjectURL(props.full ? photo.original : photo.thumbnail)
    else failed.value = true
  } catch {
    if (version === revision) failed.value = true
  }
}

function observe() {
  observer?.disconnect()
  if (!props.lazy || !host.value || !('IntersectionObserver' in window)) {
    void load()
    return
  }
  observer = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return
    observer?.disconnect()
    void load()
  }, { rootMargin: '160px' })
  observer.observe(host.value)
}

onMounted(observe)
watch(() => [props.id, props.full, props.local], observe)
onBeforeUnmount(() => {
  revision++
  observer?.disconnect()
  clear()
})
</script>

<template>
  <span ref="host" class="photo-view" :class="{ 'photo-full': full }">
    <img v-if="source && !failed" :src="source" :alt="label" @error="failed = true">
    <span v-else-if="failed" class="photo-error">
      <ImageOff :size="20" aria-hidden="true" />
      <span v-if="full">这张照片暂时无法显示</span>
    </span>
  </span>
</template>
