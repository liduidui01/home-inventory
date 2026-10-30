<script setup lang="ts">
import { ref } from 'vue'
import { Check, ChevronDown, LayoutGrid, List } from 'lucide-vue-next'
import Modal from './Modal.vue'
type ViewMode='card'|'compact'
const props=defineProps<{modelValue:ViewMode;disabled?:boolean}>()
const emit=defineEmits<{'update:modelValue':[value:ViewMode]}>()
const open=ref(false),draft=ref<ViewMode>('card')
function choose(){draft.value=props.modelValue;open.value=true}
function apply(){emit('update:modelValue',draft.value);open.value=false}
</script>
<template>
  <button class="button secondary inventory-view-choice" type="button" :disabled="disabled" aria-haspopup="dialog" :aria-expanded="open" @click="choose"><component :is="modelValue==='card'?LayoutGrid:List" :size="17" aria-hidden="true"/><span>显示方式：{{modelValue==='card'?'卡片':'紧凑列表'}}</span><ChevronDown :size="16" aria-hidden="true"/></button>
  <Modal v-if="open" title="显示方式" class="view-choice-dialog adaptive-sheet" @close="open=false">
    <form @submit.prevent="apply">
      <fieldset class="view-choice-options"><legend class="sr-only">选择物品的显示方式</legend>
        <label v-for="choice in [{value:'card',title:'卡片',detail:'图片和物品信息一目了然',icon:LayoutGrid},{value:'compact',title:'紧凑列表',detail:'集中浏览，展开查看详细信息',icon:List}]" :key="choice.value" :class="{'view-choice-selected':draft===choice.value}">
          <input v-model="draft" type="radio" name="item-view-choice" :value="choice.value"/>
          <component :is="choice.icon" :size="21" aria-hidden="true"/>
          <span><strong>{{choice.title}}</strong><small>{{choice.detail}}</small></span>
          <Check v-if="draft===choice.value" :size="20" aria-hidden="true"/>
        </label>
      </fieldset>
      <footer><button class="button secondary" type="button" @click="open=false">取消</button><button class="button primary" type="submit">应用显示方式</button></footer>
    </form>
  </Modal>
</template>
<style scoped>
.inventory-view-choice{min-height:44px;gap:8px;white-space:normal;text-align:left}
.inventory-view-choice span{overflow-wrap:anywhere}
.inventory-view-choice svg{flex-shrink:0}
@media(min-width:701px){.view-choice-dialog{max-width:440px}}
.view-choice-options{border:0;padding:0;margin:20px 0;display:grid;gap:12px;min-width:0}
.view-choice-options label{display:flex;align-items:center;gap:12px;padding:16px;min-height:76px;border:1px solid var(--line);border-radius:10px;cursor:pointer;margin:0}
.view-choice-options label:focus-within{outline:2px solid var(--green);outline-offset:3px}
.view-choice-options label.view-choice-selected{border-color:var(--green);background:var(--surface-muted)}
.view-choice-options input{width:20px;height:20px;margin:0;accent-color:var(--green);flex:0 0 20px}
.view-choice-options label>span{flex:1;min-width:0}
.view-choice-options strong,.view-choice-options small{display:block;overflow-wrap:anywhere}
.view-choice-options strong{font-size:16px}
.view-choice-options small{font-size:13px;color:var(--muted);line-height:1.6;margin-top:4px}
.view-choice-options svg{flex-shrink:0}
.view-choice-dialog footer{display:flex;gap:12px;justify-content:flex-end}
.view-choice-dialog footer .button{min-height:44px}
@media(max-width:700px){
  .inventory-view-choice{width:100%;min-height:48px;justify-content:flex-start}
  .inventory-view-choice span{flex:1}
  .view-choice-dialog footer .button{min-height:48px;flex:1}
}
</style>
