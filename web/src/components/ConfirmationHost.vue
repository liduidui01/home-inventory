<script setup lang="ts">
import {onBeforeUnmount} from 'vue'
import {AlertTriangle,Info} from 'lucide-vue-next'
import Modal from './Modal.vue'
import {confirmation,finishConfirmation} from '../lib/confirm'
onBeforeUnmount(()=>finishConfirmation(false))
</script>
<template><Transition name="panel"><Modal v-if="confirmation" :title="confirmation.title" @close="finishConfirmation(false)"><div class="confirmation-copy"><span class="confirmation-symbol" :class="{danger:confirmation.danger}"><component :is="confirmation.danger?AlertTriangle:Info" :size="25" aria-hidden="true"/></span><p>{{confirmation.message}}</p></div><footer><button autofocus class="button secondary" @click="finishConfirmation(false)">取消</button><button class="button" :class="confirmation.danger?'danger':'primary'" @click="finishConfirmation(true)">{{confirmation.confirmText||'确认'}}</button></footer></Modal></Transition></template>
<style scoped>.confirmation-copy{display:flex;align-items:flex-start;gap:16px;margin:12px 0 24px}.confirmation-copy p{white-space:pre-line;overflow-wrap:anywhere;margin:0;line-height:1.8}.confirmation-symbol{display:grid;place-items:center;flex-shrink:0;width:48px;height:48px;border-radius:12px;background:var(--green-soft);color:var(--green)}.confirmation-symbol.danger{background:var(--red-soft);color:var(--red)}</style>
