<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { X } from 'lucide-vue-next'
const props=defineProps<{title:string;busy?:boolean}>()
const emit=defineEmits<{close:[]}>()
const dialog=ref<HTMLDialogElement>()
function close(){if(!props.busy)emit('close')}
onMounted(()=>{dialog.value?.showModal();dialog.value?.querySelector<HTMLInputElement>('input:not([type=checkbox]),select,textarea')?.focus()})
onBeforeUnmount(()=>dialog.value?.close())
</script>
<template><dialog ref="dialog" class="dialog native-dialog" @cancel.prevent="close" @click="($event.target===dialog)&&close()"><header><h2>{{title}}</h2><button class="icon-button" type="button" :disabled="busy" aria-label="关闭" @click="close"><X aria-hidden="true"/></button></header><slot/></dialog></template>
