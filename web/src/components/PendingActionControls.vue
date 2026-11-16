<script setup lang="ts">
import {uiPending,uiBusy,uiError,resolveUiAction,cancelUiAction} from '../lib/ui-actions'
</script>
<template><section v-if="uiPending&&!uiBusy" class="pending-action-panel" role="alert"><strong>先核对上一次保存</strong><p>{{uiError||'请求结果暂时不明，再次操作前先核对，避免重复保存。'}}</p><div><button type="button" class="button secondary" @click="resolveUiAction()">核对结果</button><button type="button" class="button secondary" @click="resolveUiAction(true)">重试原操作</button><button type="button" class="button secondary" @click="cancelUiAction">放弃本次</button></div></section></template>
<style scoped>.pending-action-panel{padding:14px;margin:0 0 16px;background:var(--amber-soft);border-radius:12px;font-size:14px;line-height:1.7}.pending-action-panel p{font-size:13px;margin:6px 0 10px}.pending-action-panel>div{display:flex;gap:8px;flex-wrap:wrap}.pending-action-panel .button{font-size:13px}</style>
