<script setup lang="ts">
import {ChevronDown} from 'lucide-vue-next'
</script>

<template>
 <summary class="settings-summary">
  <span class="settings-summary-title"><slot/></span>
  <span class="settings-summary-action" aria-hidden="true">
   <span class="disclosure-expand">展开</span><span class="disclosure-collapse">收起</span>
   <ChevronDown :size="17"/>
  </span>
 </summary>
</template>

<style scoped>
.settings-summary{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px;cursor:pointer;list-style:none;font-size:.875rem;font-weight:600}
.settings-summary::-webkit-details-marker{display:none}
.settings-summary-title{display:flex;align-items:center;gap:8px;min-width:0}
.settings-summary-action{flex:none;display:inline-flex;align-items:center;gap:4px;color:var(--green-dark);font-size:.8125rem;font-weight:500}
.disclosure-collapse,details[open]>summary .disclosure-expand{display:none}
details[open]>summary .disclosure-collapse{display:inline}
details[open]>summary .settings-summary-action svg{transform:rotate(180deg)}
@media(max-width:760px){.settings-summary{min-height:48px}}
</style>
