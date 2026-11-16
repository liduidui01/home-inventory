<script setup lang="ts">
import { ChevronDown, LayoutGrid, List } from 'lucide-vue-next'
type ViewMode='card'|'compact'
const props=defineProps<{modelValue:ViewMode;disabled?:boolean}>()
const emit=defineEmits<{'update:modelValue':[value:ViewMode]}>()
function change(event:Event){
  const value=(event.target as HTMLSelectElement).value
  if(!props.disabled&&(value==='card'||value==='compact'))emit('update:modelValue',value)
}
</script>
<template>
  <label class="inventory-view-choice">
    <span class="sr-only">显示方式</span>
    <component :is="modelValue==='card'?LayoutGrid:List" class="view-choice-icon" :size="17" aria-hidden="true"/>
    <select name="item-view" :value="modelValue" :disabled="disabled" @change="change">
      <option value="card">卡片</option>
      <option value="compact">紧凑列表</option>
    </select>
    <ChevronDown class="view-choice-arrow" :size="16" aria-hidden="true"/>
  </label>
</template>
<style scoped>
.inventory-view-choice{position:relative;display:block;min-width:0;width:170px;max-width:100%}
.inventory-view-choice select{display:block;appearance:none;-webkit-appearance:none;width:100%;min-width:0;min-height:var(--control-height);padding:10px 40px;border:1px solid var(--line-strong);border-radius:var(--control-radius);background:var(--surface);color:var(--ink);font:inherit;font-size:var(--control-font-size);font-weight:600;line-height:22px;cursor:pointer}
.inventory-view-choice select:hover:not(:disabled){border-color:var(--green);background:var(--surface-muted)}
.inventory-view-choice select:disabled{opacity:.48;cursor:not-allowed}
.view-choice-icon,.view-choice-arrow{position:absolute;top:50%;transform:translateY(-50%);pointer-events:none;color:var(--ink)}
.view-choice-icon{left:13px}.view-choice-arrow{right:13px}
@media(max-width:700px){.inventory-view-choice{width:100%}.inventory-view-choice select{min-height:48px}}
</style>
