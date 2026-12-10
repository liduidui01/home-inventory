<script setup lang="ts">
import { ChevronRight } from 'lucide-vue-next'
import type { RouteLocationRaw } from 'vue-router'
import HouseholdIcon, { type HouseholdIconName } from './HouseholdIcon.vue'

defineProps<{
  to: RouteLocationRaw
  icon: HouseholdIconName
  label: string
  count: number
  tone: 'blue' | 'red' | 'yellow' | 'green'
}>()
</script>

<template>
  <RouterLink class="inventory-tile" :to="to" :data-tone="tone">
    <span class="tile-icon"><HouseholdIcon :name="icon"/></span>
    <ChevronRight class="tile-arrow" :size="18" aria-hidden="true"/>
    <span class="tile-label">{{ label }}</span>
    <span class="tile-count"><strong>{{ count }}</strong> <small>条</small></span>
  </RouterLink>
</template>
