<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import LocalFinder from '../components/LocalFinder.vue'

const page = ref<HTMLElement>()
function focusSearch(){
 page.value?.querySelector<HTMLInputElement>('[name=local-search]')?.focus()
}
onMounted(() => window.addEventListener('household-focus-assistant', focusSearch))
onBeforeUnmount(() => window.removeEventListener('household-focus-assistant', focusSearch))
</script>

<template>
 <section ref="page" class="ai-daily-page ai-assistant-page" aria-label="查找本机物品">
  <LocalFinder message="搜索只使用本机库存。需要 AI 助手时，请在 Windows 或安卓安装版中打开。"/>
 </section>
</template>
