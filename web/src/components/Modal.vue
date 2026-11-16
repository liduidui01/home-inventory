<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from 'vue'
import { X } from 'lucide-vue-next'
import PendingActionControls from './PendingActionControls.vue'
import { isAndroid } from '../platform'
const props = defineProps<{title:string;busy?:boolean}>()
const emit = defineEmits<{close:[]}>()
const dialog = ref<HTMLDialogElement>()
const titleId = useId()
let returnFocus:HTMLElement | null = null
function close() { if (!props.busy) emit('close') }
function backdropClick(event:MouseEvent) {
  if (event.target !== dialog.value) return
  const rect = dialog.value.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) close()
}
onMounted(() => {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal()
  // Opening a phone sheet should not immediately summon the soft keyboard.
  if(!isAndroid)dialog.value?.querySelector<HTMLElement>('input:not([type=checkbox]):not(:disabled),select:not(:disabled),textarea:not(:disabled)')?.focus()
})
onBeforeUnmount(() => {
  dialog.value?.close()
  if (returnFocus?.isConnected) returnFocus.focus({preventScroll:true})
})
</script>
<template><dialog ref="dialog" class="dialog native-dialog" :aria-labelledby="titleId" :aria-busy="busy || undefined" @cancel.prevent="close" @click="backdropClick"><header><h2 :id="titleId">{{title}}</h2><button class="icon-button" type="button" :disabled="busy" aria-label="关闭" @click="close"><X aria-hidden="true"/></button></header><PendingActionControls/><slot/></dialog></template>
