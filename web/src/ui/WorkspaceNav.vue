<script setup lang="ts">
import { BookText, CircleUserRound } from 'lucide-vue-next'

type Workspace = 'memos' | 'mine'
defineProps<{ active: Workspace }>()
const emit = defineEmits<{ navigate: [workspace: Workspace] }>()
</script>

<template>
  <nav class="workspace-nav" aria-label="主导航" :class="{ 'nav-mine': active === 'mine' }">
    <button type="button" class="workspace-destination" data-tab-memos
      :aria-current="active === 'memos' ? 'page' : undefined" @click="emit('navigate', 'memos')">
      <BookText :size="21" aria-hidden="true" /><span>备忘</span>
    </button>
    <button type="button" class="workspace-destination"
      :aria-current="active === 'mine' ? 'page' : undefined" @click="emit('navigate', 'mine')">
      <CircleUserRound :size="21" aria-hidden="true" /><span>我的</span>
    </button>
  </nav>
</template>
