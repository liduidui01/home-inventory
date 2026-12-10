<script setup lang="ts">
defineProps<{ label: string }>()
</script>

<template>
  <div class="busy-progress">
    <span class="progress-track" role="progressbar" :aria-label="label"></span>
    <span role="status">{{ label }}</span>
  </div>
</template>
