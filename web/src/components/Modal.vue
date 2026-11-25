<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from 'vue'
import { X } from 'lucide-vue-next'
import PendingActionControls from './PendingActionControls.vue'
import { isAndroid } from '../platform'
import { closeAndroidSheet, openAndroidSheet } from '../lib/android-interaction'
const props = withDefaults(defineProps<{title:string;busy?:boolean;showPending?:boolean;panelId?:string;back?:()=>void}>(),{showPending:true})
const emit = defineEmits<{close:[]}>()
const dialog = ref<HTMLDialogElement>()
const titleId = useId()
let returnFocus:HTMLElement | null = null
const opensKeyboard=(element:HTMLElement|null)=>element?.matches('input:not([type=checkbox]):not([type=radio]),textarea,[contenteditable=true]')
function close() { if (!props.busy) emit('close') }
function cancel(){if(!props.busy){if(props.back)props.back();else close()}}
function backdropClick(event:MouseEvent) {
  if (event.target !== dialog.value) return
  const rect = dialog.value.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) close()
}
onMounted(() => {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  if(isAndroid&&opensKeyboard(returnFocus)){returnFocus?.blur();returnFocus=null}
  if(isAndroid&&dialog.value)openAndroidSheet(dialog.value)
  else dialog.value?.showModal()
  // Opening a phone sheet should not immediately summon the soft keyboard.
  if(!isAndroid)dialog.value?.querySelector<HTMLElement>('input:not([type=checkbox]):not(:disabled),select:not(:disabled),textarea:not(:disabled)')?.focus()
})
onBeforeUnmount(() => {
  const element=dialog.value
  if(element?.getAnimations?.().some(animation=>animation.playState==='running')){
    const {opacity,transform}=getComputedStyle(element)
    element.style.setProperty('--panel-leave-opacity',opacity)
    element.style.setProperty('--panel-leave-transform',transform)
  }
  if(isAndroid&&element)closeAndroidSheet(element)
  else element?.close()
  if (returnFocus?.isConnected) returnFocus.focus({preventScroll:true})
  element?.setAttribute('aria-hidden','true')
  element?.setAttribute('inert','')
})
</script>
<template><dialog :id="panelId" ref="dialog" class="dialog native-dialog" :class="{'android-sheet':isAndroid}" :aria-labelledby="titleId" :aria-busy="busy || undefined" @cancel.prevent="cancel" @click="backdropClick"><header><slot name="header-start"/><h2 :id="titleId">{{title}}</h2><button class="icon-button" type="button" :disabled="busy" aria-label="关闭" @click="close"><X aria-hidden="true"/></button></header><PendingActionControls v-if="showPending"/><slot/></dialog></template>
