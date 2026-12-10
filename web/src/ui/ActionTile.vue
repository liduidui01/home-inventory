<script setup lang="ts">
import type { Component } from 'vue'
import { ArrowUpRight } from 'lucide-vue-next'

defineProps<{ icon: Component; title: string; detail?: string; tone: 'blue' | 'yellow' }>()
</script>

<template>
  <button type="button" class="action-tile" :class="'tile-' + tone">
    <span class="tile-icon"><component :is="icon" :size="24" aria-hidden="true" /></span>
    <span class="tile-copy"><strong>{{ title }}</strong><span v-if="detail">{{ detail }}</span></span>
    <ArrowUpRight class="tile-arrow" :size="19" aria-hidden="true" />
  </button>
</template>
