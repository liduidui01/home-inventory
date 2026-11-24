<script setup lang="ts">
import {computed} from 'vue'
import {isAndroid} from '../platform'
import AppSelect from './AppSelect.vue'

defineOptions({inheritAttrs:false})
const props=defineProps<{label:string;list:string;values:readonly string[];disabled?:boolean}>()
const model=defineModel<string>({required:true})
const options=computed(()=>props.values.map(value=>({value,label:value})))
</script>

<template>
 <span v-if="isAndroid" class="android-suggested-field" :class="{'has-choices':options.length}">
  <input v-bind="$attrs" v-model.trim="model" :disabled="disabled" :aria-label="label"/>
  <AppSelect v-if="options.length" v-model="model" :label="'选择'+label" :options="options" :disabled="disabled" icon-only/>
 </span>
 <input v-else v-bind="$attrs" v-model.trim="model" :list="list" :disabled="disabled"/>
</template>
