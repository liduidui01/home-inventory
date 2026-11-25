<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Image as ImageIcon, ZoomIn } from 'lucide-vue-next'
import { readPhoto } from '../lib/photos'
import Modal from './Modal.vue'
const props = defineProps<{ id: number; hash: string; name: string; thumbnail?: boolean }>()
const element = ref<HTMLElement>(), source = ref(''), error = ref(false), enlarged = ref(false)
let observer: IntersectionObserver | undefined, generation = 0, visible = false
function activate() {
  if (visible) return
  visible = true; observer?.disconnect()
  window.removeEventListener('scroll', checkVisibility, true)
  window.removeEventListener('resize', checkVisibility)
  void read()
}
function checkVisibility() {
  const rectangle = element.value?.getBoundingClientRect()
  if (rectangle && rectangle.bottom >= -200 && rectangle.top <= window.innerHeight + 200) activate()
}
async function read() {
  if (!visible) return
  const token = ++generation
  source.value = ''; error.value = false
  try { const url = await readPhoto(props.id, props.hash); if (token === generation) source.value = url }
  catch { if (token === generation) error.value = true }
}
watch(() => [props.id, props.hash], read)
onMounted(() => {
  if (typeof IntersectionObserver !== 'undefined' && element.value) {
    observer = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) activate() }, { rootMargin: '200px' })
    observer.observe(element.value)
    return
  }
  checkVisibility()
  if (visible) return
  window.addEventListener('scroll', checkVisibility, { capture: true, passive: true })
  window.addEventListener('resize', checkVisibility, { passive: true })
})
onBeforeUnmount(() => { generation++; observer?.disconnect(); window.removeEventListener('scroll', checkVisibility, true); window.removeEventListener('resize', checkVisibility) })
</script>
<template>
  <div ref="element" class="item-photo">
    <img v-if="source&&thumbnail" :src="source" alt="" width="80" height="80" loading="lazy" style="display:block;width:100%;height:100%;object-fit:contain"/><button v-else-if="source" type="button" class="item-photo-open motion-reveal" :aria-label="`放大${name}的图片`" @click="enlarged = true"><img :src="source" :alt="`${name}的图片`" loading="lazy"/><span class="item-photo-zoom"><ZoomIn :size="16" aria-hidden="true"/></span></button>
    <div v-else-if="error&&thumbnail" class="item-photo-loading" aria-hidden="true"><ImageIcon :size="20" aria-hidden="true"/></div>
    <button v-else-if="error" type="button" class="item-photo-retry" @click="read"><ImageIcon :size="22" aria-hidden="true"/><span>图片未能读取，点击重试</span></button>
    <div v-else class="item-photo-loading" role="status"><ImageIcon :size="24" aria-hidden="true"/><span class="sr-only">正在读取图片</span></div>
  </div>
  <Transition name="panel"><Modal v-if="enlarged" :title="name+'的图片'" @close="enlarged=false"><img class="item-photo-full" :src="source" :alt="`${name}的图片`"/></Modal></Transition>
</template>
