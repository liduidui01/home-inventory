<script setup lang="ts" generic="T extends string | number | null | undefined">
import {computed,ref} from 'vue'
import {Check,ChevronDown,Search} from 'lucide-vue-next'
import {isAndroid} from '../platform'
import Modal from './Modal.vue'

defineOptions({inheritAttrs:false})
const props=defineProps<{label:string;options:readonly {value:T;label:string;disabled?:boolean}[];disabled?:boolean;iconOnly?:boolean}>()
const emit=defineEmits<{change:[value:T]}>()
const model=defineModel<T>()
const open=ref(false),query=ref('')
const selection=computed({
 get:()=>model.value,
 set:(value:T|undefined)=>{model.value=value;emit('change',value as T)},
})
const chosen=computed(()=>props.options.find(option=>option.value===model.value))
const filtered=computed(()=>{
 const term=query.value.trim().toLocaleLowerCase()
 return props.options.filter(option=>(!option.disabled||option.value!=='')&&(!term||option.label.toLocaleLowerCase().includes(term)))
})
function show(){query.value='';open.value=true}
function choose(value:T){selection.value=value;open.value=false}
</script>

<template>
 <template v-if="isAndroid">
  <button v-bind="$attrs" type="button" class="android-field-trigger" :class="{'android-field-icon':iconOnly}" aria-haspopup="dialog" :aria-expanded="open" :aria-label="chosen&&!iconOnly?`${label}，${chosen.label}`:label" :disabled="disabled" @click="show">
   <span v-if="!iconOnly">{{chosen?.label||label}}</span><ChevronDown :size="18" aria-hidden="true"/>
  </button>
  <Teleport to="body">
   <Transition name="panel"><Modal v-if="open" :title="label" :show-pending="false" @close="open=false">
    <label v-if="options.length>8" class="android-search android-field-search"><Search :size="17" aria-hidden="true"/><input v-model="query" type="search" :aria-label="'查找'+label" placeholder="搜索选项" autocomplete="off"/></label>
    <div class="android-field-options" role="group" :aria-label="label">
     <button v-for="option in filtered" :key="String(option.value)" type="button" class="android-option" :aria-pressed="option.value===model" :disabled="option.disabled" @click="choose(option.value)">
      <span>{{option.label}}</span><Check class="motion-check" v-if="option.value===model" :size="18" aria-hidden="true"/>
     </button>
    </div>
    <p v-if="!filtered.length" class="muted small" role="status">{{query?'没有匹配的选项。':'暂无选项。'}}</p>
   </Modal></Transition>
  </Teleport>
 </template>
 <select v-else v-bind="$attrs" v-model="selection" :aria-label="label" :disabled="disabled">
  <option v-for="option in options" :key="String(option.value)" :value="option.value" :disabled="option.disabled">{{option.label}}</option>
 </select>
</template>
