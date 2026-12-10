<script setup lang="ts">
const enabled = defineModel<boolean>({ required: true })
</script>

<template>
  <button type="button" role="switch" :aria-checked="enabled" class="switch-row" @click="enabled = !enabled">
    <span><slot /></span>
    <span class="switch-track" aria-hidden="true"></span>
  </button>
</template>
