<script setup lang="ts">
import { ref } from 'vue'
import { Search, X } from 'lucide-vue-next'

defineProps<{name: string; label: string; placeholder: string}>()
const query = defineModel<string>({required: true})
const field = ref<HTMLInputElement>()

function clear(){
 query.value = ''
 field.value?.focus({preventScroll: true})
}
function onKey(event: KeyboardEvent){
 if(event.isComposing || event.key !== 'Escape' || !query.value) return
 event.preventDefault()
 event.stopPropagation()
 clear()
}
</script>

<template>
 <div class="search-field">
  <Search :size="19" aria-hidden="true"/>
  <input ref="field" v-model="query" :name="name" type="search" :aria-label="label" :placeholder="placeholder"
   autocomplete="off" enterkeyhint="search" aria-keyshortcuts="/" @keydown="onKey"/>
  <button v-if="query" type="button" class="icon-button" aria-label="清除搜索" @mousedown.prevent @click="clear">
   <X :size="17" aria-hidden="true"/>
  </button>
  <kbd v-else aria-hidden="true">/</kbd>
 </div>
</template>

<style scoped>
.search-field { cursor: text; padding-right: 6px; }
.search-field input { flex: 1; }
.search-field input::-webkit-search-cancel-button { appearance: none; }
.search-field button { width: 44px; height: 44px; color: var(--muted); }
kbd { display: none; }
@media (min-width: 1000px) and (pointer: fine) {
 kbd { display: block; padding: 0 7px; margin-right: 6px; border: 1px solid var(--line); border-radius: 7px; color: var(--muted); font: 700 14px/23px Nunito, sans-serif; }
}
@media (max-width: 767px) {
 .search-field input { font-size: 16px; }
 .search-field input::placeholder { font-size: 13px; }
}
</style>
